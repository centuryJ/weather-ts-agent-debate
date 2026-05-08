"""
core/api_client.py
统一API客户端

设计要点：
  1. 单例 aiohttp.ClientSession + TCPConnector 连接池
  2. 支持 20+ 并发（TCPConnector limit=200, limit_per_host=100）
  3. 加权轮询多个 API Key
  4. request_interval 控制请求间隔，避免触发 429 限速
  5. 429 单独处理，指数退避重试
  6. 程序退出时调用 close() 释放连接池
"""

from __future__ import annotations

import asyncio
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import aiohttp
from loguru import logger


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    api_key_env: str
    model: str
    max_tokens: int = 4096
    temperature: float = 0.7
    weight: int = 1

    @property
    def api_key(self) -> str:
        key = os.environ.get(self.api_key_env, "")
        if not key:
            raise EnvironmentError(f"环境变量 {self.api_key_env} 未设置")
        return key


@dataclass
class ChatMessage:
    role: str
    content: str
    agent_id: Optional[str] = None
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass
class APIResponse:
    content: str
    provider: str
    model: str
    usage: Dict[str, int]
    latency: float
    success: bool = True
    error: Optional[str] = None


class UnifiedAPIClient:

    ANTHROPIC_NATIVE = {"anthropic"}

    def __init__(
        self,
        providers: List[ProviderConfig],
        max_concurrent: int = 10,
        retry_attempts: int = 5,
        retry_delay: float = 5.0,
        request_timeout: int = 120,
        request_interval: float = 2.0,
    ):
        if not providers:
            raise ValueError("At least one API provider must be configured.")

        self._providers: Dict[str, ProviderConfig] = {p.name: p for p in providers}
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._retry_attempts = retry_attempts
        self._retry_delay = retry_delay
        self._request_timeout = request_timeout
        self._request_interval = request_interval

        # 加权轮询池
        self._rr_pool: List[str] = []
        for p in providers:
            self._rr_pool.extend([p.name] * p.weight)
        self._rr_index = 0
        self._rr_lock = asyncio.Lock()

        # 请求间隔控制
        self._last_request_time: float = 0.0
        self._interval_lock = asyncio.Lock()

        # 懒加载单例 Session
        self._session: Optional[aiohttp.ClientSession] = None
        self._session_lock = asyncio.Lock()

        # 调用统计
        self._stats: Dict[str, Dict] = defaultdict(
            lambda: {"calls": 0, "errors": 0, "total_tokens": 0, "total_latency": 0.0}
        )

    # ── Session 管理 ──────────────────────────────

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            async with self._session_lock:
                if self._session is None or self._session.closed:
                    connector = aiohttp.TCPConnector(
                        limit=200,
                        limit_per_host=100,
                        keepalive_timeout=60,
                        enable_cleanup_closed=True,
                        force_close=False,
                    )
                    self._session = aiohttp.ClientSession(
                        connector=connector,
                        timeout=aiohttp.ClientTimeout(total=self._request_timeout),
                    )
                    logger.debug("🔌 aiohttp ClientSession 已创建")
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()
            await asyncio.sleep(0.25)
            logger.debug("🔌 aiohttp ClientSession 已关闭")

    # ── 请求间隔控制 ──────────────────────────────

    async def _wait_interval(self) -> None:
        """
        全局请求间隔控制：
        确保任意两次请求之间至少间隔 request_interval 秒。
        多个并发请求会排队，不会同时打出。
        """
        if self._request_interval <= 0:
            return
        async with self._interval_lock:
            now = time.time()
            wait = self._request_interval - (now - self._last_request_time)
            if wait > 0:
                logger.debug(f"  请求间隔等待 {wait:.2f}s")
                await asyncio.sleep(wait)
            self._last_request_time = time.time()

    # ── 轮询调度 ──────────────────────────────────

    async def _next_provider(self, preferred: Optional[str] = None) -> ProviderConfig:
        if preferred and preferred in self._providers:
            return self._providers[preferred]
        async with self._rr_lock:
            name = self._rr_pool[self._rr_index % len(self._rr_pool)]
            self._rr_index += 1
        return self._providers[name]

    # ── 公共调用入口 ──────────────────────────────

    async def chat(
        self,
        messages: List[ChatMessage],
        provider_name: Optional[str] = None,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> APIResponse:
        provider = await self._next_provider(provider_name)

        for attempt in range(1, self._retry_attempts + 1):
            try:
                # 请求前等待间隔，避免瞬间并发触发限速
                await self._wait_interval()

                async with self._semaphore:
                    session = await self._get_session()
                    if provider.name in self.ANTHROPIC_NATIVE:
                        resp = await self._call_anthropic(
                            session, provider, messages, system_prompt, max_tokens, temperature
                        )
                    else:
                        resp = await self._call_openai_compatible(
                            session, provider, messages, system_prompt, max_tokens, temperature
                        )
                self._record_stats(provider.name, resp)
                return resp

            except aiohttp.ClientResponseError as exc:
                if exc.status == 429:
                    wait = self._retry_delay * attempt * 2
                    logger.warning(
                        f"[{provider.name}] 触发限速(429)，{wait:.1f}s 后重试（第{attempt}次）"
                    )
                    if attempt < self._retry_attempts:
                        await asyncio.sleep(wait)
                    else:
                        return APIResponse(
                            content="", provider=provider.name, model=provider.model,
                            usage={}, latency=0.0, success=False,
                            error=f"429 Too Many Requests，已重试 {self._retry_attempts} 次",
                        )
                else:
                    logger.warning(f"[{provider.name}] HTTP {exc.status}（第{attempt}次）: {exc}")
                    if attempt < self._retry_attempts:
                        await asyncio.sleep(self._retry_delay * attempt)
                    else:
                        return APIResponse(
                            content="", provider=provider.name, model=provider.model,
                            usage={}, latency=0.0, success=False, error=str(exc),
                        )

            except aiohttp.ClientConnectorError as exc:
                logger.warning(f"[{provider.name}] 连接错误（第{attempt}次）: {exc}")
                if attempt < self._retry_attempts:
                    await asyncio.sleep(self._retry_delay * attempt)

            except aiohttp.ServerDisconnectedError as exc:
                logger.warning(f"[{provider.name}] 服务端断开（第{attempt}次）: {exc}")
                if attempt < self._retry_attempts:
                    await asyncio.sleep(self._retry_delay * attempt)

            except Exception as exc:
                logger.warning(f"[{provider.name}] 调用失败（第{attempt}次）: {exc}")
                if attempt < self._retry_attempts:
                    await asyncio.sleep(self._retry_delay * attempt)

        return APIResponse(
            content="", provider=provider.name, model=provider.model,
            usage={}, latency=0.0, success=False,
            error=f"超过最大重试次数 {self._retry_attempts}",
        )

    # ── OpenAI-Compatible ─────────────────────────

    async def _call_openai_compatible(
        self,
        session: aiohttp.ClientSession,
        provider: ProviderConfig,
        messages: List[ChatMessage],
        system_prompt: Optional[str],
        max_tokens: Optional[int],
        temperature: Optional[float],
    ) -> APIResponse:
        t0 = time.time()

        all_messages = []
        if system_prompt:
            all_messages.append({"role": "system", "content": system_prompt})
        all_messages.extend([m.to_dict() for m in messages])

        payload = {
            "model": provider.model,
            "messages": all_messages,
            "max_tokens": max_tokens or provider.max_tokens,
            "temperature": temperature if temperature is not None else provider.temperature,
        }
        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        }

        async with session.post(
            f"{provider.base_url}/chat/completions",
            json=payload,
            headers=headers,
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()

        content = data["choices"][0]["message"]["content"] or ""
        return APIResponse(
            content=content,
            provider=provider.name,
            model=data.get("model", provider.model),
            usage=data.get("usage", {}),
            latency=time.time() - t0,
        )

    # ── Anthropic Native ──────────────────────────

    async def _call_anthropic(
        self,
        session: aiohttp.ClientSession,
        provider: ProviderConfig,
        messages: List[ChatMessage],
        system_prompt: Optional[str],
        max_tokens: Optional[int],
        temperature: Optional[float],
    ) -> APIResponse:
        t0 = time.time()
        ant_messages = [
            {"role": m.role, "content": m.content}
            for m in messages if m.role in ("user", "assistant")
        ]
        payload = {
            "model": provider.model,
            "max_tokens": max_tokens or provider.max_tokens,
            "messages": ant_messages,
        }
        if system_prompt:
            payload["system"] = system_prompt
        if temperature is not None:
            payload["temperature"] = temperature

        headers = {
            "x-api-key": provider.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        async with session.post(
            f"{provider.base_url}/messages",
            json=payload,
            headers=headers,
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()

        return APIResponse(
            content=data["content"][0]["text"],
            provider=provider.name,
            model=data.get("model", provider.model),
            usage=data.get("usage", {}),
            latency=time.time() - t0,
        )

    # ── 统计 ──────────────────────────────────────

    def _record_stats(self, provider_name: str, resp: APIResponse) -> None:
        s = self._stats[provider_name]
        s["calls"] += 1
        if not resp.success:
            s["errors"] += 1
        s["total_tokens"] += resp.usage.get("total_tokens", 0)
        s["total_latency"] += resp.latency

    def get_stats(self) -> Dict[str, Dict]:
        return dict(self._stats)

    def print_stats(self) -> None:
        logger.info("─── API 调用统计 ───")
        for name, s in self._stats.items():
            avg_lat = s["total_latency"] / max(s["calls"], 1)
            logger.info(
                f"  {name}: calls={s['calls']} errors={s['errors']} "
                f"tokens={s['total_tokens']} avg_latency={avg_lat:.2f}s"
            )

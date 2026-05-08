
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from core.api_client import ChatMessage, UnifiedAPIClient
from core.context_manager import DebateContext
from loguru import logger


@dataclass
class ScoringDimension:
    name: str
    weight: float
    max_score: float = 10.0


@dataclass
class JudgeConfig:
    judge_id: str
    name: str
    provider: str
    prompt_file: str
    max_tokens: int = 2000
    temperature: float = 0.3


@dataclass
class AgentScore:
    agent_id: str
    agent_name: str
    dimension_scores: Dict[str, float]
    weighted_total: float
    comment: str


@dataclass
class JudgeResult:
    judge_id: str
    judge_name: str
    debate_id: str
    agent_scores: List[AgentScore]
    winner_id: str
    winner_name: str
    overall_comment: str
    raw_response: str


class JudgeAgent:

    def __init__(
        self,
        config: JudgeConfig,
        api_client: UnifiedAPIClient,
        scoring_dimensions: List[ScoringDimension],
        prompts_dir: str = "prompts",
    ):
        self._cfg    = config
        self._api    = api_client
        self._dims   = scoring_dimensions
        self._system = self._load_prompt(prompts_dir)

    async def judge(self, context: DebateContext) -> JudgeResult:
        agent_ids = self._collect_agents(context)
        prompt    = self._build_prompt(context, agent_ids)

        logger.info(f"  ⚖️  [{self._cfg.name}] 评分中...")
        response = await self._api.chat(
            messages=[ChatMessage(role="user", content=prompt)],
            provider_name=self._cfg.provider,
            system_prompt=self._system,
            max_tokens=self._cfg.max_tokens,
            temperature=self._cfg.temperature,
        )

        if not response.success:
            logger.error(f"  ❌ [{self._cfg.name}] 评分失败: {response.error}")
            return self._empty_result(context, agent_ids)

        # 记录原始响应便于调试
        logger.debug(f"  [{self._cfg.name}] 原始响应:\n{response.content[:500]}")

        result = self._parse_response(response.content, context, agent_ids)
        logger.info(f"  ✅ [{self._cfg.name}] 胜者: {result.winner_name}")
        return result

    # ── Prompt 构建 ───────────────────────────────

    def _build_prompt(self, context: DebateContext, agent_ids: List[Dict]) -> str:
        dims_desc = "\n".join(
            f"  - {d.name}（权重{d.weight:.0%}，满分{d.max_score}分）"
            for d in self._dims
        )
        schema = json.dumps(
            {
                "agent_scores": [
                    {
                        "agent_id":         a["id"],
                        "agent_name":       a["name"],
                        "dimension_scores": {d.name: 0.0 for d in self._dims},
                        "weighted_total":   0.0,
                        "comment":          "评价示例",
                    }
                    for a in agent_ids
                ],
                "winner_id":       agent_ids[0]["id"] if agent_ids else "",
                "winner_name":     agent_ids[0]["name"] if agent_ids else "",
                "overall_comment": "总评示例",
            },
            ensure_ascii=False,
            indent=2,
        )
        return (
            f"{context.format_raw_data()}\n\n{'=' * 50}\n"
            f"{context.format_round2_summary()}\n{'=' * 50}\n\n"
            f"请按以下维度对各专家的第2轮综合观点评分：\n{dims_desc}\n\n"
            f"注意事项：\n"
            f"  1. dimension_scores 中每个维度必须填入 0~10 之间的具体数字\n"
            f"  2. weighted_total 为加权总分，请自行按权重计算\n"
            f"  3. 只输出JSON，不要输出任何其他文字或代码块标记\n\n"
            f"输出格式（直接输出JSON，不要加```json标记）：\n{schema}"
        )

    # ── JSON 解析（兼容GLM输出格式）─────────────────

    def _parse_response(
        self, raw: str, context: DebateContext, agent_ids: List[Dict]
    ) -> JudgeResult:
        """
        兼容 GLM 模型的多种输出格式：
          1. 纯 JSON
          2. ```json ... ``` 代码块包裹
          3. JSON 前后有多余说明文字
        """
        json_str = self._extract_json(raw)
        if not json_str:
            logger.warning(f"[{self._cfg.name}] 无法从响应中提取JSON，原始内容:\n{raw[:300]}")
            return self._empty_result(context, agent_ids)

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            logger.warning(f"[{self._cfg.name}] JSON解析失败: {e}\n内容:\n{json_str[:300]}")
            return self._empty_result(context, agent_ids)

        agent_scores = []
        for a_data in data.get("agent_scores", []):
            raw_dims = a_data.get("dimension_scores", {})
            dim_scores: Dict[str, float] = {}
            for d in self._dims:
                val = raw_dims.get(d.name, 0)
                try:
                    dim_scores[d.name] = float(val)
                except (TypeError, ValueError):
                    dim_scores[d.name] = 0.0

            # 框架重新计算加权总分，防止模型算错
            weighted = sum(dim_scores.get(d.name, 0.0) * d.weight for d in self._dims)

            agent_scores.append(AgentScore(
                agent_id=a_data.get("agent_id", ""),
                agent_name=a_data.get("agent_name", ""),
                dimension_scores=dim_scores,
                weighted_total=round(weighted, 2),
                comment=a_data.get("comment", ""),
            ))

        if not agent_scores:
            logger.warning(f"[{self._cfg.name}] agent_scores 为空")
            return self._empty_result(context, agent_ids)

        # 以框架重新计算的加权总分决定胜者
        winner = max(agent_scores, key=lambda x: x.weighted_total)

        # 打印各专家得分便于调试
        for s in agent_scores:
            logger.info(
                f"    [{self._cfg.name}] {s.agent_name}: "
                + " | ".join(f"{k}={v}" for k, v in s.dimension_scores.items())
                + f" | 总分={s.weighted_total}"
            )

        return JudgeResult(
            judge_id=self._cfg.judge_id,
            judge_name=self._cfg.name,
            debate_id=context.debate_id,
            agent_scores=agent_scores,
            winner_id=winner.agent_id,
            winner_name=winner.agent_name,
            overall_comment=data.get("overall_comment", ""),
            raw_response=raw,
        )

    @staticmethod
    def _extract_json(text: str) -> Optional[str]:
        """
        从模型输出中提取JSON字符串，处理以下情况：
          - 纯JSON
          - ```json ... ``` 包裹
          - ``` ... ``` 包裹（无语言标注）
          - JSON 前后有多余文字
        """
        text = text.strip()

        # 情况1：去掉 ```json ... ``` 或 ``` ... ``` 包裹
        code_block = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', text)
        if code_block:
            return code_block.group(1).strip()

        # 情况2：直接提取最外层的 { ... }（贪婪匹配完整JSON对象）
        # 找到第一个 { 和最后一个配对的 }
        start = text.find('{')
        if start == -1:
            return None

        depth = 0
        end = -1
        for i in range(start, len(text)):
            if text[i] == '{':
                depth += 1
            elif text[i] == '}':
                depth -= 1
                if depth == 0:
                    end = i
                    break

        if end == -1:
            return None

        return text[start:end + 1]

    # ── 工具方法 ──────────────────────────────────

    @staticmethod
    def _collect_agents(context: DebateContext) -> List[Dict]:
        seen = {}
        for view in context.round2_views:
            if view.agent_id not in seen:
                seen[view.agent_id] = {"id": view.agent_id, "name": view.agent_name}
        return list(seen.values())

    def _empty_result(self, context: DebateContext, agent_ids: List[Dict]) -> JudgeResult:
        return JudgeResult(
            judge_id=self._cfg.judge_id,
            judge_name=self._cfg.name,
            debate_id=context.debate_id,
            agent_scores=[
                AgentScore(
                    agent_id=a["id"],
                    agent_name=a["name"],
                    dimension_scores={d.name: 0.0 for d in self._dims},
                    weighted_total=0.0,
                    comment="评分失败",
                )
                for a in agent_ids
            ],
            winner_id="",
            winner_name="",
            overall_comment="评分失败",
            raw_response="",
        )

    def _load_prompt(self, prompts_dir: str) -> str:
        for p in [
            Path(prompts_dir) / Path(self._cfg.prompt_file).name,
            Path(self._cfg.prompt_file),
        ]:
            if p.exists():
                return p.read_text(encoding="utf-8").strip()
        logger.warning(f"未找到裁判提示词: {self._cfg.prompt_file}，使用默认提示词")
        return (
            "你是严格、公正的学术辩论裁判。\n"
            "必须严格按要求的JSON格式输出，直接输出JSON内容，不要加```json标记，不要输出任何其他文字。"
        )

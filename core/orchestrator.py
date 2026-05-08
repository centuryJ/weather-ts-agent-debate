"""
core/orchestrator.py
全局调度器

使用方式（推荐）：
    async with DebateOrchestrator("config/config.yaml") as orch:
        await orch.run_all()
    # __aexit__ 自动调用 api_client.close()，释放连接池

修改说明：
  - 不再将结论写回原始CSV
  - 结论统一由 ReportGenerator 保存到独立的 conclusions_*.txt 文件
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import List

import yaml
from loguru import logger

from agents.debate_agent import AgentConfig, DebateAgent
from core.api_client import ProviderConfig, UnifiedAPIClient
from core.context_manager import CheckpointManager
from core.data_loader import CSVDataLoader, DebateTask
from core.debate_engine import DebateEngine
from judges.judge_agent import JudgeAgent, JudgeConfig, ScoringDimension
from utils.report_generator import ReportGenerator


class DebateOrchestrator:

    def __init__(self, config_path: str = "config/config.yaml"):
        self._cfg = self._load_config(config_path)
        self._build_components()

    # ── async context manager ─────────────────────

    async def __aenter__(self) -> "DebateOrchestrator":
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    async def close(self) -> None:
        """关闭 API session，释放连接池资源"""
        await self._api.close()

    # ── 组件初始化 ────────────────────────────────

    def _build_components(self) -> None:
        cfg = self._cfg
        providers = [ProviderConfig(**p) for p in cfg["api"]["providers"]]
        cc        = cfg["api"]["concurrency"]

        self._api = UnifiedAPIClient(
            providers=providers,
            max_concurrent=cc["max_concurrent_api_calls"],
            retry_attempts=cc["retry_attempts"],
            retry_delay=cc["retry_delay"],
            request_timeout=cc["request_timeout"],
            request_interval=cc.get("request_interval", 2.0),
        )

        prompts_dir = cfg.get("prompts_dir", "prompts")
        dc          = cfg["debate"]

        self._agents = [
            DebateAgent(AgentConfig(**a), self._api, prompts_dir)
            for a in dc["agents"]
        ]

        dims = [ScoringDimension(**d) for d in dc["scoring"]["dimensions"]]

        self._judges = [
            JudgeAgent(JudgeConfig(**j), self._api, dims, prompts_dir)
            for j in dc["judges"]
        ]

        data_cfg = cfg["data"]
        self._ckpt   = CheckpointManager(data_cfg["checkpoint_dir"])
        self._loader = CSVDataLoader(
            input_dir=data_cfg["input_dir"],
            batch_size=data_cfg["batch_size"],
            context_columns=data_cfg.get("context_columns") or None,
            encoding=data_cfg.get("encoding", "utf-8"),
        )
        self._engine = DebateEngine(
            agents=self._agents,
            judges=self._judges,
            checkpoint_manager=self._ckpt,
        )
        self._out_cfg        = cfg.get("output", {})
        self._reporter       = ReportGenerator(
            data_cfg["output_dir"],
            self._out_cfg.get("result_output_dir", ""),
        )
        self._max_concurrent = cc["max_concurrent_debates"]

    # ── 主入口 ────────────────────────────────────

    async def run_all(self) -> None:
        done_ids  = set(self._ckpt.list_done())
        all_tasks = list(self._loader.iter_tasks(skip_ids=done_ids))
        logger.info(f"📋 已完成: {len(done_ids)}  待处理: {len(all_tasks)}")

        if all_tasks:
            await self._run_concurrent(all_tasks)
        else:
            logger.info("✅ 所有批次均已处理完毕")

        await self._generate_report()

    async def run_file(self, csv_path: str) -> None:
        done_ids = set(self._ckpt.list_done())
        target   = str(Path(csv_path).resolve())
        data_cfg = self._cfg["data"]
        loader   = CSVDataLoader(
            input_dir=str(Path(csv_path).parent),
            batch_size=data_cfg["batch_size"],
            context_columns=data_cfg.get("context_columns") or None,
            encoding=data_cfg.get("encoding", "utf-8"),
        )
        tasks = [
            t for t in loader.iter_tasks(skip_ids=done_ids)
            if str(Path(t.source_file).resolve()) == target
        ]
        logger.info(f"单文件模式: {csv_path} | 待处理 {len(tasks)} 个批次")
        await self._run_concurrent(tasks)
        await self._generate_report()

    # ── 并发执行 ──────────────────────────────────

    async def _run_concurrent(self, tasks: List[DebateTask]) -> None:
        semaphore = asyncio.Semaphore(self._max_concurrent)
        total     = len(tasks)
        completed = 0
        failed    = 0

        async def _one(task: DebateTask) -> None:
            nonlocal completed, failed
            async with semaphore:
                try:
                    ctx = await self._engine.run(task)
                    # 不写回原始CSV，结论统一保存到报告文件
                    if ctx.status == "done":
                        completed += 1
                    else:
                        failed += 1
                    logger.info(f"  进度: {completed + failed}/{total}")
                except Exception as e:
                    failed += 1
                    logger.error(f"  批次失败 {task.debate_id[:8]}: {e}")

        await asyncio.gather(*[_one(t) for t in tasks])
        logger.info(f"\n✅ 完成: 成功={completed} 失败={failed} 总计={total}")

    # ── 报告 ──────────────────────────────────────

    async def _generate_report(self) -> None:
        done_ids = self._ckpt.list_done()
        contexts = [
            ctx.to_dict()
            for did in done_ids
            if (ctx := self._ckpt.load(did)) is not None
        ]
        if not contexts:
            logger.warning("没有已完成批次，跳过报告生成")
            return

        # Generate an Excel report and per-source result CSV files.
        self._reporter.generate(contexts)

        if self._out_cfg.get("save_full_transcript", False):
            self._reporter.save_transcripts(contexts)

        self._api.print_stats()

    @staticmethod
    def _load_config(path: str) -> dict:
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f)

"""
core/debate_engine.py
辩论引擎 - 严格两轮固定流程

Round 1: 3 专家【并发】独立解读原始数据（互不可见）
Round 2: 等 Round1 全部完成后，3 专家【并发】综合观点
Judging: 等 Round2 全部完成后，2 裁判【并发】对第2轮观点评分
Aggregate: 汇总两位裁判分数，获胜专家的 Round2 观点作为最终结论
"""

from __future__ import annotations

import asyncio
from typing import Dict, List, Tuple

from agents.debate_agent import DebateAgent
from core.context_manager import CheckpointManager, DebateContext
from core.data_loader import DebateTask
from judges.judge_agent import JudgeAgent, JudgeResult
from loguru import logger
import time


class DebateEngine:

    def __init__(
        self,
        agents: List[DebateAgent],
        judges: List[JudgeAgent],
        checkpoint_manager: CheckpointManager,
    ):
        self._agents = agents
        self._judges = judges
        self._ckpt   = checkpoint_manager

    async def run(self, task: DebateTask) -> DebateContext:
        existing = self._ckpt.load(task.debate_id)
        if existing and existing.status == "done":
            logger.info(f"⏭️  跳过已完成: {task.debate_id[:8]}...")
            return existing

        ctx = DebateContext(
            debate_id=task.debate_id,
            source_file=task.source_file,
            row_indices=task.row_indices,
            raw_rows=task.raw_rows,
            status="running",
        )
        self._ckpt.save(ctx)

        logger.info(f"\n{'='*60}")
        logger.info(f"📋 批次: {task.debate_id[:8]} | {task.source_file.split('/')[-1]} | 行{task.row_indices}")
        logger.info(f"{'='*60}")

        try:
            await self._run_round1(ctx)
            await self._run_round2(ctx)

            judge_results = await self._run_judging(ctx)
            ctx.judge_scores = [self._result_to_dict(r) for r in judge_results]
            self._ckpt.save(ctx)

            winner_id, winner_name, conclusion = self._aggregate(ctx, judge_results)
            ctx.winner_agent_id   = winner_id
            ctx.winner_agent_name = winner_name
            ctx.conclusion        = conclusion
            ctx.status            = "done"
            ctx.processed_at = time.time()
            ctx.clear_histories()
            self._ckpt.save(ctx)

            # Keep completed checkpoints so future runs can skip finished batches
            # and the orchestrator can build reports after concurrent execution.

            logger.info(f"🏆 获胜专家: {winner_name}")
            logger.info(f"📝 结论: {conclusion[:80]}...")

        except Exception as e:
            ctx.status = "failed"
            self._ckpt.save(ctx)
            logger.error(f"❌ 辩论异常 {task.debate_id[:8]}: {e}")
            raise

        return ctx

    async def _run_round1(self, ctx: DebateContext) -> None:
        logger.info("\n--- Round 1: 各专家独立解读数据（并发）---")
        views = await asyncio.gather(
            *[agent.speak_round1(ctx) for agent in self._agents],
            return_exceptions=True,
        )
        for i, view in enumerate(views):
            if isinstance(view, Exception):
                logger.error(f"  专家{i+1} Round1 异常: {view}")
            else:
                ctx.round1_views.append(view)
        ctx.status = "r1_done"
        self._ckpt.save(ctx)
        logger.info(f"  Round1 完成，{len(ctx.round1_views)} 份观点")

    async def _run_round2(self, ctx: DebateContext) -> None:
        logger.info("\n--- Round 2: 各专家综合观点（并发）---")
        views = await asyncio.gather(
            *[agent.speak_round2(ctx) for agent in self._agents],
            return_exceptions=True,
        )
        for i, view in enumerate(views):
            if isinstance(view, Exception):
                logger.error(f"  专家{i+1} Round2 异常: {view}")
            else:
                ctx.round2_views.append(view)
        ctx.status = "r2_done"
        self._ckpt.save(ctx)
        logger.info(f"  Round2 完成，{len(ctx.round2_views)} 份综合观点")

    async def _run_judging(self, ctx: DebateContext) -> List[JudgeResult]:
        logger.info("\n--- Judging: 裁判评分（并发）---")
        results = await asyncio.gather(
            *[judge.judge(ctx) for judge in self._judges],
            return_exceptions=True,
        )
        valid = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                logger.error(f"  裁判{i+1} 评分异常: {r}")
            else:
                valid.append(r)
        return valid

    def _aggregate(
        self,
        ctx: DebateContext,
        judge_results: List[JudgeResult],
    ) -> Tuple[str, str, str]:
        total: Dict[str, float] = {}
        count: Dict[str, int]   = {}
        names: Dict[str, str]   = {}

        for jr in judge_results:
            for ag in jr.agent_scores:
                total[ag.agent_id] = total.get(ag.agent_id, 0.0) + ag.weighted_total
                count[ag.agent_id] = count.get(ag.agent_id, 0) + 1
                names[ag.agent_id] = ag.agent_name

        if not total:
            return "", "无法确定", "评分数据不足"

        avg = {aid: total[aid] / count[aid] for aid in total}
        winner_id   = max(avg, key=avg.get)
        winner_name = names.get(winner_id, winner_id)
        conclusion  = next(
            (v.content for v in ctx.round2_views if v.agent_id == winner_id),
            "无法提取结论",
        )

        logger.info("  📊 平均得分：")
        for aid, score in sorted(avg.items(), key=lambda x: -x[1]):
            marker = " 🏆" if aid == winner_id else ""
            logger.info(f"    {names.get(aid, aid)}: {score:.2f}{marker}")

        return winner_id, winner_name, conclusion

    @staticmethod
    def _result_to_dict(r: JudgeResult) -> dict:
        return {
            "judge_id":        r.judge_id,
            "judge_name":      r.judge_name,
            "winner_id":       r.winner_id,
            "winner_name":     r.winner_name,
            "overall_comment": r.overall_comment,
            "agent_scores": [
                {
                    "agent_id":         s.agent_id,
                    "agent_name":       s.agent_name,
                    "dimension_scores": s.dimension_scores,
                    "weighted_total":   s.weighted_total,
                    "comment":          s.comment,
                }
                for s in r.agent_scores
            ],
        }

"""
core/context_manager.py
辩论上下文管理器
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from loguru import logger


@dataclass
class ExpertView:
    round_num: int
    agent_id: str
    agent_name: str
    role: str
    content: str
    provider: str
    latency: float
    system_prompt: str = ""
    user_message: str = ""
    timestamp: float = field(default_factory=time.time)


@dataclass
class DebateContext:
    debate_id: str
    source_file: str
    row_indices: List[int]
    raw_rows: List[Dict]

    round1_views: List[ExpertView] = field(default_factory=list)
    round2_views: List[ExpertView] = field(default_factory=list)
    judge_scores: List[Dict] = field(default_factory=list)
    agent_histories: Dict[str, List[Dict]] = field(default_factory=dict)

    winner_agent_id: Optional[str] = None
    winner_agent_name: Optional[str] = None
    conclusion: Optional[str] = None
    status: str = "pending"
    processed_at: Optional[float] = None
    created_at: float = field(default_factory=time.time)

    def get_agent_history(self, agent_id: str) -> List[Dict]:
        return self.agent_histories.get(agent_id, [])

    def append_agent_history(self, agent_id: str, role: str, content: str) -> None:
        if agent_id not in self.agent_histories:
            self.agent_histories[agent_id] = []
        self.agent_histories[agent_id].append({"role": role, "content": content})

    def clear_histories(self) -> None:
        self.agent_histories.clear()

    def format_raw_data(self) -> str:
        if not self.raw_rows:
            return ""

        all_keys = list(self.raw_rows[0].keys())

        static_cols = {}
        dynamic_cols = []
        for key in all_keys:
            vals = [row.get(key, "") for row in self.raw_rows]
            if len(set(vals)) == 1:
                static_cols[key] = vals[0]
            else:
                dynamic_cols.append(key)

        lines = []
        if static_cols:
            static_str = ", ".join(f"{k}={v}" for k, v in static_cols.items())
            lines.append(f"[固定] {static_str}")

        if dynamic_cols:
            lines.append(",".join(dynamic_cols))
            for row in self.raw_rows:
                lines.append(",".join(str(row.get(k, "")) for k in dynamic_cols))

        return "\n".join(lines)

    def format_round1_summary(self) -> str:
        if not self.round1_views:
            return "（第1轮尚无观点）"
        lines = ["【第1轮各专家初步观点】\n"]
        for view in self.round1_views:
            lines.append(f"▌ {view.agent_name}（{view.role}）：")
            lines.append(view.content)
            lines.append("")
        return "\n".join(lines)

    def format_round2_summary(self) -> str:
        if not self.round2_views:
            return "（第2轮尚无观点）"
        lines = ["【第2轮各专家综合观点】\n"]
        for view in self.round2_views:
            lines.append(f"▌ {view.agent_name}（{view.role}）：")
            lines.append(view.content)
            lines.append("")
        return "\n".join(lines)

    def to_dict(self) -> Dict:
        d = asdict(self)
        d.pop("agent_histories", None)  # 历史不持久化
        return d

    @classmethod
    def from_dict(cls, data: Dict) -> "DebateContext":
        r1 = [ExpertView(**v) for v in data.pop("round1_views", [])]
        r2 = [ExpertView(**v) for v in data.pop("round2_views", [])]
        data.pop("agent_histories", None)
        ctx = cls(**{k: v for k, v in data.items()
                     if k not in ("round1_views", "round2_views")})
        ctx.round1_views = r1
        ctx.round2_views = r2
        return ctx


class CheckpointManager:

    def __init__(self, checkpoint_dir: str):
        self._dir = Path(checkpoint_dir)
        self._dir.mkdir(parents=True, exist_ok=True)

    def _path(self, debate_id: str) -> Path:
        return self._dir / f"{debate_id}.json"

    def save(self, ctx: DebateContext) -> None:
        with open(self._path(ctx.debate_id), "w", encoding="utf-8") as f:
            json.dump(ctx.to_dict(), f, ensure_ascii=False, indent=2)

    def delete(self, debate_id: str) -> None:
        path = self._path(debate_id)
        if path.exists():
            path.unlink()

    def load(self, debate_id: str) -> Optional[DebateContext]:
        path = self._path(debate_id)
        if not path.exists():
            return None
        try:
            with open(path, encoding="utf-8") as f:
                return DebateContext.from_dict(json.load(f))
        except Exception as e:
            logger.warning(f"加载检查点失败 {debate_id}: {e}")
            return None

    def is_done(self, debate_id: str) -> bool:
        ctx = self.load(debate_id)
        return ctx is not None and ctx.status == "done"

    def list_done(self) -> List[str]:
        return [p.stem for p in self._dir.glob("*.json") if self.is_done(p.stem)]

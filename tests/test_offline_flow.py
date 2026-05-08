import asyncio
import json
from pathlib import Path

from agents.debate_agent import AgentConfig, DebateAgent
from core.api_client import APIResponse
from core.context_manager import CheckpointManager
from core.data_loader import CSVDataLoader
from core.debate_engine import DebateEngine
from judges.judge_agent import JudgeAgent, JudgeConfig, ScoringDimension


class MockAPIClient:
    def __init__(self):
        self.calls = 0

    async def chat(self, messages, provider_name=None, system_prompt=None, max_tokens=None, temperature=None):
        self.calls += 1
        content = messages[-1].content if messages else ""
        if "JSON" in content or "评分" in content:
            result = {
                "agent_scores": [
                    {
                        "agent_id": "agent_A",
                        "agent_name": "Meteorology Expert",
                        "dimension_scores": {
                            "analysis_depth": 8,
                            "logical_consistency": 8,
                            "data_fidelity": 9,
                            "practical_value": 8,
                        },
                        "weighted_total": 8.25,
                        "comment": "Grounded and concise.",
                    },
                    {
                        "agent_id": "agent_B",
                        "agent_name": "Time-Series Expert",
                        "dimension_scores": {
                            "analysis_depth": 7,
                            "logical_consistency": 7,
                            "data_fidelity": 7,
                            "practical_value": 7,
                        },
                        "weighted_total": 7.0,
                        "comment": "Acceptable but less specific.",
                    },
                    {
                        "agent_id": "agent_C",
                        "agent_name": "Atmospheric Physics Expert",
                        "dimension_scores": {
                            "analysis_depth": 7,
                            "logical_consistency": 8,
                            "data_fidelity": 7,
                            "practical_value": 7,
                        },
                        "weighted_total": 7.25,
                        "comment": "Useful physical framing.",
                    },
                ],
                "winner_id": "agent_A",
                "winner_name": "Meteorology Expert",
                "overall_comment": "Meteorology Expert is the most faithful to the observations.",
            }
            answer = json.dumps(result)
        elif "round two" in content.lower():
            answer = (
                "The time series is most consistent with a modest daily weather cycle. "
                "Temperature rises during the day while pressure changes remain small and winds vary. "
                "However, the short record and brief wind shifts are not enough to confirm a distinct frontal signal."
            )
        else:
            answer = "The observations show daytime warming, small pressure changes, and variable wind."

        return APIResponse(
            content=answer,
            provider="mock",
            model="mock-model",
            usage={"total_tokens": 10},
            latency=0.01,
            success=True,
        )

    async def close(self):
        return None


def _write_csv(path: Path) -> None:
    path.write_text(
        "date,LONGITUDE,LATITUDE,Dew_Point_C,WND_Direction_deg,WND_Speed_mps,REM_Decoded_SLP_hPa,OT\n"
        "2026-03-01 00:00:00,116.4,39.9,2.1,40,2.4,1018.2,8.0\n"
        "2026-03-01 03:00:00,116.4,39.9,1.8,55,2.1,1018.0,7.2\n"
        "2026-03-01 06:00:00,116.4,39.9,2.4,70,2.8,1017.6,9.1\n"
        "2026-03-01 09:00:00,116.4,39.9,4.2,95,3.5,1016.9,14.8\n",
        encoding="utf-8",
    )


def test_csv_loader_batches_rows(tmp_path):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    _write_csv(input_dir / "sample.csv")

    loader = CSVDataLoader(str(input_dir), batch_size=2)
    tasks = list(loader.iter_tasks())

    assert len(tasks) == 2
    assert tasks[0].row_indices == [0, 1]
    assert "OT" in tasks[0].raw_rows[0]


def test_debate_engine_offline_flow_and_resume(tmp_path):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    _write_csv(input_dir / "sample.csv")
    task = next(CSVDataLoader(str(input_dir), batch_size=4).iter_tasks())

    api = MockAPIClient()
    agents = [
        DebateAgent(AgentConfig("agent_A", "Meteorology Expert", "meteorologist", "mock", "missing.txt"), api),
        DebateAgent(AgentConfig("agent_B", "Time-Series Expert", "time-series analyst", "mock", "missing.txt"), api),
        DebateAgent(AgentConfig("agent_C", "Atmospheric Physics Expert", "atmospheric physicist", "mock", "missing.txt"), api),
    ]
    dims = [
        ScoringDimension("analysis_depth", 0.30),
        ScoringDimension("logical_consistency", 0.25),
        ScoringDimension("data_fidelity", 0.25),
        ScoringDimension("practical_value", 0.20),
    ]
    judges = [
        JudgeAgent(JudgeConfig("judge_main", "Main Judge", "mock", "missing.txt"), api, dims),
        JudgeAgent(JudgeConfig("judge_sub", "Secondary Judge", "mock", "missing.txt"), api, dims),
    ]
    engine = DebateEngine(agents, judges, CheckpointManager(str(tmp_path / "checkpoints")))

    ctx = asyncio.run(engine.run(task))

    assert ctx.status == "done"
    assert ctx.winner_agent_id == "agent_A"
    assert len(ctx.round1_views) == 3
    assert len(ctx.round2_views) == 3
    assert len(ctx.judge_scores) == 2

    calls_after_first_run = api.calls
    ctx2 = asyncio.run(engine.run(task))

    assert ctx2.status == "done"
    assert api.calls == calls_after_first_run

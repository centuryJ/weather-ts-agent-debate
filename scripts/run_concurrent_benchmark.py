"""Live concurrent debate benchmark.

This script is intentionally separated from the offline pytest suite because it
requires real LLM API credentials and may consume paid API quota.

What it does:
1. Load API/provider settings from config/config.yaml and .env.
2. Verify that at least one configured provider can complete a chat request.
3. Load one or more weather time-series CSV batches.
4. Run full multi-agent debate tasks concurrently.
5. Print latency, speedup, success/failure, token, and report statistics.

Usage:
    python scripts/run_concurrent_benchmark.py
    python scripts/run_concurrent_benchmark.py --verbose
    python scripts/run_concurrent_benchmark.py --config config/config.yaml
"""

import argparse
import asyncio
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import yaml
from dotenv import load_dotenv
from loguru import logger

# Make project imports work when this file is executed from the repository root
# with `python scripts/run_concurrent_benchmark.py`.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

# Load local secrets from .env. The .env file is ignored by git and must never
# be committed to a public repository.
load_dotenv(PROJECT_ROOT / ".env")

# Keep console output compact and focused on benchmark progress.
logger.remove()
logger.add(
    sys.stdout,
    level="INFO",
    colorize=True,
    format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}",
)


def load_config(config_path: str) -> Dict[str, Any]:
    """Read YAML configuration for providers, data paths, and benchmark options."""
    path = Path(config_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_benchmark_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Return benchmark settings while keeping backward compatibility.

    Older local versions used a top-level `test` block. The public project now
    documents `benchmark`, but this fallback avoids breaking existing configs.
    """
    return cfg.get("benchmark") or cfg.get("test", {})


def build_providers(cfg: Dict[str, Any]) -> List[Any]:
    """Build only providers whose API key environment variables are available."""
    from core.api_client import ProviderConfig

    providers = []
    for provider_cfg in cfg["api"]["providers"]:
        key = os.environ.get(provider_cfg["api_key_env"], "")
        # Ignore empty/example values so accidental placeholder config does not
        # trigger confusing authentication failures.
        if key and key != "your_zhipu_api_key_here":
            providers.append(ProviderConfig(**provider_cfg))
    return providers


async def check_api_connectivity(providers: List[Any]) -> None:
    """Step 1: verify that the first configured provider can answer a request."""
    from core.api_client import ChatMessage, UnifiedAPIClient

    print("\n" + "=" * 60)
    print("  Step 1 / 步骤1：API connectivity check / API 连通性测试")
    print("=" * 60)

    if not providers:
        print("\n❌ No valid API key found / 未找到有效 API Key。")
        print("   Create .env from .env.example and fill in a real key.")
        raise SystemExit(1)

    print(f"\n  Found {len(providers)} provider(s); testing the first one...")

    client = UnifiedAPIClient(providers=[providers[0]], max_concurrent=1)
    try:
        started_at = time.time()
        response = await client.chat(
            messages=[ChatMessage(role="user", content="请回复：连接成功")],
            max_tokens=20,
        )
        elapsed = time.time() - started_at

        if response.success:
            print("  ✅ API connection succeeded / API 连接成功")
            print(f"     Model: {response.model}")
            print(f"     Response: {response.content.strip()[:50]}")
            print(f"     Latency: {elapsed:.2f}s")
            print(f"     Tokens: {response.usage.get('total_tokens', '?')}")
        else:
            print(f"  ❌ API call failed / API 调用失败: {response.error}")
            raise SystemExit(1)
    finally:
        await client.close()


async def run_concurrent_benchmark(
    cfg: Dict[str, Any],
    providers: List[Any],
    verbose: bool = False,
) -> None:
    """Step 2: run multiple full debate batches concurrently and summarize stats."""
    from agents.debate_agent import AgentConfig, DebateAgent
    from core.api_client import UnifiedAPIClient
    from core.context_manager import CheckpointManager
    from core.data_loader import CSVDataLoader
    from core.debate_engine import DebateEngine
    from judges.judge_agent import JudgeAgent, JudgeConfig, ScoringDimension
    from utils.report_generator import ReportGenerator

    benchmark_cfg = get_benchmark_config(cfg)
    num_concurrent = benchmark_cfg.get("concurrent_batches", 3)
    batch_size = benchmark_cfg.get("batch_size", 50)
    benchmark_csv_file = benchmark_cfg.get("csv_file") or benchmark_cfg.get("test_csv_file", "")

    print(f"\n{'=' * 60}")
    print(f"  Step 2 / 步骤2：concurrent debate benchmark / 并发辩论性能评估")
    print(f"  Requested batches / 计划批次数: {num_concurrent if num_concurrent else 'all'}")
    print("=" * 60)

    # Decide which input files/batches to benchmark.
    if benchmark_csv_file:
        benchmark_path = PROJECT_ROOT / benchmark_csv_file if not Path(benchmark_csv_file).is_absolute() else Path(benchmark_csv_file)
        if not benchmark_path.exists():
            print(f"\n❌ Benchmark CSV does not exist / 指定 CSV 不存在: {benchmark_csv_file}")
            return
        print(f"\n  Using file / 使用文件: {benchmark_csv_file}")
    else:
        print("\n  Using all CSV files under data/input/ / 使用 data/input/ 下所有 CSV 文件")

    # Initialize the shared API client with the same concurrency limits as the
    # production pipeline so benchmark results reflect real runtime behavior.
    concurrency_cfg = cfg["api"]["concurrency"]
    api = UnifiedAPIClient(
        providers=providers,
        max_concurrent=concurrency_cfg["max_concurrent_api_calls"],
        retry_attempts=concurrency_cfg["retry_attempts"],
        retry_delay=concurrency_cfg["retry_delay"],
        request_timeout=concurrency_cfg["request_timeout"],
        request_interval=concurrency_cfg.get("request_interval", 2.0),
    )

    prompts_dir = cfg.get("prompts_dir", "prompts")
    agents = [
        DebateAgent(AgentConfig(**agent_cfg), api, prompts_dir)
        for agent_cfg in cfg["debate"]["agents"]
    ]
    dimensions = [
        ScoringDimension(**dimension_cfg)
        for dimension_cfg in cfg["debate"]["scoring"]["dimensions"]
    ]
    judges = [
        JudgeAgent(JudgeConfig(**judge_cfg), api, dimensions, prompts_dir)
        for judge_cfg in cfg["debate"]["judges"]
    ]

    # Use a temporary checkpoint directory so repeated benchmark runs do not
    # skip work because of production checkpoints from `python main.py`.
    checkpoint_dir = PROJECT_ROOT / "data/checkpoints_concurrent_benchmark"
    shutil.rmtree(checkpoint_dir, ignore_errors=True)
    engine = DebateEngine(agents, judges, CheckpointManager(str(checkpoint_dir)))

    input_dir = PROJECT_ROOT / cfg["data"]["input_dir"]
    loader = CSVDataLoader(str(input_dir), batch_size=batch_size)
    result_dir = cfg.get("output", {}).get("result_output_dir", "")
    reporter = ReportGenerator(cfg["data"]["output_dir"], result_dir)

    # Load and optionally restrict tasks to a single configured CSV file.
    if benchmark_csv_file:
        target_name = Path(benchmark_csv_file).name
        tasks = [task for task in loader.iter_tasks() if Path(task.source_file).name == target_name]
    else:
        tasks = list(loader.iter_tasks())

    if not tasks:
        print("\n❌ No processable batches found / 未找到可处理批次。")
        await api.close()
        return

    if num_concurrent > 0 and len(tasks) > num_concurrent:
        tasks = tasks[:num_concurrent]

    print(f"\n  Batches to run / 待处理批次: {len(tasks)}")
    for index, task in enumerate(tasks, 1):
        print(f"    Batch {index}: {len(task.raw_rows)} rows / 行号 {task.row_indices}")

    print(f"\n  Starting concurrent execution / 开始并发运行 {len(tasks)} 个批次...\n")

    # A semaphore makes the benchmark execution strategy explicit and allows the
    # script to be extended later if a separate task-level concurrency cap is added.
    semaphore = asyncio.Semaphore(len(tasks))
    completed = 0
    failed = 0
    batch_times: List[float] = []
    lock = asyncio.Lock()

    async def run_one_batch(task: Any, index: int) -> Any:
        """Run one debate task and record timing/progress in a concurrency-safe way."""
        nonlocal completed, failed
        async with semaphore:
            started_at = time.time()
            logger.info(f"  🚀 Batch {index + 1} started: {task.debate_id[:8]}")
            try:
                result = await engine.run(task)
                elapsed = time.time() - started_at
                async with lock:
                    batch_times.append(elapsed)
                    completed += 1
                logger.info(
                    f"  ✅ Batch {index + 1} done: winner={result.winner_agent_name} "
                    f"time={elapsed:.1f}s progress={completed + failed}/{len(tasks)}"
                )
                return result
            except Exception as exc:  # noqa: BLE001 - benchmark should record and continue.
                elapsed = time.time() - started_at
                async with lock:
                    failed += 1
                logger.error(f"  ❌ Batch {index + 1} failed: {exc} time={elapsed:.1f}s")
                return None

    total_started_at = time.time()
    results = await asyncio.gather(*[run_one_batch(task, i) for i, task in enumerate(tasks)])
    total_elapsed = time.time() - total_started_at

    valid_results = [result for result in results if result is not None and result.status == "done"]

    # Verbose mode prints short excerpts to help users inspect whether experts
    # and judges are behaving as intended without opening transcript files.
    if verbose:
        for index, result in enumerate(valid_results, 1):
            print(f"\n{'─' * 50}")
            print(f"  Batch {index} / 批次 {index} - {result.debate_id[:8]}")

            print("\n  Round 1 expert views / 第一轮专家观点:")
            for view in result.round1_views:
                print(f"\n  ▌ {view.agent_name} ({view.role}) [latency {view.latency:.1f}s]")
                print(f"  {view.content[:200]}...")

            print("\n  Round 2 refined views / 第二轮综合观点:")
            for view in result.round2_views:
                print(f"\n  ▌ {view.agent_name} ({view.role}) [latency {view.latency:.1f}s]")
                print(f"  {view.content[:200]}...")

            print("\n  Judge scores / 裁判评分:")
            for judge_score in result.judge_scores:
                print(f"\n  ⚖️  {judge_score['judge_name']}:")
                for agent_score in judge_score["agent_scores"]:
                    print(
                        f"     {agent_score['agent_name']}: "
                        f"{agent_score['weighted_total']:.2f} - {agent_score['comment']}"
                    )
                print(f"     Winner / 胜者: {judge_score['winner_name']}")

            print(f"\n  Final conclusion / 最终结论 ({result.winner_agent_name}):")
            print(f"  {(result.conclusion or '')[:200]}...")

    print(f"\n{'=' * 60}")
    print("  Benchmark complete / 并发执行完成")
    print(f"{'=' * 60}")
    print(f"\n  Successful batches / 成功批次: {len(valid_results)}/{len(tasks)}")
    print(f"  Failed batches / 失败批次: {failed}")
    print(f"  Total elapsed / 总耗时: {total_elapsed:.1f}s")

    # Estimate speedup by comparing total concurrent time with average batch time
    # multiplied by number of batches, which approximates serial execution time.
    if batch_times:
        avg_time = sum(batch_times) / len(batch_times)
        serial_estimate = avg_time * len(tasks)
        speedup = serial_estimate / total_elapsed if total_elapsed > 0 else 0
        print("\n  Performance / 性能分析:")
        print(f"    Average per batch / 平均每批次: {avg_time:.1f}s")
        print(f"    Fastest batch / 最快批次: {min(batch_times):.1f}s")
        print(f"    Slowest batch / 最慢批次: {max(batch_times):.1f}s")
        print(f"    Serial estimate / 串行预估: {serial_estimate:.1f}s")
        print(f"    Speedup / 并发加速比: {speedup:.2f}x")

    print("\n  Token usage / Token 消耗统计:")
    stats = api.get_stats()
    total_tokens = 0
    total_calls = 0
    for name, stat in stats.items():
        total_tokens += stat["total_tokens"]
        total_calls += stat["calls"]
        avg_latency = stat["total_latency"] / max(stat["calls"], 1)
        print(f"    {name}:")
        print(f"      Calls / 调用次数: {stat['calls']}")
        print(f"      Tokens / Token 消耗: {stat['total_tokens']:,}")
        print(f"      Errors / 错误次数: {stat['errors']}")
        print(f"      Avg latency / 平均延迟: {avg_latency:.2f}s")

    print("\n    Total / 总计:")
    print(f"      API calls / API 调用总数: {total_calls}")
    print(f"      Tokens / Token 总消耗: {total_tokens:,}")
    if tasks:
        print(f"      Avg tokens per batch / 平均每批次: {total_tokens // len(tasks):,}")

    # Generate the same style of artifacts as the main pipeline so benchmark
    # outputs can be inspected or shared consistently.
    print("\n  Generating reports / 生成报告...")
    contexts = [result.to_dict() for result in valid_results]
    if contexts:
        report_path = reporter.generate(contexts, prefix="concurrent_benchmark")
        reporter.save_transcripts(contexts)
        print(f"    Excel report / Excel 报告: {report_path}")
        if result_dir and benchmark_csv_file:
            result_name = Path(benchmark_csv_file).stem + "_result.csv"
            print(f"    Result CSV / 结论文件: {result_dir}/{result_name}")

    shutil.rmtree(checkpoint_dir, ignore_errors=True)
    await api.close()


async def main(config_path: str, verbose: bool) -> None:
    """Load config, validate benchmark mode, and run the live workflow."""
    cfg = load_config(config_path)
    providers = build_providers(cfg)

    benchmark_cfg = get_benchmark_config(cfg)
    if not benchmark_cfg.get("enabled", False):
        print("❌ Benchmark mode is disabled. Set benchmark.enabled: true in config.yaml.")
        return

    await check_api_connectivity(providers)
    await run_concurrent_benchmark(cfg, providers, verbose=verbose)

    print(f"\n{'=' * 60}")
    print("  ✅ Concurrent benchmark complete / 并发性能评估完成")
    print("=" * 60)


def parse_args() -> argparse.Namespace:
    """Parse command-line options for benchmark execution."""
    parser = argparse.ArgumentParser(
        description="Run live concurrent benchmark for weather time-series multi-agent debate.",
    )
    parser.add_argument("--config", default="config/config.yaml", help="Path to YAML config file")
    parser.add_argument("--verbose", action="store_true", help="Print debate excerpts for each batch")
    return parser.parse_args()


if __name__ == "__main__":
    # Keep the executable entrypoint tiny: parse CLI arguments, then hand off to
    # the asynchronous benchmark workflow above.
    args = parse_args()
    asyncio.run(main(config_path=args.config, verbose=args.verbose))

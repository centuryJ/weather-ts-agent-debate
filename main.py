"""Main command-line entrypoint for the project.

This script runs the production workflow: load weather CSV batches, send them
through the multi-agent debate engine, and write generated reports/results.
Use `--dry-run` before live inference to confirm how many batches will run.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from dotenv import load_dotenv
from loguru import logger

load_dotenv()


def setup_logging(log_dir: str = "logs", level: str = "INFO") -> None:
    """Configure console and rotating file logs for a local run."""
    # Runtime logs are helpful locally but ignored by git for open-source safety.
    Path(log_dir).mkdir(exist_ok=True)
    logger.remove()
    logger.add(
        sys.stdout, level=level, colorize=True,
        format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}",
    )
    logger.add(
        f"{log_dir}/debate_{{time:YYYY-MM-DD}}.log",
        level="DEBUG", rotation="50 MB", retention=5, encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for production and dry-run modes."""
    parser = argparse.ArgumentParser(
        description="学术辩论多Agent框架（智谱AI）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py                                  # 处理 data/input/ 下所有CSV
  python main.py --file data/input/sample.csv     # 仅处理单个文件
  python main.py --config config/config.yaml      # 指定配置文件
  python main.py --dry-run                        # 仅统计待处理批次数，不执行
  python main.py --log-level DEBUG                # 调试模式（显示详细日志）
        """,
    )
    parser.add_argument("--config",    default="config/config.yaml")
    parser.add_argument("--file",      default=None)
    parser.add_argument("--log-level", default="INFO")
    parser.add_argument("--dry-run",   action="store_true")
    return parser.parse_args()


async def main() -> None:
    """Run either a dry-run batch count or the full debate pipeline."""
    args = parse_args()
    setup_logging(level=args.log_level)
    logger.info("🚀 学术辩论多Agent框架（智谱AI）启动")
    logger.info(f"   配置: {args.config}")

    if args.dry_run:
        # Dry-run mode intentionally avoids constructing API clients or calling LLMs.
        import yaml
        from core.data_loader import CSVDataLoader
        with open(args.config, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        loader = CSVDataLoader(
            input_dir=cfg["data"]["input_dir"],
            batch_size=cfg["data"]["batch_size"],
        )
        total = loader.count_total()
        logger.info(f"[Dry Run] 扫描完成，共 {total} 个待辩论批次")
        return

    from core.orchestrator import DebateOrchestrator

    # DebateOrchestrator owns API clients, agents, judges, checkpoints, and reports.
    async with DebateOrchestrator(config_path=args.config) as orch:
        if args.file:
            await orch.run_file(args.file)
        else:
            await orch.run_all()

    logger.info("✅ 全部完成，连接池已释放")


if __name__ == "__main__":
    # The main workflow is asynchronous because API calls and batch execution are concurrent.
    asyncio.run(main())

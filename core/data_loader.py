"""
core/data_loader.py
CSV 数据加载器

- 递归扫描多目录 CSV 文件
- 按 batch_size 将多行打包为一个 DebateTask（一场辩论处理多条数据）
- 支持断点跳过已完成批次
- 支持将结论写回原始 CSV
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Generator, List, Optional

import pandas as pd
from loguru import logger


@dataclass
class DebateTask:
    debate_id: str
    source_file: str
    row_indices: List[int]
    raw_rows: List[Dict]


class CSVDataLoader:

    def __init__(
        self,
        input_dir: str,
        batch_size: int = 10,
        context_columns: Optional[List[str]] = None,
        encoding: str = "utf-8",
    ):
        self._input_dir  = Path(input_dir)
        self._batch_size = batch_size
        self._ctx_cols   = context_columns
        self._encoding   = encoding

    def iter_tasks(self, skip_ids: Optional[set] = None) -> Generator[DebateTask, None, None]:
        skip_ids  = skip_ids or set()
        csv_files = sorted(self._input_dir.rglob("*.csv"))
        if not csv_files:
            logger.warning(f"在 {self._input_dir} 下未找到任何 CSV 文件")
            return

        total = 0
        for csv_path in csv_files:
            logger.info(f"📂 扫描文件: {csv_path.name}")
            try:
                df = pd.read_csv(csv_path, encoding=self._encoding)
            except Exception as e:
                logger.error(f"读取 CSV 失败 {csv_path}: {e}")
                continue

            if df.empty:
                continue

            all_indices = list(df.index)
            for batch_start in range(0, len(all_indices), self._batch_size):
                batch_idx = all_indices[batch_start: batch_start + self._batch_size]
                debate_id = self._make_id(str(csv_path), batch_idx)
                if debate_id in skip_ids:
                    continue

                raw_rows = [
                    self._select_columns(df.loc[i], df.columns.tolist())
                    for i in batch_idx
                ]
                yield DebateTask(
                    debate_id=debate_id,
                    source_file=str(csv_path),
                    row_indices=[int(i) for i in batch_idx],
                    raw_rows=raw_rows,
                )
                total += 1

        logger.info(f"✅ 共生成 {total} 个辩论批次任务")

    def count_total(self, skip_ids: Optional[set] = None) -> int:
        return sum(1 for _ in self.iter_tasks(skip_ids))

    def write_result(
        self,
        source_file: str,
        row_indices: List[int],
        result_column: str,
        value: str,
    ) -> None:
        path = Path(source_file)
        try:
            df = pd.read_csv(path, encoding=self._encoding)
            if result_column not in df.columns:
                df[result_column] = ""
            for idx in row_indices:
                if idx in df.index:
                    df.at[idx, result_column] = value
            df.to_csv(path, index=False, encoding=self._encoding)
            logger.info(f"✏️  已写回结论 -> {path.name} 行{row_indices}")
        except Exception as e:
            logger.error(f"写回 CSV 失败: {e}")

    @staticmethod
    def _make_id(file_path: str, row_indices: List[int]) -> str:
        raw = f"{file_path}::{sorted(row_indices)}"
        return hashlib.md5(raw.encode()).hexdigest()[:16]

    def _select_columns(self, row: pd.Series, all_cols: List[str]) -> Dict:
        cols = self._ctx_cols if self._ctx_cols else all_cols
        cols = [c for c in cols if c in all_cols]
        return {c: str(row[c]) for c in cols}

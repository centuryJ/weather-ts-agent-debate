#!/usr/bin/env python3
# -*- coding: utf-8 -*-


"""Delete coordinate-only CSV files and summarize remaining DATE coverage.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not part of the default debate pipeline; review the paths and output locations before running them on local datasets.
"""

from __future__ import annotations

import csv
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Set, Tuple


# =========================
# 请直接修改这里的路径
# =========================
ROOT_DIR = Path("data/raw/data_final_selection_6")
OUTPUT_SUMMARY_FILE = Path("data/csv_summary.csv")

# 是否仅预演：
# True  -> 只生成汇总，不真正删除文件
# False -> 真正删除目标 CSV 文件
# 当前已按你的要求改为直接删除
DRY_RUN = False


TARGET_COLUMNS: Set[str] = {"DATE", "LONGITUDE", "LATITUDE"}


def normalize_columns(columns: List[str]) -> Set[str]:
    """
    清洗表头：
    - 去掉 BOM
    - 去掉首尾空白
    - 忽略空列名
    """
    normalized = set()
    for col in columns:
        if col is None:
            continue
        cleaned = col.replace("\ufeff", "").strip()
        if cleaned:
            normalized.add(cleaned)
    return normalized


def print_progress(current: int, total: int, bar_length: int = 40) -> None:
    """
    在命令行打印进度条。
    """
    if total <= 0:
        return

    ratio = current / total
    filled = int(bar_length * ratio)
    bar = "#" * filled + "-" * (bar_length - filled)
    percent = ratio * 100
    print(f"\rProgress: [{bar}] {current}/{total} ({percent:6.2f}%)", end="", flush=True)

    if current >= total:
        print()


def get_csv_columns(file_path: Path) -> Set[str]:
    """
    获取 CSV 表头列名集合。
    """
    try:
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header is None:
                return set()
            return normalize_columns(header)
    except UnicodeDecodeError:
        with file_path.open("r", encoding="gbk", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header is None:
                return set()
            return normalize_columns(header)


def should_delete_csv(file_path: Path) -> bool:
    """
    仅当列名恰好是 DATE / LONGITUDE / LATITUDE 三列时，返回 True。
    """
    columns = get_csv_columns(file_path)
    return columns == TARGET_COLUMNS


def count_non_empty_date(file_path: Path) -> int:
    """
    统计单个 CSV 文件中 DATE 列的非空记录数。
    若没有 DATE 列，则返回 0。
    """
    try:
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                return 0

            normalized_fields = [
                name.replace("\ufeff", "").strip()
                for name in reader.fieldnames
                if name
            ]
            if "DATE" not in normalized_fields:
                return 0

            count = 0
            for row in reader:
                value = row.get("DATE")
                if value is not None and str(value).strip() != "":
                    count += 1
            return count

    except UnicodeDecodeError:
        with file_path.open("r", encoding="gbk", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                return 0

            normalized_fields = [
                name.replace("\ufeff", "").strip()
                for name in reader.fieldnames
                if name
            ]
            if "DATE" not in normalized_fields:
                return 0

            count = 0
            for row in reader:
                value = row.get("DATE")
                if value is not None and str(value).strip() != "":
                    count += 1
            return count


def scan_and_process(root_dir: Path, dry_run: bool = False) -> Tuple[Dict[str, int], List[str], List[str]]:
    """
    扫描目录，删除目标 CSV，并按文件夹汇总 DATE 数量。

    统计口径：
    - 仅统计“未被删除”的 CSV 文件
    - 按每个文件夹汇总 DATE 列的非空记录数
    """
    folder_date_summary: Dict[str, int] = defaultdict(int)
    deleted_files: List[str] = []
    error_files: List[str] = []

    csv_files = [
        p for p in root_dir.rglob("*")
        if p.is_file() and p.suffix.lower() == ".csv"
    ]

    total_files = len(csv_files)
    print(f"Found {total_files} CSV files.")
    print_progress(0, total_files)

    for index, file_path in enumerate(csv_files, start=1):
        try:
            # 先判断是否需要删除
            if should_delete_csv(file_path):
                deleted_files.append(str(file_path))
                if not dry_run:
                    file_path.unlink()
                print_progress(index, total_files)
                continue

            # 只统计未删除文件
            date_count = count_non_empty_date(file_path)
            folder_key = str(file_path.parent.resolve())
            folder_date_summary[folder_key] += date_count

        except Exception as e:
            error_files.append(f"{file_path} | {type(e).__name__}: {e}")

        print_progress(index, total_files)

    return folder_date_summary, deleted_files, error_files


def write_summary_files(
    output_file: Path,
    folder_date_summary: Dict[str, int],
    deleted_files: List[str],
    error_files: List[str],
) -> None:
    """
    输出 3 个文件：
    1. 主汇总：每个文件夹 DATE 数量
    2. 删除清单
    3. 错误清单
    """
    output_file.parent.mkdir(parents=True, exist_ok=True)

    # 主汇总
    with output_file.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["folder_path", "date_count"])
        total = 0
        for folder_path, count in sorted(folder_date_summary.items()):
            writer.writerow([folder_path, count])
            total += count
        writer.writerow(["TOTAL", total])

    # 删除清单
    deleted_file = output_file.with_name(output_file.stem + "_deleted.csv")
    with deleted_file.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["deleted_file_path"])
        for file_path in deleted_files:
            writer.writerow([file_path])

    # 错误清单
    error_file = output_file.with_name(output_file.stem + "_errors.csv")
    with error_file.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["error"])
        for err in error_files:
            writer.writerow([err])


def main() -> None:
    """Execute this local data-preprocessing workflow for raw CSV/caption files."""
    if not ROOT_DIR.exists():
        raise FileNotFoundError(f"Root directory does not exist: {ROOT_DIR}")

    if not ROOT_DIR.is_dir():
        raise NotADirectoryError(f"Root path is not a directory: {ROOT_DIR}")

    folder_date_summary, deleted_files, error_files = scan_and_process(
        root_dir=ROOT_DIR,
        dry_run=DRY_RUN,
    )

    write_summary_files(
        output_file=OUTPUT_SUMMARY_FILE,
        folder_date_summary=folder_date_summary,
        deleted_files=deleted_files,
        error_files=error_files,
    )

    total_date_count = sum(folder_date_summary.values())

    print("Processing completed.")
    print(f"Root directory: {ROOT_DIR}")
    print(f"Dry run: {DRY_RUN}")
    print(f"Deleted file count: {len(deleted_files)}")
    print(f"Folder summary count: {len(folder_date_summary)}")
    print(f"Total DATE count: {total_date_count}")
    print(f"Summary file: {OUTPUT_SUMMARY_FILE}")
    print(f"Deleted list: {OUTPUT_SUMMARY_FILE.with_name(OUTPUT_SUMMARY_FILE.stem + '_deleted.csv')}")
    print(f"Error list: {OUTPUT_SUMMARY_FILE.with_name(OUTPUT_SUMMARY_FILE.stem + '_errors.csv')}")


# Run the helper only when executed directly, not when imported by other tools.
if __name__ == "__main__":
    main()

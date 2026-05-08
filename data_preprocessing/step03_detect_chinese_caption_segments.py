#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Step 03: detect captions that still contain Chinese text and write inspection logs.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not part of the default debate pipeline; review the paths and output locations before running them on local datasets.
"""



"""
Scan all CSV files under INPUT_DIR, find rows whose `caption` contains Chinese,
and write them into a log file.

This script does NOT modify the original CSV files.
It only records rows where Chinese text is found in `caption`.
"""

import csv
import re
from pathlib import Path
from typing import List, Dict

import pandas as pd


# =========================
# Edit these paths directly
# =========================
INPUT_DIR = "data/fixed_output_1"
CHINESE_LOG_PATH = "data/caption_chinese_log.csv"
REPORT_PATH = "data/caption_chinese_report.csv"

FILE_PATTERN = "*.csv"


CHINESE_PATTERN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def contains_chinese(text: str) -> bool:
    return bool(CHINESE_PATTERN.search(text))


def extract_chinese_segments(text: str) -> str:
    parts = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]+", text)
    return " | ".join(parts)


def read_csv_with_fallbacks(path: Path) -> pd.DataFrame:
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin1"]
    last_err = None
    for enc in encodings:
        try:
            return pd.read_csv(path, encoding=enc)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Failed to read {path.name}: {last_err}")


def process_file(path: Path) -> tuple[dict, List[Dict[str, str]]]:
    df = read_csv_with_fallbacks(path)

    if "caption" not in df.columns:
        return {
            "file": path.name,
            "status": "skipped",
            "reason": "missing caption column",
            "total_rows": len(df),
            "matched_rows": 0,
        }, []

    log_rows = []

    for row_idx, val in enumerate(df["caption"], start=1):
        if pd.isna(val):
            continue

        caption = str(val)
        if contains_chinese(caption):
            log_rows.append({
                "file": path.name,
                "row_number": row_idx,
                "caption": caption,
                "chinese_segments": extract_chinese_segments(caption),
            })

    return {
        "file": path.name,
        "status": "ok",
        "reason": "",
        "total_rows": len(df),
        "matched_rows": len(log_rows),
    }, log_rows


def write_log(log_rows: List[Dict[str, str]], log_path: Path):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "file",
        "row_number",
        "caption",
        "chinese_segments",
    ]
    df = pd.DataFrame(log_rows, columns=columns)
    df.to_csv(log_path, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)


def main():
    """Execute this local data-preprocessing workflow for raw CSV/caption files."""
    input_dir = Path(INPUT_DIR)
    chinese_log_path = Path(CHINESE_LOG_PATH)
    report_path = Path(REPORT_PATH)

    if not input_dir.exists():
        raise SystemExit(f"Input directory not found: {input_dir}")

    files = sorted(input_dir.rglob(FILE_PATTERN))
    if not files:
        raise SystemExit("No CSV files found.")

    results = []
    all_logs = []

    for path in files:
        result, log_rows = process_file(path)
        results.append(result)
        all_logs.extend(log_rows)
        print(f"{result['file']}: {result['status']} matched={result['matched_rows']}/{result['total_rows']}")

    write_log(all_logs, chinese_log_path)

    report_df = pd.DataFrame(results)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_df.to_csv(report_path, index=False, encoding="utf-8-sig")

    print("\nDone.")
    print(f"Chinese log written to: {chinese_log_path}")
    print(f"Report written to: {report_path}")


# Run the helper only when executed directly, not when imported by other tools.
if __name__ == "__main__":
    main()

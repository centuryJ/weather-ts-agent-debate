#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Step 04: translate rows with fewer than seven Chinese segments into a new caption column.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not part of the default debate pipeline; review the paths and output locations before running them on local datasets.
"""



"""
Task:
- Read CSV files from INPUT_DIR
- Required columns:
    1. caption
    2. chinese_segments
- Parse chinese_segments using "|" as separator
- ONLY process rows where the number of Chinese segments is < 7
- Translate each Chinese segment into English
- Replace those Chinese segments inside caption
- Write the rebuilt result into a NEW column
- Export as new CSV files

Rule:
- If segment count >= 7, skip that row

Dependency:
    pip install pandas deep-translator
"""

from pathlib import Path
from typing import List, Dict, Tuple

import pandas as pd
from deep_translator import GoogleTranslator


# =========================
# Edit these paths directly
# =========================
INPUT_DIR = "data/caption_chinese"
OUTPUT_DIR = "data/translated_output"
REPORT_PATH = "data/caption_segment_translation_report.csv"
LOG_PATH = "data/caption_segment_translation_log.csv"

FILE_PATTERN = "*.csv"

# Column names
CAPTION_COLUMN = "caption"
CHINESE_SEGMENTS_COLUMN = "chinese_segments"
NEW_COLUMN_NAME = "caption_translated_segments"

SEGMENT_SEPARATOR = "|"

# Only translate when number of segments is less than this value
MAX_SEGMENT_COUNT_EXCLUSIVE = 7


def read_csv_with_fallbacks(path: Path) -> pd.DataFrame:
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin1"]
    last_err = None
    for enc in encodings:
        try:
            return pd.read_csv(path, encoding=enc)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Failed to read {path.name}: {last_err}")


def parse_segments(text: str) -> List[str]:
    if pd.isna(text):
        return []
    raw = str(text).strip()
    if not raw:
        return []
    parts = [p.strip() for p in raw.split(SEGMENT_SEPARATOR)]
    return [p for p in parts if p]


def translate_segments(segments: List[str], translator: GoogleTranslator) -> Dict[str, str]:
    mapping = {}
    for seg in segments:
        if seg not in mapping:
            mapping[seg] = translator.translate(seg)
    return mapping


def replace_segments_in_caption(caption: str, mapping: Dict[str, str]) -> str:
    updated = caption
    for src in sorted(mapping.keys(), key=len, reverse=True):
        updated = updated.replace(src, mapping[src])
    return updated


def process_file(path: Path, out_dir: Path, translator: GoogleTranslator) -> Tuple[dict, pd.DataFrame]:
    df = read_csv_with_fallbacks(path)

    missing = [c for c in [CAPTION_COLUMN, CHINESE_SEGMENTS_COLUMN] if c not in df.columns]
    if missing:
        return {
            "file": path.name,
            "status": "skipped",
            "reason": f"missing columns: {', '.join(missing)}",
            "processed_rows": 0,
            "skipped_rows": 0,
            "total_rows": len(df),
        }, pd.DataFrame()

    new_values = []
    log_rows = []
    processed_rows = 0
    skipped_rows = 0

    for row_idx, row in df.iterrows():
        caption = "" if pd.isna(row[CAPTION_COLUMN]) else str(row[CAPTION_COLUMN])
        chinese_segments_text = row[CHINESE_SEGMENTS_COLUMN]
        segments = parse_segments(chinese_segments_text)

        if not caption or not segments:
            new_values.append("")
            continue

        segment_count = len(segments)

        if segment_count >= MAX_SEGMENT_COUNT_EXCLUSIVE:
            new_values.append("")
            skipped_rows += 1
            log_rows.append({
                "file": path.name,
                "row_number": row_idx + 1,
                "original_caption": caption,
                "chinese_segments": str(chinese_segments_text),
                "segment_count": segment_count,
                "segment_translation_map": "",
                "translated_caption": "",
                "status": "skipped_segment_count_gte_7",
            })
            continue

        try:
            mapping = translate_segments(segments, translator)
            rebuilt_caption = replace_segments_in_caption(caption, mapping)
            new_values.append(rebuilt_caption)
            processed_rows += 1

            log_rows.append({
                "file": path.name,
                "row_number": row_idx + 1,
                "original_caption": caption,
                "chinese_segments": str(chinese_segments_text),
                "segment_count": segment_count,
                "segment_translation_map": " | ".join([f"{k}->{v}" for k, v in mapping.items()]),
                "translated_caption": rebuilt_caption,
                "status": "translated",
            })
        except Exception as e:
            new_values.append("")
            log_rows.append({
                "file": path.name,
                "row_number": row_idx + 1,
                "original_caption": caption,
                "chinese_segments": str(chinese_segments_text),
                "segment_count": segment_count,
                "segment_translation_map": "",
                "translated_caption": "",
                "status": f"translation_failed: {e}",
            })

    df[NEW_COLUMN_NAME] = new_values

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / path.name
    df.to_csv(out_path, index=False, encoding="utf-8-sig")

    return {
        "file": path.name,
        "status": "ok",
        "reason": "",
        "processed_rows": processed_rows,
        "skipped_rows": skipped_rows,
        "total_rows": len(df),
        "output": str(out_path),
    }, pd.DataFrame(log_rows)


def main():
    """Execute this local data-preprocessing workflow for raw CSV/caption files."""
    input_dir = Path(INPUT_DIR)
    output_dir = Path(OUTPUT_DIR)
    report_path = Path(REPORT_PATH)
    log_path = Path(LOG_PATH)

    if not input_dir.exists():
        raise SystemExit(f"Input directory not found: {input_dir}")

    files = sorted(input_dir.rglob(FILE_PATTERN))
    if not files:
        raise SystemExit("No CSV files found.")

    translator = GoogleTranslator(source="zh-CN", target="en")

    results = []
    log_frames = []

    for path in files:
        result, log_df = process_file(path, output_dir, translator)
        results.append(result)
        if not log_df.empty:
            log_frames.append(log_df)

        print(
            f"{result['file']}: {result['status']} "
            f"processed={result['processed_rows']} "
            f"skipped={result['skipped_rows']} "
            f"total={result['total_rows']}"
        )

    report_df = pd.DataFrame(results)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_df.to_csv(report_path, index=False, encoding="utf-8-sig")

    if log_frames:
        pd.concat(log_frames, ignore_index=True).to_csv(log_path, index=False, encoding="utf-8-sig")

    print("\nDone.")
    print(f"Translated files written to: {output_dir}")
    print(f"Report written to: {report_path}")
    print(f"Log written to: {log_path}")


# Run the helper only when executed directly, not when imported by other tools.
if __name__ == "__main__":
    main()

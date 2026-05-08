#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Step 05: compact non-empty caption values to the top of a target CSV column.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not
part of the default debate pipeline; review the paths and output locations before running
them on local datasets.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


# =========================
# Edit these paths directly before running this preprocessing helper.
# =========================
INPUT_FILE = Path("data/caption_chinese_log.csv")
OUTPUT_FILE = Path("data/caption_output_cleaned.csv")
TARGET_COLUMN = "caption_1"
INPUT_ENCODING = "gb18030"
OUTPUT_ENCODING = "utf-8-sig"


def compact_non_empty_values(df: pd.DataFrame, target_column: str) -> pd.DataFrame:
    """Move non-empty values in target_column to the top while preserving their order."""
    if target_column not in df.columns:
        raise ValueError(f"Column '{target_column}' not found in CSV.")

    # Drop missing/blank captions, normalize whitespace, and preserve original order.
    cleaned = df[target_column].dropna().astype(str).str.strip()
    cleaned = cleaned[cleaned != ""].reset_index(drop=True)

    # Clear the full column first, then write compacted values at the beginning.
    updated = df.copy()
    updated[target_column] = ""
    if len(cleaned) > 0:
        updated.loc[: len(cleaned) - 1, target_column] = cleaned
    return updated


def main() -> None:
    """Run the caption-column compaction workflow on the configured CSV file."""
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"Input file not found: {INPUT_FILE}")

    df = pd.read_csv(INPUT_FILE, encoding=INPUT_ENCODING)
    updated = compact_non_empty_values(df, TARGET_COLUMN)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    updated.to_csv(OUTPUT_FILE, index=False, encoding=OUTPUT_ENCODING)
    print(f"Done. Saved to: {OUTPUT_FILE}")


# Run the helper only when executed directly, not when imported by other tools.
if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-


"""Step 06: replace source captions using a row-level mapping CSV generated during preprocessing.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not part of the default debate pipeline; review the paths and output locations before running them on local datasets.
"""

"""
Replace original CSV `caption` values using a mapping CSV.

Mapping CSV required columns:
- file
- row_number
- caption_1

Source CSV required column:
- caption

Behavior:
1. Read the mapping CSV
2. Group rows by `file`
3. Open the corresponding source CSV from SOURCE_CSV_DIR
4. Replace source CSV `caption` with mapping CSV `caption_1` using `row_number`
5. Save updated CSV files into OUTPUT_DIR
6. Write a processing report

Important:
- This script assumes `row_number` starts from 1 for the first data row.
- If your `row_number` already starts from 0, set ROW_NUMBER_STARTS_AT_ONE = False
"""

from pathlib import Path
import pandas as pd


# =========================
# Edit these paths directly
# =========================
MAPPING_CSV = "data/caption_output_cleaned.csv"
SOURCE_CSV_DIR = "data/fixed_output_1"
OUTPUT_DIR = "data/fixed_output_2"

# True: row_number starts from 1
# False: row_number starts from 0
ROW_NUMBER_STARTS_AT_ONE = True


def read_csv_with_fallbacks(path: Path) -> tuple[pd.DataFrame, str]:
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin1"]
    last_error = None

    for enc in encodings:
        try:
            df = pd.read_csv(path, encoding=enc)
            return df, enc
        except Exception as e:
            last_error = e

    raise RuntimeError(f"Failed to read {path.name}. Last error: {last_error}")


def main():
    """Execute this local data-preprocessing workflow for raw CSV/caption files."""
    mapping_path = Path(MAPPING_CSV)
    source_dir = Path(SOURCE_CSV_DIR)
    output_dir = Path(OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)

    if not mapping_path.exists():
        raise FileNotFoundError(f"Mapping CSV not found: {mapping_path}")

    if not source_dir.exists():
        raise FileNotFoundError(f"Source CSV directory not found: {source_dir}")

    mapping_df, mapping_encoding = read_csv_with_fallbacks(mapping_path)
    print(f"Loaded mapping CSV with encoding: {mapping_encoding}")

    required_cols = {"file", "row_number", "caption_1"}
    missing = required_cols - set(mapping_df.columns)
    if missing:
        raise ValueError(f"Mapping CSV missing columns: {sorted(missing)}")

    mapping_df = mapping_df.dropna(subset=["file", "row_number", "caption_1"]).copy()
    mapping_df["file"] = mapping_df["file"].astype(str).str.strip()
    mapping_df["caption_1"] = mapping_df["caption_1"].astype(str).str.strip()
    mapping_df["row_number"] = pd.to_numeric(mapping_df["row_number"], errors="coerce")
    mapping_df = mapping_df.dropna(subset=["row_number"]).copy()
    mapping_df["row_number"] = mapping_df["row_number"].astype(int)

    # remove empty replacement text
    mapping_df = mapping_df[mapping_df["caption_1"] != ""].copy()

    report_rows = []

    for file_name, group in mapping_df.groupby("file"):
        source_path = source_dir / file_name

        if not source_path.exists():
            report_rows.append({
                "file": file_name,
                "status": "source_file_not_found",
                "updated_rows": 0,
            })
            continue

        try:
            source_df, source_encoding = read_csv_with_fallbacks(source_path)
        except Exception as e:
            report_rows.append({
                "file": file_name,
                "status": f"read_failed: {e}",
                "updated_rows": 0,
            })
            continue

        if "caption" not in source_df.columns:
            report_rows.append({
                "file": file_name,
                "status": "caption_column_not_found",
                "updated_rows": 0,
            })
            continue

        updated_count = 0
        missing_row_count = 0

        for _, row in group.iterrows():
            row_number = int(row["row_number"])
            new_caption = row["caption_1"]

            row_index = row_number - 1 if ROW_NUMBER_STARTS_AT_ONE else row_number

            if 0 <= row_index < len(source_df):
                source_df.at[row_index, "caption"] = new_caption
                updated_count += 1
            else:
                missing_row_count += 1

        out_path = output_dir / file_name
        source_df.to_csv(out_path, index=False, encoding="utf-8-sig")

        report_rows.append({
            "file": file_name,
            "status": f"ok (source encoding: {source_encoding})",
            "updated_rows": updated_count,
            "missing_row_matches": missing_row_count,
        })

    report_df = pd.DataFrame(report_rows)
    report_path = output_dir / "replace_caption_report.csv"
    report_df.to_csv(report_path, index=False, encoding="utf-8-sig")

    print("Done.")
    print(f"Updated files saved to: {output_dir}")
    print(f"Report saved to: {report_path}")


# Run the helper only when executed directly, not when imported by other tools.
if __name__ == "__main__":
    main()

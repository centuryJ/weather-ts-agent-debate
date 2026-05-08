# Data Preprocessing Utilities / 数据预处理工具

This folder contains optional scripts for preparing raw CSV files before they are passed into the multi-agent weather time-series debate pipeline. These scripts are intentionally separate from the default runtime path because they may modify local datasets, create intermediate files, or call external translation services.

本目录保存用于原始 CSV 数据预处理的辅助脚本，目的是让输入数据更适合后续气象时间序列描述生成流程。这些脚本不会在主流程中自动运行，因为它们可能会修改本地数据、生成中间文件，或调用外部翻译服务。

## Script map / 脚本说明

| File | Purpose |
| --- | --- |
| `audit_coordinate_only_csvs_and_date_counts.py` | Dry-run audit for CSV files that contain only `DATE`, `LONGITUDE`, and `LATITUDE`, while summarizing non-empty `DATE` counts by folder. |
| `prune_coordinate_only_csvs_and_summarize_dates.py` | Removes coordinate-only CSV files and writes folder-level `DATE` coverage summaries, deletion logs, and error logs. |
| `step01_repair_caption_encoding_and_translate.py` | Repairs caption mojibake/encoding artifacts and translates common weather/ocean Chinese terms to English. |
| `step02_translate_captions_and_remove_prefixes.py` | Translates remaining Chinese caption fragments, removes generic instruction-style prefixes, and logs all edits. |
| `step03_detect_chinese_caption_segments.py` | Scans processed captions for remaining Chinese text and exports rows requiring manual inspection. |
| `step04_translate_short_chinese_segments.py` | Translates rows with fewer than seven Chinese segments into a new caption column for safer review. |
| `step05_compact_caption_column.py` | Compacts non-empty values in a caption column to the top of a CSV file while preserving order. |
| `step06_replace_captions_from_mapping.py` | Replaces captions in source CSV files using row-level mappings generated during preprocessing. |

## Usage notes / 使用说明

1. Open the script you want to run and review the path constants near the top.
2. Run it from the project root, for example:

```bash
python data_preprocessing/step01_repair_caption_encoding_and_translate.py
```

3. For translation-related utilities, install the optional tool dependency first:

```bash
pip install -e ".[tools]"
# or
pip install -r requirements-preprocessing.txt
```

Do not run destructive scripts on your only copy of a dataset. Keep a backup before running pruning or replacement steps.

运行删除或替换类脚本前，请先备份数据，不要直接在唯一原始数据上操作。

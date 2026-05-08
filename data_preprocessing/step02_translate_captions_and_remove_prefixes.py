#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Step 02: translate remaining Chinese caption fragments and remove generic instruction prefixes.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not part of the default debate pipeline; review the paths and output locations before running them on local datasets.
"""



"""
Edit the paths below directly, then run the script.

Functions:
1. Process all CSV files under INPUT_DIR
2. Translate Chinese content in `caption` into English as much as possible
3. Remove short leading instruction-like prefixes from `caption`, such as:
      "150 words. ..."
      "briefly. ..."
      "in English. ..."
      "200 words only: ..."
4. Keep only the final processed `caption` in the output CSV
5. Record all translation and prefix-removal actions in OPERATION_LOG_PATH

Notes:
- Works offline
- No transformers dependency
"""

import csv
import re
from pathlib import Path
from typing import List, Tuple, Dict

import pandas as pd


# =========================
# Edit these paths directly
# =========================
INPUT_DIR = "data/fixed_output"
OUTPUT_DIR = "data/fixed_output_1"
REPORT_PATH = "data/fixed_output_1/caption_fix_report.csv"
OPERATION_LOG_PATH = "data/fixed_output_1/caption_operation_log.csv"

INPLACE = False
FILE_PATTERN = "*.csv"


COMMON_CHAR_MAP = {
    "\ufeff": "",
    "℃": "°C",
    "㎧": "m/s",
    "（": "(",
    "）": ")",
    "：": ": ",
    "，": ", ",
    "。": ". ",
    "；": "; ",
    "、": ", ",
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
}

CHINESE_RANGES = (
    ("\u4e00", "\u9fff"),
    ("\u3400", "\u4dbf"),
)

TERM_MAP = {
    "海平面气压": "sea level pressure",
    "相对湿度": "relative humidity",
    "露点温度": "dew point temperature",
    "观测时间": "observation time",
    "时间序列分析": "time series analysis",
    "海表温度": "sea surface temperature",
    "海面温度": "sea surface temperature",
    "风力等级": "wind force level",
    "天气现象": "weather phenomenon",
    "海浪高度": "wave height",
    "能见度较低": "low visibility",
    "持续降雨": "continuous rainfall",
    "局地强对流": "localized severe convection",
    "雷暴天气": "thunderstorm conditions",
    "多云到阴": "cloudy to overcast",
    "阴转多云": "overcast turning cloudy",
    "晴转多云": "clear turning cloudy",
    "风向变化": "wind direction change",
    "风速较大": "high wind speed",
    "气压偏低": "low pressure",
    "气压偏高": "high pressure",
    "温度较高": "high temperature",
    "温度较低": "low temperature",
    "海况较差": "rough sea conditions",
    "海况良好": "good sea conditions",
    "观测站": "observation station",
    "自动站": "automatic station",
    "气象站": "weather station",
    "海洋站": "ocean station",
    "露点": "dew point",
    "温度": "temperature",
    "气温": "air temperature",
    "湿度": "humidity",
    "风速": "wind speed",
    "风向": "wind direction",
    "气压": "pressure",
    "天气": "weather",
    "多云": "cloudy",
    "晴朗": "clear",
    "晴": "clear",
    "阴": "overcast",
    "小雨": "light rain",
    "中雨": "moderate rain",
    "大雨": "heavy rain",
    "阵雨": "showers",
    "雷雨": "thunderstorm",
    "雷暴": "thunderstorm",
    "雾": "fog",
    "霾": "haze",
    "能见度": "visibility",
    "海温": "sea temperature",
    "水温": "water temperature",
    "浪高": "wave height",
    "海浪": "waves",
    "洋流": "ocean current",
    "流速": "current speed",
    "经度": "longitude",
    "纬度": "latitude",
    "时间": "time",
    "日期": "date",
    "观测": "observation",
    "站点": "station",
    "港口": "port",
    "海域": "sea area",
    "台风": "typhoon",
    "低压": "low pressure",
    "高压": "high pressure",
    "东北风": "northeast wind",
    "东南风": "southeast wind",
    "西北风": "northwest wind",
    "西南风": "southwest wind",
    "东风": "east wind",
    "西风": "west wind",
    "南风": "south wind",
    "北风": "north wind",
    "无风": "calm",
    "摄氏度": "°C",
    "米每秒": "m/s",
    "米/秒": "m/s",
    "伴有": "with",
    "以及": "and",
    "由于": "due to",
    "因此": "therefore",
    "可能": "may",
    "明显": "significant",
    "逐渐": "gradually",
    "增强": "strengthening",
    "减弱": "weakening",
    "转": "to",
}


def has_cjk(text: str) -> bool:
    for ch in text:
        for lo, hi in CHINESE_RANGES:
            if lo <= ch <= hi:
                return True
    return False


def normalize_text(text: str) -> str:
    out = str(text)
    for bad, good in COMMON_CHAR_MAP.items():
        out = out.replace(bad, good)
    out = re.sub(r"\s+", " ", out).strip()
    out = re.sub(r"\s+([,;:\.\)])", r"\1", out)
    out = re.sub(r"([\(])\s+", r"\1", out)
    return out


def apply_dictionary_translation(text: str) -> Tuple[str, bool]:
    updated = text
    changed = False

    for cn in sorted(TERM_MAP.keys(), key=len, reverse=True):
        if cn in updated:
            updated = updated.replace(cn, TERM_MAP[cn])
            changed = True

    updated = re.sub(r"(\d+(?:\.\d+)?)\s*摄氏度", r"\1°C", updated)
    updated = re.sub(r"(\d+(?:\.\d+)?)\s*度", r"\1 degree", updated)
    updated = updated.replace("米每秒", "m/s").replace("米/秒", "m/s")

    updated = normalize_text(updated)
    return updated, changed


def split_mixed_segments(text: str) -> List[str]:
    parts = re.split(r"([\u4e00-\u9fff]+)", text)
    return [p for p in parts if p != ""]


def translate_chinese_segments(text: str) -> Tuple[str, List[str]]:
    if not has_cjk(text):
        return text, []

    parts = split_mixed_segments(text)
    output_parts = []
    actions = []

    for part in parts:
        if not has_cjk(part):
            output_parts.append(part)
            continue

        dict_translated, changed = apply_dictionary_translation(part)
        output_parts.append(dict_translated)
        if dict_translated != part:
            if not has_cjk(dict_translated):
                actions.append(f"translated_segment:{part}->{dict_translated}")
            else:
                actions.append(f"partially_translated_segment:{part}->{dict_translated}")

    merged = "".join(output_parts)
    return normalize_text(merged), actions


def translate_caption_to_english(text: str) -> Tuple[str, List[str]]:
    original = normalize_text(text)

    step1, changed1 = apply_dictionary_translation(original)
    actions = []
    if changed1 and step1 != original:
        actions.append("dictionary_translation")

    step2, segment_actions = translate_chinese_segments(step1)
    actions.extend(segment_actions)

    return normalize_text(step2), actions


LEADING_PREFIX_PATTERNS = [
    re.compile(r"^\s*\d{1,4}\s*words?(?:\s+(?:only|max|maximum|at most|min(?:imum)?))?\s*[\.\:\-\—]\s*", re.I),
    re.compile(r"^\s*(?:briefly|brief|concisely|shortly|in english|english only|summarize briefly|short answer|rewrite|paraphrase|describe briefly)\s*[\.\:\-\—]\s*", re.I),
    re.compile(r"^\s*(?:\d{1,4}\s*words?(?:\s+only)?|briefly|concisely|in english|english only)\s+(?:please|pls)\s*[\.\:\-\—]\s*", re.I),
    re.compile(r"^\s*(?:few words|few sentences|one sentence|two sentences|three sentences)\s*[\.\:\-\—]\s*", re.I),
]

GENERIC_PREFIX_PATTERN = re.compile(
    r"^\s*((?:[A-Za-z]{1,12}|\d{1,4}|[A-Za-z]{1,12}\.)(?:\s+(?:[A-Za-z]{1,12}|\d{1,4}|[A-Za-z]{1,12}\.)){0,3})\s*[\.\:\-\—]\s*(.+)$"
)

GENERIC_PREFIX_STOPWORDS = {
    "words", "word", "briefly", "brief", "concisely", "english", "only", "please", "pls",
    "sentence", "sentences", "rewrite", "paraphrase", "describe", "short", "answer", "summarize",
}


def remove_leading_instruction_prefix(text: str) -> Tuple[str, List[str]]:
    updated = text
    actions = []

    changed = True
    while changed:
        changed = False

        for pattern in LEADING_PREFIX_PATTERNS:
            m = pattern.match(updated)
            if m:
                removed = updated[:m.end()].strip()
                updated = updated[m.end():].strip()
                if updated:
                    actions.append(f"removed_prefix:{removed}")
                    changed = True
                    break

        if changed:
            continue

        m = GENERIC_PREFIX_PATTERN.match(updated)
        if m:
            prefix = m.group(1).strip()
            remainder = m.group(2).strip()

            tokens = re.findall(r"[A-Za-z]+|\d{1,4}", prefix.lower())
            short_token_count = len(tokens)
            stopword_hits = sum(tok in GENERIC_PREFIX_STOPWORDS for tok in tokens)

            looks_instructional = (
                short_token_count <= 4 and (
                    stopword_hits >= 1 or
                    ("words" in tokens) or
                    ("word" in tokens) or
                    ("sentence" in tokens) or
                    ("sentences" in tokens)
                )
            )

            if looks_instructional and remainder:
                updated = remainder
                actions.append(f"removed_prefix:{prefix}")
                changed = True

    return normalize_text(updated), actions


def read_csv_with_fallbacks(path: Path) -> pd.DataFrame:
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin1"]
    last_err = None
    for enc in encodings:
        try:
            return pd.read_csv(path, encoding=enc)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Failed to read {path.name}: {last_err}")


def process_caption(text) -> Tuple[str, Dict[str, str]]:
    if pd.isna(text):
        return text, {
            "original_caption": "",
            "after_translation": "",
            "final_caption": "",
            "translation_actions": "empty",
            "prefix_removals": "",
        }

    original = str(text)
    normalized = normalize_text(original)

    translated, translation_actions = translate_caption_to_english(normalized)
    cleaned, prefix_actions = remove_leading_instruction_prefix(translated)
    final_caption = normalize_text(cleaned)

    detail = {
        "original_caption": original,
        "after_translation": translated,
        "final_caption": final_caption,
        "translation_actions": " | ".join(translation_actions),
        "prefix_removals": " | ".join(prefix_actions),
    }
    return final_caption, detail


def process_file(path: Path, out_dir: Path, inplace: bool = False) -> Tuple[dict, List[Dict[str, str]]]:
    df = read_csv_with_fallbacks(path)

    if "caption" not in df.columns:
        return {
            "file": path.name,
            "status": "skipped",
            "reason": "missing caption column",
            "changed_rows": 0,
            "total_rows": len(df),
        }, []

    changed_rows = 0
    final_values = []
    log_rows = []

    for row_idx, val in enumerate(df["caption"], start=1):
        final_caption, detail = process_caption(val)
        final_values.append(final_caption)

        original_caption = detail["original_caption"]
        changed = final_caption != original_caption

        if changed:
            changed_rows += 1
            log_rows.append({
                "file": path.name,
                "row_number": row_idx,
                "original_caption": detail["original_caption"],
                "after_translation": detail["after_translation"],
                "final_caption": detail["final_caption"],
                "translation_actions": detail["translation_actions"],
                "prefix_removals": detail["prefix_removals"],
                "changed": "True",
            })

    df["caption"] = final_values

    if inplace:
        out_path = path
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / path.name

    df.to_csv(out_path, index=False, encoding="utf-8-sig")

    return {
        "file": path.name,
        "status": "ok",
        "reason": "",
        "changed_rows": changed_rows,
        "total_rows": len(df),
        "output": str(out_path),
    }, log_rows


def write_operation_log(log_rows: List[Dict[str, str]], log_path: Path):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "file",
        "row_number",
        "original_caption",
        "after_translation",
        "final_caption",
        "translation_actions",
        "prefix_removals",
        "changed",
    ]
    df = pd.DataFrame(log_rows, columns=columns)
    df.to_csv(log_path, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)


def main():
    """Execute this local data-preprocessing workflow for raw CSV/caption files."""
    input_dir = Path(INPUT_DIR)
    output_dir = Path(OUTPUT_DIR)
    report_path = Path(REPORT_PATH)
    operation_log_path = Path(OPERATION_LOG_PATH)

    if not input_dir.exists():
        raise SystemExit(f"Input directory not found: {input_dir}")

    files = sorted(input_dir.rglob(FILE_PATTERN))
    if not files:
        raise SystemExit("No CSV files found.")

    results = []
    all_logs = []

    for path in files:
        res, log_rows = process_file(path, out_dir=output_dir, inplace=INPLACE)
        results.append(res)
        all_logs.extend(log_rows)
        print(f"{res['file']}: {res['status']} changed={res['changed_rows']}/{res['total_rows']}")

    report_df = pd.DataFrame(results)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_df.to_csv(report_path, index=False, encoding="utf-8-sig")

    write_operation_log(all_logs, operation_log_path)

    print("\nDone.")
    print(f"Report written to: {report_path}")
    print(f"Operation log written to: {operation_log_path}")
    if not INPLACE:
        print(f"Fixed files written to: {output_dir}")


# Run the helper only when executed directly, not when imported by other tools.
if __name__ == "__main__":
    main()

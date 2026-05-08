#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Step 01: repair caption encoding artifacts and translate weather-domain Chinese terms to English.

These data_preprocessing scripts are optional raw CSV preprocessing utilities. They are not part of the default debate pipeline; review the paths and output locations before running them on local datasets.
"""



"""
Edit the paths below directly, then run the script.

What it does:
- Repairs mojibake / encoding issues in the `caption` column of CSV files
- Tries to convert repaired captions to English
- Keeps only the final repaired English `caption` in output CSV
- Writes a full operation log for every changed row

Typical examples:
    "1.6掳C" -> "1.6°C"
    garbled Chinese like "俯涓庤緪灏" -> repaired Chinese when recoverable
    repaired Chinese caption -> translated English caption when possible

Notes:
- Translation in this script is rule-based / dictionary-based, not online machine translation
- It works best for weather / marine / observation related captions
- All modifications are logged to OPERATION_LOG_PATH
"""

import csv
import re
from pathlib import Path
from typing import List, Tuple, Dict

import pandas as pd


# =========================
# Edit these paths directly
# =========================
INPUT_DIR = "data/results"
OUTPUT_DIR = "data/fixed_output"
REPORT_PATH = "data/caption_fix_report.csv"
OPERATION_LOG_PATH = "data/caption_operation_log.csv"

# Whether to overwrite original CSV files
INPLACE = False

# Which files to scan
FILE_PATTERN = "*.csv"


COMMON_CHAR_MAP = {
    "掳": "°",
    "锟斤拷": "",
    "\ufeff": "",
    "鈥": "—",
    "鈥淺": '"',
    "鈥榾": "'",
    "銆": "。",
    "锛": "：",
    "锛堬級": "()",
    "℃": "°C",
    "㎧": "m/s",
}

MOJIBAKE_TOKENS = [
    "æ", "Ã", "â", "¤", "�", "锟", "鈥", "銆", "锛", "闂", "掳", "庐", "娑", "涓", "灏",
]

CHINESE_RANGES = (
    ("\u4e00", "\u9fff"),
    ("\u3400", "\u4dbf"),
)

PREFERRED_ENCODINGS = [
    ("latin1", "utf-8"),
    ("cp1252", "utf-8"),
    ("gbk", "utf-8"),
    ("gb18030", "utf-8"),
    ("big5", "utf-8"),
    ("utf-8", "gbk"),
    ("utf-8", "gb18030"),
]

# Domain dictionary for weather/ocean/observation captions
TERM_MAP = {
    "温度": "temperature",
    "气温": "air temperature",
    "露点": "dew point",
    "露点温度": "dew point temperature",
    "湿度": "humidity",
    "相对湿度": "relative humidity",
    "风速": "wind speed",
    "风向": "wind direction",
    "气压": "pressure",
    "海平面气压": "sea level pressure",
    "天气": "weather",
    "阴": "overcast",
    "多云": "cloudy",
    "晴": "clear",
    "晴朗": "clear",
    "小雨": "light rain",
    "中雨": "moderate rain",
    "大雨": "heavy rain",
    "阵雨": "showers",
    "雷雨": "thunderstorm",
    "雾": "fog",
    "霾": "haze",
    "能见度": "visibility",
    "海温": "sea surface temperature",
    "水温": "water temperature",
    "浪高": "wave height",
    "海浪": "waves",
    "洋流": "ocean current",
    "流速": "current speed",
    "经度": "longitude",
    "纬度": "latitude",
    "观测时间": "observation time",
    "时间": "time",
    "日期": "date",
    "观测": "observation",
    "站点": "station",
    "港口": "port",
    "海域": "sea area",
    "台风": "typhoon",
    "低压": "low pressure",
    "高压": "high pressure",
    "东风": "east wind",
    "西风": "west wind",
    "南风": "south wind",
    "北风": "north wind",
    "东北风": "northeast wind",
    "东南风": "southeast wind",
    "西北风": "northwest wind",
    "西南风": "southwest wind",
    "无风": "calm",
    "米每秒": "m/s",
    "米/秒": "m/s",
    "摄氏度": "°C",
    "度": "degree",
    "转": "to",
    "伴有": "with",
    "以及": "and",
}


def has_cjk(text: str) -> bool:
    for ch in text:
        for lo, hi in CHINESE_RANGES:
            if lo <= ch <= hi:
                return True
    return False


def replace_common_map(text: str) -> str:
    out = text
    for bad, good in COMMON_CHAR_MAP.items():
        out = out.replace(bad, good)
    return out.strip()


def safe_recode(text: str, src_encode: str, dst_decode: str):
    try:
        return text.encode(src_encode, errors="strict").decode(dst_decode, errors="strict")
    except Exception:
        return None


def cleanup_text(text: str) -> str:
    text = replace_common_map(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def readability_score(text: str) -> float:
    if not text:
        return -1e9

    score = 0.0
    score += min(len(text), 80) * 0.02

    if "°C" in text or "°" in text:
        score += 5
    if has_cjk(text):
        score += 3

    printable = sum(ch.isprintable() for ch in text)
    score += printable / max(len(text), 1)

    good = sum(bool(re.match(r"[A-Za-z0-9\u4e00-\u9fff\s\.,:;!\?%°\-\(\)/]", ch)) for ch in text)
    score += good / max(len(text), 1) * 3

    bad_hits = sum(text.count(tok) for tok in MOJIBAKE_TOKENS)
    score -= bad_hits * 2.5

    score -= text.count("�") * 10
    score -= sum((ord(ch) < 32 and ch not in "\t\n\r") for ch in text) * 5

    weird = sum(not re.match(r"[A-Za-z0-9\u4e00-\u9fff\s\.,:;!\?%°\-\(\)/_+&'\"，。；：、（）【】《》]", ch) for ch in text)
    score -= weird * 0.5

    return score


def generate_candidates(text: str) -> List[str]:
    candidates = set()
    candidates.add(text)
    candidates.add(cleanup_text(text))
    candidates.add(replace_common_map(text))

    for enc_a, enc_b in PREFERRED_ENCODINGS:
        repaired = safe_recode(text, enc_a, enc_b)
        if repaired:
            candidates.add(repaired)
            candidates.add(cleanup_text(repaired))

    first_pass = list(candidates)
    for mid in first_pass:
        for enc_a, enc_b in PREFERRED_ENCODINGS:
            repaired = safe_recode(mid, enc_a, enc_b)
            if repaired:
                candidates.add(cleanup_text(repaired))

    more = []
    for c in list(candidates):
        x = c.replace(" C", "°C") if re.search(r"\b\d+(?:\.\d+)? C\b", c) else c
        x = x.replace("掳C", "°C").replace("ºC", "°C")
        x = x.replace("米每秒", "m/s").replace("米/秒", "m/s")
        more.append(cleanup_text(x))
    candidates.update(more)

    return [c for c in candidates if c]


def should_change(original: str, fixed: str) -> bool:
    return original != fixed and readability_score(fixed) > readability_score(original) + 0.8


def repair_caption(text) -> Tuple[str, bool, str]:
    if pd.isna(text):
        return text, False, "empty"

    original = str(text)
    candidates = generate_candidates(original)
    ranked = sorted(candidates, key=readability_score, reverse=True)
    best = ranked[0] if ranked else original

    if should_change(original, best):
        return best, True, "encoding_repair"

    safe = cleanup_text(original)
    if should_change(original, safe):
        return safe, True, "cleanup"

    return original, False, "unchanged"


def translate_to_english(text: str) -> Tuple[str, bool, str]:
    if pd.isna(text):
        return text, False, "empty"

    original = str(text)
    translated = original

    # Replace longer terms first
    for cn in sorted(TERM_MAP.keys(), key=len, reverse=True):
        translated = translated.replace(cn, TERM_MAP[cn])

    # Weather/unit normalization
    translated = translated.replace("（", "(").replace("）", ")")
    translated = translated.replace("：", ": ").replace("，", ", ").replace("。", ". ")
    translated = translated.replace("；", "; ").replace("、", ", ")
    translated = translated.replace("℃", "°C")
    translated = translated.replace("米每秒", "m/s")
    translated = translated.replace("米/秒", "m/s")

    # Normalize spacing
    translated = re.sub(r"\s+", " ", translated).strip()
    translated = re.sub(r"\s+([,;:\.\)])", r"\1", translated)
    translated = re.sub(r"([\(])\s+", r"\1", translated)

    # Convert some mixed patterns
    translated = re.sub(r"(\d+(?:\.\d+)?)\s*度", r"\1 degree", translated)
    translated = re.sub(r"(\d+(?:\.\d+)?)\s*摄氏度", r"\1°C", translated)

    # If still contains Chinese, keep as-is but note partial translation
    changed = translated != original
    if changed and has_cjk(translated):
        return translated, True, "partial_english_conversion"
    if changed:
        return translated, True, "english_conversion"
    return original, False, "no_translation_needed"


def read_csv_with_fallbacks(path: Path) -> pd.DataFrame:
    encodings = ["utf-8-sig", "utf-8", "gb18030", "gbk", "latin1"]
    last_err = None
    for enc in encodings:
        try:
            return pd.read_csv(path, encoding=enc)
        except Exception as e:
            last_err = e
    raise RuntimeError(f"Failed to read {path.name}: {last_err}")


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
    fixed_values = []
    log_rows = []

    for row_idx, val in enumerate(df["caption"], start=1):
        original = val if pd.isna(val) else str(val)

        repaired, repaired_changed, repair_action = repair_caption(val)
        translated, translated_changed, translate_action = translate_to_english(repaired)

        final_value = translated
        fixed_values.append(final_value)

        changed = (final_value != original)
        if changed:
            changed_rows += 1
            log_rows.append({
                "file": path.name,
                "row_number": row_idx,
                "original_caption": "" if pd.isna(val) else str(val),
                "after_repair": "" if pd.isna(repaired) else str(repaired),
                "final_caption": "" if pd.isna(final_value) else str(final_value),
                "repair_action": repair_action,
                "translate_action": translate_action,
                "changed": "True",
            })

    df["caption"] = fixed_values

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


def find_csv_files(root: Path, pattern: str):
    return sorted(root.rglob(pattern))


def write_operation_log(log_rows: List[Dict[str, str]], log_path: Path):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    columns = [
        "file",
        "row_number",
        "original_caption",
        "after_repair",
        "final_caption",
        "repair_action",
        "translate_action",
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

    files = find_csv_files(input_dir, FILE_PATTERN)
    if not files:
        raise SystemExit("No CSV files found.")

    results = []
    all_logs = []

    for path in files:
        res, log_rows = process_file(path, out_dir=output_dir, inplace=INPLACE)
        results.append(res)
        all_logs.extend(log_rows)
        print(f"{res['file']}: {res['status']} changed={res['changed_rows']}/{res['total_rows']} {res.get('reason', '')}")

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

"""
utils/report_generator.py
Excel 报告生成器（3个Sheet）

结论保存逻辑：
  - 不写回原始CSV
  - 针对每个输入CSV，在 result_output_dir（可配置）下新建同名_result.csv
  - 复制原始数据全部列，新增 best_conclusion 列
  - 只在第一行写入本次辩论的最佳结论（整个文件只写一次）
  - result_output_dir 留空则保存在原CSV文件旁边
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
from loguru import logger


class ReportGenerator:

    def __init__(self, output_dir: str, result_output_dir: str = ""):
        self._out = Path(output_dir)
        self._out.mkdir(parents=True, exist_ok=True)

        # 结论CSV保存目录：有值则用指定目录，留空则保存在原文件旁边
        self._result_dir: Optional[Path] = None
        if result_output_dir:
            self._result_dir = Path(result_output_dir)
            self._result_dir.mkdir(parents=True, exist_ok=True)

    def generate(self, contexts: List[dict], prefix: str = "debate_report") -> Path:
        ts   = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self._out / f"{prefix}_{ts}.xlsx"

        overview, detail, stat = [], [], {}
        for ctx in contexts:
            overview.append(self._overview_row(ctx))
            detail.extend(self._detail_rows(ctx))
            self._accum(ctx, stat)

        with pd.ExcelWriter(path, engine="openpyxl") as w:
            for sheet, df in [
                ("总览",     pd.DataFrame(overview)),
                ("详细评分", pd.DataFrame(detail)),
                ("统计摘要", self._stats_df(stat)),
            ]:
                df.to_excel(w, sheet_name=sheet, index=False)
                self._autofit(w, sheet, df)

        logger.info(f"📊 报告已生成: {path}")

        # 针对每个输入CSV新建同名_result.csv，只在第一行写入结论
        self._save_result_csv(contexts)

        return path

    def save_transcripts(self, contexts: List[dict], subdir: str = "transcripts") -> None:
        out = self._out / subdir
        out.mkdir(exist_ok=True)
        for ctx in contexts:
            lines = [
                f"批次ID: {ctx['debate_id']}",
                f"来源: {Path(ctx['source_file']).name}  行: {ctx['row_indices']}",
                f"获胜: {ctx.get('winner_agent_name', '')}",
                "", "=" * 50, "【原始数据】",
            ]
            for i, row in enumerate(ctx.get("raw_rows", []), 1):
                lines += [f"\n--- 数据 {i} ---"] + [f"  {k}: {v}" for k, v in row.items()]
            lines += ["", "=" * 50, "【Round 1 - 完整对话记录】"]
            for v in ctx.get("round1_views", []):
                lines += [
                    f"\n▌ {v['agent_name']}（{v['role']}）",
                    f"\n[System Prompt]:",
                    v.get("system_prompt", "（未记录）"),
                    f"\n[User Message]:",
                    v.get("user_message", "（未记录）"),
                    f"\n[LLM Response]:",
                    v["content"],
                    f"\n延迟: {v['latency']:.1f}s",
                ]

            lines += ["", "=" * 50, "【Round 2 - 完整对话记录】"]
            for v in ctx.get("round2_views", []):
                lines += [
                    f"\n▌ {v['agent_name']}（{v['role']}）",
                    f"\n[System Prompt]:",
                    v.get("system_prompt", "（未记录）"),
                    f"\n[User Message]:",
                    v.get("user_message", "（未记录）"),
                    f"\n[LLM Response]:",
                    v["content"],
                    f"\n延迟: {v['latency']:.1f}s",
                ]

            lines += ["", "=" * 50, "【裁判评分】"]
            for js in ctx.get("judge_scores", []):
                lines += [
                    f"\n裁判: {js.get('judge_name', '')}",
                    f"胜者: {js.get('winner_name', '')}",
                    f"评语: {js.get('overall_comment', '')}",
                ]
            if ctx.get("conclusion"):
                lines += ["", "=" * 50, "【最终结论（获胜专家 Round2 观点）】", ctx["conclusion"]]

            (out / f"{ctx['debate_id']}.txt").write_text("\n".join(lines), encoding="utf-8")

        logger.info(f"💾 {len(contexts)} 份记录已保存至 {out}")

    # ── 结论CSV ───────────────────────────────────

    def _save_result_csv(self, contexts: List[dict]) -> None:
        """
        每个批次一行输出：
        - Timestamp: 批次序号
        - date: 批次时间范围（首个时间戳 ~ 末个时间戳）
        - LONGITUDE/LATITUDE: 首次出现填值，后续相同则留空
        - 其他气象列: 该批次所有值逗号拼接完整保留
        - caption: 辩论生成的最优描述
        """
        # 按来源文件分组
        file_groups: Dict[str, list] = {}
        for ctx in contexts:
            src = ctx["source_file"]
            file_groups.setdefault(src, []).append(ctx)

        for source_file, ctxs in file_groups.items():
            src_path = Path(source_file)
            if not src_path.exists():
                logger.warning(f"原始文件不存在，跳过: {src_path}")
                continue

            try:
                df = pd.read_csv(src_path, encoding="utf-8")

                # 按批次行号排序
                ctxs_sorted = sorted(ctxs, key=lambda c: min(c["row_indices"]))

                # 经纬度去重用（记录上一批次的值）
                prev_lon = None
                prev_lat = None

                rows = []
                for batch_idx, ctx in enumerate(ctxs_sorted, 1):
                    if ctx.get("status") != "done":
                        continue

                    indices = ctx["row_indices"]
                    batch_df = df.loc[df.index.isin(indices)]

                    if batch_df.empty:
                        continue

                    # date：完整保留该批次所有时间戳范围
                    date_vals = batch_df["date"].tolist() if "date" in batch_df.columns else []
                    date_str = f"{date_vals[0]} ~ {date_vals[-1]}" if date_vals else ""

                    # 批次内去重：如果50行经纬度都一样，只填一个值
                    out_lon = ", ".join(str(v) for v in batch_df[
                        "LONGITUDE"].unique().tolist()) if "LONGITUDE" in batch_df.columns else ""
                    out_lat = ", ".join(str(v) for v in batch_df[
                        "LATITUDE"].unique().tolist()) if "LATITUDE" in batch_df.columns else ""



                    # 其他气象列：所有值逗号拼接
                    skip_cols = {"Timestamp", "date", "LONGITUDE", "LATITUDE", "caption"}
                    row = {
                        "Timestamp": batch_idx,
                        "date": date_str,
                        "LONGITUDE": out_lon,
                        "LATITUDE": out_lat,
                    }
                    for col in df.columns:
                        if col in skip_cols:
                            continue
                        vals = batch_df[col].tolist()
                        row[col] = ", ".join(str(v) for v in vals)

                    row["caption"] = ctx.get("conclusion", "")
                    rows.append(row)

                if not rows:
                    logger.warning(f"没有已完成批次，跳过: {src_path.name}")
                    continue

                # 按原始列顺序输出
                out_cols = ["Timestamp"] + [c for c in df.columns if c not in {"Timestamp", "caption"}] + ["caption"]
                result_df = pd.DataFrame(rows, columns=out_cols)

                # 确定保存路径
                if self._result_dir:
                    result_path = self._result_dir / src_path.name
                else:
                    result_path = src_path.with_name(f"{src_path.stem}_result{src_path.suffix}")

                result_df.to_csv(result_path, index=False, encoding="utf-8")
                logger.info(f"📝 结果文件已生成: {result_path}")

            except Exception as e:
                logger.error(f"生成结果文件失败 {source_file}: {e}")

    # ── Excel行构建 ───────────────────────────────

    @staticmethod
    def _overview_row(ctx: dict) -> dict:
        votes: Dict[str, int] = {}
        for js in ctx.get("judge_scores", []):
            wid = js.get("winner_id", "")
            if wid:
                votes[wid] = votes.get(wid, 0) + 1
        return {
            "批次ID":    ctx["debate_id"],
            "来源文件":  Path(ctx["source_file"]).name,
            "数据行":    str(ctx["row_indices"]),
            "数据条数":  len(ctx.get("raw_rows", [])),
            "获胜专家":  ctx.get("winner_agent_name", ""),
            "裁判票数":  max(votes.values()) if votes else 0,
            "参与裁判数": len(ctx.get("judge_scores", [])),
            "最终结论":  (ctx.get("conclusion") or "")[:200],
            "状态":      ctx.get("status", ""),
        }

    @staticmethod
    def _detail_rows(ctx: dict) -> List[dict]:
        rows = []
        for js in ctx.get("judge_scores", []):
            for ag in js.get("agent_scores", []):
                row = {
                    "批次ID":  ctx["debate_id"],
                    "来源文件": Path(ctx["source_file"]).name,
                    "裁判":    js.get("judge_name", ""),
                    "专家":    ag.get("agent_name", ""),
                    "加权总分": ag.get("weighted_total", 0),
                    "评语":    ag.get("comment", ""),
                }
                row.update(ag.get("dimension_scores", {}))
                rows.append(row)
        return rows

    @staticmethod
    def _accum(ctx: dict, stat: dict) -> None:
        votes: Dict[str, int] = {}
        for js in ctx.get("judge_scores", []):
            wid = js.get("winner_id", "")
            if wid:
                votes[wid] = votes.get(wid, 0) + 1
        winner_id = max(votes, key=votes.get) if votes else ""

        for js in ctx.get("judge_scores", []):
            for ag in js.get("agent_scores", []):
                aid = ag["agent_id"]
                if aid not in stat:
                    stat[aid] = {"name": ag["agent_name"], "wins": 0, "n": 0, "total": 0.0}
                stat[aid]["n"]     += 1
                stat[aid]["total"] += ag.get("weighted_total", 0.0)
                if aid == winner_id:
                    stat[aid]["wins"] += 1

    @staticmethod
    def _stats_df(stat: dict) -> pd.DataFrame:
        rows = []
        for aid, s in stat.items():
            n = max(s["n"], 1)
            rows.append({
                "专家ID":   aid,
                "专家名称": s["name"],
                "参与批次": s["n"],
                "胜场":     s["wins"],
                "胜率":     f"{s['wins']/n:.1%}",
                "平均分":   round(s["total"] / n, 2),
            })
        df = pd.DataFrame(rows)
        return df.sort_values("平均分", ascending=False).reset_index(drop=True) if not df.empty else df

    @staticmethod
    def _autofit(writer, sheet_name: str, df: pd.DataFrame) -> None:
        try:
            ws = writer.sheets[sheet_name]
            for i, col in enumerate(df.columns, 1):
                w = max(
                    df[col].astype(str).map(len).max() if not df.empty else 8,
                    len(str(col)),
                )
                ws.column_dimensions[ws.cell(1, i).column_letter].width = min(w + 4, 60)
        except Exception:
            pass

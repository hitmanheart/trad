"""
文件路径：zui/pages/structure_intent_display.py
文件名：structure_intent_display.py
文件职责：集中渲染结构意图研究态摘要，避免多个页面重复堆叠大字号 metric 和浅色 caption。
"""

from __future__ import annotations

from typing import Any, SupportsFloat, SupportsIndex

import pandas as pd
import streamlit as st

SCORE_NAME_MAP = {
    "pullback_quality": "高质量回踩",
    "startup_strength": "启动强度",
    "distribution_risk_score": "派发风险",
    "breakdown_risk_score": "破位衰退风险",
}

MODE_NAME_MAP = {
    "phase1b_scores": "Phase 1B 分数验证",
}


def _text(value: object, *, default: str = "N/A") -> str:
    text = str(value or "").strip()
    return text or default


def _float_text(value: object, *, digits: int = 2) -> str:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return f"{float(value):.{digits}f}"
    except (TypeError, ValueError, OverflowError):
        pass
    return "N/A"


def _pct_text(value: object) -> str:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError, OverflowError):
        pass
    return "N/A"


def _yes_no_text(value: object) -> str:
    return "是" if bool(value) else "否"


def _humanize_mode(value: object) -> str:
    text = _text(value)
    return str(MODE_NAME_MAP.get(text) or text)


def build_structure_score_rows(summary: dict[str, Any]) -> list[dict[str, Any]]:
    score_rows_raw = summary.get("score_rows")
    score_rows: dict[str, Any] = score_rows_raw if isinstance(score_rows_raw, dict) else {}
    rows: list[dict[str, Any]] = []
    for score_key in (
        "pullback_quality",
        "distribution_risk_score",
        "startup_strength",
        "breakdown_risk_score",
    ):
        row_raw = score_rows.get(score_key)
        row: dict[str, Any] = row_raw if isinstance(row_raw, dict) else {}
        rows.append(
            {
                "中文名": str(SCORE_NAME_MAP.get(score_key) or score_key),
                "英文键名": score_key,
                "高分样本数": int(row.get("high_bucket_sample_count") or 0),
                "低分样本数": int(row.get("very_low_bucket_sample_count") or 0),
                "5日收益差(高分-低分)": _float_text(row.get("mean_return_spread_5d_pct")),
                "可信度": _float_text(row.get("path_stat_confidence")),
                "可信度档位": str(row.get("path_stat_confidence_bucket") or "unknown"),
            }
        )
    return rows


def render_structure_intent_summary(
    summary: dict[str, Any],
    *,
    source_label: str,
    source_path_key: str = "path",
    show_field_help: bool = True,
) -> None:
    status = _text(summary.get("status"))
    mode = _humanize_mode(summary.get("mode"))
    ready = int(summary.get("window_count_ready") or 0)
    requested = int(summary.get("window_count_requested") or 0)
    quality = _text(summary.get("quality_status"))
    acceptance = _text(summary.get("score_acceptance_status"))
    phase1c = _yes_no_text(summary.get("phase1c_allowed"))
    coverage = _pct_text(summary.get("coverage_ratio"))
    research_only = _yes_no_text(summary.get("research_only", True))
    formal_use_allowed = _yes_no_text(summary.get("formal_use_allowed"))

    st.write(
        f"**结构意图（Structure Intent）**：状态 `{status}`，模式 `{mode}`，"
        f"窗口 `{ready}/{requested or ready}`，质量 `{quality}`，验收 `{acceptance}`，"
        f"Phase 1c `{phase1c}`，覆盖率 `{coverage}`，仅研究态 `{research_only}`，"
        f"允许正式使用 `{formal_use_allowed}`。"
    )
    st.write(
        "人话：这块只解释候选股票结构是否像高质量回踩、启动转强或派发风险；"
        "它不直接改正式排序、仓位或订单。"
    )
    missing = list(summary.get("missing_required_features") or [])
    if missing:
        st.warning("结构意图缺失字段：" + "、".join(str(x) for x in missing))

    rows = build_structure_score_rows(summary)
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if show_field_help:
        st.write(
            "字段读法：`高质量回踩（pullback_quality）` 看强趋势里的健康回踩；"
            "`派发风险（distribution_risk_score）` 看高位冲高回落和承接走弱；"
            "`路径可信度（path_stat_confidence）` 看历史分层证据稳不稳。"
        )
    source_path = str(summary.get(source_path_key) or summary.get("source_path") or "").strip()
    if source_path:
        st.caption(f"来源标签={source_label}；来源文件=`{source_path}`")


__all__ = [
    "SCORE_NAME_MAP",
    "build_structure_score_rows",
    "render_structure_intent_summary",
]

"""
文件路径：zui/services/promotion_review_read_model.py
文件名：promotion_review_read_model.py
文件职责：为 Web UI 页面提供 promotion 证据的只读展示 helper，避免页面直接依赖 promotion evidence 生产服务。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from zservices.trading.promotion_evidence_service import (
    OUT_LAST,
    describe_execution_sanity_scope_caption,
    humanize_rejection_reason_category,
)

__all__ = [
    "OUT_LAST",
    "describe_execution_sanity_scope_caption",
    "humanize_rejection_reason_category",
    "render_promotion_report_scope",
]


class _PromotionReportDisplay(Protocol):
    def caption(self, body: str) -> object: ...

    def warning(self, body: str) -> object: ...


def render_promotion_report_scope(
    *,
    st: _PromotionReportDisplay,
    promotion_evidence: Mapping[str, object],
    current_fair25d_window_end: str | None,
) -> str:
    """Display the report dates and return the date for reading its review history."""
    inputs = promotion_evidence.get("inputs")
    legacy_window_end = inputs.get("offline_eval_window_end") if isinstance(inputs, Mapping) else None
    evidence_window_end = str(promotion_evidence.get("window_end") or legacy_window_end or "").strip()
    current_window_end = str(current_fair25d_window_end or "").strip()
    st.caption(
        f"晋升报告窗口终点：`{evidence_window_end or '暂缺'}`。"
        f"现任能力报告窗口终点：`{current_window_end or '暂缺'}`。"
        "日期只用于标明报告范围。候选晋级以正式双 seed 配对结果为准。"
    )
    if current_window_end and not evidence_window_end:
        st.warning("晋升报告未提供可核对的窗口终点。")
    elif evidence_window_end and current_window_end and evidence_window_end != current_window_end:
        st.warning(f"两份报告日期不同。晋升报告终点为 {evidence_window_end}，现任能力报告终点为 {current_window_end}。")
    return evidence_window_end

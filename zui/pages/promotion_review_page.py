"""
文件路径: zui/pages/promotion_review_page.py
文件名: promotion_review_page.py
主要功能/职责: TradingPlan 晋升/切换证据审核详情页（从人工审核中心跳转）。

约束：
- 本页只读展示 runtime_data 落盘事实（SSOT），并记录人工审核确认(ack)；
- 不在 UI 内发明门禁/晋升规则；不触发自动切换/不启用 enforce。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st

from zservices.trading.promotion_evidence_service import OUT_LAST
from zui.base import ZBasePage
from zui.services.manual_review_data_service import acknowledge


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


class PromotionReviewPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="promotion_review", title="晋升证据审核详情")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        st.caption(
            "说明：本页展示 TradingPlan 晋升/切换证据（facts-only），并记录人工 ack；"
            "不在此处自动切换/不启用 enforce。"
        )

        st.subheader("操作")
        if st.button("返回人工审核中心", use_container_width=True):
            st.session_state.current_page = "manual_review"
            st.rerun()

        payload = _read_json(Path(OUT_LAST))
        if payload is None:
            st.info("尚未生成晋升证据。")
            st.caption(f"期望路径: `{Path(OUT_LAST).as_posix()}`")
            return

        report_id = (
            str(payload.get("run_id") or "").strip()
            or str(payload.get("generated_at") or "").strip()
            or "last"
        )
        item_id = f"promotion_evidence:{report_id}"

        st.subheader("摘要（只读）")
        cols = st.columns(3)
        rec = payload.get("recommendation") if isinstance(payload.get("recommendation"), dict) else {}
        cols[0].metric("decision", str(rec.get("decision") or "N/A"))
        cols[1].metric("status", str(rec.get("status") or "N/A"))
        cols[2].metric("generated_at(UTC)", str(payload.get("generated_at") or "N/A"))

        if rec.get("reason"):
            st.write(f"reason: `{rec.get('reason')}`")

        inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
        pg = inputs.get("profitability_gate") if isinstance(inputs.get("profitability_gate"), dict) else {}
        if pg:
            st.caption(
                "profitability_gate（只读阈值快照）: "
                f"min_weeks={pg.get('min_weeks')}, horizons={pg.get('horizons')}, epsilon_ret={pg.get('epsilon_ret')}"
            )
        if "trader_evidence_complete" in inputs:
            missing = inputs.get("trader_evidence_missing_traders")
            st.caption(
                "trader_evidence（只读完整性）: "
                f"complete={inputs.get('trader_evidence_complete')}, missing={missing}"
            )

        st.subheader("证据正文(只读)")
        st.json(payload)

        st.subheader("人工确认(ack)")
        note = st.text_input("备注(可选)", value="")
        if st.button("标记为已审核", type="primary", use_container_width=True):
            ok = acknowledge(item_id=item_id, note=note)
            if ok:
                st.success("已记录审核确认。")
            else:
                st.error("写入审核确认失败(请检查 runtime_data 是否可写)。")

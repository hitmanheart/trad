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


def _fmt_float(x: Any) -> str:
    try:
        if x is None:
            return "N/A"
        return f"{float(x):.4f}"
    except Exception:
        return "N/A"


def _render_execution_sanity_summary(payload: dict[str, Any]) -> None:
    ex = payload.get("execution_sanity") if isinstance(payload.get("execution_sanity"), dict) else {}
    if not ex:
        return

    st.subheader("执行可交易性/成本（只读摘要）")
    status = str(ex.get("status") or "N/A")
    summ = ex.get("summary") if isinstance(ex.get("summary"), dict) else {}
    orders_total = summ.get("orders_total")
    orders_rejected = summ.get("orders_rejected")
    cash_partial = summ.get("cash_constrained_partial_fill")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("execution_sanity", status)
    with c2:
        st.metric("orders_total", str(orders_total) if orders_total is not None else "N/A")
    with c3:
        st.metric("rejected / cash_partial", f"{orders_rejected or 0} / {cash_partial or 0}")

    if status == "fail":
        st.warning("建议：先排查拒单原因/可交易性口径/成本模型，再考虑晋升（本页不自动切换）。")
    elif status == "warn":
        st.info("提示：存在少量拒单，请重点关注拒单原因是否来自口径/数据/市场状态。")

    by_trader = ex.get("by_trader") if isinstance(ex.get("by_trader"), dict) else {}
    if by_trader:
        st.caption("分 Trader 摘要（只读）")
        for tt in sorted(by_trader.keys()):
            info = by_trader.get(tt) if isinstance(by_trader.get(tt), dict) else {}
            s = str(info.get("status") or "N/A")
            reason = str(info.get("reason") or "")
            orders = info.get("orders") if isinstance(info.get("orders"), dict) else {}
            cost = info.get("cost") if isinstance(info.get("cost"), dict) else {}
            top_reasons = orders.get("top_rejection_reasons") if isinstance(orders.get("top_rejection_reasons"), list) else []
            top_txt = ", ".join(
                f"{str((it or {}).get('reason') or '')}:{int((it or {}).get('count') or 0)}"
                for it in top_reasons
                if isinstance(it, dict)
            )
            st.write(
                f"- `{tt}`: status=`{s}`"
                + (f", reason=`{reason}`" if reason else "")
                + f"; total={orders.get('total')}, rejected={orders.get('rejected')}, cash_partial={orders.get('cash_constrained_partial_fill')}"
                + (f"; top_reasons=({top_txt})" if top_txt else "")
                + f"; turnover={_fmt_float(cost.get('turnover'))}, fees={_fmt_float(cost.get('fees_total'))}, slippage_abs={_fmt_float(cost.get('slippage_cost_abs'))}"
            )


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

        _render_execution_sanity_summary(payload)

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

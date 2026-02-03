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

import pandas as pd
import streamlit as st

from zservices.trading.promotion_evidence_service import OUT_LAST
from zservices.governance.manual_review_item_ids import (
    paper_auto_evolution_item_id,
    promotion_evidence_autogen_preview_item_id,
    promotion_evidence_item_id,
)
from zui.base import ZBasePage
from zui.services.manual_review_data_service import acknowledge, is_acknowledged

PAPER_AUTO_EVOLUTION_LAST = Path("runtime_data/paper_active/paper_auto_evolution_last.json")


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

    top_cat = summ.get("top_rejection_reason_categories") if isinstance(summ.get("top_rejection_reason_categories"), list) else []
    if top_cat:
        txt = ", ".join(f"{str((it or {}).get('key') or '')}:{int((it or {}).get('count') or 0)}" for it in top_cat if isinstance(it, dict))
        if txt.strip():
            st.caption(f"拒单原因分类（汇总，top）：{txt}")

    by_trader = ex.get("by_trader") if isinstance(ex.get("by_trader"), dict) else {}
    if by_trader:
        rows: list[dict[str, Any]] = []
        for tt in sorted(by_trader.keys()):
            info = by_trader.get(tt) if isinstance(by_trader.get(tt), dict) else {}
            orders = info.get("orders") if isinstance(info.get("orders"), dict) else {}
            cost = info.get("cost") if isinstance(info.get("cost"), dict) else {}
            top_reasons = orders.get("top_rejection_reasons") if isinstance(orders.get("top_rejection_reasons"), list) else []
            top_reason = ""
            if top_reasons and isinstance(top_reasons[0], dict):
                top_reason = str(top_reasons[0].get("reason") or "")
            top_cats = orders.get("top_rejection_reason_categories") if isinstance(orders.get("top_rejection_reason_categories"), list) else []
            top_cat = ""
            if top_cats and isinstance(top_cats[0], dict):
                top_cat = str(top_cats[0].get("key") or "")
            rows.append(
                {
                    "trader": tt,
                    "status": str(info.get("status") or "N/A"),
                    "reason": str(info.get("reason") or ""),
                    "orders_total": orders.get("total"),
                    "rejected": orders.get("rejected"),
                    "rejected_ratio": orders.get("rejected_ratio"),
                    "cash_partial": orders.get("cash_constrained_partial_fill"),
                    "top_reason": top_reason,
                    "top_reason_category": top_cat,
                    "turnover": cost.get("turnover"),
                    "fees_total": cost.get("fees_total"),
                    "slippage_cost_abs": cost.get("slippage_cost_abs"),
                }
            )
        if rows:
            st.caption("分 Trader 摘要（只读）")
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    calib = (
        payload.get("execution_sanity_calibration")
        if isinstance(payload.get("execution_sanity_calibration"), dict)
        else {}
    )
    if calib:
        st.subheader("阈值校准（只读事实：基于已有离线评估历史）")
        obs = calib.get("observed") if isinstance(calib.get("observed"), dict) else {}
        thr = calib.get("thresholds_current") if isinstance(calib.get("thresholds_current"), dict) else {}
        cc1, cc2, cc3 = st.columns(3)
        with cc1:
            st.metric("reports_seen", str(obs.get("reports_seen") if obs else "N/A"))
        with cc2:
            st.metric("samples_with_diag", str(obs.get("samples_with_execution_diagnostics") if obs else "N/A"))
        with cc3:
            st.metric(
                "thresholds",
                f"ratio_fail={thr.get('rejected_ratio_fail')}, min_total={thr.get('min_total_orders_for_ratio')}",
            )
        top_cat2 = obs.get("top_rejection_reason_categories") if isinstance(obs.get("top_rejection_reason_categories"), list) else []
        if top_cat2:
            txt = ", ".join(f"{str((it or {}).get('key') or '')}:{int((it or {}).get('count') or 0)}" for it in top_cat2 if isinstance(it, dict))
            if txt.strip():
                st.caption(f"历史拒单分类（top）：{txt}")


def _render_fitness_summary(payload: dict[str, Any]) -> None:
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    if not summary:
        return

    st.subheader("统一评分（FitnessPolicy，monitoring-only）")
    avg_ret = summary.get("avg_gov_minus_cand_ret")
    avg_fit = summary.get("avg_gov_minus_cand_fitness")
    avg_ap_ret = summary.get("avg_autogen_preview_minus_cand_ret")
    avg_ap_fit = summary.get("avg_autogen_preview_minus_cand_fitness")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("avg_gov_minus_cand_ret", _fmt_float(avg_ret))
    with c2:
        st.metric("avg_gov_minus_cand_fitness", _fmt_float(avg_fit))
    with c3:
        st.metric("avg_autogen_preview_minus_cand_ret", _fmt_float(avg_ap_ret))
    with c4:
        st.metric("avg_autogen_preview_minus_cand_fitness", _fmt_float(avg_ap_fit))

    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    fp = inputs.get("fitness_policy") if isinstance(inputs.get("fitness_policy"), dict) else {}
    if fp:
        st.caption(
            "fitness_policy（只读快照）: "
            f"version={fp.get('policy_version_id')}, mode={fp.get('mode')}"
        )

    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        return

    view: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        view.append(
            {
                "trader_type": r.get("trader_type"),
                "horizon_used": r.get("horizon_used"),
                "gov_minus_cand_ret": r.get("gov_minus_cand_ret"),
                "gov_minus_cand_fitness": r.get("gov_minus_cand_fitness"),
                "autogen_preview_minus_cand_ret": r.get("autogen_preview_minus_cand_ret"),
                "autogen_preview_minus_cand_fitness": r.get("autogen_preview_minus_cand_fitness"),
                "reason": r.get("reason"),
            }
        )
    if view:
        st.caption("分 Trader 对照（只读）")
        st.dataframe(pd.DataFrame(view), use_container_width=True, hide_index=True)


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

        # Contract: keep item_id generation aligned with zservices consumers.
        item_id = promotion_evidence_item_id(payload)
        item_id_ap = promotion_evidence_autogen_preview_item_id(payload)

        st.subheader("摘要（只读）")
        cols = st.columns(3)
        rec = payload.get("recommendation") if isinstance(payload.get("recommendation"), dict) else {}
        rec_ap = (
            payload.get("autogen_preview_recommendation")
            if isinstance(payload.get("autogen_preview_recommendation"), dict)
            else {}
        )
        cols[0].metric("decision", str(rec.get("decision") or "N/A"))
        cols[1].metric("status", str(rec.get("status") or "N/A"))
        cols[2].metric("generated_at(UTC)", str(payload.get("generated_at") or "N/A"))

        if rec.get("reason"):
            st.write(f"reason: `{rec.get('reason')}`")

        if rec_ap:
            st.caption(
                "AutoGen preview（shadow lane）: "
                f"decision={rec_ap.get('decision')}, status={rec_ap.get('status')}, reason={rec_ap.get('reason')}"
            )

        inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
        pg = inputs.get("profitability_gate") if isinstance(inputs.get("profitability_gate"), dict) else {}
        if pg:
            st.caption(
                "profitability_gate（只读阈值快照）: "
                f"min_weeks={pg.get('min_weeks')}, horizons={pg.get('horizons')}, epsilon_ret={pg.get('epsilon_ret')}"
            )
        pg_obj = payload.get("profitability_gate") if isinstance(payload.get("profitability_gate"), dict) else {}
        if pg_obj:
            pg_inputs = pg_obj.get("inputs") if isinstance(pg_obj.get("inputs"), dict) else {}
            st.caption(
                "profitability_gate（只读结果）: "
                f"status={pg_obj.get('status')}, reason={pg_obj.get('reason')}, "
                f"history_total={pg_inputs.get('history_reports_total')}, "
                f"unique_window_ends={pg_inputs.get('history_reports_unique_window_ends')}"
            )
        if "trader_evidence_complete" in inputs:
            missing = inputs.get("trader_evidence_missing_traders")
            st.caption(
                "trader_evidence（只读完整性）: "
                f"complete={inputs.get('trader_evidence_complete')}, missing={missing}"
            )

        _render_execution_sanity_summary(payload)

        st.subheader("Paper lane 自动演进/AutoGen 晋升回执（只读）")
        pae = _read_json(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
        pap = _read_json(Path("runtime_data") / "paper_active" / "paper_autogen_promotion_last.json") or {}
        pov = _read_json(Path("runtime_data") / "paper_active" / "trader_model_overrides.json") or {}
        c5, c6, c7 = st.columns(3)
        with c5:
            st.metric("paper_auto_evolution", str(pae.get("status") or "N/A"))
            if pae.get("window_end"):
                st.caption(f"window_end: `{pae.get('window_end')}`")
        with c6:
            st.metric("paper_autogen_promotion", str(pap.get("decision") or "N/A"))
            if pap.get("reason"):
                st.caption(f"reason: `{pap.get('reason')}`")
        with c7:
            enabled = bool(pov.get("enabled")) if isinstance(pov, dict) else False
            st.metric("paper overrides", "启用" if enabled else "未启用")
            if enabled:
                ov = pov.get("overrides") if isinstance(pov.get("overrides"), dict) else {}
                if ov:
                    st.caption("trader覆盖: " + "、".join(sorted([str(k) for k in ov.keys()])))

        with st.expander("查看 paper 回执/覆盖全文（facts-only）", expanded=False):
            st.write(
                {
                    "paper_auto_evolution_last": str(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json"),
                    "paper_autogen_promotion_last": str(Path("runtime_data") / "paper_active" / "paper_autogen_promotion_last.json"),
                    "trader_model_overrides": str(Path("runtime_data") / "paper_active" / "trader_model_overrides.json"),
                }
            )
            if pae:
                st.json(pae)
            if pap:
                st.json(pap)
            if pov:
                st.json(pov)

        st.subheader("证据正文(只读)")
        st.json(payload)

        st.subheader("人工确认(ack)")
        st.caption("说明：ack 只记录“人已审核/已知悉”，不会触发任何自动切换/晋升。")

        c1, c2 = st.columns(2)
        with c1:
            acked = bool(is_acknowledged(item_id=item_id))
            st.write(f"主线晋升证据 item_id: `{item_id}`")
            st.caption("已确认" if acked else "未确认")
            note = st.text_input("备注(可选)-主线", value="", key="ack_note_promotion_main")
            if st.button("标记主线为已审核", type="primary", use_container_width=True, key="ack_btn_promotion_main"):
                ok = acknowledge(item_id=item_id, note=note)
                if ok:
                    st.success("已记录主线审核确认。")
                else:
                    st.error("写入审核确认失败(请检查 runtime_data 是否可写)。")

        with c2:
            rec_ap = (
                payload.get("autogen_preview_recommendation")
                if isinstance(payload.get("autogen_preview_recommendation"), dict)
                else {}
            )
            # 仅当存在 autogen preview recommendation 时提供独立 ack（避免“无法 ack”的脑裂）。
            if rec_ap:
                acked_ap = bool(is_acknowledged(item_id=item_id_ap))
                st.write(f"AutoGen preview item_id: `{item_id_ap}`")
                st.caption("已确认" if acked_ap else "未确认")
                note_ap = st.text_input("备注(可选)-AutoGen preview", value="", key="ack_note_promotion_ap")
                if st.button(
                    "标记 AutoGen preview 为已审核",
                    type="primary",
                    use_container_width=True,
                    key="ack_btn_promotion_ap",
                ):
                    ok = acknowledge(item_id=item_id_ap, note=note_ap)
                    if ok:
                        st.success("已记录 AutoGen preview 审核确认。")
                    else:
                        st.error("写入审核确认失败(请检查 runtime_data 是否可写)。")
            else:
                st.info("本次证据不包含 AutoGen preview recommendation。")

        # Paper lane: TradingPolicy 自动进化需要独立 ack（强流程）。
        st.divider()
        st.subheader("Paper 自动进化（TradingPolicy）审核")
        pae = _read_json(PAPER_AUTO_EVOLUTION_LAST)
        if isinstance(pae, dict) and pae:
            status_pae = str(pae.get("status") or "").strip().lower() or "unknown"
            decision_pae = pae.get("decision") if isinstance(pae.get("decision"), dict) else {}
            window_end = str(pae.get("window_end") or "").strip()
            if status_pae == "pending_review" and str(decision_pae.get("reason") or "") == "awaiting_manual_ack":
                pae_item_id = paper_auto_evolution_item_id(window_end=window_end)
                acked_pae = bool(is_acknowledged(item_id=pae_item_id))
                st.write(f"item_id: `{pae_item_id}`")
                st.caption("已确认" if acked_pae else "未确认")
                st.caption(f"事实文件: `{PAPER_AUTO_EVOLUTION_LAST.as_posix()}`")
                note_pae = st.text_input("备注(可选)-Paper 自动进化", value="", key="ack_note_paper_auto_evolution")
                if st.button(
                    "标记 Paper 自动进化为已审核",
                    type="primary",
                    use_container_width=True,
                    key="ack_btn_paper_auto_evolution",
                ):
                    ok = acknowledge(item_id=pae_item_id, note=note_pae)
                    if ok:
                        st.success("已记录 Paper 自动进化审核确认。")
                    else:
                        st.error("写入审核确认失败(请检查 runtime_data 是否可写)。")
            else:
                st.info("当前没有待审核的 Paper 自动进化建议（或尚未生成）。")
        else:
            st.info("尚未生成 Paper 自动进化回执。")

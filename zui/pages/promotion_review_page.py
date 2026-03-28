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

from zservices.trading.promotion_evidence_service import OUT_LAST, describe_execution_sanity_scope_caption, humanize_rejection_reason_category
from zservices.governance.manual_review_item_ids import (
    paper_auto_evolution_item_id,
    promotion_evidence_item_id,
    stock_selector_auto_promotion_item_id,
)
from zui.base import ZBasePage
from zui.services.manual_review_data_service import acknowledge, format_ack_status_caption, get_ack_info, is_acknowledged

PAPER_AUTO_EVOLUTION_LAST = Path("runtime_data/paper_active/paper_auto_evolution_last.json")
STOCK_SELECTOR_AUTO_PROMOTION_LAST = Path("runtime_data/stock_selector_auto_promotion_last.json")
TRADING_PLAN_OFFLINE_EVAL_LAST = Path("runtime_data/trading_plan_offline_eval_last.json")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        obj = json.loads(raw) if raw.strip() else None
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_team_seat_feedback_review() -> dict[str, Any] | None:
    payload = _read_json(TRADING_PLAN_OFFLINE_EVAL_LAST)
    if not isinstance(payload, dict) or not payload:
        return None
    try:
        from zui.pages.system_overview_page import _extract_team_seat_readout_from_offline_eval
    except Exception:
        return None
    out = _extract_team_seat_readout_from_offline_eval(payload)
    return dict(out) if isinstance(out, dict) and out else None


def _fmt_float(x: Any) -> str:
    try:
        if x is None:
            return "N/A"
        return f"{float(x):.4f}"
    except Exception:
        return "N/A"


def _render_stock_selector_auto_promotion_notice(payload: dict[str, Any] | None) -> None:
    st.subheader("LGBM 自动晋级通知（已生效）")
    if not isinstance(payload, dict) or not payload:
        st.info("尚未生成 LGBM 自动晋级通知。")
        st.caption(f"期望路径: `{STOCK_SELECTOR_AUTO_PROMOTION_LAST.as_posix()}`")
        return

    decision = payload.get("decision") if isinstance(payload.get("decision"), dict) else {}
    current_after = payload.get("current_after") if isinstance(payload.get("current_after"), dict) else {}
    gate = payload.get("gate") if isinstance(payload.get("gate"), dict) else {}
    recent_window = payload.get("recent_window") if isinstance(payload.get("recent_window"), dict) else {}
    version_change = payload.get("version_change") if isinstance(payload.get("version_change"), dict) else {}
    notice = payload.get("notice") if isinstance(payload.get("notice"), dict) else {}
    cleanup = payload.get("artifact_cleanup") if isinstance(payload.get("artifact_cleanup"), dict) else {}

    cols = st.columns(4)
    cols[0].metric("status", str(payload.get("status") or "N/A"))
    cols[1].metric("auto_adopted", str(bool(decision.get("auto_adopted"))))
    cols[2].metric("version_after", str(decision.get("version_id_after") or current_after.get("version_id") or "N/A"))
    cols[3].metric("recent_8w_days", str(recent_window.get("history_days_found") or 0))

    if notice.get("summary"):
        st.caption(str(notice.get("summary") or ""))
    changed_fields = version_change.get("changed_fields") if isinstance(version_change.get("changed_fields"), list) else []
    if changed_fields:
        st.write("- 版本变化：" + "、".join([str(x) for x in changed_fields if str(x).strip()]))
    st.write(
        "- 结构门禁："
        f"required={len(gate.get('required_traders') or [])}，"
        f"success={len(gate.get('successful_traders') or [])}，"
        f"missing={len(gate.get('missing_traders') or [])}"
    )
    if recent_window:
        st.caption(
            "最近 8 周上下文："
            f"status={recent_window.get('status')}，"
            f"days={recent_window.get('history_days_found')}，"
            f"latest={recent_window.get('latest_history_as_of_date')}"
        )
    if cleanup:
        st.caption(
            "旧模型清理："
            f"status={cleanup.get('status')}，"
            f"deleted={len(cleanup.get('deleted_model_files') or [])}"
        )

    item_id = stock_selector_auto_promotion_item_id(payload)
    acked = bool(is_acknowledged(item_id=item_id))
    ack_info = get_ack_info(item_id=item_id) or {}
    ack_at = str(ack_info.get("ack_at") or "").strip()
    st.write(f"item_id: `{item_id}`")
    st.caption(format_ack_status_caption(acked=acked, ack_at=ack_at))
    note = st.text_input("备注(可选)-LGBM 自动晋级", value="", key="ack_note_stock_selector_auto_promotion")
    if st.button("记录 LGBM 自动晋级通知为已知悉", type="primary", use_container_width=True, key="ack_btn_stock_selector_auto_promotion"):
        ok = acknowledge(item_id=item_id, note=note)
        if ok:
            st.success("已记录 LGBM 自动晋级通知为已知悉。")
        else:
            st.error("写入知悉记录失败(请检查 runtime_data 是否可写)。")

    with st.expander("查看 LGBM 自动晋级通知全文（facts-only）", expanded=False):
        st.json(payload)


def _render_execution_sanity_summary(payload: dict[str, Any]) -> None:
    ex = payload.get("execution_sanity") if isinstance(payload.get("execution_sanity"), dict) else {}
    if not ex:
        return

    st.subheader("执行可交易性/成本（只读摘要）")
    st.caption(describe_execution_sanity_scope_caption())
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
        txt = ", ".join(f"{humanize_rejection_reason_category(str((it or {}).get('key') or ''))}:{int((it or {}).get('count') or 0)}" for it in top_cat if isinstance(it, dict))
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
                top_cat = humanize_rejection_reason_category(str(top_cats[0].get("key") or ""))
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
    c1, c2 = st.columns(2)
    with c1:
        st.metric("avg_gov_minus_cand_ret", _fmt_float(avg_ret))
    with c2:
        st.metric("avg_gov_minus_cand_fitness", _fmt_float(avg_fit))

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
        auto_promotion_payload = _read_json(STOCK_SELECTOR_AUTO_PROMOTION_LAST)
        if payload is None:
            st.info("尚未生成晋升证据。")
            st.caption(f"期望路径: `{Path(OUT_LAST).as_posix()}`")
            _render_stock_selector_auto_promotion_notice(auto_promotion_payload)
            return

        # Contract: keep item_id generation aligned with zservices consumers.
        item_id = promotion_evidence_item_id(payload)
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

        team_review = _load_team_seat_feedback_review()
        if isinstance(team_review, dict) and team_review:
            st.subheader("团队席位反馈（只读验收卡片）")
            st.caption("这块用于辅助晋升/切换复核：最近一轮离线评估对应的团队计划里，哪些 trader 当天已受限、原因是什么。")
            rows = team_review.get("trader_feedback_rows") if isinstance(team_review.get("trader_feedback_rows"), list) else []
            if rows:
                st.dataframe(
                    pd.DataFrame([
                        {
                            "trader": str(r.get("trader") or ""),
                            "今日状态": str(r.get("status") or ""),
                            "限制原因": str(r.get("constraints") or ""),
                            "可动现金": str(r.get("deployable_cash") or ""),
                            "表现证据": str(r.get("performance") or ""),
                        }
                        for r in rows
                        if isinstance(r, dict)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            action_rows = team_review.get("seat_state_action_rows") if isinstance(team_review.get("seat_state_action_rows"), list) else []
            if action_rows:
                st.caption("这块补充回答：今天少买/不买，到底是 trader 自己过滤，还是席位预算/冻结在起作用。")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "trader": str(r.get("trader") or ""),
                            "今日动作结论": str(r.get("headline") or ""),
                            "动作摘要": str(r.get("summary_line") or ""),
                            "非买入主因": str(r.get("note") or ""),
                        }
                        for r in action_rows
                        if isinstance(r, dict)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            seat_state_rows = team_review.get("seat_state_snapshot_rows") if isinstance(team_review.get("seat_state_snapshot_rows"), list) else []
            if seat_state_rows:
                st.caption("这块补充回答：团队批准后，每个席位今天理论上还能动多少、已占用多少资本。")
                st.dataframe(
                    pd.DataFrame([
                        {
                            "trader": str(r.get("trader") or ""),
                            "今日状态": str(r.get("status") or ""),
                            "今日可批新增": str(r.get("approved_buying_power") or ""),
                            "可动现金": str(r.get("deployable_cash") or ""),
                            "已占用资本": str(r.get("committed_capital") or ""),
                            "持仓摘要": str(r.get("positions") or ""),
                        }
                        for r in seat_state_rows
                        if isinstance(r, dict)
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
            seat_state_action_rows = team_review.get("seat_state_action_rows") if isinstance(team_review.get("seat_state_action_rows"), list) else []
            if seat_state_action_rows:
                st.write("- Trader 席位动作：" + "；".join([
                    f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                    + (f"（{str(r.get('summary_line') or '').strip()}）" if str(r.get('summary_line') or '').strip() else "")
                    for r in seat_state_action_rows[:3]
                    if isinstance(r, dict)
                ]))
            held_add_summary_line = str(team_review.get("held_add_summary_line") or "").strip()
            if held_add_summary_line:
                st.write("- 加仓动作摘要：" + held_add_summary_line)
            phase25_readout = team_review.get("phase25_verify_readout") if isinstance(team_review.get("phase25_verify_readout"), dict) else {}
            if phase25_readout:
                st.write("- 学习/赚钱验收：" + str(phase25_readout.get("headline") or ""))
                phase25_summary_line = str(phase25_readout.get("summary_line") or "").strip()
                if phase25_summary_line:
                    st.caption("验收摘要：" + phase25_summary_line)
                phase25_rows = phase25_readout.get("rows") if isinstance(phase25_readout.get("rows"), list) else []
                if phase25_rows:
                    st.write("- Trader 赚钱验证：" + "；".join([
                        f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}"
                        for r in phase25_rows[:3]
                        if isinstance(r, dict) and str(r.get('headline') or '').strip()
                    ]))
            evidence_status_line = str(team_review.get("evidence_status_line") or "").strip()
            if evidence_status_line:
                st.caption("证据来源：" + evidence_status_line)
            order_policy_scope_summary = team_review.get("order_policy_scope_summary") if isinstance(team_review.get("order_policy_scope_summary"), dict) else {}
            if order_policy_scope_summary:
                st.caption("这块补充回答：今天下单到底主要是 trader 自主，还是被全局护栏/覆盖改过。")
                bits = [
                    f"seat={int(order_policy_scope_summary.get('seat_count') or 0)}",
                    f"global={int(order_policy_scope_summary.get('global_count') or 0)}",
                ]
                if int(order_policy_scope_summary.get('missing_count') or 0) > 0:
                    bits.append(f"未标作用域={int(order_policy_scope_summary.get('missing_count') or 0)}")
                st.write("- 订单动作归因：" + "；".join(bits))
                override_summary_line = str(order_policy_scope_summary.get("override_reason_summary_line") or "").strip()
                if not override_summary_line:
                    override_counts_human = order_policy_scope_summary.get("override_reason_counts_human") if isinstance(order_policy_scope_summary.get("override_reason_counts_human"), dict) else {}
                    override_counts = override_counts_human if override_counts_human else (order_policy_scope_summary.get("override_reason_counts") if isinstance(order_policy_scope_summary.get("override_reason_counts"), dict) else {})
                    if override_counts:
                        ordered = sorted(override_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0] or "")))
                        override_summary_line = "；".join([f"{str(k)}={int(v or 0)}" for k, v in ordered[:3]])
                if override_summary_line:
                    st.caption("全局覆盖主因：" + override_summary_line)
            explicit_sell_summary = team_review.get("explicit_sell_summary") if isinstance(team_review.get("explicit_sell_summary"), dict) else {}
            if explicit_sell_summary:
                st.caption("这块补充回答：最近一轮团队计划里，显式清仓有没有真正落成卖单。")
                bits = [
                    f"显式卖出 {int(explicit_sell_summary.get('sell_signal_count') or 0)} 条",
                    f"已落卖单 {int(explicit_sell_summary.get('sell_order_count') or 0)} 条",
                ]
                missing_count = int(explicit_sell_summary.get('missing_sell_order_count') or 0)
                if missing_count > 0:
                    bits.append(f"未落卖单 {missing_count} 条")
                bypass_count = int(explicit_sell_summary.get('explicit_sell_bypass_count') or 0)
                if bypass_count > 0:
                    bits.append(f"直通清仓 {bypass_count} 条")
                st.write("- 卖出执行证据：" + "；".join(bits))
                reason_human = str(explicit_sell_summary.get('execution_reason_human') or '').strip()
                reason_code = str(explicit_sell_summary.get('execution_reason_code') or '').strip()
                if reason_human:
                    st.caption("卖出执行摘要：" + reason_human)
                elif reason_code:
                    st.caption("卖出执行摘要：" + reason_code)
            reduce_summary = team_review.get("reduce_summary") if isinstance(team_review.get("reduce_summary"), dict) else {}
            if reduce_summary:
                st.caption("这块补充回答：最近一轮团队计划里，减仓建议有没有真正落成卖单。")
                bits = [
                    f"减仓信号 {int(reduce_summary.get('reduce_signal_count') or 0)} 条",
                    f"已落减仓卖单 {int(reduce_summary.get('reduce_order_count') or 0)} 条",
                ]
                missing_count = int(reduce_summary.get('missing_reduce_order_count') or 0)
                if missing_count > 0:
                    bits.append(f"未落减仓卖单 {missing_count} 条")
                preview_rows = reduce_summary.get('target_positions_preview') if isinstance(reduce_summary.get('target_positions_preview'), list) else []
                preview_bits = []
                for row in preview_rows[:2]:
                    if not isinstance(row, dict):
                        continue
                    symbol = str(row.get('symbol') or '').strip()
                    try:
                        target_position = float(row.get('target_position') or 0.0)
                    except Exception:
                        continue
                    if symbol:
                        preview_bits.append(f"{symbol}→{target_position * 100:.1f}%")
                if preview_bits:
                    bits.append("目标=" + ", ".join(preview_bits))
                st.write("- 减仓执行证据：" + "；".join(bits))
                reason_human = str(reduce_summary.get('execution_reason_human') or '').strip()
                reason_code = str(reduce_summary.get('execution_reason_code') or '').strip()
                if reason_human:
                    st.caption("减仓执行摘要：" + reason_human)
                elif reason_code:
                    st.caption("减仓执行摘要：" + reason_code)
            learned_fields_verify_readout = team_review.get("learned_fields_verify_readout") if isinstance(team_review.get("learned_fields_verify_readout"), dict) else {}
            if learned_fields_verify_readout:
                st.caption("这块补充回答：卖出影子快照没出现 sell 时，是否只是 snapshot 口径偏保守。")
                headline = str(learned_fields_verify_readout.get("headline") or "").strip()
                if headline:
                    st.write("- 学习层卖出验收：" + headline)
                summary_line = str(learned_fields_verify_readout.get("summary_line") or "").strip()
                if summary_line:
                    st.caption("学习层验收摘要：" + summary_line)
                note = str(learned_fields_verify_readout.get("note") or "").strip()
                if note:
                    st.caption("学习层边界提示：" + note)
            seat_state_summary_line = str(team_review.get("seat_state_snapshot_summary_line") or "").strip()
            if seat_state_summary_line:
                st.caption("批准后席位状态口径：" + seat_state_summary_line)
            if team_review.get("window_end"):
                st.caption(f"window_end: `{team_review.get('window_end')}`")

        st.subheader("Paper lane 自动演进回执（只读）")
        pae = _read_json(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json") or {}
        c5 = st.columns(1)[0]
        with c5:
            st.metric("paper_auto_evolution", str(pae.get("status") or "N/A"))
            if pae.get("window_end"):
                st.caption(f"window_end: `{pae.get('window_end')}`")

        with st.expander("查看 paper 回执全文（facts-only）", expanded=False):
            st.write(
                {
                    "paper_auto_evolution_last": str(Path("runtime_data") / "paper_active" / "paper_auto_evolution_last.json"),
                }
            )
            if pae:
                st.json(pae)

        st.subheader("证据正文(只读)")
        st.json(payload)

        st.subheader("人工确认(ack)")
        st.caption("说明：ack 只记录“人已审核/已知悉”，不会触发任何自动切换/晋升。")

        c1, c2 = st.columns(2)
        with c1:
            acked = bool(is_acknowledged(item_id=item_id))
            ack_info = get_ack_info(item_id=item_id) or {}
            ack_at = str(ack_info.get("ack_at") or "").strip()
            st.write(f"主线晋升证据 item_id: `{item_id}`")
            st.caption(format_ack_status_caption(acked=acked, ack_at=ack_at))
            note = st.text_input("备注(可选)-主线", value="", key="ack_note_promotion_main")
            if st.button("记录主线为已审核", type="primary", use_container_width=True, key="ack_btn_promotion_main"):
                ok = acknowledge(item_id=item_id, note=note)
                if ok:
                    st.success("已记录主线审核确认。")
                else:
                    st.error("写入审核确认失败(请检查 runtime_data 是否可写)。")

        with c2:
            st.info("本次仅保留主线晋升证据审核。")

        st.divider()
        _render_stock_selector_auto_promotion_notice(auto_promotion_payload)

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
                ack_info_pae = get_ack_info(item_id=pae_item_id) or {}
                ack_at_pae = str(ack_info_pae.get("ack_at") or "").strip()
                st.write(f"item_id: `{pae_item_id}`")
                st.caption(format_ack_status_caption(acked=acked_pae, ack_at=ack_at_pae))
                st.caption(f"事实文件: `{PAPER_AUTO_EVOLUTION_LAST.as_posix()}`")
                note_pae = st.text_input("备注(可选)-Paper 自动进化", value="", key="ack_note_paper_auto_evolution")
                if st.button(
                    "记录 Paper 自动进化为已审核",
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

"""
文件路径：zui/pages/system_overview_team_seat_readout_helpers.py
文件名：system_overview_team_seat_readout_helpers.py
文件职责：承接系统概览页从 offline_eval 提取团队席位管理摘要的只读辅助逻辑，避免主页面文件继续膨胀。
"""

from __future__ import annotations

from typing import Any


def _normalize_system_overview_action_headline(text: object) -> str:
    out = str(text or "").strip()
    if not out:
        return ""
    return out.replace("已出现持仓后谨慎加仓", "已出现已持仓后保守加仓")


def _normalize_system_overview_action_summary_text(text: object) -> str:
    out = str(text or "").strip()
    if not out:
        return ""
    return (
        out.replace("持仓谨慎加仓=1", "持仓保守加仓=1")
        .replace("持仓原因=保守加仓1次", "held原因=保守加仓1次")
        .replace("样例=", "结构化样例=")
    )


def _normalize_system_overview_comparison_summary_line(text: object) -> str:
    out = str(text or "").strip()
    if not out:
        return ""
    return out.replace("4个席位持仓动作对比：", "4席位 held 对比：")


def _normalize_system_overview_held_add_summary_line(text: object) -> str:
    out = str(text or "").strip()
    if not out:
        return ""
    return out.replace("本轮已观察到持仓后谨慎加仓：", "本轮已观察到持仓后保守加仓：")


def _normalize_system_overview_seat_snapshot_summary_line(text: object) -> str:
    out = str(text or "").strip()
    if not out:
        return ""
    return (
        out.replace("计划日=", "as_of=")
        .replace("；席位数=", "；seat_count=")
        .replace("；预算版本=", "；budget=")
    )


def extract_team_seat_readout_from_offline_eval(tp_eval: dict[str, Any] | None) -> dict[str, Any] | None:
    """从 offline-eval 报告中提取团队席位管理的人话摘要（只读）。"""
    payload = tp_eval if isinstance(tp_eval, dict) else {}
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    plan_diag = (
        inputs.get("plan_diagnostics_window_end")
        if isinstance(inputs.get("plan_diagnostics_window_end"), dict)
        else {}
    )
    by_trader = plan_diag.get("by_trader") if isinstance(plan_diag.get("by_trader"), dict) else {}
    default_node = by_trader.get("default") if isinstance(by_trader.get("default"), dict) else {}
    diagnostics = default_node.get("diagnostics") if isinstance(default_node.get("diagnostics"), dict) else {}
    if not diagnostics:
        return None

    try:
        from zui.pages.trading_plan_page import (
            _build_learned_fields_verify_readout,
            _build_phase25_verify_readout,
            _build_seat_state_snapshot_readout,
            _build_team_seat_risk_readout,
            _build_team_trader_held_add_summary_line,
            _build_team_trader_held_reasoning_alert_summary_line,
            _build_team_trader_held_reasoning_comparison_rows,
            _build_team_trader_held_reasoning_comparison_summary_line,
            _build_team_trader_seat_state_action_evidence_rows,
            _build_team_trader_seat_state_action_rows,
            _build_trader_team_seat_feedback_rows,
            _humanize_explicit_sell_execution_reason,
            _humanize_override_reason_counts,
            _humanize_reduce_execution_reason,
        )
    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        return None

    out = _build_team_seat_risk_readout(diagnostics)
    if not isinstance(out, dict) or not out:
        return None
    out = dict(out)
    explicit_sell_summary = (
        diagnostics.get("explicit_sell_summary")
        if isinstance(diagnostics.get("explicit_sell_summary"), dict)
        else {}
    )
    if explicit_sell_summary:
        explicit_sell_summary = dict(explicit_sell_summary)
        if not str(explicit_sell_summary.get("execution_reason_human") or "").strip():
            explicit_sell_summary["execution_reason_human"] = _humanize_explicit_sell_execution_reason(
                reason_code=str(explicit_sell_summary.get("execution_reason_code") or ""),
                missing_sell_order_count=int(explicit_sell_summary.get("missing_sell_order_count") or 0),
                explicit_sell_bypass_count=int(explicit_sell_summary.get("explicit_sell_bypass_count") or 0),
            )
        out["explicit_sell_summary"] = dict(explicit_sell_summary)
    reduce_summary = (
        diagnostics.get("reduce_summary") if isinstance(diagnostics.get("reduce_summary"), dict) else {}
    )
    if reduce_summary:
        reduce_summary = dict(reduce_summary)
        if not str(reduce_summary.get("execution_reason_human") or "").strip():
            reduce_summary["execution_reason_human"] = _humanize_reduce_execution_reason(
                reason_code=str(reduce_summary.get("execution_reason_code") or ""),
                missing_reduce_order_count=int(reduce_summary.get("missing_reduce_order_count") or 0),
            )
        out["reduce_summary"] = dict(reduce_summary)
    out["window_end"] = payload.get("window_end")
    out["generated_at"] = payload.get("generated_at")
    trader_feedback_rows = _build_trader_team_seat_feedback_rows(diagnostics)
    order_policy_scope_summary = (
        diagnostics.get("order_policy_scope_summary")
        if isinstance(diagnostics.get("order_policy_scope_summary"), dict)
        else {}
    )
    if order_policy_scope_summary:
        order_policy_scope_summary = dict(order_policy_scope_summary)
        if not isinstance(order_policy_scope_summary.get("override_reason_counts_human"), dict) or not str(
            order_policy_scope_summary.get("override_reason_summary_line") or ""
        ).strip():
            human_counts, summary_line = _humanize_override_reason_counts(
                order_policy_scope_summary.get("override_reason_counts")
            )
            if human_counts:
                order_policy_scope_summary["override_reason_counts_human"] = dict(human_counts)
            if summary_line:
                order_policy_scope_summary["override_reason_summary_line"] = summary_line
        out["order_policy_scope_summary"] = dict(order_policy_scope_summary)
    trader_evidence_window_end = (
        inputs.get("trader_evidence_window_end")
        if isinstance(inputs.get("trader_evidence_window_end"), dict)
        else {}
    )
    default_evidence = (
        trader_evidence_window_end.get("default")
        if isinstance(trader_evidence_window_end.get("default"), dict)
        else {}
    )
    seat_state_readout = _build_seat_state_snapshot_readout(default_evidence)
    if isinstance(seat_state_readout, dict) and seat_state_readout:
        if not trader_feedback_rows:
            trader_feedback_rows = list(seat_state_readout.get("rows") or [])
        out["trader_feedback_rows"] = trader_feedback_rows
        out["seat_state_snapshot_rows"] = list(seat_state_readout.get("rows") or [])
        out["seat_state_snapshot_summary_line"] = _normalize_system_overview_seat_snapshot_summary_line(
            seat_state_readout.get("summary_line")
        )
    elif trader_feedback_rows:
        out["trader_feedback_rows"] = trader_feedback_rows
    seat_state_action_rows = _build_team_trader_seat_state_action_rows(by_trader)
    if seat_state_action_rows:
        normalized_action_rows: list[dict[str, Any]] = []
        for row in seat_state_action_rows:
            if not isinstance(row, dict):
                continue
            normalized = dict(row)
            normalized["headline"] = _normalize_system_overview_action_headline(
                normalized.get("headline")
            )
            normalized["summary_line"] = _normalize_system_overview_action_summary_text(
                normalized.get("summary_line")
            )
            normalized["note"] = _normalize_system_overview_action_summary_text(normalized.get("note"))
            normalized_action_rows.append(normalized)
        seat_state_action_rows = normalized_action_rows
        out["seat_state_action_rows"] = list(seat_state_action_rows)
        action_evidence_rows = _build_team_trader_seat_state_action_evidence_rows(seat_state_action_rows)
        if action_evidence_rows:
            out["seat_state_action_evidence_rows"] = list(action_evidence_rows)
        comparison_rows = _build_team_trader_held_reasoning_comparison_rows(seat_state_action_rows)
        if comparison_rows:
            normalized_comparison_rows: list[dict[str, Any]] = []
            for row in comparison_rows:
                if not isinstance(row, dict):
                    continue
                normalized = dict(row)
                normalized["动作摘要"] = _normalize_system_overview_action_headline(
                    normalized.get("动作摘要")
                )
                normalized_comparison_rows.append(normalized)
            comparison_rows = normalized_comparison_rows
            out["seat_state_action_comparison_rows"] = list(comparison_rows)
            comparison_summary_line = _build_team_trader_held_reasoning_comparison_summary_line(comparison_rows)
            if comparison_summary_line:
                out["seat_state_action_comparison_summary_line"] = (
                    _normalize_system_overview_comparison_summary_line(comparison_summary_line)
                )
            alert_summary_line = _build_team_trader_held_reasoning_alert_summary_line(comparison_rows)
            if alert_summary_line:
                out["seat_state_action_alert_summary_line"] = alert_summary_line
        held_add_summary_line = _build_team_trader_held_add_summary_line(seat_state_action_rows)
        if held_add_summary_line:
            out["held_add_summary_line"] = _normalize_system_overview_held_add_summary_line(
                held_add_summary_line
            )
    learned_fields_verify_readout = _build_learned_fields_verify_readout(diagnostics)
    if isinstance(learned_fields_verify_readout, dict) and learned_fields_verify_readout:
        out["learned_fields_verify_readout"] = dict(learned_fields_verify_readout)
    phase25_verify_readout = _build_phase25_verify_readout(diagnostics)
    if isinstance(phase25_verify_readout, dict) and phase25_verify_readout:
        out["phase25_verify_readout"] = dict(phase25_verify_readout)
    return out

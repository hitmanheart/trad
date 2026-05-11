"""
文件路径：zservices/preflight/formal_evidence_summary_team_gate.py
文件名：formal_evidence_summary_team_gate.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 team_gate 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


_SOURCE = r'''\
\
def _build_position_sizing_posterior_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    diagnostics = raw.get("diagnostics") if isinstance(raw.get("diagnostics"), dict) else {}
    governed = raw.get("governed") if isinstance(raw.get("governed"), dict) else {}
    trader_credibility = (
        governed.get("trader_credibility_summary")
        if isinstance(governed.get("trader_credibility_summary"), dict)
        else {}
    )
    regime_credibility = (
        governed.get("regime_conditional_credibility")
        if isinstance(governed.get("regime_conditional_credibility"), dict)
        else {}
    )
    rebalance_thresholds = (
        governed.get("rebalance_evidence_thresholds")
        if isinstance(governed.get("rebalance_evidence_thresholds"), dict)
        else {}
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "window_end_latest": str(governed.get("window_end_latest") or ""),
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "reason": str(diagnostics.get("reason") or ""),
        "evidence_mix": str(diagnostics.get("evidence_mix") or ""),
        "windows_used": int(diagnostics.get("windows_used") or 0),
        "traders_ready_count": int(diagnostics.get("traders_ready_count") or 0),
        "min_windows_per_trader": (
            int(trader_credibility.get("min_windows_per_trader") or 0)
            if isinstance(trader_credibility, dict)
            else 0
        ),
        "insufficient_windows_sample": [
            str(item or "")
            for item in ((governed.get("diagnostics") or {}).get("insufficient_windows") or [])[:8]
            if str(item or "")
        ]
        if isinstance(governed.get("diagnostics"), dict)
        else [],
        "trader_credibility_summary": trader_credibility,
        "regime_conditional_credibility": {
            "status": str(regime_credibility.get("status") or ""),
            "regime_count": len(regime_credibility.get("by_regime") or {})
            if isinstance(regime_credibility.get("by_regime"), dict)
            else 0,
            "policy": str(regime_credibility.get("policy") or ""),
        },
        "rebalance_evidence_thresholds": {
            "status": str(rebalance_thresholds.get("status") or ""),
            "threshold_source": str(rebalance_thresholds.get("threshold_source") or ""),
            "policy": str(rebalance_thresholds.get("policy") or ""),
        },
    }


def _build_team_gate_context_compact(policy_raw: Any, seat_budget_raw: Any) -> dict[str, Any] | None:
    if not isinstance(policy_raw, dict) and not isinstance(seat_budget_raw, dict):
        return None
    policy = policy_raw if isinstance(policy_raw, dict) else {}
    seat_budget = seat_budget_raw if isinstance(seat_budget_raw, dict) else {}
    policy_quality = policy.get("quality") if isinstance(policy.get("quality"), dict) else {}
    latest_env = policy.get("market_env_latest") if isinstance(policy.get("market_env_latest"), dict) else {}
    by_environment = (
        (policy.get("policy") or {}).get("by_environment")
        if isinstance(policy.get("policy"), dict)
        else {}
    )
    seats = seat_budget.get("seats") if isinstance(seat_budget.get("seats"), dict) else {}
    performance_evidence = (
        seat_budget.get("performance_evidence")
        if isinstance(seat_budget.get("performance_evidence"), dict)
        else {}
    )
    evidence_sources = (
        seat_budget.get("evidence_source_summary")
        if isinstance(seat_budget.get("evidence_source_summary"), dict)
        else {}
    )
    risk_hard_limits_summary = (
        evidence_sources.get("risk_hard_limits")
        if isinstance(evidence_sources.get("risk_hard_limits"), dict)
        else {}
    )
    change_reasons = (
        seat_budget.get("change_reason_summary")
        if isinstance(seat_budget.get("change_reason_summary"), dict)
        else {}
    )
    return {
        "generated_at": str(policy.get("generated_at") or seat_budget.get("generated_at") or ""),
        "policy_status": str(policy.get("status") or ""),
        "window_end_latest": str(policy.get("window_end_latest") or ""),
        "policy_quality_status": str(policy_quality.get("status") or ""),
        "policy_quality_source_type": str(policy_quality.get("source_type") or ""),
        "policy_quality_window_end_latest": str(policy_quality.get("window_end_latest") or ""),
        "policy_quality_window_count": int(policy_quality.get("window_count") or 0),
        "policy_quality_sample_count_total": int(policy_quality.get("sample_count_total") or 0),
        "policy_quality_sample_count_by_environment": (
            dict(policy_quality.get("sample_count_by_environment"))
            if isinstance(policy_quality.get("sample_count_by_environment"), dict)
            else {}
        ),
        "policy_quality_sample_count_by_trader": (
            dict(policy_quality.get("sample_count_by_trader"))
            if isinstance(policy_quality.get("sample_count_by_trader"), dict)
            else {}
        ),
        "policy_quality_min_sample_count_by_trader": int(
            policy_quality.get("min_sample_count_by_trader") or 0
        ),
        "policy_quality_all_expected_traders_have_samples": bool(
            policy_quality.get("all_expected_traders_have_samples")
        ),
        "policy_quality_producer_contract": str(policy_quality.get("producer_contract") or ""),
        "environment": str(latest_env.get("environment") or ""),
        "risk_level": str(latest_env.get("risk_level") or ""),
        "model_version": str(latest_env.get("model_version") or ""),
        "policy_environment_count": len(by_environment) if isinstance(by_environment, dict) else 0,
        "policy_trader_types": [
            str(item or "") for item in ((policy.get("inputs") or {}).get("trader_types") or []) if str(item or "")
        ]
        if isinstance(policy.get("inputs"), dict)
        else [],
        "seat_budget_status": str(seat_budget.get("status") or ""),
        "seat_apply_mode_effective": str(seat_budget.get("apply_mode_effective") or ""),
        "seat_reason": str(seat_budget.get("reason") or ""),
        "seat_count": len(seats),
        "frozen_seat_count": int(change_reasons.get("frozen_seat_count") or 0),
        "limited_seat_count": int(change_reasons.get("limited_seat_count") or 0),
        "active_seat_count": int(change_reasons.get("active_seat_count") or 0),
        "performance_evidence_status": str(performance_evidence.get("status") or ""),
        "risk_hard_limits_status": str(risk_hard_limits_summary.get("status") or ""),
        "risk_hard_limits_permission_mode": str(risk_hard_limits_summary.get("permission_mode") or ""),
        "risk_hard_limits_global_risk_blocked": bool(risk_hard_limits_summary.get("global_risk_blocked")),
        "risk_hard_limits_allow_new_buy": bool(risk_hard_limits_summary.get("allow_new_buy")),
        "risk_hard_limits_readable": bool(risk_hard_limits_summary),
    }


def build_team_gate_context_summary(policy_raw: Any, seat_budget_raw: Any) -> dict[str, Any] | None:
    return _build_team_gate_context_compact(policy_raw, seat_budget_raw)
'''


def install_formal_evidence_summary_team_gate(target_globals: dict[str, Any]) -> None:
    """Install mechanically extracted functions into the legacy module namespace."""
    exec(compile(_SOURCE, __file__, "exec"), target_globals)

"""
文件路径：zservices/preflight/formal_evidence_summary_team_gate.py
文件名：formal_evidence_summary_team_gate.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 team_gate 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict


class RegimeConditionalCredibilityCompact(TypedDict):
    status: str
    regime_count: int
    policy: str


class RebalanceEvidenceThresholdsCompact(TypedDict):
    status: str
    threshold_source: str
    policy: str


class PositionSizingPosteriorCompact(TypedDict):
    generated_at: str
    window_end_latest: str
    ready_for_governed_enforce: bool
    reason: str
    evidence_mix: str
    windows_used: int
    traders_ready_count: int
    min_windows_per_trader: int
    insufficient_windows_sample: list[str]
    trader_credibility_summary: dict[str, object]
    regime_conditional_credibility: RegimeConditionalCredibilityCompact
    rebalance_evidence_thresholds: RebalanceEvidenceThresholdsCompact


class TeamGateContextCompact(TypedDict):
    generated_at: str
    policy_status: str
    policy_retired: bool
    window_end_latest: str
    policy_quality_status: str
    policy_quality_source_type: str
    policy_quality_window_end_latest: str
    policy_quality_window_count: int
    policy_quality_sample_count_total: int
    policy_quality_sample_count_by_environment: dict[str, object]
    policy_quality_sample_count_by_trader: dict[str, object]
    policy_quality_min_sample_count_by_trader: int
    policy_quality_all_expected_traders_have_samples: bool
    policy_quality_producer_contract: str
    environment: str
    risk_level: str
    model_version: str
    policy_environment_count: int
    policy_trader_types: list[str]
    seat_budget_status: str
    seat_apply_mode_effective: str
    seat_reason: str
    seat_count: int
    frozen_seat_count: int
    limited_seat_count: int
    active_seat_count: int
    performance_evidence_status: str
    risk_hard_limits_status: str
    risk_hard_limits_permission_mode: str
    risk_hard_limits_global_risk_blocked: bool
    risk_hard_limits_allow_new_buy: bool
    risk_hard_limits_readable: bool


def _as_dict(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _coerce_int(value: object) -> int:
    try:
        if value is None or (isinstance(value, str) and value == ""):
            return 0
        if not isinstance(value, (str, bytes, int, float)):
            return 0
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return 0


def _build_position_sizing_posterior_compact(raw: object) -> PositionSizingPosteriorCompact | None:
    if not isinstance(raw, dict):
        return None
    diagnostics = _as_dict(raw.get("diagnostics"))
    governed = _as_dict(raw.get("governed"))
    trader_credibility = _as_dict(governed.get("trader_credibility_summary"))
    regime_credibility = _as_dict(governed.get("regime_conditional_credibility"))
    rebalance_thresholds = _as_dict(governed.get("rebalance_evidence_thresholds"))
    governed_diagnostics = _as_dict(governed.get("diagnostics"))
    insufficient_windows = _as_list(governed_diagnostics.get("insufficient_windows"))
    regime_by_regime = _as_dict(regime_credibility.get("by_regime"))
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "window_end_latest": str(governed.get("window_end_latest") or ""),
        "ready_for_governed_enforce": bool(diagnostics.get("ready_for_governed_enforce")),
        "reason": str(diagnostics.get("reason") or ""),
        "evidence_mix": str(diagnostics.get("evidence_mix") or ""),
        "windows_used": _coerce_int(diagnostics.get("windows_used")),
        "traders_ready_count": _coerce_int(diagnostics.get("traders_ready_count")),
        "min_windows_per_trader": _coerce_int(trader_credibility.get("min_windows_per_trader")),
        "insufficient_windows_sample": [
            str(item or "")
            for item in insufficient_windows[:8]
            if str(item or "")
        ],
        "trader_credibility_summary": dict(trader_credibility),
        "regime_conditional_credibility": {
            "status": str(regime_credibility.get("status") or ""),
            "regime_count": len(regime_by_regime),
            "policy": str(regime_credibility.get("policy") or ""),
        },
        "rebalance_evidence_thresholds": {
            "status": str(rebalance_thresholds.get("status") or ""),
            "threshold_source": str(rebalance_thresholds.get("threshold_source") or ""),
            "policy": str(rebalance_thresholds.get("policy") or ""),
        },
    }


def _build_team_gate_context_compact(
    policy_raw: object,
    seat_budget_raw: object,
) -> TeamGateContextCompact | None:
    if not isinstance(policy_raw, dict) and not isinstance(seat_budget_raw, dict):
        return None
    policy = _as_dict(policy_raw)
    seat_budget = _as_dict(seat_budget_raw)
    policy_quality = _as_dict(policy.get("quality"))
    latest_env = _as_dict(policy.get("market_env_latest"))
    policy_rules = _as_dict(policy.get("policy"))
    by_environment = _as_dict(policy_rules.get("by_environment"))
    seats = _as_dict(seat_budget.get("seats"))
    performance_evidence = _as_dict(seat_budget.get("performance_evidence"))
    evidence_sources = _as_dict(seat_budget.get("evidence_source_summary"))
    risk_hard_limits_summary = _as_dict(evidence_sources.get("risk_hard_limits"))
    change_reasons = _as_dict(seat_budget.get("change_reason_summary"))
    sample_count_by_environment = _as_dict(policy_quality.get("sample_count_by_environment"))
    sample_count_by_trader = _as_dict(policy_quality.get("sample_count_by_trader"))
    policy_inputs = _as_dict(policy.get("inputs"))
    trader_types = _as_list(policy_inputs.get("trader_types"))
    return {
        "generated_at": str(policy.get("generated_at") or seat_budget.get("generated_at") or ""),
        "policy_status": str(policy.get("status") or "retired"),
        "policy_retired": not isinstance(policy_raw, dict),
        "window_end_latest": str(policy.get("window_end_latest") or ""),
        "policy_quality_status": str(policy_quality.get("status") or "retired"),
        "policy_quality_source_type": str(policy_quality.get("source_type") or ""),
        "policy_quality_window_end_latest": str(policy_quality.get("window_end_latest") or ""),
        "policy_quality_window_count": _coerce_int(policy_quality.get("window_count")),
        "policy_quality_sample_count_total": _coerce_int(policy_quality.get("sample_count_total")),
        "policy_quality_sample_count_by_environment": dict(sample_count_by_environment),
        "policy_quality_sample_count_by_trader": dict(sample_count_by_trader),
        "policy_quality_min_sample_count_by_trader": _coerce_int(policy_quality.get("min_sample_count_by_trader")),
        "policy_quality_all_expected_traders_have_samples": bool(
            policy_quality.get("all_expected_traders_have_samples")
        ),
        "policy_quality_producer_contract": str(policy_quality.get("producer_contract") or ""),
        "environment": str(latest_env.get("environment") or ""),
        "risk_level": str(latest_env.get("risk_level") or ""),
        "model_version": str(latest_env.get("model_version") or ""),
        "policy_environment_count": len(by_environment) if isinstance(by_environment, dict) else 0,
        "policy_trader_types": [
            str(item or "") for item in trader_types if str(item or "")
        ],
        "seat_budget_status": str(seat_budget.get("status") or ""),
        "seat_apply_mode_effective": str(seat_budget.get("apply_mode_effective") or ""),
        "seat_reason": str(seat_budget.get("reason") or ""),
        "seat_count": len(seats),
        "frozen_seat_count": _coerce_int(change_reasons.get("frozen_seat_count")),
        "limited_seat_count": _coerce_int(change_reasons.get("limited_seat_count")),
        "active_seat_count": _coerce_int(change_reasons.get("active_seat_count")),
        "performance_evidence_status": str(performance_evidence.get("status") or ""),
        "risk_hard_limits_status": str(risk_hard_limits_summary.get("status") or ""),
        "risk_hard_limits_permission_mode": str(risk_hard_limits_summary.get("permission_mode") or ""),
        "risk_hard_limits_global_risk_blocked": bool(risk_hard_limits_summary.get("global_risk_blocked")),
        "risk_hard_limits_allow_new_buy": bool(risk_hard_limits_summary.get("allow_new_buy")),
        "risk_hard_limits_readable": bool(risk_hard_limits_summary),
    }


def build_team_gate_context_summary(
    policy_raw: object,
    seat_budget_raw: object,
) -> TeamGateContextCompact | None:
    return _build_team_gate_context_compact(policy_raw, seat_budget_raw)


SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "_as_dict",
    "_as_list",
    "_coerce_int",
    "_build_position_sizing_posterior_compact",
    "_build_team_gate_context_compact",
    "build_team_gate_context_summary",
)

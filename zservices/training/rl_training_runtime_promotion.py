"""
文件路径：zservices/training/rl_training_runtime_promotion.py
文件名：rl_training_runtime_promotion.py
文件职责：
- 承载 `rl_training_runtime.py` 中 compare summary、promotion decision、registry write gate 相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为正式训练入口；
- 不读取、不写入 runtime_data，不改变模型训练、晋级门禁或 registry 落盘语义。
"""

from __future__ import annotations

from datetime import date
from typing import Any

_PERIODIC_SCRATCH_CHALLENGER_LANE = "periodic_scratch_challenger"
_PERIODIC_SCRATCH_CHALLENGER_GATE_VERSION = "periodic_scratch_challenger_v1"
_UNIFIED_CHAMPION_REPLACE_GATE_VERSION = "unified_champion_replace_gate_v1"
_UNIFIED_CHAMPION_REPLACE_GATE_VERSION_STABLE = "unified_champion_replace_gate_v1_stable"
_MODEL_GATE_VERSION_V1 = "rl_model_gate_v1"
_MODEL_GATE_VERSION_V2 = "rl_model_gate_v2"
_BUSINESS_ADVISORY_VERSION_V1 = "rl_business_advisory_v1"
READONLY_PROMOTION_EXCEPTIONS = (TypeError, ValueError, OverflowError, AttributeError, KeyError)


def _safe_float(v: object, default: float) -> float:
    try:
        if v is None:
            return float(default)
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _parse_iso_date(raw: object) -> date | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _resolve_compare_config(meta: dict[str, Any]) -> dict[str, Any]:
    weights_raw = meta.get("compare_score_weights") if isinstance(meta.get("compare_score_weights"), dict) else {}
    weights = {
        "profitability": _safe_float(weights_raw.get("profitability"), 0.35),
        "risk_adjusted_return": _safe_float(weights_raw.get("risk_adjusted_return"), 0.30),
        "max_drawdown": _safe_float(weights_raw.get("max_drawdown"), 0.20),
        "win_rate": _safe_float(weights_raw.get("win_rate"), 0.10),
        "trade_win_rate": _safe_float(weights_raw.get("trade_win_rate"), 0.0),
        "turnover_cost": _safe_float(weights_raw.get("turnover_cost"), 0.05),
    }
    return {
        "weights": weights,
        "min_improvement_threshold": _safe_float(meta.get("min_improvement_threshold"), 0.02),
        "max_drawdown_degrade_tolerance": _safe_float(meta.get("max_drawdown_degrade_tolerance"), 0.02),
        "turnover_cost_degrade_tolerance": _safe_float(meta.get("turnover_cost_degrade_tolerance"), 0.002),
    }


def _build_compare_formula_payload(compare_cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "weighted_score_v1",
        "weights": dict(compare_cfg.get("weights") or {}),
        "win_rate_metric_name": "positive_day_rate",
        "trade_win_rate_metric_name": "trade_win_rate",
        "min_improvement_threshold": float(compare_cfg.get("min_improvement_threshold") or 0.0),
        "max_drawdown_degrade_tolerance": float(compare_cfg.get("max_drawdown_degrade_tolerance") or 0.0),
        "turnover_cost_degrade_tolerance": float(compare_cfg.get("turnover_cost_degrade_tolerance") or 0.0),
    }


def _build_eval_compare_summary(
    *,
    eval_metrics: dict[str, Any],
    quality_passed: bool,
    evidence_gate: dict[str, Any],
) -> dict[str, Any]:
    eval_metrics = eval_metrics if isinstance(eval_metrics, dict) else {}
    cost_diag = eval_metrics.get("cost_diagnostics") if isinstance(eval_metrics.get("cost_diagnostics"), dict) else {}
    action_diag = eval_metrics.get("action_diagnostics") if isinstance(eval_metrics.get("action_diagnostics"), dict) else {}
    fee_ratio = (
        cost_diag.get("estimated_fees_ratio_of_notional")
        if isinstance(cost_diag.get("estimated_fees_ratio_of_notional"), dict)
        else {}
    )
    errors: list[str] = []
    notes: list[str] = []
    turnover_cost_ratio = 0.0
    turnover_cost_ratio_source = "default_zero_missing_cost_diagnostics"
    try:
        fee_ratio_value = fee_ratio.get("realistic_with_min_commission") if isinstance(fee_ratio, dict) else None
        if fee_ratio_value is None:
            executed = cost_diag.get("executed") if isinstance(cost_diag.get("executed"), dict) else {}
            notional_total = executed.get("notional_total") if isinstance(executed, dict) else None
            estimated_fees_abs = (
                cost_diag.get("estimated_fees_abs")
                if isinstance(cost_diag.get("estimated_fees_abs"), dict)
                else {}
            )
            estimated_fees_realistic = (
                estimated_fees_abs.get("realistic_with_min_commission")
                if isinstance(estimated_fees_abs, dict)
                else None
            )
            if (
                isinstance(notional_total, (int, float))
                and float(notional_total) == 0.0
                and isinstance(estimated_fees_realistic, (int, float))
                and float(estimated_fees_realistic) == 0.0
            ):
                turnover_cost_ratio = 0.0
                turnover_cost_ratio_source = "zero_notional_no_trade_cost_diagnostics"
                notes.append("turnover_cost_ratio_zero_for_no_trade_eval")
            else:
                errors.append("turnover_cost_ratio_missing_from_cost_diagnostics")
        else:
            turnover_cost_ratio = float(fee_ratio_value)
            turnover_cost_ratio_source = (
                "cost_diagnostics.estimated_fees_ratio_of_notional.realistic_with_min_commission"
            )
    except READONLY_PROMOTION_EXCEPTIONS as exc:
        errors.append(f"turnover_cost_ratio_parse_failed:{exc}")
    cost_diag_status = str(cost_diag.get("status") or ("missing" if not cost_diag else "ready"))
    cost_diag_errors = [str(x) for x in list(cost_diag.get("errors") or []) if str(x)]
    action_diag_state = (
        action_diag.get("diagnostics_state")
        if isinstance(action_diag.get("diagnostics_state"), dict)
        else {}
    )
    action_diag_status = str(
        action_diag_state.get("status")
        or action_diag.get("status")
        or ("missing" if not action_diag else "ready")
    )
    action_diag_errors = [str(x) for x in list(action_diag.get("errors") or []) if str(x)]
    if cost_diag_status not in {"ready", "not_applicable"}:
        notes.append(f"cost_diagnostics_status={cost_diag_status}")
    if action_diag_status not in {"ready", "not_applicable"}:
        notes.append(f"action_diagnostics_status={action_diag_status}")
    profitability_after_fee = None
    profitability_after_fee_source = "missing"
    try:
        profitability_after_fee_raw = eval_metrics.get("profitability_after_fee")
        if isinstance(profitability_after_fee_raw, (int, float)):
            profitability_after_fee = float(profitability_after_fee_raw)
            profitability_after_fee_source = "eval_metrics.profitability_after_fee"
        else:
            profitability_after_fee_estimate = (
                eval_metrics.get("profitability_after_fee_estimate")
                if isinstance(eval_metrics.get("profitability_after_fee_estimate"), dict)
                else {}
            )
            profitability_after_fee_est = (
                profitability_after_fee_estimate.get("realistic_with_min_commission")
                if isinstance(profitability_after_fee_estimate, dict)
                else None
            )
            if isinstance(profitability_after_fee_est, (int, float)):
                profitability_after_fee = float(profitability_after_fee_est)
                profitability_after_fee_source = (
                    "eval_metrics.profitability_after_fee_estimate.realistic_with_min_commission"
                )
    except READONLY_PROMOTION_EXCEPTIONS as exc:
        errors.append(f"profitability_after_fee_parse_failed:{exc}")
    status = (
        "degraded"
        if (
            errors
            or cost_diag_status not in {"ready", "not_applicable"}
            or action_diag_status not in {"ready", "not_applicable"}
        )
        else "ready"
    )
    return {
        "profitability_mean": float(eval_metrics.get("profitability_mean") or 0.0),
        "profitability_after_fee": (
            float(profitability_after_fee) if isinstance(profitability_after_fee, (int, float)) else None
        ),
        "profitability_after_fee_source": str(profitability_after_fee_source),
        "profit_factor_mean": float(
            eval_metrics.get("profit_factor_mean")
            if eval_metrics.get("profit_factor_mean") is not None
            else (eval_metrics.get("profit_factor") or 0.0)
        ),
        "risk_adjusted_return_mean": float(eval_metrics.get("risk_adjusted_return_mean") or 0.0),
        "max_drawdown_mean": float(eval_metrics.get("max_drawdown_mean") or 0.0),
        "win_rate_mean": float(eval_metrics.get("win_rate_mean") or 0.0),
        "positive_day_rate_mean": float(
            eval_metrics.get("positive_day_rate_mean")
            if eval_metrics.get("positive_day_rate_mean") is not None
            else (eval_metrics.get("win_rate_mean") or 0.0)
        ),
        "trade_win_rate_mean": float(eval_metrics.get("trade_win_rate_mean") or 0.0),
        "turnover_cost_ratio": float(turnover_cost_ratio),
        "turnover_cost_ratio_source": str(turnover_cost_ratio_source),
        "quality_gate_passed": bool(quality_passed),
        "evidence_gate_passed": bool((evidence_gate or {}).get("passed")),
        "status": str(status),
        "errors": list(errors),
        "notes": list(notes),
        "diagnostics_state": {
            "status": str(status),
            "cost_diagnostics": {
                "status": str(cost_diag_status),
                "errors": list(cost_diag_errors),
            },
            "action_diagnostics": {
                "status": str(action_diag_status),
                "errors": list(action_diag_errors),
            },
            "turnover_cost_ratio_source": str(turnover_cost_ratio_source),
        },
    }


def _resolve_compare_profitability_metric(summary: dict[str, Any]) -> tuple[float, str]:
    profitability_after_fee = summary.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), "profitability_after_fee"
    return 0.0, "profitability_after_fee_missing"


def _resolve_compare_score_profitability_metric(summary: dict[str, Any]) -> tuple[float, str]:
    rolling_20d_profitability_after_fee, rolling_20d_source = _resolve_gate_rolling_20d_profitability_after_fee(summary)
    if isinstance(rolling_20d_profitability_after_fee, (int, float)):
        return float(rolling_20d_profitability_after_fee), str(rolling_20d_source)
    return _resolve_compare_profitability_metric(summary)


def _resolve_recent_profitability_metric(summary: dict[str, Any]) -> tuple[float, str]:
    recent_profitability_after_fee = summary.get("recent_profitability_after_fee")
    if isinstance(recent_profitability_after_fee, (int, float)):
        return float(recent_profitability_after_fee), "recent_profitability_after_fee"
    profitability_after_fee = summary.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), "profitability_after_fee"
    return 0.0, "recent_profitability_after_fee_missing"


def _resolve_summary_metric(
    summary: dict[str, Any],
    *,
    metric_key: str,
    default: float = 0.0,
) -> tuple[float, str]:
    value = summary.get(metric_key)
    if isinstance(value, (int, float)):
        return float(value), f"summary.{metric_key}"
    return float(default), f"summary_missing:{metric_key}"


def _compute_compare_score_with_details(summary: dict[str, Any], compare_cfg: dict[str, Any]) -> tuple[float, str]:
    weights = compare_cfg.get("weights") if isinstance(compare_cfg.get("weights"), dict) else {}
    profitability_value, profitability_metric_used = _resolve_compare_score_profitability_metric(summary)
    return (
        profitability_value * _safe_float(weights.get("profitability"), 0.35)
        + _safe_float(summary.get("risk_adjusted_return_mean"), 0.0)
        * _safe_float(weights.get("risk_adjusted_return"), 0.30)
        + _safe_float(summary.get("max_drawdown_mean"), 0.0) * _safe_float(weights.get("max_drawdown"), 0.20)
        + _safe_float(summary.get("win_rate_mean"), 0.0) * _safe_float(weights.get("win_rate"), 0.10)
        + _safe_float(summary.get("trade_win_rate_mean"), 0.0) * _safe_float(weights.get("trade_win_rate"), 0.0)
        - _safe_float(summary.get("turnover_cost_ratio"), 0.0) * _safe_float(weights.get("turnover_cost"), 0.05),
        str(profitability_metric_used),
    )


def _compute_compare_score(summary: dict[str, Any], compare_cfg: dict[str, Any]) -> float:
    score, _ = _compute_compare_score_with_details(summary, compare_cfg)
    return float(score)


def _clamp_score(raw: float, max_score: float) -> float:
    return max(0.0, min(float(max_score), float(raw)))


def _linear_score(value: object, *, min_value: float, max_value: float, max_score: float) -> float:
    hi = float(max_value)
    lo = float(min_value)
    if hi <= lo:
        return 0.0
    ratio = (_safe_float(value, lo) - lo) / (hi - lo)
    return _clamp_score(ratio * float(max_score), max_score)


def _inverse_linear_score(value: object, *, best_value: float, worst_value: float, max_score: float) -> float:
    best = float(best_value)
    worst = float(worst_value)
    if worst <= best:
        return 0.0
    ratio = (worst - _safe_float(value, worst)) / (worst - best)
    return _clamp_score(ratio * float(max_score), max_score)


def _normalize_training_release_lane(raw: object) -> str:
    lane = str(raw or "").strip().lower()
    if lane == _PERIODIC_SCRATCH_CHALLENGER_LANE:
        return lane
    return ""


def _is_registry_write_diagnostic_only(runtime_metadata: dict[str, Any] | None) -> bool:
    meta = runtime_metadata if isinstance(runtime_metadata, dict) else {}
    request_purpose = str(meta.get("request_purpose") or "").strip().lower()
    schedule_meta = meta.get("__schedule_meta__") if isinstance(meta.get("__schedule_meta__"), dict) else {}
    diagnostic_kind = str(
        (schedule_meta or {}).get("diagnostic_kind") or meta.get("diagnostic_kind") or ""
    ).strip().lower()
    if bool(meta.get("diagnostic_only")) or bool((schedule_meta or {}).get("diagnostic_only")):
        return True
    return request_purpose in {
        "diagnostic_only",
        "same_pool_paired_control",
        "shadow_reset_diagnostic",
        "shadow_reset_candidate_observation_only",
    } or diagnostic_kind in {
        "diagnostic_only",
        "same_pool_paired_control",
        "shadow_reset_diagnostic",
        "shadow_reset_candidate_observation_only",
    }


def _normalize_trader_type(raw: object) -> str:
    trader_type = str(raw or "").strip().lower()
    if trader_type in {"stable", "trend", "opportunistic", "explorer"}:
        return trader_type
    return "trend"


def _resolve_window_score_range(
    window_score_ranges: dict[str, Any],
    window_name: str,
    *,
    fallback_range: dict[str, Any],
) -> dict[str, float]:
    raw = window_score_ranges.get(window_name) if isinstance(window_score_ranges.get(window_name), dict) else {}
    return {
        "min": _safe_float(raw.get("min"), _safe_float(fallback_range.get("min"), -0.20)),
        "max": _safe_float(raw.get("max"), _safe_float(fallback_range.get("max"), 0.20)),
    }


def _evaluate_max_drawdown_gate(
    *,
    challenger_summary: dict[str, Any],
    incumbent_summary: dict[str, Any],
    compare_cfg: dict[str, Any],
    gate_profile: dict[str, Any],
    primary_window_profitability_delta: float,
    secondary_window_profitability_delta: float,
    tertiary_window_profitability_delta: float,
    risk_adjusted_return_delta: float,
    challenger_primary_window_rar: float,
) -> dict[str, Any]:
    compensation = (
        gate_profile.get("max_drawdown_compensation")
        if isinstance(gate_profile.get("max_drawdown_compensation"), dict)
        else {}
    )
    legacy_tol = _safe_float(compare_cfg.get("max_drawdown_degrade_tolerance"), 0.0)
    allow_compensation = bool(compensation.get("allow_compensation", True))
    soft_tol = _safe_float(compensation.get("soft_tol"), legacy_tol)
    hard_cap = _safe_float(
        compensation.get("hard_cap"),
        soft_tol if not allow_compensation else max(soft_tol, legacy_tol),
    )
    window_metric_keys = (
        gate_profile.get("window_metric_keys") if isinstance(gate_profile.get("window_metric_keys"), dict) else {}
    )
    primary_window_key = str(window_metric_keys.get("primary") or "")
    challenger_max_drawdown, challenger_max_drawdown_source, _ = _resolve_window_eval_metric(
        challenger_summary,
        primary_window_key,
        metric_key="max_drawdown_mean",
        fallback_summary_key="max_drawdown_mean",
        default=0.0,
    )
    incumbent_max_drawdown, incumbent_max_drawdown_source, _ = _resolve_window_eval_metric(
        incumbent_summary,
        primary_window_key,
        metric_key="max_drawdown_mean",
        fallback_summary_key="max_drawdown_mean",
        default=0.0,
    )
    degradation = max(0.0, float(incumbent_max_drawdown - challenger_max_drawdown))
    in_compensation_band = bool(degradation > soft_tol and degradation <= hard_cap)
    support_window_profitability_delta = max(
        float(primary_window_profitability_delta),
        float(secondary_window_profitability_delta),
        float(tertiary_window_profitability_delta),
    )
    profit_per_drawdown = (
        float(support_window_profitability_delta / degradation) if degradation > 0.0 else None
    )
    requirements = {
        "required_profit_per_drawdown": _safe_float(compensation.get("required_profit_per_drawdown"), 0.0),
        "required_primary_delta": _safe_float(compensation.get("required_primary_delta"), 0.0),
        "required_rar_floor": _safe_float(compensation.get("required_rar_floor"), -999.0),
    }
    compensation_requirements_passed = bool(
        (profit_per_drawdown is not None and profit_per_drawdown >= requirements["required_profit_per_drawdown"])
        and primary_window_profitability_delta >= requirements["required_primary_delta"]
        and challenger_primary_window_rar >= requirements["required_rar_floor"]
    )
    passed = True
    reason = ""
    hard_cap_exceeded = bool(degradation > hard_cap)
    if degradation > soft_tol:
        if not allow_compensation:
            passed = False
            reason = "max_drawdown_degraded_too_much"
        elif not compensation_requirements_passed:
            passed = False
            reason = "max_drawdown_compensation_requirements_not_met"
    return {
        "passed": bool(passed),
        "reason": str(reason),
        "challenger_max_drawdown_mean": float(challenger_max_drawdown),
        "challenger_max_drawdown_source": str(challenger_max_drawdown_source),
        "incumbent_max_drawdown_mean": float(incumbent_max_drawdown),
        "incumbent_max_drawdown_source": str(incumbent_max_drawdown_source),
        "degradation": float(degradation),
        "soft_tol": float(soft_tol),
        "hard_cap": float(hard_cap),
        "hard_cap_exceeded": bool(hard_cap_exceeded),
        "allow_compensation": bool(allow_compensation),
        "in_compensation_band": bool(in_compensation_band),
        "compensation_requirements_passed": bool(compensation_requirements_passed),
        "requirements": dict(requirements),
        "observed": {
            "primary_window_profitability_delta": float(primary_window_profitability_delta),
            "secondary_window_profitability_delta": float(secondary_window_profitability_delta),
            "tertiary_window_profitability_delta": float(tertiary_window_profitability_delta),
            "support_window_profitability_delta": float(support_window_profitability_delta),
            "profit_per_drawdown": float(profit_per_drawdown) if profit_per_drawdown is not None else None,
            "risk_adjusted_return_delta": float(risk_adjusted_return_delta),
            "challenger_primary_window_rar": float(challenger_primary_window_rar),
        },
    }


def _evaluate_summary_max_drawdown_gate(
    *,
    challenger_summary: dict[str, Any],
    incumbent_summary: dict[str, Any],
    compare_cfg: dict[str, Any],
    gate_profile: dict[str, Any],
    rolling_20d_profitability_delta: float | None,
    profitability_delta: float,
    risk_adjusted_return_delta: float,
    challenger_rar: float,
) -> dict[str, Any]:
    compensation = (
        gate_profile.get("max_drawdown_compensation")
        if isinstance(gate_profile.get("max_drawdown_compensation"), dict)
        else {}
    )
    legacy_tol = _safe_float(compare_cfg.get("max_drawdown_degrade_tolerance"), 0.0)
    allow_compensation = bool(compensation.get("allow_compensation", True))
    soft_tol = _safe_float(compensation.get("soft_tol"), legacy_tol)
    hard_cap = _safe_float(
        compensation.get("hard_cap"),
        soft_tol if not allow_compensation else max(soft_tol, legacy_tol),
    )
    challenger_max_drawdown, challenger_max_drawdown_source = _resolve_summary_metric(
        challenger_summary,
        metric_key="max_drawdown_mean",
        default=0.0,
    )
    incumbent_max_drawdown, incumbent_max_drawdown_source = _resolve_summary_metric(
        incumbent_summary,
        metric_key="max_drawdown_mean",
        default=0.0,
    )
    degradation = max(0.0, float(incumbent_max_drawdown - challenger_max_drawdown))
    in_compensation_band = bool(degradation > soft_tol and degradation <= hard_cap)
    support_profitability_delta = max(
        float(profitability_delta),
        float(rolling_20d_profitability_delta or float("-inf")),
    )
    profit_per_drawdown = (
        float(support_profitability_delta / degradation) if degradation > 0.0 else None
    )
    requirements = {
        "required_profit_per_drawdown": _safe_float(compensation.get("required_profit_per_drawdown"), 0.0),
        "required_primary_delta": _safe_float(compensation.get("required_primary_delta"), 0.0),
        "required_rar_floor": _safe_float(compensation.get("required_rar_floor"), -999.0),
    }
    compensation_requirements_passed = bool(
        (profit_per_drawdown is not None and profit_per_drawdown >= requirements["required_profit_per_drawdown"])
        and support_profitability_delta >= requirements["required_primary_delta"]
        and challenger_rar >= requirements["required_rar_floor"]
    )
    passed = True
    reason = ""
    hard_cap_exceeded = bool(degradation > hard_cap)
    if degradation > soft_tol:
        if not allow_compensation:
            passed = False
            reason = "max_drawdown_degraded_too_much"
        elif not compensation_requirements_passed:
            passed = False
            reason = "max_drawdown_compensation_requirements_not_met"
    return {
        "passed": bool(passed),
        "reason": str(reason),
        "challenger_max_drawdown_mean": float(challenger_max_drawdown),
        "challenger_max_drawdown_source": str(challenger_max_drawdown_source),
        "incumbent_max_drawdown_mean": float(incumbent_max_drawdown),
        "incumbent_max_drawdown_source": str(incumbent_max_drawdown_source),
        "degradation": float(degradation),
        "soft_tol": float(soft_tol),
        "hard_cap": float(hard_cap),
        "hard_cap_exceeded": bool(hard_cap_exceeded),
        "allow_compensation": bool(allow_compensation),
        "in_compensation_band": bool(in_compensation_band),
        "compensation_requirements_passed": bool(compensation_requirements_passed),
        "requirements": dict(requirements),
        "observed": {
            "rolling_20d_profitability_delta": (
                float(rolling_20d_profitability_delta)
                if isinstance(rolling_20d_profitability_delta, (int, float))
                else None
            ),
            "profitability_after_fee_delta": float(profitability_delta),
            "support_profitability_delta": float(support_profitability_delta),
            "profit_per_drawdown": float(profit_per_drawdown) if profit_per_drawdown is not None else None,
            "risk_adjusted_return_delta": float(risk_adjusted_return_delta),
            "challenger_rar": float(challenger_rar),
        },
    }


def _append_unique_reason(reasons: list[str], reason: str) -> None:
    value = str(reason or "").strip()
    if value and value not in reasons:
        reasons.append(value)


def _resolve_model_gate_profile(*, challenger_summary: dict[str, Any], release_gate_version: str | None) -> dict[str, Any]:
    trader_type = _normalize_trader_type((challenger_summary or {}).get("trader_type"))
    requested_version_raw = str(release_gate_version or "").strip()
    requested_version = _MODEL_GATE_VERSION_V1 if requested_version_raw == _MODEL_GATE_VERSION_V1 else _MODEL_GATE_VERSION_V2
    use_v1 = requested_version == _MODEL_GATE_VERSION_V1
    base_thresholds = {
        "challenger_total_score_min": 56.0,
        "score_delta_min": 1.5,
        "profitability_after_fee_delta_min": 0.0,
        "recent_profitability_after_fee_severe_floor": -0.10,
        "win_rate_delta_floor": -0.03,
    }
    profile_map = {
        "stable": {
            "profile_id": "stable_model_gate_v1" if use_v1 else "stable_model_gate_v2",
            "score_weights": {
                "primary_window_profitability_after_fee": 34.0 if use_v1 else 0.0,
                "secondary_window_profitability_after_fee": 16.0 if use_v1 else 0.0,
                "tertiary_window_profitability_after_fee": 8.0 if use_v1 else 0.0,
                "long_horizon_profitability_after_fee": 15.0 if use_v1 else 45.0,
                "recent_horizon_profitability_after_fee": 0.0 if use_v1 else 23.0,
                "max_drawdown": 10.0,
                "win_rate": 5.0,
                "sharpe_or_risk_adjusted_return": 12.0,
                "turnover_cost": 5.0,
            },
            "score_ranges": {
                "long_horizon_profitability_after_fee": {"min": -0.20, "max": 0.60}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "recent_horizon_profitability_after_fee": {"min": -0.12, "max": 0.12}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "max_drawdown": {"min": -0.50, "max": 0.0},
                "win_rate": {"min": 0.35, "max": 0.70},
                "sharpe_or_risk_adjusted_return": {"min": -0.20, "max": 1.80},
                "turnover_cost": {"best": 0.0, "worst": 0.02},
            },
            "window_score_ranges": (
                {
                    "primary": {"min": -0.20, "max": 0.60},
                    "secondary": {"min": -0.20, "max": 0.60},
                    "tertiary": {"min": -0.20, "max": 0.60},
                }
                if use_v1
                else {
                    "primary": {"min": -0.15, "max": 0.55},
                    "secondary": {"min": -0.15, "max": 0.50},
                    "tertiary": {"min": -0.20, "max": 0.65},
                }
            ),
            "window_metric_keys": (
                {"primary": "band_5d", "secondary": "band_10d", "tertiary": "band_20d"}
                if use_v1
                else {"primary": "band_20d", "secondary": "band_10d", "tertiary": "band_5d"}
            ),
            "max_drawdown_compensation": (
                {"allow_compensation": False}
                if use_v1
                else {
                    "allow_compensation": True,
                    "soft_tol": 0.03,
                    "hard_cap": 0.06,
                    "required_profit_per_drawdown": 2.5,
                    "required_primary_delta": 0.0,
                    "required_rar_floor": 0.8,
                }
            ),
            "thresholds": {
                **base_thresholds,
                "score_delta_min": 1.0 if use_v1 else 0.5,
            },
            "style_windows_advisory_only": bool(not use_v1),
        },
        "trend": {
            "profile_id": "trend_model_gate_v1" if use_v1 else "trend_model_gate_v2",
            "score_weights": {
                "primary_window_profitability_after_fee": 26.0 if use_v1 else 0.0,
                "secondary_window_profitability_after_fee": 24.0 if use_v1 else 0.0,
                "tertiary_window_profitability_after_fee": 10.0 if use_v1 else 0.0,
                "long_horizon_profitability_after_fee": 10.0 if use_v1 else 45.0,
                "recent_horizon_profitability_after_fee": 0.0 if use_v1 else 23.0,
                "max_drawdown": 10.0,
                "win_rate": 5.0,
                "sharpe_or_risk_adjusted_return": 17.0,
                "turnover_cost": 5.0,
            },
            "score_ranges": {
                "long_horizon_profitability_after_fee": {"min": -0.20, "max": 0.30}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "recent_horizon_profitability_after_fee": {"min": -0.12, "max": 0.14}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "max_drawdown": {"min": -0.50, "max": 0.0},
                "win_rate": {"min": 0.35, "max": 0.68},
                "sharpe_or_risk_adjusted_return": {"min": -0.20, "max": 1.40},
                "turnover_cost": {"best": 0.0, "worst": 0.025},
            },
            "window_score_ranges": (
                {
                    "primary": {"min": -0.20, "max": 0.30},
                    "secondary": {"min": -0.20, "max": 0.30},
                    "tertiary": {"min": -0.20, "max": 0.30},
                }
                if use_v1
                else {
                    "primary": {"min": -0.20, "max": 0.75},
                    "secondary": {"min": -0.20, "max": 0.65},
                    "tertiary": {"min": -0.20, "max": 0.85},
                }
            ),
            "window_metric_keys": {"primary": "band_5d", "secondary": "band_10d", "tertiary": "band_20d"},
            "max_drawdown_compensation": (
                {"allow_compensation": False}
                if use_v1
                else {
                    "allow_compensation": True,
                    "soft_tol": 0.03,
                    "hard_cap": 0.08,
                    "required_profit_per_drawdown": 1.8,
                    "required_primary_delta": 0.04,
                    "required_rar_floor": 0.45,
                }
            ),
            "thresholds": {
                **base_thresholds,
                "score_delta_min": 1.5 if use_v1 else 0.5,
            },
            "style_windows_advisory_only": bool(not use_v1),
        },
        "opportunistic": {
            "profile_id": (
                "opportunistic_model_gate_v1"
                if use_v1
                else "opportunistic_model_gate_v2"
            ),
            "score_weights": {
                "primary_window_profitability_after_fee": 34.0 if use_v1 else 0.0,
                "secondary_window_profitability_after_fee": 16.0 if use_v1 else 0.0,
                "tertiary_window_profitability_after_fee": 8.0 if use_v1 else 0.0,
                "long_horizon_profitability_after_fee": 10.0 if use_v1 else 45.0,
                "recent_horizon_profitability_after_fee": 0.0 if use_v1 else 20.0,
                "max_drawdown": 10.0,
                "win_rate": 8.0,
                "sharpe_or_risk_adjusted_return": 11.0,
                "turnover_cost": 5.0,
            },
            "score_ranges": {
                "long_horizon_profitability_after_fee": {"min": -0.20, "max": 0.28}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "recent_horizon_profitability_after_fee": {"min": -0.12, "max": 0.16}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "max_drawdown": {"min": -0.55, "max": 0.0},
                "win_rate": {"min": 0.35, "max": 0.70},
                "sharpe_or_risk_adjusted_return": {"min": -0.20, "max": 1.30},
                "turnover_cost": {"best": 0.0, "worst": 0.03},
            },
            "window_score_ranges": (
                {
                    "primary": {"min": -0.20, "max": 0.28},
                    "secondary": {"min": -0.20, "max": 0.28},
                    "tertiary": {"min": -0.20, "max": 0.28},
                }
                if use_v1
                else {
                    "primary": {"min": -0.25, "max": 0.85},
                    "secondary": {"min": -0.25, "max": 0.75},
                    "tertiary": {"min": -0.20, "max": 0.90},
                }
            ),
            "window_metric_keys": {"primary": "band_10d", "secondary": "band_5d", "tertiary": "band_20d"},
            "max_drawdown_compensation": {"allow_compensation": False},
            "thresholds": {
                **base_thresholds,
                "challenger_total_score_min": 56.0,
                "score_delta_min": 2.5 if use_v1 else 0.75,
            },
            "style_windows_advisory_only": bool(not use_v1),
        },
        "explorer": {
            "profile_id": "explorer_model_gate_v1" if use_v1 else "explorer_model_gate_v2",
            "score_weights": {
                "primary_window_profitability_after_fee": 32.0 if use_v1 else 0.0,
                "secondary_window_profitability_after_fee": 16.0 if use_v1 else 0.0,
                "tertiary_window_profitability_after_fee": 10.0 if use_v1 else 0.0,
                "long_horizon_profitability_after_fee": 12.0 if use_v1 else 45.0,
                "recent_horizon_profitability_after_fee": 0.0 if use_v1 else 23.0,
                "max_drawdown": 10.0,
                "win_rate": 5.0,
                "sharpe_or_risk_adjusted_return": 16.0,
                "turnover_cost": 5.0,
            },
            "score_ranges": {
                "long_horizon_profitability_after_fee": {"min": -0.20, "max": 0.30}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "recent_horizon_profitability_after_fee": {"min": -0.12, "max": 0.14}
                if use_v1
                else {"min": -0.05, "max": 0.05},
                "max_drawdown": {"min": -0.55, "max": 0.0},
                "win_rate": {"min": 0.35, "max": 0.68},
                "sharpe_or_risk_adjusted_return": {"min": -0.20, "max": 1.35},
                "turnover_cost": {"best": 0.0, "worst": 0.025},
            },
            "window_score_ranges": (
                {
                    "primary": {"min": -0.20, "max": 0.30},
                    "secondary": {"min": -0.20, "max": 0.30},
                    "tertiary": {"min": -0.20, "max": 0.30},
                }
                if use_v1
                else {
                    "primary": {"min": -0.20, "max": 0.70},
                    "secondary": {"min": -0.20, "max": 0.55},
                    "tertiary": {"min": -0.20, "max": 0.80},
                }
            ),
            "window_metric_keys": {"primary": "band_20d", "secondary": "band_10d", "tertiary": "band_60d"},
            "max_drawdown_compensation": (
                {"allow_compensation": False}
                if use_v1
                else {
                    "allow_compensation": True,
                    "soft_tol": 0.04,
                    "hard_cap": 0.08,
                    "required_profit_per_drawdown": 1.4,
                    "required_primary_delta": 0.05,
                    "required_rar_floor": 0.35,
                }
            ),
            "thresholds": {
                **base_thresholds,
                "score_delta_min": 1.0 if use_v1 else 0.5,
            },
            "style_windows_advisory_only": bool(not use_v1),
        },
    }
    resolved = profile_map.get(trader_type, profile_map["trend"])
    return {
        "version": str(requested_version),
        "profile_id": str(
            resolved.get("profile_id")
            or (
                f"{trader_type}_model_gate_v1"
                if use_v1
                else f"{trader_type}_model_gate_v2"
            )
        ),
        "trader_type": str(trader_type),
        "score_weights": dict(resolved.get("score_weights") or {}),
        "score_ranges": dict(resolved.get("score_ranges") or {}),
        "window_score_ranges": dict(resolved.get("window_score_ranges") or {}),
        "window_metric_keys": dict(resolved.get("window_metric_keys") or {}),
        "max_drawdown_compensation": dict(resolved.get("max_drawdown_compensation") or {}),
        "thresholds": dict(resolved.get("thresholds") or {}),
        "style_windows_advisory_only": bool(resolved.get("style_windows_advisory_only", False)),
    }


def _resolve_release_gate_profile(*, challenger_summary: dict[str, Any], release_gate_version: str | None) -> dict[str, Any]:
    trader_type = str((challenger_summary or {}).get("trader_type") or "").strip().lower()
    requested_version = str(release_gate_version or "").strip()
    if trader_type == "stable":
        return {
            "mode": _UNIFIED_CHAMPION_REPLACE_GATE_VERSION_STABLE,
            "score_weights": {
                "long_horizon_profitability_after_fee": 60.0,
                "recent_horizon_profitability_after_fee": 10.0,
                "max_drawdown": 10.0,
                "win_rate": 5.0,
                "sharpe_or_risk_adjusted_return": 10.0,
                "turnover_cost": 5.0,
            },
            "score_ranges": {
                "long_horizon_profitability_after_fee": {"min": -0.20, "max": 0.60},
                "recent_horizon_profitability_after_fee": {"min": -0.12, "max": 0.12},
                "max_drawdown": {"min": -0.50, "max": 0.0},
                "win_rate": {"min": 0.35, "max": 0.70},
                "sharpe_or_risk_adjusted_return": {"min": -0.20, "max": 1.80},
                "turnover_cost": {"best": 0.0, "worst": 0.02},
            },
            "thresholds": {
                "challenger_total_score_min": 60.0,
                "score_delta_min": 2.0,
                "profitability_after_fee_delta_min": 0.0,
                "win_rate_delta_floor": -0.03,
            },
            "requested_version": requested_version or _UNIFIED_CHAMPION_REPLACE_GATE_VERSION,
        }
    return {
        "mode": requested_version or _UNIFIED_CHAMPION_REPLACE_GATE_VERSION,
        "score_weights": {
            "long_horizon_profitability_after_fee": 50.0,
            "recent_horizon_profitability_after_fee": 25.0,
            "max_drawdown": 10.0,
            "win_rate": 5.0,
            "sharpe_or_risk_adjusted_return": 5.0,
            "turnover_cost": 5.0,
        },
        "score_ranges": {
            "long_horizon_profitability_after_fee": {"min": -0.20, "max": 0.20},
            "recent_horizon_profitability_after_fee": {"min": -0.12, "max": 0.12},
            "max_drawdown": {"min": -0.50, "max": 0.0},
            "win_rate": {"min": 0.35, "max": 0.70},
            "sharpe_or_risk_adjusted_return": {"min": -0.20, "max": 1.20},
            "turnover_cost": {"best": 0.0, "worst": 0.02},
        },
        "thresholds": {
            "challenger_total_score_min": 60.0,
            "score_delta_min": 2.0,
            "profitability_after_fee_delta_min": 0.0,
            "win_rate_delta_floor": -0.03,
        },
        "requested_version": requested_version or _UNIFIED_CHAMPION_REPLACE_GATE_VERSION,
    }


def _resolve_window_eval_summary(
    summary: dict[str, Any],
    window_key: str,
    *,
    prefer_band: bool = False,
) -> tuple[float | None, str, dict[str, Any]]:
    summaries_key = (
        "trader_window_band_eval_summaries"
        if prefer_band or str(window_key).startswith("band_")
        else "trader_window_eval_summaries"
    )
    summaries = summary.get(summaries_key) if isinstance(summary.get(summaries_key), dict) else {}
    node = summaries.get(window_key) if isinstance(summaries.get(window_key), dict) else {}
    if not node and str(window_key).startswith("band_"):
        node = _build_band_summary_from_raw_windows(summary, window_key=window_key)
    profitability_after_fee = node.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), f"{window_key}.profitability_after_fee", dict(node)
    return None, f"{window_key}_missing", dict(node)


def _optional_metric_delta(left: object, right: object) -> float | None:
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return float(left - right)
    return None


def _metric_value_or_none(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _resolve_window_eval_metric(
    summary: dict[str, Any],
    window_key: str,
    *,
    metric_key: str,
    fallback_summary_key: str | None = None,
    default: float = 0.0,
    prefer_band: bool = False,
) -> tuple[float, str, dict[str, Any]]:
    summaries_key = (
        "trader_window_band_eval_summaries"
        if prefer_band or str(window_key).startswith("band_")
        else "trader_window_eval_summaries"
    )
    summaries = summary.get(summaries_key) if isinstance(summary.get(summaries_key), dict) else {}
    node = summaries.get(window_key) if isinstance(summaries.get(window_key), dict) else {}
    if not node and str(window_key).startswith("band_"):
        node = _build_band_summary_from_raw_windows(summary, window_key=window_key)
    value = node.get(metric_key)
    if isinstance(value, (int, float)):
        return float(value), f"{window_key}.{metric_key}", dict(node)
    return float(default), f"{window_key}_missing:{metric_key}", dict(node)


def _has_window_profitability_metric(summary: dict[str, Any], window_key: str) -> bool:
    if str(window_key).startswith("band_"):
        band_node = _build_band_summary_from_raw_windows(summary, window_key=window_key)
        if band_node:
            return isinstance(band_node.get("profitability_after_fee"), (int, float)) or isinstance(
                band_node.get("profitability_mean"), (int, float)
            )
    for summaries_key in ("trader_window_band_eval_summaries", "trader_window_eval_summaries"):
        summaries = summary.get(summaries_key) if isinstance(summary.get(summaries_key), dict) else {}
        node = summaries.get(window_key) if isinstance(summaries.get(window_key), dict) else {}
        if isinstance(node.get("profitability_after_fee"), (int, float)) or isinstance(
            node.get("profitability_mean"), (int, float)
        ):
            return True
    return False


def _resolve_band_member_days(window_key: str) -> tuple[int, ...]:
    mapping = {
        "band_5d": (4, 5, 6),
        "band_10d": (8, 9, 10, 11, 12),
        "band_20d": (18, 19, 20, 21, 22),
        "band_60d": (55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65),
    }
    return tuple(mapping.get(str(window_key), ()))


def _build_band_summary_from_raw_windows(summary: dict[str, Any], *, window_key: str) -> dict[str, Any]:
    member_days = _resolve_band_member_days(window_key)
    if not member_days:
        return {}
    raw_summaries = (
        summary.get("trader_window_eval_summaries")
        if isinstance(summary.get("trader_window_eval_summaries"), dict)
        else {}
    )
    member_nodes = [
        raw_summaries.get(f"window_{int(day)}d")
        for day in member_days
        if isinstance(raw_summaries.get(f"window_{int(day)}d"), dict)
    ]
    if not member_nodes:
        return {}
    numeric_metric_keys = (
        "profitability_mean",
        "profitability_after_fee",
        "risk_adjusted_return_mean",
        "max_drawdown_mean",
        "win_rate_mean",
        "trade_win_rate_mean",
        "turnover_cost_ratio",
    )
    out: dict[str, Any] = {
        "label": str(window_key),
        "window_days": int(member_days[len(member_days) // 2]),
        "min_window_days": int(member_days[0]),
        "max_window_days": int(member_days[-1]),
        "member_window_days": list(member_days),
        "status": "ready",
    }
    for metric_key in numeric_metric_keys:
        values = [
            float(node.get(metric_key))
            for node in member_nodes
            if isinstance(node.get(metric_key), (int, float))
        ]
        if values:
            out[metric_key] = float(sum(values) / float(len(values)))
    if isinstance(out.get("profitability_after_fee"), (int, float)):
        out["profitability_after_fee_source"] = (
            f"band_mean[{','.join(str(int(day)) + 'd' for day in member_days if isinstance(raw_summaries.get(f'window_{int(day)}d'), dict))}]"
        )
    return out


def _resolve_gate_rolling_20d_profitability_after_fee(summary: dict[str, Any]) -> tuple[float | None, str]:
    rolling_p50 = summary.get("rolling_20d_profitability_after_fee_p50")
    if isinstance(rolling_p50, (int, float)):
        return float(rolling_p50), "rolling_20d_profitability_after_fee_p50"
    rolling_payload = (
        summary.get("rolling_20d_profitability_after_fee")
        if isinstance(summary.get("rolling_20d_profitability_after_fee"), dict)
        else {}
    )
    rolling_mean = rolling_payload.get("mean") if isinstance(rolling_payload, dict) else None
    if isinstance(rolling_mean, (int, float)):
        return float(rolling_mean), "rolling_20d_profitability_after_fee.mean"
    return None, "rolling_20d_profitability_after_fee_missing"


def _resolve_gate_rolling_20d_profitability_after_fee_mean(summary: dict[str, Any]) -> tuple[float | None, str]:
    rolling_payload = (
        summary.get("rolling_20d_profitability_after_fee")
        if isinstance(summary.get("rolling_20d_profitability_after_fee"), dict)
        else {}
    )
    rolling_mean = rolling_payload.get("mean") if isinstance(rolling_payload, dict) else None
    if isinstance(rolling_mean, (int, float)):
        return float(rolling_mean), "rolling_20d_profitability_after_fee.mean"
    rolling_mean = summary.get("rolling_20d_profitability_after_fee_mean")
    if isinstance(rolling_mean, (int, float)):
        return float(rolling_mean), "rolling_20d_profitability_after_fee_mean"
    return None, "rolling_20d_profitability_after_fee_mean_missing"


def _is_rolling_20d_profitability_source(source: str) -> bool:
    return str(source or "").strip().startswith("rolling_20d_profitability_after_fee")


def _build_model_gate_metric_breakdown(
    *,
    challenger_summary: dict[str, Any],
    incumbent_summary: dict[str, Any],
    release_gate_version: str | None,
) -> tuple[dict[str, Any], float, float, dict[str, Any]]:
    gate_profile = _resolve_model_gate_profile(
        challenger_summary=dict(challenger_summary or {}),
        release_gate_version=release_gate_version,
    )
    score_weights = gate_profile.get("score_weights") if isinstance(gate_profile.get("score_weights"), dict) else {}
    score_ranges = gate_profile.get("score_ranges") if isinstance(gate_profile.get("score_ranges"), dict) else {}
    long_weight = _safe_float(score_weights.get("long_horizon_profitability_after_fee"), 50.0)
    recent_weight = _safe_float(score_weights.get("recent_horizon_profitability_after_fee"), 25.0)
    drawdown_weight = _safe_float(score_weights.get("max_drawdown"), 10.0)
    win_rate_weight = _safe_float(score_weights.get("win_rate"), 5.0)
    rar_weight = _safe_float(score_weights.get("sharpe_or_risk_adjusted_return"), 5.0)
    cost_weight = _safe_float(score_weights.get("turnover_cost"), 5.0)
    long_range = score_ranges.get("long_horizon_profitability_after_fee") if isinstance(score_ranges.get("long_horizon_profitability_after_fee"), dict) else {}
    recent_range = score_ranges.get("recent_horizon_profitability_after_fee") if isinstance(score_ranges.get("recent_horizon_profitability_after_fee"), dict) else {}
    drawdown_range = score_ranges.get("max_drawdown") if isinstance(score_ranges.get("max_drawdown"), dict) else {}
    win_rate_range = score_ranges.get("win_rate") if isinstance(score_ranges.get("win_rate"), dict) else {}
    rar_range = score_ranges.get("sharpe_or_risk_adjusted_return") if isinstance(score_ranges.get("sharpe_or_risk_adjusted_return"), dict) else {}
    cost_range = score_ranges.get("turnover_cost") if isinstance(score_ranges.get("turnover_cost"), dict) else {}
    window_score_ranges = (
        gate_profile.get("window_score_ranges") if isinstance(gate_profile.get("window_score_ranges"), dict) else {}
    )
    window_metric_keys = (
        gate_profile.get("window_metric_keys") if isinstance(gate_profile.get("window_metric_keys"), dict) else {}
    )
    style_windows_advisory_only = bool(gate_profile.get("style_windows_advisory_only", False))
    challenger_profitability, challenger_profitability_source = _resolve_gate_rolling_20d_profitability_after_fee(
        challenger_summary
    )
    incumbent_profitability, incumbent_profitability_source = _resolve_gate_rolling_20d_profitability_after_fee(
        incumbent_summary
    )
    challenger_recent_profitability, challenger_recent_profitability_source = (
        _resolve_gate_rolling_20d_profitability_after_fee_mean(challenger_summary)
        if style_windows_advisory_only
        else _resolve_recent_profitability_metric(challenger_summary)
    )
    incumbent_recent_profitability, incumbent_recent_profitability_source = (
        _resolve_gate_rolling_20d_profitability_after_fee_mean(incumbent_summary)
        if style_windows_advisory_only
        else _resolve_recent_profitability_metric(incumbent_summary)
    )
    challenger_profitability = float(challenger_profitability) if isinstance(challenger_profitability, (int, float)) else 0.0
    incumbent_profitability = float(incumbent_profitability) if isinstance(incumbent_profitability, (int, float)) else 0.0
    challenger_recent_profitability = (
        float(challenger_recent_profitability) if isinstance(challenger_recent_profitability, (int, float)) else 0.0
    )
    incumbent_recent_profitability = (
        float(incumbent_recent_profitability) if isinstance(incumbent_recent_profitability, (int, float)) else 0.0
    )
    primary_window_key = str(window_metric_keys.get("primary") or "")
    secondary_window_key = str(window_metric_keys.get("secondary") or "")
    tertiary_window_key = str(window_metric_keys.get("tertiary") or "")
    challenger_primary_window_profitability, challenger_primary_window_source, challenger_primary_window_payload = _resolve_window_eval_summary(
        challenger_summary, primary_window_key
    )
    incumbent_primary_window_profitability, incumbent_primary_window_source, incumbent_primary_window_payload = _resolve_window_eval_summary(
        incumbent_summary, primary_window_key
    )
    challenger_secondary_window_profitability, challenger_secondary_window_source, challenger_secondary_window_payload = _resolve_window_eval_summary(
        challenger_summary, secondary_window_key
    )
    incumbent_secondary_window_profitability, incumbent_secondary_window_source, incumbent_secondary_window_payload = _resolve_window_eval_summary(
        incumbent_summary, secondary_window_key
    )
    challenger_tertiary_window_profitability, challenger_tertiary_window_source, challenger_tertiary_window_payload = _resolve_window_eval_summary(
        challenger_summary, tertiary_window_key
    )
    incumbent_tertiary_window_profitability, incumbent_tertiary_window_source, incumbent_tertiary_window_payload = _resolve_window_eval_summary(
        incumbent_summary, tertiary_window_key
    )
    if style_windows_advisory_only:
        challenger_primary_window_max_drawdown, challenger_primary_window_max_drawdown_source = _resolve_summary_metric(
            challenger_summary,
            metric_key="max_drawdown_mean",
            default=-1.0,
        )
        incumbent_primary_window_max_drawdown, incumbent_primary_window_max_drawdown_source = _resolve_summary_metric(
            incumbent_summary,
            metric_key="max_drawdown_mean",
            default=-1.0,
        )
        challenger_primary_window_win_rate, challenger_primary_window_win_rate_source = _resolve_summary_metric(
            challenger_summary,
            metric_key="win_rate_mean",
            default=0.0,
        )
        incumbent_primary_window_win_rate, incumbent_primary_window_win_rate_source = _resolve_summary_metric(
            incumbent_summary,
            metric_key="win_rate_mean",
            default=0.0,
        )
        challenger_primary_window_rar, challenger_primary_window_rar_source = _resolve_summary_metric(
            challenger_summary,
            metric_key="risk_adjusted_return_mean",
            default=0.0,
        )
        incumbent_primary_window_rar, incumbent_primary_window_rar_source = _resolve_summary_metric(
            incumbent_summary,
            metric_key="risk_adjusted_return_mean",
            default=0.0,
        )
        challenger_primary_window_turnover_cost, challenger_primary_window_turnover_cost_source = _resolve_summary_metric(
            challenger_summary,
            metric_key="turnover_cost_ratio",
            default=0.0,
        )
        incumbent_primary_window_turnover_cost, incumbent_primary_window_turnover_cost_source = _resolve_summary_metric(
            incumbent_summary,
            metric_key="turnover_cost_ratio",
            default=0.0,
        )
        challenger_primary_window_risk_payload = {"scope": "summary"}
        incumbent_primary_window_risk_payload = {"scope": "summary"}
        challenger_primary_window_win_rate_payload = {"scope": "summary"}
        incumbent_primary_window_win_rate_payload = {"scope": "summary"}
        challenger_primary_window_rar_payload = {"scope": "summary"}
        incumbent_primary_window_rar_payload = {"scope": "summary"}
        challenger_primary_window_turnover_cost_payload = {"scope": "summary"}
        incumbent_primary_window_turnover_cost_payload = {"scope": "summary"}
    else:
        challenger_primary_window_max_drawdown, challenger_primary_window_max_drawdown_source, challenger_primary_window_risk_payload = (
            _resolve_window_eval_metric(
                challenger_summary,
                primary_window_key,
                metric_key="max_drawdown_mean",
                fallback_summary_key="max_drawdown_mean",
                default=-1.0,
            )
        )
        incumbent_primary_window_max_drawdown, incumbent_primary_window_max_drawdown_source, incumbent_primary_window_risk_payload = (
            _resolve_window_eval_metric(
                incumbent_summary,
                primary_window_key,
                metric_key="max_drawdown_mean",
                fallback_summary_key="max_drawdown_mean",
                default=-1.0,
            )
        )
        challenger_primary_window_win_rate, challenger_primary_window_win_rate_source, challenger_primary_window_win_rate_payload = (
            _resolve_window_eval_metric(
                challenger_summary,
                primary_window_key,
                metric_key="win_rate_mean",
                fallback_summary_key="win_rate_mean",
                default=0.0,
            )
        )
        incumbent_primary_window_win_rate, incumbent_primary_window_win_rate_source, incumbent_primary_window_win_rate_payload = (
            _resolve_window_eval_metric(
                incumbent_summary,
                primary_window_key,
                metric_key="win_rate_mean",
                fallback_summary_key="win_rate_mean",
                default=0.0,
            )
        )
        challenger_primary_window_rar, challenger_primary_window_rar_source, challenger_primary_window_rar_payload = _resolve_window_eval_metric(
            challenger_summary,
            primary_window_key,
            metric_key="risk_adjusted_return_mean",
            fallback_summary_key="risk_adjusted_return_mean",
            default=0.0,
        )
        incumbent_primary_window_rar, incumbent_primary_window_rar_source, incumbent_primary_window_rar_payload = _resolve_window_eval_metric(
            incumbent_summary,
            primary_window_key,
            metric_key="risk_adjusted_return_mean",
            fallback_summary_key="risk_adjusted_return_mean",
            default=0.0,
        )
        challenger_primary_window_turnover_cost, challenger_primary_window_turnover_cost_source, challenger_primary_window_turnover_cost_payload = (
            _resolve_window_eval_metric(
                challenger_summary,
                primary_window_key,
                metric_key="turnover_cost_ratio",
                fallback_summary_key="turnover_cost_ratio",
                default=0.0,
            )
        )
        incumbent_primary_window_turnover_cost, incumbent_primary_window_turnover_cost_source, incumbent_primary_window_turnover_cost_payload = (
            _resolve_window_eval_metric(
                incumbent_summary,
                primary_window_key,
                metric_key="turnover_cost_ratio",
                fallback_summary_key="turnover_cost_ratio",
                default=0.0,
            )
        )
    risk_metric_window_key = "summary" if style_windows_advisory_only else str(primary_window_key)
    primary_window_range = _resolve_window_score_range(
        window_score_ranges,
        "primary",
        fallback_range=long_range,
    )
    secondary_window_range = _resolve_window_score_range(
        window_score_ranges,
        "secondary",
        fallback_range=long_range,
    )
    tertiary_window_range = _resolve_window_score_range(
        window_score_ranges,
        "tertiary",
        fallback_range=long_range,
    )
    primary_window_weight = _safe_float(score_weights.get("primary_window_profitability_after_fee"), 0.0)
    secondary_window_weight = _safe_float(score_weights.get("secondary_window_profitability_after_fee"), 0.0)
    tertiary_window_weight = _safe_float(score_weights.get("tertiary_window_profitability_after_fee"), 0.0)
    breakdown = {
        "primary_window_profitability_after_fee_score": {
            "window_key": str(primary_window_key),
            "score_range": dict(primary_window_range),
            "max_score": float(primary_window_weight),
            "challenger_value": _metric_value_or_none(challenger_primary_window_profitability),
            "challenger_source": str(challenger_primary_window_source),
            "challenger_window_payload": dict(challenger_primary_window_payload),
            "challenger_score": _linear_score(
                challenger_primary_window_profitability,
                min_value=_safe_float(primary_window_range.get("min"), -0.20),
                max_value=_safe_float(primary_window_range.get("max"), 0.20),
                max_score=primary_window_weight,
            ),
            "incumbent_value": _metric_value_or_none(incumbent_primary_window_profitability),
            "incumbent_source": str(incumbent_primary_window_source),
            "incumbent_window_payload": dict(incumbent_primary_window_payload),
            "incumbent_score": _linear_score(
                incumbent_primary_window_profitability,
                min_value=_safe_float(primary_window_range.get("min"), -0.20),
                max_value=_safe_float(primary_window_range.get("max"), 0.20),
                max_score=primary_window_weight,
            ),
        },
        "secondary_window_profitability_after_fee_score": {
            "window_key": str(secondary_window_key),
            "score_range": dict(secondary_window_range),
            "max_score": float(secondary_window_weight),
            "challenger_value": _metric_value_or_none(challenger_secondary_window_profitability),
            "challenger_source": str(challenger_secondary_window_source),
            "challenger_window_payload": dict(challenger_secondary_window_payload),
            "challenger_score": _linear_score(
                challenger_secondary_window_profitability,
                min_value=_safe_float(secondary_window_range.get("min"), -0.20),
                max_value=_safe_float(secondary_window_range.get("max"), 0.20),
                max_score=secondary_window_weight,
            ),
            "incumbent_value": _metric_value_or_none(incumbent_secondary_window_profitability),
            "incumbent_source": str(incumbent_secondary_window_source),
            "incumbent_window_payload": dict(incumbent_secondary_window_payload),
            "incumbent_score": _linear_score(
                incumbent_secondary_window_profitability,
                min_value=_safe_float(secondary_window_range.get("min"), -0.20),
                max_value=_safe_float(secondary_window_range.get("max"), 0.20),
                max_score=secondary_window_weight,
            ),
        },
        "tertiary_window_profitability_after_fee_score": {
            "window_key": str(tertiary_window_key),
            "score_range": dict(tertiary_window_range),
            "max_score": float(tertiary_window_weight),
            "challenger_value": _metric_value_or_none(challenger_tertiary_window_profitability),
            "challenger_source": str(challenger_tertiary_window_source),
            "challenger_window_payload": dict(challenger_tertiary_window_payload),
            "challenger_score": _linear_score(
                challenger_tertiary_window_profitability,
                min_value=_safe_float(tertiary_window_range.get("min"), -0.20),
                max_value=_safe_float(tertiary_window_range.get("max"), 0.20),
                max_score=tertiary_window_weight,
            ),
            "incumbent_value": _metric_value_or_none(incumbent_tertiary_window_profitability),
            "incumbent_source": str(incumbent_tertiary_window_source),
            "incumbent_window_payload": dict(incumbent_tertiary_window_payload),
            "incumbent_score": _linear_score(
                incumbent_tertiary_window_profitability,
                min_value=_safe_float(tertiary_window_range.get("min"), -0.20),
                max_value=_safe_float(tertiary_window_range.get("max"), 0.20),
                max_score=tertiary_window_weight,
            ),
        },
        "long_horizon_profitability_after_fee_score": {
            "max_score": float(long_weight),
            "challenger_value": float(challenger_profitability),
            "challenger_source": str(challenger_profitability_source),
            "challenger_score": _linear_score(
                challenger_profitability,
                min_value=_safe_float(long_range.get("min"), -0.20),
                max_value=_safe_float(long_range.get("max"), 0.20),
                max_score=long_weight,
            ),
            "incumbent_value": float(incumbent_profitability),
            "incumbent_source": str(incumbent_profitability_source),
            "incumbent_score": _linear_score(
                incumbent_profitability,
                min_value=_safe_float(long_range.get("min"), -0.20),
                max_value=_safe_float(long_range.get("max"), 0.20),
                max_score=long_weight,
            ),
        },
        "recent_horizon_profitability_after_fee_score": {
            "max_score": float(recent_weight),
            "challenger_value": float(challenger_recent_profitability),
            "challenger_source": str(challenger_recent_profitability_source),
            "challenger_score": _linear_score(
                challenger_recent_profitability,
                min_value=_safe_float(recent_range.get("min"), -0.12),
                max_value=_safe_float(recent_range.get("max"), 0.12),
                max_score=recent_weight,
            ),
            "incumbent_value": float(incumbent_recent_profitability),
            "incumbent_source": str(incumbent_recent_profitability_source),
            "incumbent_score": _linear_score(
                incumbent_recent_profitability,
                min_value=_safe_float(recent_range.get("min"), -0.12),
                max_value=_safe_float(recent_range.get("max"), 0.12),
                max_score=recent_weight,
            ),
        },
        "max_drawdown_score": {
            "window_key": str(risk_metric_window_key),
            "max_score": float(drawdown_weight),
            "challenger_value": float(challenger_primary_window_max_drawdown),
            "challenger_source": str(challenger_primary_window_max_drawdown_source),
            "challenger_window_payload": dict(challenger_primary_window_risk_payload),
            "challenger_score": _linear_score(
                challenger_primary_window_max_drawdown,
                min_value=_safe_float(drawdown_range.get("min"), -0.50),
                max_value=_safe_float(drawdown_range.get("max"), 0.0),
                max_score=drawdown_weight,
            ),
            "incumbent_value": float(incumbent_primary_window_max_drawdown),
            "incumbent_source": str(incumbent_primary_window_max_drawdown_source),
            "incumbent_window_payload": dict(incumbent_primary_window_risk_payload),
            "incumbent_score": _linear_score(
                incumbent_primary_window_max_drawdown,
                min_value=_safe_float(drawdown_range.get("min"), -0.50),
                max_value=_safe_float(drawdown_range.get("max"), 0.0),
                max_score=drawdown_weight,
            ),
        },
        "win_rate_score": {
            "window_key": str(risk_metric_window_key),
            "max_score": float(win_rate_weight),
            "challenger_value": float(challenger_primary_window_win_rate),
            "challenger_source": str(challenger_primary_window_win_rate_source),
            "challenger_window_payload": dict(challenger_primary_window_win_rate_payload),
            "challenger_score": _linear_score(
                challenger_primary_window_win_rate,
                min_value=_safe_float(win_rate_range.get("min"), 0.35),
                max_value=_safe_float(win_rate_range.get("max"), 0.70),
                max_score=win_rate_weight,
            ),
            "incumbent_value": float(incumbent_primary_window_win_rate),
            "incumbent_source": str(incumbent_primary_window_win_rate_source),
            "incumbent_window_payload": dict(incumbent_primary_window_win_rate_payload),
            "incumbent_score": _linear_score(
                incumbent_primary_window_win_rate,
                min_value=_safe_float(win_rate_range.get("min"), 0.35),
                max_value=_safe_float(win_rate_range.get("max"), 0.70),
                max_score=win_rate_weight,
            ),
        },
        "sharpe_or_risk_adjusted_return_score": {
            "window_key": str(risk_metric_window_key),
            "max_score": float(rar_weight),
            "challenger_value": float(challenger_primary_window_rar),
            "challenger_source": str(challenger_primary_window_rar_source),
            "challenger_window_payload": dict(challenger_primary_window_rar_payload),
            "challenger_score": _linear_score(
                challenger_primary_window_rar,
                min_value=_safe_float(rar_range.get("min"), -0.20),
                max_value=_safe_float(rar_range.get("max"), 1.20),
                max_score=rar_weight,
            ),
            "incumbent_value": float(incumbent_primary_window_rar),
            "incumbent_source": str(incumbent_primary_window_rar_source),
            "incumbent_window_payload": dict(incumbent_primary_window_rar_payload),
            "incumbent_score": _linear_score(
                incumbent_primary_window_rar,
                min_value=_safe_float(rar_range.get("min"), -0.20),
                max_value=_safe_float(rar_range.get("max"), 1.20),
                max_score=rar_weight,
            ),
        },
        "turnover_cost_score": {
            "window_key": str(risk_metric_window_key),
            "max_score": float(cost_weight),
            "challenger_value": float(challenger_primary_window_turnover_cost),
            "challenger_source": str(challenger_primary_window_turnover_cost_source),
            "challenger_window_payload": dict(challenger_primary_window_turnover_cost_payload),
            "challenger_score": _inverse_linear_score(
                challenger_primary_window_turnover_cost,
                best_value=_safe_float(cost_range.get("best"), 0.0),
                worst_value=_safe_float(cost_range.get("worst"), 0.02),
                max_score=cost_weight,
            ),
            "incumbent_value": float(incumbent_primary_window_turnover_cost),
            "incumbent_source": str(incumbent_primary_window_turnover_cost_source),
            "incumbent_window_payload": dict(incumbent_primary_window_turnover_cost_payload),
            "incumbent_score": _inverse_linear_score(
                incumbent_primary_window_turnover_cost,
                best_value=_safe_float(cost_range.get("best"), 0.0),
                worst_value=_safe_float(cost_range.get("worst"), 0.02),
                max_score=cost_weight,
            ),
        },
    }
    challenger_total = float(sum(float(item.get("challenger_score") or 0.0) for item in breakdown.values()))
    incumbent_total = float(sum(float(item.get("incumbent_score") or 0.0) for item in breakdown.values()))
    return breakdown, challenger_total, incumbent_total, gate_profile


def _build_periodic_scratch_challenger_metric_breakdown(
    *,
    challenger_summary: dict[str, Any],
    incumbent_summary: dict[str, Any],
) -> tuple[dict[str, Any], float, float, dict[str, Any]]:
    gate_profile = _resolve_release_gate_profile(
        challenger_summary=dict(challenger_summary or {}),
        release_gate_version=None,
    )
    score_weights = gate_profile.get("score_weights") if isinstance(gate_profile.get("score_weights"), dict) else {}
    score_ranges = gate_profile.get("score_ranges") if isinstance(gate_profile.get("score_ranges"), dict) else {}
    long_weight = _safe_float(score_weights.get("long_horizon_profitability_after_fee"), 50.0)
    recent_weight = _safe_float(score_weights.get("recent_horizon_profitability_after_fee"), 25.0)
    drawdown_weight = _safe_float(score_weights.get("max_drawdown"), 10.0)
    win_rate_weight = _safe_float(score_weights.get("win_rate"), 5.0)
    rar_weight = _safe_float(score_weights.get("sharpe_or_risk_adjusted_return"), 5.0)
    cost_weight = _safe_float(score_weights.get("turnover_cost"), 5.0)
    long_range = score_ranges.get("long_horizon_profitability_after_fee") if isinstance(score_ranges.get("long_horizon_profitability_after_fee"), dict) else {}
    recent_range = score_ranges.get("recent_horizon_profitability_after_fee") if isinstance(score_ranges.get("recent_horizon_profitability_after_fee"), dict) else {}
    drawdown_range = score_ranges.get("max_drawdown") if isinstance(score_ranges.get("max_drawdown"), dict) else {}
    win_rate_range = score_ranges.get("win_rate") if isinstance(score_ranges.get("win_rate"), dict) else {}
    rar_range = score_ranges.get("sharpe_or_risk_adjusted_return") if isinstance(score_ranges.get("sharpe_or_risk_adjusted_return"), dict) else {}
    cost_range = score_ranges.get("turnover_cost") if isinstance(score_ranges.get("turnover_cost"), dict) else {}
    challenger_profitability, challenger_profitability_source = _resolve_compare_profitability_metric(challenger_summary)
    incumbent_profitability, incumbent_profitability_source = _resolve_compare_profitability_metric(incumbent_summary)
    challenger_recent_profitability, challenger_recent_profitability_source = _resolve_recent_profitability_metric(
        challenger_summary
    )
    incumbent_recent_profitability, incumbent_recent_profitability_source = _resolve_recent_profitability_metric(
        incumbent_summary
    )
    breakdown = {
        "long_horizon_profitability_after_fee_score": {
            "max_score": float(long_weight),
            "challenger_value": float(challenger_profitability),
            "challenger_source": str(challenger_profitability_source),
            "challenger_score": _linear_score(
                challenger_profitability,
                min_value=_safe_float(long_range.get("min"), -0.20),
                max_value=_safe_float(long_range.get("max"), 0.20),
                max_score=long_weight,
            ),
            "incumbent_value": float(incumbent_profitability),
            "incumbent_source": str(incumbent_profitability_source),
            "incumbent_score": _linear_score(
                incumbent_profitability,
                min_value=_safe_float(long_range.get("min"), -0.20),
                max_value=_safe_float(long_range.get("max"), 0.20),
                max_score=long_weight,
            ),
        },
        "recent_horizon_profitability_after_fee_score": {
            "max_score": float(recent_weight),
            "challenger_value": float(challenger_recent_profitability),
            "challenger_source": str(challenger_recent_profitability_source),
            "challenger_score": _linear_score(
                challenger_recent_profitability,
                min_value=_safe_float(recent_range.get("min"), -0.12),
                max_value=_safe_float(recent_range.get("max"), 0.12),
                max_score=recent_weight,
            ),
            "incumbent_value": float(incumbent_recent_profitability),
            "incumbent_source": str(incumbent_recent_profitability_source),
            "incumbent_score": _linear_score(
                incumbent_recent_profitability,
                min_value=_safe_float(recent_range.get("min"), -0.12),
                max_value=_safe_float(recent_range.get("max"), 0.12),
                max_score=recent_weight,
            ),
        },
        "max_drawdown_score": {
            "max_score": float(drawdown_weight),
            "challenger_value": _safe_float(challenger_summary.get("max_drawdown_mean"), -1.0),
            "challenger_score": _linear_score(
                challenger_summary.get("max_drawdown_mean"),
                min_value=_safe_float(drawdown_range.get("min"), -0.50),
                max_value=_safe_float(drawdown_range.get("max"), 0.0),
                max_score=drawdown_weight,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("max_drawdown_mean"), -1.0),
            "incumbent_score": _linear_score(
                incumbent_summary.get("max_drawdown_mean"),
                min_value=_safe_float(drawdown_range.get("min"), -0.50),
                max_value=_safe_float(drawdown_range.get("max"), 0.0),
                max_score=drawdown_weight,
            ),
        },
        "win_rate_score": {
            "max_score": float(win_rate_weight),
            "challenger_value": _safe_float(challenger_summary.get("win_rate_mean"), 0.0),
            "challenger_score": _linear_score(
                challenger_summary.get("win_rate_mean"),
                min_value=_safe_float(win_rate_range.get("min"), 0.35),
                max_value=_safe_float(win_rate_range.get("max"), 0.70),
                max_score=win_rate_weight,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("win_rate_mean"), 0.0),
            "incumbent_score": _linear_score(
                incumbent_summary.get("win_rate_mean"),
                min_value=_safe_float(win_rate_range.get("min"), 0.35),
                max_value=_safe_float(win_rate_range.get("max"), 0.70),
                max_score=win_rate_weight,
            ),
        },
        "sharpe_or_risk_adjusted_return_score": {
            "max_score": float(rar_weight),
            "challenger_value": _safe_float(challenger_summary.get("risk_adjusted_return_mean"), 0.0),
            "challenger_score": _linear_score(
                challenger_summary.get("risk_adjusted_return_mean"),
                min_value=_safe_float(rar_range.get("min"), -0.20),
                max_value=_safe_float(rar_range.get("max"), 1.20),
                max_score=rar_weight,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("risk_adjusted_return_mean"), 0.0),
            "incumbent_score": _linear_score(
                incumbent_summary.get("risk_adjusted_return_mean"),
                min_value=_safe_float(rar_range.get("min"), -0.20),
                max_value=_safe_float(rar_range.get("max"), 1.20),
                max_score=rar_weight,
            ),
        },
        "turnover_cost_score": {
            "max_score": float(cost_weight),
            "challenger_value": _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0),
            "challenger_score": _inverse_linear_score(
                challenger_summary.get("turnover_cost_ratio"),
                best_value=_safe_float(cost_range.get("best"), 0.0),
                worst_value=_safe_float(cost_range.get("worst"), 0.02),
                max_score=cost_weight,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0),
            "incumbent_score": _inverse_linear_score(
                incumbent_summary.get("turnover_cost_ratio"),
                best_value=_safe_float(cost_range.get("best"), 0.0),
                worst_value=_safe_float(cost_range.get("worst"), 0.02),
                max_score=cost_weight,
            ),
        },
    }
    challenger_total = float(sum(float(item.get("challenger_score") or 0.0) for item in breakdown.values()))
    incumbent_total = float(sum(float(item.get("incumbent_score") or 0.0) for item in breakdown.values()))
    return breakdown, challenger_total, incumbent_total, gate_profile


def _resolve_business_advisory_profile(*, challenger_summary: dict[str, Any]) -> dict[str, Any]:
    trader_type = _normalize_trader_type((challenger_summary or {}).get("trader_type"))
    profile_map = {
        "stable": {
            "profile_id": "stable_business_advisory_v1",
            "recent_window_headwind_floor": -0.03,
            "recent_window_severe_floor": -0.08,
            "turnover_cost_warning_abs": 0.010,
            "turnover_cost_warning_delta": 0.0020,
            "style_min_rar": 0.15,
            "style_min_win_rate": 0.48,
        },
        "trend": {
            "profile_id": "trend_business_advisory_v1",
            "recent_window_headwind_floor": -0.02,
            "recent_window_severe_floor": -0.07,
            "turnover_cost_warning_abs": 0.012,
            "turnover_cost_warning_delta": 0.0025,
            "style_min_rar": 0.10,
            "style_min_win_rate": 0.47,
        },
        "opportunistic": {
            "profile_id": "opportunistic_business_advisory_v1",
            "recent_window_headwind_floor": -0.01,
            "recent_window_severe_floor": -0.06,
            "turnover_cost_warning_abs": 0.015,
            "turnover_cost_warning_delta": 0.0030,
            "style_min_rar": 0.08,
            "style_min_win_rate": 0.45,
        },
        "explorer": {
            "profile_id": "explorer_business_advisory_v1",
            "recent_window_headwind_floor": -0.02,
            "recent_window_severe_floor": -0.07,
            "turnover_cost_warning_abs": 0.012,
            "turnover_cost_warning_delta": 0.0025,
            "style_min_rar": 0.10,
            "style_min_win_rate": 0.46,
        },
    }
    resolved = profile_map.get(trader_type, profile_map["trend"])
    return {
        "version": _BUSINESS_ADVISORY_VERSION_V1,
        "profile_id": str(resolved.get("profile_id") or f"{trader_type}_business_advisory_v1"),
        "trader_type": str(trader_type),
        "thresholds": dict(resolved),
    }


def _build_business_advisory_payload(
    *,
    challenger_summary: dict[str, Any],
    incumbent_summary: dict[str, Any],
) -> dict[str, Any]:
    advisory_profile = _resolve_business_advisory_profile(challenger_summary=challenger_summary)
    thresholds = advisory_profile.get("thresholds") if isinstance(advisory_profile.get("thresholds"), dict) else {}
    challenger_recent_profitability, challenger_recent_source = _resolve_recent_profitability_metric(challenger_summary)
    incumbent_recent_profitability, incumbent_recent_source = _resolve_recent_profitability_metric(incumbent_summary)
    recent_delta = float(challenger_recent_profitability - incumbent_recent_profitability)
    challenger_turnover_cost = _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0)
    incumbent_turnover_cost = _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0)
    turnover_cost_delta = float(challenger_turnover_cost - incumbent_turnover_cost)
    challenger_rar = _safe_float(challenger_summary.get("risk_adjusted_return_mean"), 0.0)
    challenger_win_rate = _safe_float(challenger_summary.get("win_rate_mean"), 0.0)
    advisory_reasons: list[str] = []
    severe_reasons: list[str] = []
    if recent_delta <= _safe_float(thresholds.get("recent_window_headwind_floor"), -0.03):
        advisory_reasons.append("recent_window_headwind")
    if challenger_recent_profitability <= _safe_float(thresholds.get("recent_window_severe_floor"), -0.08):
        advisory_reasons.append("recent_window_headwind")
        severe_reasons.append("recent_window_headwind")
    if challenger_turnover_cost >= _safe_float(thresholds.get("turnover_cost_warning_abs"), 0.01) or turnover_cost_delta >= _safe_float(
        thresholds.get("turnover_cost_warning_delta"), 0.002
    ):
        advisory_reasons.append("execution_friction_warning")
    if challenger_rar < _safe_float(thresholds.get("style_min_rar"), 0.10) or challenger_win_rate < _safe_float(
        thresholds.get("style_min_win_rate"), 0.47
    ):
        advisory_reasons.append("style_market_mismatch_hint")
    deduped_reasons = list(dict.fromkeys(str(item) for item in advisory_reasons if str(item)))
    advisory_level = "none"
    if severe_reasons:
        advisory_level = "severe"
    elif deduped_reasons:
        advisory_level = "warning"
    return {
        "business_advisory_version": str(advisory_profile.get("version") or _BUSINESS_ADVISORY_VERSION_V1),
        "business_advisory_profile_id": str(advisory_profile.get("profile_id") or ""),
        "business_advisory_level": str(advisory_level),
        "business_advisory_reasons": list(deduped_reasons),
        "business_advisory_metrics": {
            "recent_window_metrics": {
                "challenger_recent_profitability_after_fee": float(challenger_recent_profitability),
                "challenger_recent_profitability_source": str(challenger_recent_source),
                "incumbent_recent_profitability_after_fee": float(incumbent_recent_profitability),
                "incumbent_recent_profitability_source": str(incumbent_recent_source),
                "recent_profitability_after_fee_delta": float(recent_delta),
            },
            "execution_friction_metrics": {
                "challenger_turnover_cost_ratio": float(challenger_turnover_cost),
                "incumbent_turnover_cost_ratio": float(incumbent_turnover_cost),
                "turnover_cost_ratio_delta": float(turnover_cost_delta),
            },
            "market_stage_metrics": {
                "trader_type": str(advisory_profile.get("trader_type") or ""),
                "risk_adjusted_return_mean": float(challenger_rar),
                "win_rate_mean": float(challenger_win_rate),
            },
            "thresholds": dict(thresholds),
        },
    }


def _apply_training_release_gate(
    *,
    promotion_decision: dict[str, Any] | None,
    challenger_summary: dict[str, Any],
    incumbent_candidate: dict[str, Any] | None,
    compare_cfg: dict[str, Any],
    training_release_lane: str | None,
    release_gate_version: str | None = None,
) -> dict[str, Any]:
    lane = _normalize_training_release_lane(training_release_lane)
    decision = dict(promotion_decision or {})
    incumbent_summary = (
        incumbent_candidate.get("summary") if isinstance((incumbent_candidate or {}).get("summary"), dict) else {}
    )
    legacy_breakdown, legacy_challenger_total, legacy_incumbent_total, legacy_gate_profile = _build_periodic_scratch_challenger_metric_breakdown(
        challenger_summary=dict(challenger_summary or {}),
        incumbent_summary=dict(incumbent_summary or {}),
    )
    model_breakdown, model_challenger_total, model_incumbent_total, model_gate_profile = _build_model_gate_metric_breakdown(
        challenger_summary=dict(challenger_summary or {}),
        incumbent_summary=dict(incumbent_summary or {}),
        release_gate_version=release_gate_version,
    )
    thresholds = model_gate_profile.get("thresholds") if isinstance(model_gate_profile.get("thresholds"), dict) else {}
    model_window_metric_keys = (
        model_gate_profile.get("window_metric_keys") if isinstance(model_gate_profile.get("window_metric_keys"), dict) else {}
    )
    style_windows_advisory_only = bool(model_gate_profile.get("style_windows_advisory_only", False))
    legacy_thresholds = (
        legacy_gate_profile.get("thresholds") if isinstance(legacy_gate_profile.get("thresholds"), dict) else {}
    )
    profitability_after_fee, _ = _resolve_compare_profitability_metric(challenger_summary)
    incumbent_profitability_after_fee, _ = _resolve_compare_profitability_metric(incumbent_summary)
    profitability_delta = float(profitability_after_fee - incumbent_profitability_after_fee)
    challenger_absolute_recent_profitability_after_fee, _ = _resolve_recent_profitability_metric(challenger_summary)
    rolling_20d_profitability_after_fee, rolling_20d_profitability_after_fee_source = (
        _resolve_gate_rolling_20d_profitability_after_fee(challenger_summary)
    )
    incumbent_rolling_20d_profitability_after_fee, incumbent_rolling_20d_profitability_after_fee_source = (
        _resolve_gate_rolling_20d_profitability_after_fee(incumbent_summary)
    )
    rolling_20d_profitability_after_fee_delta = (
        None
        if not (
            isinstance(rolling_20d_profitability_after_fee, (int, float))
            and isinstance(incumbent_rolling_20d_profitability_after_fee, (int, float))
        )
        else float(
            rolling_20d_profitability_after_fee
            - incumbent_rolling_20d_profitability_after_fee
        )
    )
    primary_window_key = str(model_window_metric_keys.get("primary") or "")
    secondary_window_key = str(model_window_metric_keys.get("secondary") or "")
    challenger_primary_window_profitability, _, _ = _resolve_window_eval_summary(challenger_summary, primary_window_key)
    incumbent_primary_window_profitability, _, _ = _resolve_window_eval_summary(incumbent_summary, primary_window_key)
    primary_window_profitability_delta = _optional_metric_delta(
        challenger_primary_window_profitability,
        incumbent_primary_window_profitability,
    )
    challenger_secondary_window_profitability, _, _ = _resolve_window_eval_summary(challenger_summary, secondary_window_key)
    incumbent_secondary_window_profitability, _, _ = _resolve_window_eval_summary(incumbent_summary, secondary_window_key)
    secondary_window_profitability_delta = _optional_metric_delta(
        challenger_secondary_window_profitability,
        incumbent_secondary_window_profitability,
    )
    tertiary_window_key = str(model_window_metric_keys.get("tertiary") or "")
    challenger_tertiary_window_profitability, _, _ = _resolve_window_eval_summary(challenger_summary, tertiary_window_key)
    incumbent_tertiary_window_profitability, _, _ = _resolve_window_eval_summary(incumbent_summary, tertiary_window_key)
    tertiary_window_profitability_delta = _optional_metric_delta(
        challenger_tertiary_window_profitability,
        incumbent_tertiary_window_profitability,
    )
    if style_windows_advisory_only:
        recent_profitability_after_fee, _ = _resolve_gate_rolling_20d_profitability_after_fee_mean(challenger_summary)
        incumbent_recent_profitability_after_fee, _ = _resolve_gate_rolling_20d_profitability_after_fee_mean(incumbent_summary)
        recent_profitability_after_fee = (
            float(recent_profitability_after_fee) if isinstance(recent_profitability_after_fee, (int, float)) else 0.0
        )
        incumbent_recent_profitability_after_fee = (
            float(incumbent_recent_profitability_after_fee)
            if isinstance(incumbent_recent_profitability_after_fee, (int, float))
            else 0.0
        )
    else:
        recent_profitability_after_fee, _ = _resolve_recent_profitability_metric(challenger_summary)
        incumbent_recent_profitability_after_fee, _ = _resolve_recent_profitability_metric(incumbent_summary)
    recent_profitability_delta = float(recent_profitability_after_fee - incumbent_recent_profitability_after_fee)
    if style_windows_advisory_only:
        challenger_primary_window_rar, _ = _resolve_summary_metric(
            challenger_summary,
            metric_key="risk_adjusted_return_mean",
            default=0.0,
        )
        incumbent_primary_window_rar, _ = _resolve_summary_metric(
            incumbent_summary,
            metric_key="risk_adjusted_return_mean",
            default=0.0,
        )
    else:
        challenger_primary_window_rar, _, _ = _resolve_window_eval_metric(
            challenger_summary,
            primary_window_key,
            metric_key="risk_adjusted_return_mean",
            fallback_summary_key="risk_adjusted_return_mean",
            default=0.0,
        )
        incumbent_primary_window_rar, _, _ = _resolve_window_eval_metric(
            incumbent_summary,
            primary_window_key,
            metric_key="risk_adjusted_return_mean",
            fallback_summary_key="risk_adjusted_return_mean",
            default=0.0,
        )
    risk_adjusted_return_delta = float(
        challenger_primary_window_rar - incumbent_primary_window_rar
    )
    if style_windows_advisory_only:
        challenger_primary_window_win_rate, _ = _resolve_summary_metric(
            challenger_summary,
            metric_key="win_rate_mean",
            default=0.0,
        )
        incumbent_primary_window_win_rate, _ = _resolve_summary_metric(
            incumbent_summary,
            metric_key="win_rate_mean",
            default=0.0,
        )
    else:
        challenger_primary_window_win_rate, _, _ = _resolve_window_eval_metric(
            challenger_summary,
            primary_window_key,
            metric_key="win_rate_mean",
            fallback_summary_key="win_rate_mean",
            default=0.0,
        )
        incumbent_primary_window_win_rate, _, _ = _resolve_window_eval_metric(
            incumbent_summary,
            primary_window_key,
            metric_key="win_rate_mean",
            fallback_summary_key="win_rate_mean",
            default=0.0,
        )
    win_rate_delta = float(
        challenger_primary_window_win_rate - incumbent_primary_window_win_rate
    )
    if style_windows_advisory_only:
        challenger_primary_window_max_drawdown, _ = _resolve_summary_metric(
            challenger_summary,
            metric_key="max_drawdown_mean",
            default=0.0,
        )
        incumbent_primary_window_max_drawdown, _ = _resolve_summary_metric(
            incumbent_summary,
            metric_key="max_drawdown_mean",
            default=0.0,
        )
    else:
        challenger_primary_window_max_drawdown, _, _ = _resolve_window_eval_metric(
            challenger_summary,
            primary_window_key,
            metric_key="max_drawdown_mean",
            fallback_summary_key="max_drawdown_mean",
            default=0.0,
        )
        incumbent_primary_window_max_drawdown, _, _ = _resolve_window_eval_metric(
            incumbent_summary,
            primary_window_key,
            metric_key="max_drawdown_mean",
            fallback_summary_key="max_drawdown_mean",
            default=0.0,
        )
    max_drawdown_delta = float(
        challenger_primary_window_max_drawdown - incumbent_primary_window_max_drawdown
    )
    if style_windows_advisory_only:
        challenger_primary_window_turnover_cost, _ = _resolve_summary_metric(
            challenger_summary,
            metric_key="turnover_cost_ratio",
            default=0.0,
        )
        incumbent_primary_window_turnover_cost, _ = _resolve_summary_metric(
            incumbent_summary,
            metric_key="turnover_cost_ratio",
            default=0.0,
        )
    else:
        challenger_primary_window_turnover_cost, _, _ = _resolve_window_eval_metric(
            challenger_summary,
            primary_window_key,
            metric_key="turnover_cost_ratio",
            fallback_summary_key="turnover_cost_ratio",
            default=0.0,
        )
        incumbent_primary_window_turnover_cost, _, _ = _resolve_window_eval_metric(
            incumbent_summary,
            primary_window_key,
            metric_key="turnover_cost_ratio",
            fallback_summary_key="turnover_cost_ratio",
            default=0.0,
        )
    turnover_cost_delta = float(
        challenger_primary_window_turnover_cost - incumbent_primary_window_turnover_cost
    )
    hard_failures: list[str] = []
    diagnostic_flags: list[str] = []
    drawdown_gate: dict[str, Any] = {}
    model_score_weights = (
        model_gate_profile.get("score_weights") if isinstance(model_gate_profile.get("score_weights"), dict) else {}
    )
    weighted_window_labels = {
        "primary": _safe_float(model_score_weights.get("primary_window_profitability_after_fee"), 0.0),
        "secondary": _safe_float(model_score_weights.get("secondary_window_profitability_after_fee"), 0.0),
        "tertiary": _safe_float(model_score_weights.get("tertiary_window_profitability_after_fee"), 0.0),
    }
    challenger_window_coverage = {
        "primary": _has_window_profitability_metric(challenger_summary, primary_window_key),
        "secondary": _has_window_profitability_metric(challenger_summary, secondary_window_key),
        "tertiary": _has_window_profitability_metric(challenger_summary, tertiary_window_key),
    }
    incumbent_window_coverage = {
        "primary": _has_window_profitability_metric(incumbent_summary, primary_window_key),
        "secondary": _has_window_profitability_metric(incumbent_summary, secondary_window_key),
        "tertiary": _has_window_profitability_metric(incumbent_summary, tertiary_window_key),
    }
    compare_status = str(challenger_summary.get("status") or "ready").strip().lower()
    if compare_status != "ready":
        _append_unique_reason(hard_failures, "challenger_compare_summary_not_ready")
    if not bool(challenger_summary.get("quality_gate_passed")):
        _append_unique_reason(hard_failures, "challenger_quality_gate_failed")
    if not bool(challenger_summary.get("evidence_gate_passed")):
        _append_unique_reason(hard_failures, "challenger_evidence_gate_failed")
    if not isinstance(rolling_20d_profitability_after_fee, (int, float)):
        _append_unique_reason(hard_failures, "challenger_rolling_20d_profitability_after_fee_missing")
    if isinstance(incumbent_candidate, dict):
        if not isinstance(incumbent_rolling_20d_profitability_after_fee, (int, float)):
            _append_unique_reason(hard_failures, "incumbent_rolling_20d_profitability_after_fee_missing")
        for required_label in ("primary", "secondary", "tertiary"):
            window_is_weighted = (
                not style_windows_advisory_only
                and _safe_float(weighted_window_labels.get(required_label), 0.0) > 0.0
            )
            if not bool(challenger_window_coverage.get(required_label)):
                if window_is_weighted:
                    _append_unique_reason(
                        hard_failures,
                        f"challenger_{required_label}_window_profitability_missing",
                    )
                else:
                    _append_unique_reason(
                        diagnostic_flags,
                        f"challenger_{required_label}_window_profitability_missing",
                    )
            if not bool(incumbent_window_coverage.get(required_label)):
                target = hard_failures if window_is_weighted else diagnostic_flags
                _append_unique_reason(target, f"incumbent_{required_label}_window_profitability_missing")
        if style_windows_advisory_only:
            drawdown_gate = _evaluate_summary_max_drawdown_gate(
                challenger_summary=dict(challenger_summary or {}),
                incumbent_summary=dict(incumbent_summary or {}),
                compare_cfg=dict(compare_cfg or {}),
                gate_profile=dict(model_gate_profile or {}),
                rolling_20d_profitability_delta=rolling_20d_profitability_after_fee_delta,
                profitability_delta=profitability_delta,
                risk_adjusted_return_delta=risk_adjusted_return_delta,
                challenger_rar=challenger_primary_window_rar,
            )
            if not bool(drawdown_gate.get("passed")):
                _append_unique_reason(
                    hard_failures,
                    str(drawdown_gate.get("reason") or "max_drawdown_degraded_too_much"),
                )
        elif all(
            isinstance(delta, (int, float))
            for delta in (
                primary_window_profitability_delta,
                secondary_window_profitability_delta,
                tertiary_window_profitability_delta,
            )
        ):
            drawdown_gate = _evaluate_max_drawdown_gate(
                challenger_summary=dict(challenger_summary or {}),
                incumbent_summary=dict(incumbent_summary or {}),
                compare_cfg=dict(compare_cfg or {}),
                gate_profile=dict(model_gate_profile or {}),
                primary_window_profitability_delta=float(primary_window_profitability_delta),
                secondary_window_profitability_delta=float(secondary_window_profitability_delta),
                tertiary_window_profitability_delta=float(tertiary_window_profitability_delta),
                risk_adjusted_return_delta=risk_adjusted_return_delta,
                challenger_primary_window_rar=challenger_primary_window_rar,
            )
            if not bool(drawdown_gate.get("passed")):
                _append_unique_reason(
                    hard_failures,
                    str(drawdown_gate.get("reason") or "max_drawdown_degraded_too_much"),
                )
        else:
            drawdown_gate = {
                "passed": True,
                "reason": "",
                "skipped": True,
                "skip_reason": "incumbent_or_challenger_primary_window_missing",
            }
            _append_unique_reason(
                diagnostic_flags,
                "max_drawdown_gate_skipped_due_to_missing_primary_window_metrics",
            )
        cost_tol = float(compare_cfg.get("turnover_cost_degrade_tolerance") or 0.0)
        if challenger_primary_window_turnover_cost > (incumbent_primary_window_turnover_cost + cost_tol):
            _append_unique_reason(diagnostic_flags, "turnover_cost_degraded_too_much")
        eval_equivalent_delta_min = thresholds.get("profitability_after_fee_delta_min")
        if (
            eval_equivalent_delta_min is not None
            and isinstance(rolling_20d_profitability_after_fee_delta, (int, float))
            and rolling_20d_profitability_after_fee_delta < _safe_float(eval_equivalent_delta_min, -999.0)
        ):
            _append_unique_reason(hard_failures, "rolling_20d_profitability_after_fee_delta_negative")
        recent_severe_floor = thresholds.get("recent_profitability_after_fee_severe_floor")
        if (
            recent_severe_floor is not None
            and profitability_after_fee < 0.0
            and challenger_absolute_recent_profitability_after_fee < _safe_float(recent_severe_floor, -999.0)
        ):
            _append_unique_reason(hard_failures, "profitability_after_fee_negative_with_recent_cliff")
        if win_rate_delta <= _safe_float(thresholds.get("win_rate_delta_floor"), -0.03):
            _append_unique_reason(diagnostic_flags, "win_rate_delta_below_floor")
    else:
        if profitability_after_fee < 0.0:
            _append_unique_reason(hard_failures, "profitability_after_fee_negative_without_incumbent")
        if isinstance(rolling_20d_profitability_after_fee, (int, float)) and rolling_20d_profitability_after_fee < 0.0:
            _append_unique_reason(hard_failures, "rolling_20d_profitability_after_fee_negative_without_incumbent")
    if str(decision.get("reason") or "") == "observation_schema_lifecycle_not_formal":
        _append_unique_reason(hard_failures, "observation_schema_lifecycle_not_formal")
    hard_passed = len(hard_failures) == 0
    model_gate_score_delta = (
        None if not isinstance(incumbent_candidate, dict) else float(model_challenger_total - model_incumbent_total)
    )
    model_gate_score_passed = bool(
        model_challenger_total >= _safe_float(thresholds.get("challenger_total_score_min"), 60.0)
        and (
            model_gate_score_delta is None
            or model_gate_score_delta >= _safe_float(thresholds.get("score_delta_min"), 2.0)
        )
    )
    model_gate_passed = bool(hard_passed and model_gate_score_passed)
    model_gate_reason = (
        "model_gate_passed"
        if model_gate_passed
        else str(
            hard_failures[0]
            if hard_failures
            else (
                "model_gate_score_below_threshold"
                if not model_gate_score_passed
                else str(decision.get("reason") or "keep_incumbent")
            )
        )
    )
    legacy_score_delta = (
        None if not isinstance(incumbent_candidate, dict) else float(legacy_challenger_total - legacy_incumbent_total)
    )
    legacy_score_passed = bool(
        legacy_challenger_total >= _safe_float(legacy_thresholds.get("challenger_total_score_min"), 60.0)
        and (
            legacy_score_delta is None
            or legacy_score_delta >= _safe_float(legacy_thresholds.get("score_delta_min"), 2.0)
        )
    )
    release_gate_mode = str(
        legacy_gate_profile.get("mode") or release_gate_version or _UNIFIED_CHAMPION_REPLACE_GATE_VERSION
    )
    release_gate_passed = bool(hard_passed and legacy_score_passed)
    release_gate_decision_reason = (
        "unified_release_gate_passed"
        if release_gate_passed
        else str(
            hard_failures[0]
            if hard_failures
            else (
                "release_gate_score_below_threshold"
                if not legacy_score_passed
                else str(decision.get("reason") or "keep_incumbent")
            )
        )
    )
    business_advisory_payload = _build_business_advisory_payload(
        challenger_summary=dict(challenger_summary or {}),
        incumbent_summary=dict(incumbent_summary or {}),
    )
    legacy_decision = {
        "decision": str(decision.get("decision") or ""),
        "promoted": bool(decision.get("promoted")),
        "reason": str(decision.get("reason") or ""),
        "decision_reasons": list(decision.get("decision_reasons") or []),
    }
    updated = {
        **decision,
        "legacy_compare_decision": dict(legacy_decision),
        "legacy_compare_promoted": bool(legacy_decision.get("promoted")),
        "legacy_compare_reason": str(legacy_decision.get("reason") or ""),
        "model_gate_version": str(model_gate_profile.get("version") or _MODEL_GATE_VERSION_V1),
        "model_gate_profile_id": str(model_gate_profile.get("profile_id") or ""),
        "model_gate_passed": bool(model_gate_passed),
        "model_gate_reason": str(model_gate_reason),
        "model_gate_score": float(model_challenger_total),
        "model_gate_incumbent_score": (
            float(model_incumbent_total) if isinstance(incumbent_candidate, dict) else None
        ),
        "model_gate_score_delta": (
            float(model_gate_score_delta) if model_gate_score_delta is not None else None
        ),
        "model_gate_metric_breakdown": {
            **dict(model_breakdown),
            "hard_failures": list(hard_failures),
            "diagnostic_flags": list(diagnostic_flags),
            "thresholds": dict(thresholds),
            "deltas": {
                "profitability_after_fee": float(profitability_delta),
                "rolling_20d_profitability_after_fee": (
                    float(rolling_20d_profitability_after_fee_delta)
                    if isinstance(rolling_20d_profitability_after_fee_delta, (int, float))
                    else None
                ),
                "primary_window_profitability_after_fee": (
                    float(primary_window_profitability_delta)
                    if isinstance(primary_window_profitability_delta, (int, float))
                    else None
                ),
                "secondary_window_profitability_after_fee": (
                    float(secondary_window_profitability_delta)
                    if isinstance(secondary_window_profitability_delta, (int, float))
                    else None
                ),
                "tertiary_window_profitability_after_fee": (
                    float(tertiary_window_profitability_delta)
                    if isinstance(tertiary_window_profitability_delta, (int, float))
                    else None
                ),
                "recent_profitability_after_fee": float(recent_profitability_delta),
                "risk_adjusted_return_mean": float(risk_adjusted_return_delta),
                "max_drawdown_mean": float(max_drawdown_delta),
                "win_rate_mean": float(win_rate_delta),
                "turnover_cost_ratio": float(turnover_cost_delta),
            },
            "interpretability_metrics": {
                "rolling_20d_profitability_after_fee": rolling_20d_profitability_after_fee,
                "rolling_20d_profitability_after_fee_source": str(rolling_20d_profitability_after_fee_source),
                "incumbent_rolling_20d_profitability_after_fee": incumbent_rolling_20d_profitability_after_fee,
                "incumbent_rolling_20d_profitability_after_fee_source": str(
                    incumbent_rolling_20d_profitability_after_fee_source
                ),
            },
            "gate_profile": {
                "version": str(model_gate_profile.get("version") or _MODEL_GATE_VERSION_V1),
                "profile_id": str(model_gate_profile.get("profile_id") or ""),
                "trader_type": str(model_gate_profile.get("trader_type") or ""),
                "window_metric_keys": dict(model_gate_profile.get("window_metric_keys") or {}),
                "score_weights": dict(model_gate_profile.get("score_weights") or {}),
                "window_score_ranges": dict(model_gate_profile.get("window_score_ranges") or {}),
                "max_drawdown_compensation": dict(model_gate_profile.get("max_drawdown_compensation") or {}),
            },
            "max_drawdown_gate": dict(drawdown_gate),
        },
        "business_advisory_version": str(
            business_advisory_payload.get("business_advisory_version") or _BUSINESS_ADVISORY_VERSION_V1
        ),
        "business_advisory_profile_id": str(business_advisory_payload.get("business_advisory_profile_id") or ""),
        "business_advisory_level": str(business_advisory_payload.get("business_advisory_level") or "none"),
        "business_advisory_reasons": list(business_advisory_payload.get("business_advisory_reasons") or []),
        "business_advisory_metrics": dict(business_advisory_payload.get("business_advisory_metrics") or {}),
        "release_gate_mode": str(release_gate_mode),
        "release_gate_hard_passed": bool(hard_passed),
        "release_gate_passed": bool(release_gate_passed),
        "release_gate_total_score": float(legacy_challenger_total),
        "release_gate_incumbent_total_score": (
            float(legacy_incumbent_total) if isinstance(incumbent_candidate, dict) else None
        ),
        "release_gate_score_delta": (float(legacy_score_delta) if legacy_score_delta is not None else None),
        "release_gate_decision_reason": str(release_gate_decision_reason),
        "release_gate_metric_breakdown": {
            **dict(legacy_breakdown),
            "hard_failures": list(hard_failures),
            "diagnostic_flags": list(diagnostic_flags),
            "thresholds": dict(legacy_thresholds),
            "deltas": {
                "profitability_after_fee": float(profitability_delta),
                "recent_profitability_after_fee": float(recent_profitability_delta),
                "max_drawdown_mean": float(max_drawdown_delta),
                "win_rate_mean": float(win_rate_delta),
                "turnover_cost_ratio": float(turnover_cost_delta),
            },
            "gate_profile": {
                "mode": str(legacy_gate_profile.get("mode") or ""),
                "score_weights": dict(legacy_gate_profile.get("score_weights") or {}),
            },
        },
    }
    if model_gate_passed:
        if not isinstance(incumbent_candidate, dict):
            updated["decision"] = "promote_initial_incumbent"
            updated["reason"] = "model_gate_passed"
            updated["decision_reasons"] = ["model_gate_passed", "no_incumbent_available"]
        else:
            updated["decision"] = "promote"
            updated["reason"] = "model_gate_passed"
            updated["decision_reasons"] = ["model_gate_passed"]
        updated["promoted"] = True
    else:
        updated["decision"] = "keep_incumbent"
        updated["promoted"] = False
        fallback_reason = str(model_gate_reason)
        if fallback_reason == "model_gate_score_below_threshold" and not release_gate_passed:
            fallback_reason = str(release_gate_decision_reason)
        updated["reason"] = str(fallback_reason)
        updated["decision_reasons"] = [str(fallback_reason)]
    if lane == _PERIODIC_SCRATCH_CHALLENGER_LANE:
        updated["training_release_lane"] = _PERIODIC_SCRATCH_CHALLENGER_LANE
    return updated


def _evaluate_promotion_decision(
    *,
    challenger_artifact_id: str,
    challenger_summary: dict[str, Any],
    incumbent_candidate: dict[str, Any] | None,
    compare_cfg: dict[str, Any],
    training_release_lane: str | None = None,
    release_gate_version: str | None = None,
) -> dict[str, Any]:
    compare_formula = _build_compare_formula_payload(compare_cfg)
    challenger_score, challenger_profitability_metric_used = _compute_compare_score_with_details(
        challenger_summary, compare_cfg
    )
    challenger_compare_status = str(challenger_summary.get("status") or "ready").strip().lower()

    if challenger_compare_status != "ready":
        return _apply_training_release_gate(
            promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_compare_summary_not_ready",
            "decision_reasons": ["challenger_compare_summary_not_ready"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, dict)
                else ""
            ),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
            },
            challenger_summary=dict(challenger_summary),
            incumbent_candidate=incumbent_candidate,
            compare_cfg=compare_cfg,
            training_release_lane=training_release_lane,
            release_gate_version=release_gate_version,
        )

    if not bool(challenger_summary.get("quality_gate_passed")):
        return _apply_training_release_gate(
            promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_quality_gate_failed",
            "decision_reasons": ["challenger_quality_gate_failed"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, dict)
                else ""
            ),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
            },
            challenger_summary=dict(challenger_summary),
            incumbent_candidate=incumbent_candidate,
            compare_cfg=compare_cfg,
            training_release_lane=training_release_lane,
            release_gate_version=release_gate_version,
        )
    if not bool(challenger_summary.get("evidence_gate_passed")):
        return _apply_training_release_gate(
            promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_evidence_gate_failed",
            "decision_reasons": ["challenger_evidence_gate_failed"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, dict)
                else ""
            ),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
            },
            challenger_summary=dict(challenger_summary),
            incumbent_candidate=incumbent_candidate,
            compare_cfg=compare_cfg,
            training_release_lane=training_release_lane,
            release_gate_version=release_gate_version,
        )

    if not isinstance(incumbent_candidate, dict):
        return _apply_training_release_gate(
            promotion_decision={
            "decision": "promote_initial_incumbent",
            "promoted": True,
            "reason": "no_incumbent_available",
            "decision_reasons": ["no_incumbent_available"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "challenger_compare_summary": dict(challenger_summary),
            "challenger_compare_score": float(challenger_score),
            "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
            "compare_score_formula": compare_formula,
            "rollback_ready": True,
            },
            challenger_summary=dict(challenger_summary),
            incumbent_candidate=incumbent_candidate,
            compare_cfg=compare_cfg,
            training_release_lane=training_release_lane,
            release_gate_version=release_gate_version,
        )

    incumbent_summary = (
        incumbent_candidate.get("summary") if isinstance(incumbent_candidate.get("summary"), dict) else {}
    )
    incumbent_score_fallback, incumbent_profitability_metric_used = _compute_compare_score_with_details(
        incumbent_summary, compare_cfg
    )
    incumbent_score = float(incumbent_candidate.get("compare_score") or incumbent_score_fallback)
    decision_reasons: list[str] = []

    model_gate_profile = _resolve_model_gate_profile(
        challenger_summary=dict(challenger_summary or {}),
        release_gate_version=release_gate_version,
    )
    model_window_metric_keys = (
        model_gate_profile.get("window_metric_keys") if isinstance(model_gate_profile.get("window_metric_keys"), dict) else {}
    )
    primary_window_key = str(model_window_metric_keys.get("primary") or "")
    secondary_window_key = str(model_window_metric_keys.get("secondary") or "")
    challenger_primary_window_profitability, _, _ = _resolve_window_eval_summary(challenger_summary, primary_window_key)
    incumbent_primary_window_profitability, _, _ = _resolve_window_eval_summary(incumbent_summary, primary_window_key)
    challenger_secondary_window_profitability, _, _ = _resolve_window_eval_summary(challenger_summary, secondary_window_key)
    incumbent_secondary_window_profitability, _, _ = _resolve_window_eval_summary(incumbent_summary, secondary_window_key)
    tertiary_window_key = str(model_window_metric_keys.get("tertiary") or "")
    challenger_tertiary_window_profitability, _, _ = _resolve_window_eval_summary(challenger_summary, tertiary_window_key)
    incumbent_tertiary_window_profitability, _, _ = _resolve_window_eval_summary(incumbent_summary, tertiary_window_key)
    challenger_primary_window_rar, _, _ = _resolve_window_eval_metric(
        challenger_summary,
        primary_window_key,
        metric_key="risk_adjusted_return_mean",
        fallback_summary_key="risk_adjusted_return_mean",
        default=0.0,
    )
    incumbent_primary_window_rar, _, _ = _resolve_window_eval_metric(
        incumbent_summary,
        primary_window_key,
        metric_key="risk_adjusted_return_mean",
        fallback_summary_key="risk_adjusted_return_mean",
        default=0.0,
    )
    primary_window_profitability_delta = _optional_metric_delta(
        challenger_primary_window_profitability,
        incumbent_primary_window_profitability,
    )
    secondary_window_profitability_delta = _optional_metric_delta(
        challenger_secondary_window_profitability,
        incumbent_secondary_window_profitability,
    )
    tertiary_window_profitability_delta = _optional_metric_delta(
        challenger_tertiary_window_profitability,
        incumbent_tertiary_window_profitability,
    )
    if all(
        isinstance(delta, (int, float))
        for delta in (
            primary_window_profitability_delta,
            secondary_window_profitability_delta,
            tertiary_window_profitability_delta,
        )
    ):
        drawdown_gate = _evaluate_max_drawdown_gate(
            challenger_summary=dict(challenger_summary or {}),
            incumbent_summary=dict(incumbent_summary or {}),
            compare_cfg=dict(compare_cfg or {}),
            gate_profile=dict(model_gate_profile or {}),
            primary_window_profitability_delta=float(primary_window_profitability_delta),
            secondary_window_profitability_delta=float(secondary_window_profitability_delta),
            tertiary_window_profitability_delta=float(tertiary_window_profitability_delta),
            risk_adjusted_return_delta=float(
                challenger_primary_window_rar - incumbent_primary_window_rar
            ),
            challenger_primary_window_rar=float(challenger_primary_window_rar),
        )
        if not bool(drawdown_gate.get("passed")):
            decision_reasons.append(str(drawdown_gate.get("reason") or "max_drawdown_degraded_too_much"))
    else:
        decision_reasons.append("window_profitability_missing_for_drawdown_gate")

    cost_tol = float(compare_cfg.get("turnover_cost_degrade_tolerance") or 0.0)
    if _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0) > (
        _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0) + cost_tol
    ):
        decision_reasons.append("turnover_cost_degraded_too_much")

    improvement = float(challenger_score - incumbent_score)
    min_improvement = float(compare_cfg.get("min_improvement_threshold") or 0.0)
    promoted = (not decision_reasons) and improvement >= min_improvement
    if not promoted and not decision_reasons:
        decision_reasons.append("score_improvement_below_threshold")

    return _apply_training_release_gate(
        promotion_decision={
        "decision": "promote" if promoted else "keep_incumbent",
        "promoted": bool(promoted),
        "reason": "challenger_outperforms_incumbent" if promoted else str(decision_reasons[0]),
        "decision_reasons": list(decision_reasons or ["challenger_outperforms_incumbent"]),
        "challenger_artifact_id": str(challenger_artifact_id),
        "incumbent_artifact_id": str(incumbent_candidate.get("artifact_id") or ""),
        "challenger_compare_summary": dict(challenger_summary),
        "incumbent_compare_summary": dict(incumbent_summary),
        "challenger_compare_score": float(challenger_score),
        "challenger_profitability_metric_used": str(challenger_profitability_metric_used),
        "incumbent_compare_score": float(incumbent_score),
        "incumbent_profitability_metric_used": str(incumbent_profitability_metric_used),
        "score_improvement": float(improvement),
        "compare_score_formula": compare_formula,
        "rollback_ready": True,
        },
        challenger_summary=dict(challenger_summary),
        incumbent_candidate=incumbent_candidate,
        compare_cfg=compare_cfg,
        training_release_lane=training_release_lane,
        release_gate_version=release_gate_version,
    )


def _apply_observation_schema_lifecycle_promotion_guard(
    *,
    promotion_decision: dict[str, Any] | None,
    observation_schema_lifecycle: str | None,
) -> dict[str, Any]:
    decision = dict(promotion_decision or {})
    lifecycle = str(observation_schema_lifecycle or "").strip().lower()
    if lifecycle in {"", "formal"}:
        return decision
    if not bool(decision.get("promoted")):
        decision["observation_schema_lifecycle"] = str(lifecycle)
        return decision
    original_decision = dict(decision)
    return {
        **decision,
        "decision": "keep_incumbent",
        "promoted": False,
        "reason": "observation_schema_lifecycle_not_formal",
        "decision_reasons": ["observation_schema_lifecycle_not_formal"],
        "observation_schema_lifecycle": str(lifecycle),
        "candidate_schema_original_decision": original_decision,
    }


def _evaluate_registry_write_gate(
    *,
    promotion_decision: dict[str, Any] | None,
    challenger_summary: dict[str, Any] | None,
    runtime_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    promotion_decision = promotion_decision if isinstance(promotion_decision, dict) else {}
    challenger_summary = challenger_summary if isinstance(challenger_summary, dict) else {}
    runtime_metadata = runtime_metadata if isinstance(runtime_metadata, dict) else {}
    compare_status = str(challenger_summary.get("status") or "ready").strip().lower()
    promotion_reason = str(promotion_decision.get("reason") or "").strip().lower()
    training_release_lane = str(runtime_metadata.get("training_release_lane") or "").strip().lower()
    request_purpose = str(runtime_metadata.get("request_purpose") or "").strip().lower()
    diagnostic_only = _is_registry_write_diagnostic_only(runtime_metadata)
    baseline_as_of_date = _parse_iso_date(runtime_metadata.get("compare_baseline_as_of_date"))
    current_as_of_date = _parse_iso_date(runtime_metadata.get("as_of_date"))
    has_compare_baseline_identity = any(
        str(runtime_metadata.get(key) or "").strip()
        for key in (
            "compare_baseline_run_id",
            "compare_baseline_artifact_id",
            "compare_baseline_manifest_path",
        )
    )
    baseline_source = str(runtime_metadata.get("compare_baseline_source") or "").strip().lower()
    has_compare_baseline_identity = bool(
        has_compare_baseline_identity or (baseline_source and baseline_source not in {"none", "disabled_by_metadata"})
    )
    if training_release_lane == "research_only":
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "research_only_lane_forbids_registry_write",
            "compare_summary_status": str(compare_status or "unknown"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
        }
    if bool(diagnostic_only):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "diagnostic_only_forbids_registry_write",
            "compare_summary_status": str(compare_status or "unknown"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": True,
        }
    if compare_status != "ready" or promotion_reason == "challenger_compare_summary_not_ready":
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "compare_summary_not_ready",
            "compare_summary_status": str(compare_status or "unknown"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
        }
    if has_compare_baseline_identity and current_as_of_date is not None and baseline_as_of_date is None:
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "compare_baseline_as_of_date_missing",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
            "current_as_of_date": current_as_of_date.isoformat(),
        }
    if baseline_as_of_date is not None and current_as_of_date is not None and baseline_as_of_date != current_as_of_date:
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "compare_baseline_as_of_date_mismatch",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
            "compare_baseline_as_of_date": baseline_as_of_date.isoformat(),
            "current_as_of_date": current_as_of_date.isoformat(),
        }
    if not bool(promotion_decision.get("promoted")):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "promotion_decision_not_promoted",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
        }
    return {
        "allowed": True,
        "status": "allowed",
        "reason": "promotion_and_compare_summary_ready",
        "compare_summary_status": str(compare_status),
        "training_release_lane": str(training_release_lane),
        "request_purpose": str(request_purpose),
        "diagnostic_only": bool(diagnostic_only),
    }


__all__ = [
    "_build_compare_formula_payload",
    "_build_eval_compare_summary",
    "_compute_compare_score",
    "_compute_compare_score_with_details",
    "_apply_training_release_gate",
    "_apply_observation_schema_lifecycle_promotion_guard",
    "_build_business_advisory_payload",
    "_build_model_gate_metric_breakdown",
    "_evaluate_promotion_decision",
    "_evaluate_registry_write_gate",
    "_resolve_compare_config",
    "_resolve_business_advisory_profile",
    "_resolve_compare_profitability_metric",
    "_resolve_model_gate_profile",
]

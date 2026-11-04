"""
文件路径：zservices/training/rl_training_runtime_promotion.py
文件名：rl_training_runtime_promotion.py
文件职责：
- 承载 `rl_training_runtime.py` 中 compare summary、promotion decision、registry write gate 相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为正式训练入口；
- 不读取、不写入 runtime_data，不改变模型训练、reward、observation、动作空间或 registry 落盘路径；registry write gate 仅复用显式、可审计的比较身份和新鲜度事实。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import SupportsFloat, SupportsIndex

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_SERVING_DATE_SEMANTICS,
)
from zservices.training.rl_training_runtime_schedule import (
    _parse_iso_date,
    _resolve_formal_temporal_oos_status,
    _resolve_sector_calibration_temporal_status,
    extract_policy_raw_consensus_identity,
    validate_cross_seed_training_input_identity,
)

_FORMAL_CHALLENGER_LANE = "formal_challenger"
_UNIFIED_CHAMPION_REPLACE_GATE_VERSION = "unified_champion_replace_gate_v1"
_UNIFIED_CHAMPION_REPLACE_GATE_VERSION_STABLE = "unified_champion_replace_gate_v1_stable"
_MODEL_GATE_VERSION_V1 = "rl_model_gate_v1"
_MODEL_GATE_VERSION_V2 = "rl_model_gate_v2"
_BUSINESS_ADVISORY_VERSION_V1 = "rl_business_advisory_v1"
READONLY_PROMOTION_EXCEPTIONS = (TypeError, ValueError, OverflowError, AttributeError, KeyError)
JsonDict = dict[str, object]


def _safe_float(v: object, default: float) -> float:
    try:
        if v is None:
            return float(default)
        if isinstance(v, str | SupportsFloat | SupportsIndex):
            return float(v)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return float(default)


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _as_dict(value: object) -> JsonDict:
    if isinstance(value, Mapping):
        return dict(value)
    return {}


def _resolve_compare_config(meta: object) -> JsonDict:
    meta = _as_dict(meta)
    weights_raw = _as_dict(meta.get("compare_score_weights"))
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


def _build_compare_formula_payload(compare_cfg: Mapping[str, object]) -> JsonDict:
    return {
        "type": "weighted_score_v1",
        "weights": _as_dict(compare_cfg.get("weights")),
        "win_rate_metric_name": "positive_day_rate",
        "trade_win_rate_metric_name": "trade_win_rate",
        "min_improvement_threshold": _safe_float(compare_cfg.get("min_improvement_threshold"), 0.0),
        "max_drawdown_degrade_tolerance": _safe_float(compare_cfg.get("max_drawdown_degrade_tolerance"), 0.0),
        "turnover_cost_degrade_tolerance": _safe_float(compare_cfg.get("turnover_cost_degrade_tolerance"), 0.0),
    }


def _build_eval_compare_summary(
    *,
    eval_metrics: Mapping[str, object],
    quality_passed: bool,
    evidence_gate: Mapping[str, object],
) -> JsonDict:
    eval_metrics = eval_metrics if isinstance(eval_metrics, Mapping) else {}
    cost_diag = _as_dict(eval_metrics.get("cost_diagnostics"))
    action_diag = _as_dict(eval_metrics.get("action_diagnostics"))
    fee_ratio = _as_dict(cost_diag.get("estimated_fees_ratio_of_notional"))
    errors: list[str] = []
    notes: list[str] = []
    turnover_cost_ratio = 0.0
    turnover_cost_ratio_source = "default_zero_missing_cost_diagnostics"
    try:
        fee_ratio_value = fee_ratio.get("realistic_with_min_commission")
        if fee_ratio_value is None:
            executed = _as_dict(cost_diag.get("executed"))
            notional_total = executed.get("notional_total")
            estimated_fees_abs = _as_dict(cost_diag.get("estimated_fees_abs"))
            estimated_fees_realistic = estimated_fees_abs.get("realistic_with_min_commission")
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
            turnover_cost_ratio = _safe_float(fee_ratio_value, 0.0)
            turnover_cost_ratio_source = (
                "cost_diagnostics.estimated_fees_ratio_of_notional.realistic_with_min_commission"
            )
    except READONLY_PROMOTION_EXCEPTIONS as exc:
        errors.append(f"turnover_cost_ratio_parse_failed:{exc}")
    cost_diag_status = str(cost_diag.get("status") or ("missing" if not cost_diag else "ready"))
    cost_diag_errors = [str(x) for x in _list_or_empty(cost_diag.get("errors")) if str(x)]
    action_diag_state = _as_dict(action_diag.get("diagnostics_state"))
    action_diag_status = str(
        action_diag_state.get("status")
        or action_diag.get("status")
        or ("missing" if not action_diag else "ready")
    )
    action_diag_errors = [str(x) for x in _list_or_empty(action_diag.get("errors")) if str(x)]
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
            profitability_after_fee_estimate = _as_dict(eval_metrics.get("profitability_after_fee_estimate"))
            profitability_after_fee_est = profitability_after_fee_estimate.get("realistic_with_min_commission")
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
        "profitability_mean": _safe_float(eval_metrics.get("profitability_mean"), 0.0),
        "profitability_after_fee": (
            float(profitability_after_fee) if isinstance(profitability_after_fee, (int, float)) else None
        ),
        "profitability_after_fee_source": str(profitability_after_fee_source),
        "profit_factor_mean": _safe_float(
            eval_metrics.get("profit_factor_mean")
            if eval_metrics.get("profit_factor_mean") is not None
            else eval_metrics.get("profit_factor"),
            0.0,
        ),
        "risk_adjusted_return_mean": _safe_float(eval_metrics.get("risk_adjusted_return_mean"), 0.0),
        "max_drawdown_mean": _safe_float(eval_metrics.get("max_drawdown_mean"), 0.0),
        "win_rate_mean": _safe_float(eval_metrics.get("win_rate_mean"), 0.0),
        "positive_day_rate_mean": _safe_float(
            eval_metrics.get("positive_day_rate_mean")
            if eval_metrics.get("positive_day_rate_mean") is not None
            else eval_metrics.get("win_rate_mean"),
            0.0,
        ),
        "trade_win_rate_mean": _safe_float(eval_metrics.get("trade_win_rate_mean"), 0.0),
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


def _resolve_compare_profitability_metric(summary: object) -> tuple[float, str]:
    summary = _as_dict(summary)
    profitability_after_fee = summary.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), "profitability_after_fee"
    return 0.0, "profitability_after_fee_missing"


def _resolve_compare_score_profitability_metric(summary: object) -> tuple[float, str]:
    return _resolve_compare_profitability_metric(summary)


def _resolve_recent_profitability_metric(summary: object) -> tuple[float, str]:
    summary = _as_dict(summary)
    recent_profitability_after_fee = summary.get("recent_profitability_after_fee")
    if isinstance(recent_profitability_after_fee, (int, float)):
        return float(recent_profitability_after_fee), "recent_profitability_after_fee"
    return 0.0, "recent_profitability_after_fee_missing"


def _resolve_summary_metric(
    summary: object,
    *,
    metric_key: str,
    default: float = 0.0,
) -> tuple[float, str]:
    summary = _as_dict(summary)
    value = summary.get(metric_key)
    if isinstance(value, (int, float)):
        return float(value), f"summary.{metric_key}"
    return float(default), f"summary_missing:{metric_key}"


def _compute_compare_score_with_details(summary: object, compare_cfg: object) -> tuple[float, str]:
    summary = _as_dict(summary)
    compare_cfg = _as_dict(compare_cfg)
    weights = _as_dict(compare_cfg.get("weights"))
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


def _compute_compare_score(summary: Mapping[str, object], compare_cfg: Mapping[str, object]) -> float:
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
    if lane == _FORMAL_CHALLENGER_LANE:
        return lane
    return ""


def _is_registry_write_diagnostic_only(runtime_metadata: Mapping[str, object] | None) -> bool:
    meta = runtime_metadata if isinstance(runtime_metadata, Mapping) else {}
    request_purpose = str(meta.get("request_purpose") or "").strip().lower()
    schedule_meta = _as_dict(meta.get("__schedule_meta__"))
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


def _resolve_formal_promotion_metric_scope(
    challenger_summary: Mapping[str, object],
) -> str:
    """Return the evidence scope of metrics used by a formal candidate."""
    explicit = str(challenger_summary.get("promotion_metric_scope") or "").strip().lower()
    if explicit in {"recent_fair25d", "post_training_oos", "overlap_diagnostic"}:
        return explicit
    # The scope is part of the persisted compare contract. Do not infer it
    # from a separate temporal field: legacy/flattened payloads can carry
    # valid-looking dates while their summary metrics came from overlap.
    return "unavailable"


def _resolve_recent_fair25d_freshness_status(
    challenger_summary: Mapping[str, object],
) -> tuple[str, str]:
    """Validate explicit freshness facts required by the recent-F25D lane."""
    facts = _as_dict(challenger_summary.get("promotion_metric_scope_facts"))
    if not facts:
        # Sidecar writers historically nested normalized fields under
        # ``compare_summary``.  Read that existing shape without inferring
        # freshness from filenames or window dates.
        facts = _as_dict(
            _as_dict(challenger_summary.get("compare_summary")).get(
                "promotion_metric_scope_facts"
            )
        )
    if str(facts.get("freshness_status") or "").strip().lower() != "ok":
        return "unavailable", "recent_fair25d_freshness_status_missing"
    if (
        str(facts.get("preflight_status") or "").strip().lower() != "success"
        or str(facts.get("freshness_source") or "").strip()
        != "recent_fair25d_preflight.latest_complete_trade_date"
    ):
        return "unavailable", "recent_fair25d_preflight_source_invalid"
    latest_mature = str(
        facts.get("latest_mature_trading_day")
        or facts.get("latest_completed_trading_day")
        or ""
    ).strip()
    window_end = str(facts.get("evaluation_end") or facts.get("compare_window_end") or "").strip()
    window_start = str(facts.get("evaluation_window_start") or "").strip()
    training_as_of = str(facts.get("training_as_of_date") or "").strip()
    summary_window_end = str(
        challenger_summary.get("window_end")
        or challenger_summary.get("compare_window_end")
        or _as_dict(challenger_summary.get("compare_summary")).get("window_end")
        or _as_dict(challenger_summary.get("compare_summary")).get("compare_window_end")
        or ""
    ).strip()
    summary_window_start = str(
        challenger_summary.get("window_start")
        or challenger_summary.get("compare_window_start")
        or _as_dict(challenger_summary.get("compare_summary")).get("window_start")
        or _as_dict(challenger_summary.get("compare_summary")).get("compare_window_start")
        or ""
    ).strip()
    raw_lag = facts.get("trading_day_lag")
    raw_max_lag = facts.get("max_trading_day_lag", 3)
    if type(raw_lag) is not int or type(raw_max_lag) is not int:
        return "unavailable", "recent_fair25d_trading_day_lag_missing"
    lag = raw_lag
    max_lag = raw_max_lag
    if not latest_mature or not window_end or not window_start or not training_as_of:
        return "unavailable", "recent_fair25d_freshness_dates_missing"
    latest_date = _parse_iso_date(latest_mature)
    window_end_date = _parse_iso_date(window_end)
    window_start_date = _parse_iso_date(window_start)
    training_date = _parse_iso_date(training_as_of)
    if (
        latest_date is None
        or window_end_date is None
        or window_start_date is None
        or training_date is None
        or window_end_date > latest_date
        or window_start_date >= window_end_date
        or not summary_window_end
        or summary_window_end != window_end
        or not summary_window_start
        or summary_window_start != window_start
    ):
        return "unavailable", "recent_fair25d_freshness_dates_invalid"
    temporal_status = str(facts.get("temporal_status") or "").strip().lower()
    expected_temporal_status = (
        "research_current_overlap"
        if window_start_date <= training_date
        else "ok"
    )
    if temporal_status and temporal_status != expected_temporal_status:
        return "unavailable", "recent_fair25d_temporal_status_mismatch"
    if expected_temporal_status == "research_current_overlap" and not temporal_status:
        return "unavailable", "recent_fair25d_temporal_status_missing"
    raw_calendar_days = facts.get("calendar_trading_days")
    calendar_days: list[str] = []
    if isinstance(raw_calendar_days, list):
        for value in raw_calendar_days:
            parsed = _parse_iso_date(value)
            if parsed is None or parsed.isoformat() != str(value):
                return "unavailable", "recent_fair25d_calendar_dates_invalid"
            calendar_days.append(parsed.isoformat())
    if (
        max_lag != 3
        or lag < 0
        or lag > max_lag
        or not calendar_days
        or calendar_days != sorted(set(calendar_days))
        or calendar_days[0] != window_end
        or calendar_days[-1] != latest_mature
        or len(calendar_days) - 1 != lag
        or temporal_status not in {"", "ok", "research_current_overlap"}
    ):
        return "stale", "recent_fair25d_window_older_than_three_trading_days"
    if str(facts.get("selection_policy") or "").strip().lower() != "pre_registered_single_candidate":
        return "unavailable", "recent_fair25d_selection_policy_missing"
    return "ok", "recent_fair25d_fresh_and_pre_registered"


def _resolve_recent_fair25d_compare_binding_status(
    *,
    summary: Mapping[str, object],
    compare: Mapping[str, object],
    training_as_of_date: object,
) -> tuple[str, str]:
    compare_summary = _as_dict(compare.get("compare_summary"))
    facts = _as_dict(compare.get("promotion_metric_scope_facts")) or _as_dict(
        compare_summary.get("promotion_metric_scope_facts")
    ) or _as_dict(summary.get("promotion_metric_scope_facts"))
    bound_summary: dict[str, object] = {**compare_summary, **summary}
    bound_summary["promotion_metric_scope_facts"] = facts
    bound_summary["window_start"] = str(compare.get("compare_window_start") or "")
    bound_summary["window_end"] = str(compare.get("compare_window_end") or "")
    status, reason = _resolve_recent_fair25d_freshness_status(bound_summary)
    if status != "ok":
        return status, reason
    actual_training_date = _parse_iso_date(training_as_of_date)
    facts_training_date = _parse_iso_date(facts.get("training_as_of_date"))
    if actual_training_date is None or facts_training_date != actual_training_date:
        return "unavailable", "recent_fair25d_training_cutoff_binding_invalid"
    return "ok", "recent_fair25d_compare_binding_valid"


def _normalize_trader_type(raw: object) -> str:
    trader_type = str(raw or "").strip().lower()
    if trader_type in {"stable", "trend", "opportunistic", "explorer"}:
        return trader_type
    return "trend"


def _resolve_window_score_range(
    window_score_ranges: object,
    window_name: str,
    *,
    fallback_range: object,
) -> dict[str, float]:
    window_score_ranges = _as_dict(window_score_ranges)
    fallback_range = _as_dict(fallback_range)
    raw = _as_dict(window_score_ranges.get(window_name))
    return {
        "min": _safe_float(raw.get("min"), _safe_float(fallback_range.get("min"), -0.20)),
        "max": _safe_float(raw.get("max"), _safe_float(fallback_range.get("max"), 0.20)),
    }


def _evaluate_max_drawdown_gate(
    *,
    challenger_summary: Mapping[str, object],
    incumbent_summary: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    gate_profile: Mapping[str, object],
    primary_window_profitability_delta: float,
    secondary_window_profitability_delta: float,
    tertiary_window_profitability_delta: float,
    risk_adjusted_return_delta: float,
    challenger_primary_window_rar: float,
) -> JsonDict:
    compensation = _as_dict(gate_profile.get("max_drawdown_compensation"))
    legacy_tol = _safe_float(compare_cfg.get("max_drawdown_degrade_tolerance"), 0.0)
    allow_compensation = bool(compensation.get("allow_compensation", True))
    soft_tol = _safe_float(compensation.get("soft_tol"), legacy_tol)
    hard_cap = _safe_float(
        compensation.get("hard_cap"),
        soft_tol if not allow_compensation else max(soft_tol, legacy_tol),
    )
    window_metric_keys = _as_dict(gate_profile.get("window_metric_keys"))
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
    challenger_summary: Mapping[str, object],
    incumbent_summary: Mapping[str, object],
    compare_cfg: Mapping[str, object],
    gate_profile: Mapping[str, object],
    profitability_delta: float,
    risk_adjusted_return_delta: float,
    challenger_rar: float,
) -> JsonDict:
    compensation = _as_dict(gate_profile.get("max_drawdown_compensation"))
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
    support_profitability_delta = float(profitability_delta)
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


def _evaluate_relative_cross_seed_consensus(
    *,
    context: Mapping[str, object] | None,
    challenger_summary: Mapping[str, object],
    incumbent_candidate: Mapping[str, object] | None,
) -> JsonDict:
    """Require two independent paired policy RAW wins against one incumbent."""
    raw = _as_dict(context)
    prior = _as_dict(raw.get("prior"))
    current = _as_dict(raw.get("current"))
    reasons: list[str] = []
    if str(prior.get("provenance") or "") != "batch_policy_raw_repeat_result_v2":
        _append_unique_reason(reasons, "prior_repeat_provenance_missing")
    prior_identity = _as_dict(prior.get("identity"))
    current_identity = _as_dict(current)
    incumbent_artifact_id = str((incumbent_candidate or {}).get("artifact_id") or "")

    for key in ("trader_type", "repeat_group_id", "as_of_date", "candidate_snapshot_path", "candidate_snapshot_as_of_date"):
        prior_value = str(prior_identity.get(key) or "")
        current_value = str(current_identity.get(key) or "")
        if not prior_value or prior_value != current_value:
            _append_unique_reason(reasons, f"{key}_mismatch")
    if str(current_identity.get("schedule_mode") or "") != "formal":
        _append_unique_reason(reasons, "current_repeat_not_formal")
    if int(_safe_float(prior_identity.get("seed"), -1.0)) == int(_safe_float(current_identity.get("seed"), -1.0)):
        _append_unique_reason(reasons, "repeat_seed_not_independent")
    if int(_safe_float(prior_identity.get("repeat_index"), 0.0)) < 1 or int(
        _safe_float(current_identity.get("repeat_index"), 0.0)
    ) < 2:
        _append_unique_reason(reasons, "repeat_index_not_confirmed")
    if int(_safe_float(prior_identity.get("repeat_total"), 0.0)) != 2 or int(
        _safe_float(current_identity.get("repeat_total"), 0.0)
    ) != 2:
        _append_unique_reason(reasons, "formal_repeat_total_must_be_two")
    if int(_safe_float(prior_identity.get("repeat_index"), 0.0)) != 1 or int(
        _safe_float(current_identity.get("repeat_index"), 0.0)
    ) != 2:
        _append_unique_reason(reasons, "formal_repeat_identity_must_be_one_then_two")
    if str(prior_identity.get("incumbent_artifact_id") or "") != incumbent_artifact_id or not incumbent_artifact_id:
        _append_unique_reason(reasons, "incumbent_artifact_mismatch")

    prior_policy_raw = extract_policy_raw_consensus_identity(prior)
    current_policy_raw = extract_policy_raw_consensus_identity(challenger_summary)
    for label, summary, _identity, compare in (
        ("prior", _as_dict(prior.get("challenger_compare_summary")), prior_identity, _as_dict(prior.get("policy_raw_compare"))),
        ("current", challenger_summary, current_identity, _as_dict(challenger_summary.get("policy_raw_compare"))),
    ):
        # ``identity`` is the training-input identity and does not carry the
        # policy-RAW metric scope.  Read the scope from the compare payload so
        # the legacy post-training path remains the default for old sidecars.
        scope = str(extract_policy_raw_consensus_identity(compare).get("promotion_metric_scope") or "")
        if scope == "recent_fair25d":
            scope_ok = _resolve_recent_fair25d_compare_binding_status(
                summary=summary,
                compare=compare,
                training_as_of_date=_identity.get("as_of_date"),
            )[0] == "ok"
        else:
            scope_ok = False
        if not scope_ok:
            _append_unique_reason(reasons, f"{label}_policy_raw_temporal_oos_binding_invalid")
    for label, identity in (("prior", prior_policy_raw), ("current", current_policy_raw)):
        if not identity.get("bound_market_env_content_digest"):
            _append_unique_reason(reasons, f"{label}_policy_raw_bound_market_env_identity_invalid")
        if not identity.get("sector_calibration_content_digest"):
            _append_unique_reason(reasons, f"{label}_policy_raw_sector_calibration_identity_invalid")
        if not identity.get("evaluation_snapshot_input_content_digest"):
            _append_unique_reason(reasons, f"{label}_policy_raw_snapshot_input_receipt_invalid")
        if not identity.get("shared_execution_condition_content_digest"):
            _append_unique_reason(reasons, f"{label}_policy_raw_execution_condition_identity_invalid")
        if identity.get("execution_identity_scopes") != [
            "named_seat_execution_input_sha256_v2"
        ]:
            _append_unique_reason(reasons, f"{label}_policy_raw_execution_identity_v2_required")
        if str(identity.get("rl_serving_date_semantics") or "") != RL_SERVING_DATE_SEMANTICS:
            _append_unique_reason(reasons, f"{label}_policy_raw_serving_date_semantics_invalid")
        if str(identity.get("status") or "") != "ready":
            _append_unique_reason(reasons, f"{label}_policy_raw_compare_not_ready")
        if str(identity.get("winner") or "") != "challenger":
            _append_unique_reason(reasons, f"{label}_policy_raw_challenger_not_winner")
        if str(identity.get("promotion_metric_scope") or "") != "recent_fair25d":
            _append_unique_reason(
                reasons, f"{label}_policy_raw_compare_scope_invalid"
            )
        if str(identity.get("incumbent_artifact_id") or "") != incumbent_artifact_id:
            _append_unique_reason(reasons, f"{label}_policy_raw_incumbent_mismatch")
        if (
            str(identity.get("account_seed_contract_version") or "")
            != POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
        ):
            _append_unique_reason(
                reasons, f"{label}_policy_raw_equal_seat_account_contract_invalid"
            )
        if str(identity.get("rolling_account_status") or "") != "ok":
            _append_unique_reason(
                reasons, f"{label}_policy_raw_rolling_account_not_ready"
            )
        if (
            str(identity.get("rolling_account_semantics_version") or "")
            != "account_epoch_events_continuous_t1_v1"
            or int(
                _safe_float(
                    identity.get("rolling_account_effective_execution_day_count"),
                    0.0,
                )
            )
            != 25
        ):
            _append_unique_reason(
                reasons, f"{label}_policy_raw_rolling_account_contract_invalid"
            )
    for key in (
        "promotion_metric_scope",
        "incumbent_artifact_id",
        "window_start",
        "window_end",
        "account_seed_content_digest",
        "account_seed_contract_version",
        "selector_snapshot_content_digest",
        "shared_execution_condition_content_digest",
        "evaluation_snapshot_input_content_digest",
        "bound_market_env_content_digest",
        "sector_calibration_content_digest",
        "rolling_account_semantics_version",
        "rolling_account_effective_execution_day_count",
        "rolling_account_continuity_contract_digest",
    ):
        prior_value = str(prior_policy_raw.get(key) or "")
        current_value = str(current_policy_raw.get(key) or "")
        if not prior_value or prior_value != current_value:
            _append_unique_reason(reasons, f"policy_raw_cross_seed_{key}_mismatch")

    prior_selection = _as_dict(prior_identity.get("selection_identity"))
    current_selection = _as_dict(current_identity.get("selection_identity"))
    try:
        validate_cross_seed_training_input_identity(
            current=current_selection,
            prior=prior_selection,
        )
    except ValueError as exc:
        _append_unique_reason(reasons, str(exc))
    return {
        "passed": not reasons,
        "reason": "policy_raw_cross_seed_consensus_passed" if not reasons else str(reasons[0]),
        "reasons": list(reasons),
        "promotion_authority": "paired_policy_raw",
        "formal_profitability_authority": False,
        "prior_run_id": str(prior.get("run_id") or ""),
        "prior_artifact_id": str(prior.get("artifact_id") or ""),
        "current_repeat_index": int(_safe_float(current_identity.get("repeat_index"), 0.0)),
        "prior_repeat_index": int(_safe_float(prior_identity.get("repeat_index"), 0.0)),
    }


def _resolve_model_gate_profile(
    *,
    challenger_summary: Mapping[str, object],
    release_gate_version: str | None,
) -> JsonDict:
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
    profile_map: dict[str, JsonDict] = {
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
    resolved = _as_dict(profile_map.get(trader_type, profile_map["trend"]))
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
        "score_weights": _as_dict(resolved.get("score_weights")),
        "score_ranges": _as_dict(resolved.get("score_ranges")),
        "window_score_ranges": _as_dict(resolved.get("window_score_ranges")),
        "window_metric_keys": _as_dict(resolved.get("window_metric_keys")),
        "max_drawdown_compensation": _as_dict(resolved.get("max_drawdown_compensation")),
        "thresholds": _as_dict(resolved.get("thresholds")),
        "style_windows_advisory_only": bool(resolved.get("style_windows_advisory_only", False)),
    }


def _resolve_window_eval_summary(
    summary: object,
    window_key: str,
    *,
    prefer_band: bool = False,
) -> tuple[float | None, str, JsonDict]:
    summary = _as_dict(summary)
    summaries_key = (
        "trader_window_band_eval_summaries"
        if prefer_band or str(window_key).startswith("band_")
        else "trader_window_eval_summaries"
    )
    summaries = _as_dict(summary.get(summaries_key))
    node = _as_dict(summaries.get(window_key))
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
    summary: object,
    window_key: str,
    *,
    metric_key: str,
    fallback_summary_key: str | None = None,
    default: float = 0.0,
    prefer_band: bool = False,
) -> tuple[float, str, JsonDict]:
    summary = _as_dict(summary)
    summaries_key = (
        "trader_window_band_eval_summaries"
        if prefer_band or str(window_key).startswith("band_")
        else "trader_window_eval_summaries"
    )
    summaries = _as_dict(summary.get(summaries_key))
    node = _as_dict(summaries.get(window_key))
    if not node and str(window_key).startswith("band_"):
        node = _build_band_summary_from_raw_windows(summary, window_key=window_key)
    value = node.get(metric_key)
    if isinstance(value, (int, float)):
        return float(value), f"{window_key}.{metric_key}", dict(node)
    return float(default), f"{window_key}_missing:{metric_key}", dict(node)


def _has_window_profitability_metric(summary: object, window_key: str) -> bool:
    summary = _as_dict(summary)
    if str(window_key).startswith("band_"):
        band_node = _build_band_summary_from_raw_windows(summary, window_key=window_key)
        if band_node:
            return isinstance(band_node.get("profitability_after_fee"), (int, float)) or isinstance(
                band_node.get("profitability_mean"), (int, float)
            )
    for summaries_key in ("trader_window_band_eval_summaries", "trader_window_eval_summaries"):
        summaries = _as_dict(summary.get(summaries_key))
        node = _as_dict(summaries.get(window_key))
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


def _build_band_summary_from_raw_windows(summary: object, *, window_key: str) -> JsonDict:
    summary = _as_dict(summary)
    member_days = _resolve_band_member_days(window_key)
    if not member_days:
        return {}
    raw_summaries = _as_dict(summary.get("trader_window_eval_summaries"))
    member_nodes = [_as_dict(raw_summaries.get(f"window_{int(day)}d")) for day in member_days]
    member_nodes = [node for node in member_nodes if node]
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
    out: JsonDict = {
        "label": str(window_key),
        "window_days": int(member_days[len(member_days) // 2]),
        "min_window_days": int(member_days[0]),
        "max_window_days": int(member_days[-1]),
        "member_window_days": list(member_days),
        "status": "ready",
    }
    for metric_key in numeric_metric_keys:
        values: list[float] = []
        for node in member_nodes:
            metric_value = node.get(metric_key)
            if isinstance(metric_value, (int, float)):
                values.append(float(metric_value))
        if values:
            out[metric_key] = float(sum(values) / float(len(values)))
    if isinstance(out.get("profitability_after_fee"), (int, float)):
        out["profitability_after_fee_source"] = (
            f"band_mean[{','.join(str(int(day)) + 'd' for day in member_days if isinstance(raw_summaries.get(f'window_{int(day)}d'), dict))}]"
        )
    return out


def _build_model_gate_metric_breakdown(
    *,
    challenger_summary: Mapping[str, object],
    incumbent_summary: Mapping[str, object],
    release_gate_version: str | None,
) -> tuple[dict[str, JsonDict], float, float, JsonDict]:
    gate_profile = _resolve_model_gate_profile(
        challenger_summary=dict(challenger_summary or {}),
        release_gate_version=release_gate_version,
    )
    score_weights = _as_dict(gate_profile.get("score_weights"))
    score_ranges = _as_dict(gate_profile.get("score_ranges"))
    long_weight = _safe_float(score_weights.get("long_horizon_profitability_after_fee"), 50.0)
    recent_weight = _safe_float(score_weights.get("recent_horizon_profitability_after_fee"), 25.0)
    drawdown_weight = _safe_float(score_weights.get("max_drawdown"), 10.0)
    win_rate_weight = _safe_float(score_weights.get("win_rate"), 5.0)
    rar_weight = _safe_float(score_weights.get("sharpe_or_risk_adjusted_return"), 5.0)
    cost_weight = _safe_float(score_weights.get("turnover_cost"), 5.0)
    long_range = _as_dict(score_ranges.get("long_horizon_profitability_after_fee"))
    recent_range = _as_dict(score_ranges.get("recent_horizon_profitability_after_fee"))
    drawdown_range = _as_dict(score_ranges.get("max_drawdown"))
    win_rate_range = _as_dict(score_ranges.get("win_rate"))
    rar_range = _as_dict(score_ranges.get("sharpe_or_risk_adjusted_return"))
    cost_range = _as_dict(score_ranges.get("turnover_cost"))
    window_score_ranges = _as_dict(gate_profile.get("window_score_ranges"))
    window_metric_keys = _as_dict(gate_profile.get("window_metric_keys"))
    style_windows_advisory_only = bool(gate_profile.get("style_windows_advisory_only", False))
    if style_windows_advisory_only:
        recent_weight = 0.0
    challenger_profitability, challenger_profitability_source = _resolve_compare_profitability_metric(
        challenger_summary
    )
    incumbent_profitability, incumbent_profitability_source = _resolve_compare_profitability_metric(
        incumbent_summary
    )
    challenger_recent_profitability, challenger_recent_profitability_source = _resolve_recent_profitability_metric(
        challenger_summary
    )
    incumbent_recent_profitability, incumbent_recent_profitability_source = _resolve_recent_profitability_metric(
        incumbent_summary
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
        challenger_primary_window_risk_payload: JsonDict = {"scope": "summary"}
        incumbent_primary_window_risk_payload: JsonDict = {"scope": "summary"}
        challenger_primary_window_win_rate_payload: JsonDict = {"scope": "summary"}
        incumbent_primary_window_win_rate_payload: JsonDict = {"scope": "summary"}
        challenger_primary_window_rar_payload: JsonDict = {"scope": "summary"}
        incumbent_primary_window_rar_payload: JsonDict = {"scope": "summary"}
        challenger_primary_window_turnover_cost_payload: JsonDict = {"scope": "summary"}
        incumbent_primary_window_turnover_cost_payload: JsonDict = {"scope": "summary"}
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
    challenger_total = 0.0
    incumbent_total = 0.0
    for item in breakdown.values():
        challenger_total += _safe_float(item.get("challenger_score"), 0.0)
        incumbent_total += _safe_float(item.get("incumbent_score"), 0.0)
    return breakdown, challenger_total, incumbent_total, gate_profile


def _resolve_business_advisory_profile(*, challenger_summary: Mapping[str, object]) -> JsonDict:
    trader_type = _normalize_trader_type((challenger_summary or {}).get("trader_type"))
    profile_map: dict[str, JsonDict] = {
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
    resolved = _as_dict(profile_map.get(trader_type, profile_map["trend"]))
    return {
        "version": _BUSINESS_ADVISORY_VERSION_V1,
        "profile_id": str(resolved.get("profile_id") or f"{trader_type}_business_advisory_v1"),
        "trader_type": str(trader_type),
        "thresholds": dict(resolved),
    }


def _build_business_advisory_payload(
    *,
    challenger_summary: Mapping[str, object],
    incumbent_summary: Mapping[str, object],
) -> JsonDict:
    advisory_profile = _resolve_business_advisory_profile(challenger_summary=challenger_summary)
    thresholds = _as_dict(advisory_profile.get("thresholds"))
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


def _apply_training_model_gate(
    *,
    promotion_decision: Mapping[str, object] | None,
    challenger_summary: Mapping[str, object],
    incumbent_candidate: Mapping[str, object] | None,
    compare_cfg: Mapping[str, object],
    training_release_lane: str | None,
    release_gate_version: str | None = None,
    relative_cross_seed_context: Mapping[str, object] | None = None,
) -> JsonDict:
    lane = _normalize_training_release_lane(training_release_lane)
    decision = dict(promotion_decision or {})
    for legacy_key in (
        "legacy_release_gate",
        "legacy_compare_promoted",
        "legacy_compare_reason",
        "release_gate_passed",
        "release_gate_hard_passed",
        "release_gate_decision_reason",
        "release_gate_total_score",
        "release_gate_score_delta",
        "release_gate_metric_breakdown",
    ):
        decision.pop(legacy_key, None)
    incumbent_summary = _as_dict((incumbent_candidate or {}).get("summary"))
    model_breakdown, model_challenger_total, model_incumbent_total, model_gate_profile = _build_model_gate_metric_breakdown(
        challenger_summary=dict(challenger_summary or {}),
        incumbent_summary=dict(incumbent_summary or {}),
        release_gate_version=release_gate_version,
    )
    thresholds = _as_dict(model_gate_profile.get("thresholds"))
    model_window_metric_keys = _as_dict(model_gate_profile.get("window_metric_keys"))
    style_windows_advisory_only = bool(model_gate_profile.get("style_windows_advisory_only", False))
    profitability_after_fee, _ = _resolve_compare_profitability_metric(challenger_summary)
    incumbent_profitability_after_fee, _ = _resolve_compare_profitability_metric(incumbent_summary)
    profitability_delta = float(profitability_after_fee - incumbent_profitability_after_fee)
    challenger_absolute_recent_profitability_after_fee, _ = _resolve_recent_profitability_metric(challenger_summary)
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
    drawdown_gate: JsonDict = {}
    model_score_weights = _as_dict(model_gate_profile.get("score_weights"))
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
    compare_status = str(_as_dict(challenger_summary).get("status") or "ready").strip().lower()
    if compare_status != "ready":
        _append_unique_reason(hard_failures, "challenger_compare_summary_not_ready")
    if not bool(challenger_summary.get("quality_gate_passed")):
        _append_unique_reason(hard_failures, "challenger_quality_gate_failed")
    if not bool(challenger_summary.get("evidence_gate_passed")):
        _append_unique_reason(hard_failures, "challenger_evidence_gate_failed")
    if isinstance(incumbent_candidate, dict):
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
                primary_window_profitability_delta=_safe_float(primary_window_profitability_delta, 0.0),
                secondary_window_profitability_delta=_safe_float(secondary_window_profitability_delta, 0.0),
                tertiary_window_profitability_delta=_safe_float(tertiary_window_profitability_delta, 0.0),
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
        cost_tol = _safe_float(compare_cfg.get("turnover_cost_degrade_tolerance"), 0.0)
        if challenger_primary_window_turnover_cost > (incumbent_primary_window_turnover_cost + cost_tol):
            _append_unique_reason(diagnostic_flags, "turnover_cost_degraded_too_much")
        eval_equivalent_delta_min = thresholds.get("profitability_after_fee_delta_min")
        if eval_equivalent_delta_min is not None and profitability_delta < _safe_float(
            eval_equivalent_delta_min, -999.0
        ):
            _append_unique_reason(hard_failures, "profitability_after_fee_delta_negative")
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
    relative_cross_seed_consensus = _evaluate_relative_cross_seed_consensus(
        context=relative_cross_seed_context,
        challenger_summary=challenger_summary,
        incumbent_candidate=incumbent_candidate,
    )
    relative_cross_seed_passed = bool(relative_cross_seed_consensus.get("passed"))
    repeat_context = _as_dict(relative_cross_seed_context)
    cross_seed_confirmation_required = bool(repeat_context.get("confirmation_required"))
    repeat_promotion_final = bool(repeat_context.get("promotion_final"))
    # A second seed can replace the legacy composite score, but it cannot
    # override evidence or safety failures. Formal/downstream quality gates
    # are intentionally not in this list: paired policy-RAW is the model
    # authority, while non-exempt PIT, identity, temporal/account/data and risk
    # failures stay non-bypassable.
    cross_seed_exemptions = {
        "challenger_compare_summary_not_ready",
        "challenger_quality_gate_failed",
        "challenger_evidence_gate_failed",
    }
    cross_seed_safety_failures = [
        reason for reason in hard_failures if reason not in cross_seed_exemptions
    ]
    cross_seed_safety_passed = not cross_seed_safety_failures
    model_gate_passed = bool(
        cross_seed_safety_passed
        and relative_cross_seed_passed
        and repeat_promotion_final
        if cross_seed_confirmation_required
        else hard_passed and (model_gate_score_passed or relative_cross_seed_passed)
    )
    model_gate_reason = (
        str(cross_seed_safety_failures[0])
        if cross_seed_confirmation_required and not cross_seed_safety_passed
        else "policy_raw_cross_seed_consensus_passed"
        if relative_cross_seed_passed and cross_seed_confirmation_required
        else "policy_raw_cross_seed_consensus_passed"
        if hard_passed and relative_cross_seed_passed and not model_gate_score_passed
        else "model_gate_passed"
        if model_gate_passed
        else str(
            "policy_raw_repeat_cross_seed_consensus_required"
            if cross_seed_confirmation_required and not relative_cross_seed_passed
            else "policy_raw_repeat_not_final_repeat"
            if cross_seed_confirmation_required and not repeat_promotion_final
            else hard_failures[0]
            if hard_failures
            else (
                "policy_raw_cross_seed_consensus_passed"
                if relative_cross_seed_passed
                else "model_gate_score_below_threshold"
                if not model_gate_score_passed
                else str(decision.get("reason") or "keep_incumbent")
            )
        )
    )
    business_advisory_payload = _build_business_advisory_payload(
        challenger_summary=dict(challenger_summary or {}),
        incumbent_summary=dict(incumbent_summary or {}),
    )
    updated = {
        **decision,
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
            "cross_seed_safety_failures": list(cross_seed_safety_failures),
            "cross_seed_safety_passed": bool(cross_seed_safety_passed),
            "thresholds": dict(thresholds),
            "deltas": {
                "profitability_after_fee": float(profitability_delta),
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
            "gate_profile": {
                "version": str(model_gate_profile.get("version") or _MODEL_GATE_VERSION_V1),
                "profile_id": str(model_gate_profile.get("profile_id") or ""),
                "trader_type": str(model_gate_profile.get("trader_type") or ""),
                "window_metric_keys": _as_dict(model_gate_profile.get("window_metric_keys")),
                "score_weights": _as_dict(model_gate_profile.get("score_weights")),
                "window_score_ranges": _as_dict(model_gate_profile.get("window_score_ranges")),
                "max_drawdown_compensation": _as_dict(model_gate_profile.get("max_drawdown_compensation")),
            },
            "max_drawdown_gate": dict(drawdown_gate),
            "relative_cross_seed_consensus": dict(relative_cross_seed_consensus),
        },
        "business_advisory_version": str(
            business_advisory_payload.get("business_advisory_version") or _BUSINESS_ADVISORY_VERSION_V1
        ),
        "business_advisory_profile_id": str(business_advisory_payload.get("business_advisory_profile_id") or ""),
        "business_advisory_level": str(business_advisory_payload.get("business_advisory_level") or "none"),
        "business_advisory_reasons": _list_or_empty(business_advisory_payload.get("business_advisory_reasons")),
        "business_advisory_metrics": _as_dict(business_advisory_payload.get("business_advisory_metrics")),
    }
    if model_gate_passed:
        if not isinstance(incumbent_candidate, dict):
            updated["decision"] = "promote_initial_incumbent"
            updated["reason"] = "model_gate_passed"
            updated["decision_reasons"] = ["model_gate_passed", "no_incumbent_available"]
        else:
            updated["decision"] = "promote"
            updated["reason"] = str(model_gate_reason)
            updated["decision_reasons"] = [str(model_gate_reason)]
        updated["promoted"] = True
    else:
        updated["decision"] = "keep_incumbent"
        updated["promoted"] = False
        fallback_reason = str(model_gate_reason)
        updated["reason"] = str(fallback_reason)
        updated["decision_reasons"] = [str(fallback_reason)]
    if lane:
        updated["training_release_lane"] = lane
    return updated


def _evaluate_promotion_decision(
    *,
    challenger_artifact_id: str,
    challenger_summary: Mapping[str, object],
    incumbent_candidate: Mapping[str, object] | None,
    compare_cfg: Mapping[str, object],
    training_release_lane: str | None = None,
    release_gate_version: str | None = None,
    relative_cross_seed_context: Mapping[str, object] | None = None,
) -> JsonDict:
    compare_formula = _build_compare_formula_payload(compare_cfg)
    challenger_score, challenger_profitability_metric_used = _compute_compare_score_with_details(
        challenger_summary, compare_cfg
    )
    challenger_compare_status = str(challenger_summary.get("status") or "ready").strip().lower()

    if challenger_compare_status != "ready":
        return _apply_training_model_gate(
            promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_compare_summary_not_ready",
            "decision_reasons": ["challenger_compare_summary_not_ready"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, Mapping)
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
            relative_cross_seed_context=relative_cross_seed_context,
        )

    if not bool(challenger_summary.get("quality_gate_passed")):
        return _apply_training_model_gate(
            promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_quality_gate_failed",
            "decision_reasons": ["challenger_quality_gate_failed"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, Mapping)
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
            relative_cross_seed_context=relative_cross_seed_context,
        )
    if not bool(challenger_summary.get("evidence_gate_passed")):
        return _apply_training_model_gate(
            promotion_decision={
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "challenger_evidence_gate_failed",
            "decision_reasons": ["challenger_evidence_gate_failed"],
            "challenger_artifact_id": str(challenger_artifact_id),
            "incumbent_artifact_id": (
                str(incumbent_candidate.get("artifact_id") or "")
                if isinstance(incumbent_candidate, Mapping)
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
            relative_cross_seed_context=relative_cross_seed_context,
        )

    if not isinstance(incumbent_candidate, Mapping):
        return _apply_training_model_gate(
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
            relative_cross_seed_context=relative_cross_seed_context,
        )

    incumbent_summary = _as_dict(incumbent_candidate.get("summary"))
    incumbent_score_fallback, incumbent_profitability_metric_used = _compute_compare_score_with_details(
        incumbent_summary, compare_cfg
    )
    incumbent_score = _safe_float(incumbent_candidate.get("compare_score"), incumbent_score_fallback)
    decision_reasons: list[str] = []

    model_gate_profile = _resolve_model_gate_profile(
        challenger_summary=dict(challenger_summary or {}),
        release_gate_version=release_gate_version,
    )
    model_window_metric_keys = _as_dict(model_gate_profile.get("window_metric_keys"))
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
            primary_window_profitability_delta=_safe_float(primary_window_profitability_delta, 0.0),
            secondary_window_profitability_delta=_safe_float(secondary_window_profitability_delta, 0.0),
            tertiary_window_profitability_delta=_safe_float(tertiary_window_profitability_delta, 0.0),
            risk_adjusted_return_delta=float(
                challenger_primary_window_rar - incumbent_primary_window_rar
            ),
            challenger_primary_window_rar=float(challenger_primary_window_rar),
        )
        if not bool(drawdown_gate.get("passed")):
            decision_reasons.append(str(drawdown_gate.get("reason") or "max_drawdown_degraded_too_much"))
    else:
        decision_reasons.append("window_profitability_missing_for_drawdown_gate")

    cost_tol = _safe_float(compare_cfg.get("turnover_cost_degrade_tolerance"), 0.0)
    if _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0) > (
        _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0) + cost_tol
    ):
        decision_reasons.append("turnover_cost_degraded_too_much")

    improvement = float(challenger_score - incumbent_score)
    min_improvement = _safe_float(compare_cfg.get("min_improvement_threshold"), 0.0)
    promoted = (not decision_reasons) and improvement >= min_improvement
    if not promoted and not decision_reasons:
        decision_reasons.append("score_improvement_below_threshold")

    return _apply_training_model_gate(
        promotion_decision={
        "decision": "promote" if promoted else "keep_incumbent",
        "promoted": bool(promoted),
        "reason": "challenger_outperforms_incumbent" if promoted else str(decision_reasons[0]),
        "decision_reasons": list(decision_reasons or ["challenger_outperforms_incumbent"]),
        "challenger_artifact_id": str(challenger_artifact_id),
        "incumbent_artifact_id": str(incumbent_candidate.get("artifact_id") or ""),
        "challenger_compare_summary": dict(_as_dict(challenger_summary)),
        "incumbent_compare_summary": dict(_as_dict(incumbent_summary)),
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
        relative_cross_seed_context=relative_cross_seed_context,
    )


def _apply_observation_schema_lifecycle_promotion_guard(
    *,
    promotion_decision: Mapping[str, object] | None,
    observation_schema_lifecycle: str | None,
) -> JsonDict:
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
    promotion_decision: Mapping[str, object] | None,
    challenger_summary: Mapping[str, object] | None,
    runtime_metadata: Mapping[str, object] | None = None,
) -> JsonDict:
    promotion_decision = promotion_decision if isinstance(promotion_decision, Mapping) else {}
    challenger_summary = challenger_summary if isinstance(challenger_summary, Mapping) else {}
    runtime_metadata = runtime_metadata if isinstance(runtime_metadata, Mapping) else {}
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
    policy_raw_compare = _as_dict(challenger_summary.get("policy_raw_compare"))
    policy_raw_status = str(policy_raw_compare.get("status") or "missing").strip().lower()
    policy_raw_winner = str(policy_raw_compare.get("winner") or "").strip().lower()
    policy_raw_evidence_source = str(
        policy_raw_compare.get("evidence_source")
        or policy_raw_compare.get("source")
        or ""
    ).strip().lower()
    policy_raw_account_contract = str(
        policy_raw_compare.get("account_seed_contract_version") or ""
    ).strip()
    policy_raw_rolling_account = _as_dict(
        policy_raw_compare.get("rolling_research_account_evidence")
    )
    formal_challenger = training_release_lane == _FORMAL_CHALLENGER_LANE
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
    sector_fit_status = _resolve_sector_calibration_temporal_status(
        metadata=runtime_metadata, training_as_of_date=str(runtime_metadata.get("as_of_date") or ""),
    )
    if sector_fit_status not in {"ok", "unused", "legacy_unproven"}:
        return {"allowed": False, "status": "blocked", "reason": f"sector_calibration_{sector_fit_status}"}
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
    if formal_challenger and not (
        policy_raw_status == "ready" and policy_raw_winner == "challenger"
    ):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "formal_challenger_requires_paired_policy_raw_winner",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
            "policy_raw_compare_status": str(policy_raw_status),
            "policy_raw_compare_winner": str(policy_raw_winner or "missing"),
        }
    if formal_challenger and policy_raw_evidence_source in {
        "research_paired_fair25d_fallback",
        "research_only_paired_policy_raw_fair25d",
    }:
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "formal_challenger_fallback_policy_raw_evidence_not_allowed",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
            "policy_raw_evidence_source": str(policy_raw_evidence_source),
        }
    if (
        formal_challenger
        and policy_raw_account_contract
        != POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
    ):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "formal_challenger_policy_raw_equal_seat_account_contract_invalid",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
            "policy_raw_account_seed_contract_version": str(
                policy_raw_account_contract or "missing"
            ),
        }
    if formal_challenger and not (
        str(policy_raw_rolling_account.get("status") or "") == "ok"
        and str(policy_raw_rolling_account.get("semantics_version") or "")
        == "account_epoch_events_continuous_t1_v1"
        and int(
            _safe_float(
                policy_raw_rolling_account.get("effective_execution_day_count"),
                0.0,
            )
        )
        == 25
        and bool(
            str(
                policy_raw_rolling_account.get("continuity_contract_digest") or ""
            ).strip()
        )
    ):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "formal_challenger_policy_raw_continuous_account_evidence_invalid",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
            "policy_raw_rolling_account_evidence": dict(
                policy_raw_rolling_account
            ),
        }
    if formal_challenger and not (
        bool(promotion_decision.get("cross_seed_confirmation_required"))
        and bool(promotion_decision.get("cross_seed_promotion_final"))
        and str(promotion_decision.get("cross_seed_prior_run_id") or "").strip()
    ):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "formal_challenger_requires_completed_cross_seed_confirmation",
            "compare_summary_status": str(compare_status or "ready"),
            "training_release_lane": str(training_release_lane),
            "request_purpose": str(request_purpose),
            "diagnostic_only": bool(diagnostic_only),
        }
    if formal_challenger:
        promotion_metric_scope = _resolve_formal_promotion_metric_scope(challenger_summary)
        temporal_oos_status = _resolve_formal_temporal_oos_status(
            challenger_summary, training_as_of_date=runtime_metadata.get("as_of_date"),
            policy_raw_compare=policy_raw_compare,
            strict_recent_identity=promotion_metric_scope == "recent_fair25d",
        )
        recent_fair25d_status, recent_fair25d_reason = (
            _resolve_recent_fair25d_compare_binding_status(
                summary=challenger_summary,
                compare=policy_raw_compare,
                training_as_of_date=runtime_metadata.get("as_of_date"),
            )
            if promotion_metric_scope == "recent_fair25d"
            else ("", "")
        )
        scope_is_valid = (
            promotion_metric_scope == "recent_fair25d" and recent_fair25d_status == "ok"
        )
        if not scope_is_valid:
            return {
                "allowed": False,
                "status": "blocked",
                "reason": (
                    "formal_challenger_recent_fair25d_freshness_invalid"
                    if promotion_metric_scope == "recent_fair25d"
                    else "formal_challenger_requires_recent_fair25d"
                ),
                "compare_summary_status": str(compare_status or "ready"),
                "training_release_lane": str(training_release_lane),
                "request_purpose": str(request_purpose),
                "diagnostic_only": bool(diagnostic_only),
                "temporal_oos_status": str(temporal_oos_status or "missing"),
                "promotion_metric_scope": str(promotion_metric_scope),
                "recent_fair25d_status": str(recent_fair25d_status or "not_applicable"),
                "recent_fair25d_reason": str(recent_fair25d_reason or "not_applicable"),
            }
        if temporal_oos_status not in {"ok", "research_current_overlap"}:
            return {
                "allowed": False,
                "status": "blocked",
                "reason": "formal_challenger_temporal_oos_evidence_missing",
                "compare_summary_status": str(compare_status or "ready"),
                "training_release_lane": str(training_release_lane),
                "request_purpose": str(request_purpose),
                "diagnostic_only": bool(diagnostic_only),
                "temporal_oos_status": str(temporal_oos_status or "missing"),
                "promotion_metric_scope": str(promotion_metric_scope),
            }
        current_compare_identity = extract_policy_raw_consensus_identity(policy_raw_compare)
        prior = _as_dict(runtime_metadata.get("relative_cross_seed_prior"))
        prior_compare = _as_dict(prior.get("policy_raw_compare"))
        prior_identity = _as_dict(prior.get("identity"))
        prior_summary = _as_dict(prior.get("challenger_compare_summary")) or _as_dict(prior_compare.get("compare_summary"))
        prior_metric_scope = str(
            extract_policy_raw_consensus_identity(prior).get("promotion_metric_scope") or ""
        )
        prior_scope_valid = (
            _resolve_recent_fair25d_compare_binding_status(
                summary=prior_summary,
                compare=prior_compare,
                training_as_of_date=prior_identity.get("as_of_date"),
            )[0] == "ok"
        ) if prior_metric_scope == "recent_fair25d" else False
        prior_temporal_status = _resolve_formal_temporal_oos_status(
            prior_summary or prior_compare,
            training_as_of_date=prior_identity.get("as_of_date"),
            policy_raw_compare=prior_compare,
            strict_recent_identity=True,
        )
        if (
            _parse_iso_date(prior_identity.get("as_of_date")) != current_as_of_date
            or not prior_scope_valid
            or prior_temporal_status not in {"ok", "research_current_overlap"}
            or prior_metric_scope != promotion_metric_scope
            or any(prior_compare.get(key) != policy_raw_compare.get(key) for key in ("compare_window_start", "compare_window_end"))
        ):
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_prior_temporal_oos_binding_invalid"}
        prior_compare_identity = extract_policy_raw_consensus_identity(prior)
        required_execution_identity_scopes = [
            "named_seat_execution_input_sha256_v2"
        ]
        if current_compare_identity.get("execution_identity_scopes") != required_execution_identity_scopes:
            return {
                "allowed": False,
                "status": "blocked",
                "reason": "formal_challenger_current_policy_raw_execution_identity_v2_required",
            }
        if prior_compare_identity.get("execution_identity_scopes") != required_execution_identity_scopes:
            return {
                "allowed": False,
                "status": "blocked",
                "reason": "formal_challenger_prior_policy_raw_execution_identity_v2_required",
            }
        current_market_env_digest = current_compare_identity.get("bound_market_env_content_digest")
        prior_market_env_digest = prior_compare_identity.get("bound_market_env_content_digest")
        if not current_market_env_digest or not prior_market_env_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_bound_market_env_identity_invalid"}
        if current_market_env_digest != prior_market_env_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_bound_market_env_identity_mismatch"}
        current_sector_digest = current_compare_identity.get("sector_calibration_content_digest")
        prior_sector_digest = prior_compare_identity.get("sector_calibration_content_digest")
        if not current_sector_digest or not prior_sector_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_sector_calibration_identity_invalid"}
        if current_sector_digest != prior_sector_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_sector_calibration_identity_mismatch"}
        current_execution_digest = current_compare_identity.get("shared_execution_condition_content_digest")
        prior_execution_digest = prior_compare_identity.get("shared_execution_condition_content_digest")
        if not current_execution_digest or not prior_execution_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_execution_condition_identity_invalid"}
        if current_execution_digest != prior_execution_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_execution_condition_identity_mismatch"}
        current_snapshot_digest = current_compare_identity.get("evaluation_snapshot_input_content_digest")
        prior_snapshot_digest = prior_compare_identity.get("evaluation_snapshot_input_content_digest")
        if not current_snapshot_digest or not prior_snapshot_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_snapshot_input_receipt_invalid"}
        if current_snapshot_digest != prior_snapshot_digest:
            return {"allowed": False, "status": "blocked", "reason": "formal_challenger_snapshot_input_receipt_mismatch"}
        prior = _as_dict(runtime_metadata.get("relative_cross_seed_prior"))
        prior_identity = _as_dict(prior.get("identity"))
        selection = _as_dict(prior_identity.get("selection_identity"))
        try:
            validate_cross_seed_training_input_identity(
                current=runtime_metadata,
                prior=selection,
            )
        except ValueError as exc:
            return {"allowed": False, "status": "blocked", "reason": str(exc)}
    if (
        not formal_challenger
        and has_compare_baseline_identity
        and current_as_of_date is not None
        and baseline_as_of_date is None
    ):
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
    if (
        not formal_challenger
        and baseline_as_of_date is not None
        and current_as_of_date is not None
        and baseline_as_of_date != current_as_of_date
    ):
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
    "_apply_training_model_gate",
    "_apply_training_release_gate",
    "_apply_observation_schema_lifecycle_promotion_guard",
    "_build_business_advisory_payload",
    "_resolve_formal_promotion_metric_scope",
    "_build_model_gate_metric_breakdown",
    "_evaluate_promotion_decision",
    "_evaluate_registry_write_gate",
    "_resolve_compare_config",
    "_resolve_business_advisory_profile",
    "_resolve_compare_profitability_metric",
    "_resolve_model_gate_profile",
]


def _apply_training_release_gate(
    *,
    promotion_decision: Mapping[str, object] | None,
    challenger_summary: Mapping[str, object],
    incumbent_candidate: Mapping[str, object] | None,
    compare_cfg: Mapping[str, object],
    training_release_lane: str | None,
    release_gate_version: str | None = None,
) -> JsonDict:
    # Legacy compatibility alias. Current behavior is fully model-gate based.
    return _apply_training_model_gate(
        promotion_decision=promotion_decision,
        challenger_summary=challenger_summary,
        incumbent_candidate=incumbent_candidate,
        compare_cfg=compare_cfg,
        training_release_lane=training_release_lane,
        release_gate_version=release_gate_version,
    )

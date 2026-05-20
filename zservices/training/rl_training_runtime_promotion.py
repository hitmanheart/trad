"""
文件路径：zservices/training/rl_training_runtime_promotion.py
文件名：rl_training_runtime_promotion.py
文件职责：
- 承载 `rl_training_runtime.py` 中 compare summary、promotion decision、registry write gate 相关纯 helper；
- 保持 `zservices/training/rl_training_runtime.py` 作为正式训练入口；
- 不读取、不写入 runtime_data，不改变模型训练、晋级门禁或 registry 落盘语义。
"""

from __future__ import annotations

from typing import Any

_PERIODIC_SCRATCH_CHALLENGER_LANE = "periodic_scratch_challenger"
_PERIODIC_SCRATCH_CHALLENGER_GATE_VERSION = "periodic_scratch_challenger_v1"
_UNIFIED_CHAMPION_REPLACE_GATE_VERSION = "unified_champion_replace_gate_v1"
READONLY_PROMOTION_EXCEPTIONS = (TypeError, ValueError, OverflowError, AttributeError, KeyError)


def _safe_float(v: Any, default: float) -> float:
    try:
        if v is None:
            return float(default)
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return float(default)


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
    return _safe_float(summary.get("profitability_mean"), 0.0), "profitability_mean"


def _resolve_recent_profitability_metric(summary: dict[str, Any]) -> tuple[float, str]:
    recent_profitability_after_fee = summary.get("recent_profitability_after_fee")
    if isinstance(recent_profitability_after_fee, (int, float)):
        return float(recent_profitability_after_fee), "recent_profitability_after_fee"
    profitability_after_fee = summary.get("profitability_after_fee")
    if isinstance(profitability_after_fee, (int, float)):
        return float(profitability_after_fee), "profitability_after_fee_fallback"
    return _safe_float(summary.get("profitability_mean"), 0.0), "profitability_mean_fallback"


def _compute_compare_score_with_details(summary: dict[str, Any], compare_cfg: dict[str, Any]) -> tuple[float, str]:
    weights = compare_cfg.get("weights") if isinstance(compare_cfg.get("weights"), dict) else {}
    profitability_value, profitability_metric_used = _resolve_compare_profitability_metric(summary)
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


def _linear_score(value: Any, *, min_value: float, max_value: float, max_score: float) -> float:
    hi = float(max_value)
    lo = float(min_value)
    if hi <= lo:
        return 0.0
    ratio = (_safe_float(value, lo) - lo) / (hi - lo)
    return _clamp_score(ratio * float(max_score), max_score)


def _inverse_linear_score(value: Any, *, best_value: float, worst_value: float, max_score: float) -> float:
    best = float(best_value)
    worst = float(worst_value)
    if worst <= best:
        return 0.0
    ratio = (worst - _safe_float(value, worst)) / (worst - best)
    return _clamp_score(ratio * float(max_score), max_score)


def _normalize_training_release_lane(raw: Any) -> str:
    lane = str(raw or "").strip().lower()
    if lane == _PERIODIC_SCRATCH_CHALLENGER_LANE:
        return lane
    return ""


def _build_periodic_scratch_challenger_metric_breakdown(
    *,
    challenger_summary: dict[str, Any],
    incumbent_summary: dict[str, Any],
) -> tuple[dict[str, Any], float, float]:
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
            "max_score": 50.0,
            "challenger_value": float(challenger_profitability),
            "challenger_source": str(challenger_profitability_source),
            "challenger_score": _linear_score(
                challenger_profitability,
                min_value=-0.20,
                max_value=0.20,
                max_score=50.0,
            ),
            "incumbent_value": float(incumbent_profitability),
            "incumbent_source": str(incumbent_profitability_source),
            "incumbent_score": _linear_score(
                incumbent_profitability,
                min_value=-0.20,
                max_value=0.20,
                max_score=50.0,
            ),
        },
        "recent_horizon_profitability_after_fee_score": {
            "max_score": 25.0,
            "challenger_value": float(challenger_recent_profitability),
            "challenger_source": str(challenger_recent_profitability_source),
            "challenger_score": _linear_score(
                challenger_recent_profitability,
                min_value=-0.12,
                max_value=0.12,
                max_score=25.0,
            ),
            "incumbent_value": float(incumbent_recent_profitability),
            "incumbent_source": str(incumbent_recent_profitability_source),
            "incumbent_score": _linear_score(
                incumbent_recent_profitability,
                min_value=-0.12,
                max_value=0.12,
                max_score=25.0,
            ),
        },
        "max_drawdown_score": {
            "max_score": 10.0,
            "challenger_value": _safe_float(challenger_summary.get("max_drawdown_mean"), -1.0),
            "challenger_score": _linear_score(
                challenger_summary.get("max_drawdown_mean"),
                min_value=-0.50,
                max_value=0.0,
                max_score=10.0,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("max_drawdown_mean"), -1.0),
            "incumbent_score": _linear_score(
                incumbent_summary.get("max_drawdown_mean"),
                min_value=-0.50,
                max_value=0.0,
                max_score=10.0,
            ),
        },
        "win_rate_score": {
            "max_score": 5.0,
            "challenger_value": _safe_float(challenger_summary.get("win_rate_mean"), 0.0),
            "challenger_score": _linear_score(
                challenger_summary.get("win_rate_mean"),
                min_value=0.35,
                max_value=0.70,
                max_score=5.0,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("win_rate_mean"), 0.0),
            "incumbent_score": _linear_score(
                incumbent_summary.get("win_rate_mean"),
                min_value=0.35,
                max_value=0.70,
                max_score=5.0,
            ),
        },
        "sharpe_or_risk_adjusted_return_score": {
            "max_score": 5.0,
            "challenger_value": _safe_float(challenger_summary.get("risk_adjusted_return_mean"), 0.0),
            "challenger_score": _linear_score(
                challenger_summary.get("risk_adjusted_return_mean"),
                min_value=-0.20,
                max_value=1.20,
                max_score=5.0,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("risk_adjusted_return_mean"), 0.0),
            "incumbent_score": _linear_score(
                incumbent_summary.get("risk_adjusted_return_mean"),
                min_value=-0.20,
                max_value=1.20,
                max_score=5.0,
            ),
        },
        "turnover_cost_score": {
            "max_score": 5.0,
            "challenger_value": _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0),
            "challenger_score": _inverse_linear_score(
                challenger_summary.get("turnover_cost_ratio"),
                best_value=0.0,
                worst_value=0.02,
                max_score=5.0,
            ),
            "incumbent_value": _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0),
            "incumbent_score": _inverse_linear_score(
                incumbent_summary.get("turnover_cost_ratio"),
                best_value=0.0,
                worst_value=0.02,
                max_score=5.0,
            ),
        },
    }
    challenger_total = float(sum(float(item.get("challenger_score") or 0.0) for item in breakdown.values()))
    incumbent_total = float(sum(float(item.get("incumbent_score") or 0.0) for item in breakdown.values()))
    return breakdown, challenger_total, incumbent_total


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
    breakdown, challenger_total, incumbent_total = _build_periodic_scratch_challenger_metric_breakdown(
        challenger_summary=dict(challenger_summary or {}),
        incumbent_summary=dict(incumbent_summary or {}),
    )
    profitability_after_fee, _ = _resolve_compare_profitability_metric(challenger_summary)
    incumbent_profitability_after_fee, _ = _resolve_compare_profitability_metric(incumbent_summary)
    profitability_delta = float(profitability_after_fee - incumbent_profitability_after_fee)
    win_rate_delta = float(
        _safe_float(challenger_summary.get("win_rate_mean"), 0.0)
        - _safe_float(incumbent_summary.get("win_rate_mean"), 0.0)
    )
    max_drawdown_delta = float(
        _safe_float(challenger_summary.get("max_drawdown_mean"), 0.0)
        - _safe_float(incumbent_summary.get("max_drawdown_mean"), 0.0)
    )
    turnover_cost_delta = float(
        _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0)
        - _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0)
    )
    hard_failures: list[str] = []
    compare_status = str(challenger_summary.get("status") or "ready").strip().lower()
    if compare_status != "ready":
        hard_failures.append("challenger_compare_summary_not_ready")
    if not bool(challenger_summary.get("quality_gate_passed")):
        hard_failures.append("challenger_quality_gate_failed")
    if not bool(challenger_summary.get("evidence_gate_passed")):
        hard_failures.append("challenger_evidence_gate_failed")
    if isinstance(incumbent_candidate, dict):
        max_dd_tol = float(compare_cfg.get("max_drawdown_degrade_tolerance") or 0.0)
        if _safe_float(challenger_summary.get("max_drawdown_mean"), 0.0) < (
            _safe_float(incumbent_summary.get("max_drawdown_mean"), 0.0) - max_dd_tol
        ):
            hard_failures.append("max_drawdown_degraded_too_much")
        cost_tol = float(compare_cfg.get("turnover_cost_degrade_tolerance") or 0.0)
        if _safe_float(challenger_summary.get("turnover_cost_ratio"), 0.0) > (
            _safe_float(incumbent_summary.get("turnover_cost_ratio"), 0.0) + cost_tol
        ):
            hard_failures.append("turnover_cost_degraded_too_much")
        if profitability_delta < 0.0:
            hard_failures.append("profitability_after_fee_delta_negative")
        if win_rate_delta <= -0.03:
            hard_failures.append("win_rate_delta_below_floor")
    else:
        if profitability_after_fee < 0.0:
            hard_failures.append("profitability_after_fee_negative_without_incumbent")
    if str(decision.get("reason") or "") == "observation_schema_lifecycle_not_formal":
        hard_failures.append("observation_schema_lifecycle_not_formal")
    hard_passed = len(hard_failures) == 0
    score_delta = None if not isinstance(incumbent_candidate, dict) else float(challenger_total - incumbent_total)
    score_passed = bool(challenger_total >= 60.0 and (score_delta is None or score_delta >= 2.0))
    release_gate_mode = str(release_gate_version or _UNIFIED_CHAMPION_REPLACE_GATE_VERSION)
    release_gate_passed = bool(hard_passed and score_passed)
    release_gate_decision_reason = (
        "unified_release_gate_passed"
        if release_gate_passed
        else str(
            hard_failures[0]
            if hard_failures
            else (
                "release_gate_score_below_threshold"
                if not score_passed
                else str(decision.get("reason") or "keep_incumbent")
            )
        )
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
        "release_gate_mode": str(release_gate_mode),
        "release_gate_hard_passed": bool(hard_passed),
        "release_gate_passed": bool(release_gate_passed),
        "release_gate_total_score": float(challenger_total),
        "release_gate_incumbent_total_score": (
            float(incumbent_total) if isinstance(incumbent_candidate, dict) else None
        ),
        "release_gate_score_delta": (float(score_delta) if score_delta is not None else None),
        "release_gate_decision_reason": str(release_gate_decision_reason),
        "release_gate_metric_breakdown": {
            **dict(breakdown),
            "hard_failures": list(hard_failures),
            "thresholds": {
                "challenger_total_score_min": 60.0,
                "score_delta_min": 2.0,
                "profitability_after_fee_delta_min": 0.0,
                "win_rate_delta_floor": -0.03,
            },
            "deltas": {
                "profitability_after_fee": float(profitability_delta),
                "max_drawdown_mean": float(max_drawdown_delta),
                "win_rate_mean": float(win_rate_delta),
                "turnover_cost_ratio": float(turnover_cost_delta),
            },
        },
    }
    if release_gate_passed:
        if not isinstance(incumbent_candidate, dict):
            updated["decision"] = "promote_initial_incumbent"
            updated["reason"] = "unified_release_gate_passed"
            updated["decision_reasons"] = ["unified_release_gate_passed", "no_incumbent_available"]
        else:
            updated["decision"] = "promote"
            updated["reason"] = "unified_release_gate_passed"
            updated["decision_reasons"] = ["unified_release_gate_passed"]
        updated["promoted"] = True
    else:
        updated["decision"] = "keep_incumbent"
        updated["promoted"] = False
        updated["reason"] = str(release_gate_decision_reason)
        updated["decision_reasons"] = [str(release_gate_decision_reason)]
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

    max_dd_tol = float(compare_cfg.get("max_drawdown_degrade_tolerance") or 0.0)
    if _safe_float(challenger_summary.get("max_drawdown_mean"), 0.0) < (
        _safe_float(incumbent_summary.get("max_drawdown_mean"), 0.0) - max_dd_tol
    ):
        decision_reasons.append("max_drawdown_degraded_too_much")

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
) -> dict[str, Any]:
    promotion_decision = promotion_decision if isinstance(promotion_decision, dict) else {}
    challenger_summary = challenger_summary if isinstance(challenger_summary, dict) else {}
    compare_status = str(challenger_summary.get("status") or "ready").strip().lower()
    promotion_reason = str(promotion_decision.get("reason") or "").strip().lower()
    if compare_status != "ready" or promotion_reason == "challenger_compare_summary_not_ready":
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "compare_summary_not_ready",
            "compare_summary_status": str(compare_status or "unknown"),
        }
    if not bool(promotion_decision.get("promoted")):
        return {
            "allowed": False,
            "status": "blocked",
            "reason": "promotion_decision_not_promoted",
            "compare_summary_status": str(compare_status or "ready"),
        }
    return {
        "allowed": True,
        "status": "allowed",
        "reason": "promotion_and_compare_summary_ready",
        "compare_summary_status": str(compare_status),
    }


__all__ = [
    "_build_compare_formula_payload",
    "_build_eval_compare_summary",
    "_compute_compare_score",
    "_compute_compare_score_with_details",
    "_apply_training_release_gate",
    "_apply_observation_schema_lifecycle_promotion_guard",
    "_evaluate_promotion_decision",
    "_evaluate_registry_write_gate",
    "_resolve_compare_config",
    "_resolve_compare_profitability_metric",
]

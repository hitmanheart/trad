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


def _safe_float(v: Any, default: float) -> float:
    try:
        if v is None:
            return float(default)
        return float(v)
    except Exception:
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
    except Exception as exc:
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
    except Exception as exc:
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


def _evaluate_promotion_decision(
    *,
    challenger_artifact_id: str,
    challenger_summary: dict[str, Any],
    incumbent_candidate: dict[str, Any] | None,
    compare_cfg: dict[str, Any],
) -> dict[str, Any]:
    compare_formula = _build_compare_formula_payload(compare_cfg)
    challenger_score, challenger_profitability_metric_used = _compute_compare_score_with_details(
        challenger_summary, compare_cfg
    )
    challenger_compare_status = str(challenger_summary.get("status") or "ready").strip().lower()

    if challenger_compare_status != "ready":
        return {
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
        }

    if not bool(challenger_summary.get("quality_gate_passed")):
        return {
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
        }
    if not bool(challenger_summary.get("evidence_gate_passed")):
        return {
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
        }

    if not isinstance(incumbent_candidate, dict):
        return {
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
        }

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

    return {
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
    }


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
    "_apply_observation_schema_lifecycle_promotion_guard",
    "_evaluate_promotion_decision",
    "_evaluate_registry_write_gate",
    "_resolve_compare_config",
    "_resolve_compare_profitability_metric",
]

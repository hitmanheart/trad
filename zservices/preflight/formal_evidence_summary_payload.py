"""
文件路径：zservices/preflight/formal_evidence_summary_payload.py
文件名：formal_evidence_summary_payload.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 payload 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from typing import Any


_SOURCE = r'''\
\
def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _extract_metrics_compact(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    metrics = raw.get("metrics") if isinstance(raw.get("metrics"), dict) else {}
    if not metrics:
        return {}
    success = bool(metrics.get("success"))
    out: dict[str, Any] = {"success": success}
    if not success:
        reason = str(metrics.get("reason") or raw.get("reason") or "").strip()
        if reason:
            out["reason"] = reason
        return out
    for key in (
        "total_return",
        "sharpe_ratio",
        "max_drawdown",
        "win_rate",
        "profit_factor",
        "trade_count",
        "volatility",
    ):
        value = metrics.get(key)
        if _is_number(value):
            out[key] = value
    return out


def _extract_delta_summary(*, left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    left_metrics = left.get("metrics") if isinstance(left.get("metrics"), dict) else {}
    right_metrics = right.get("metrics") if isinstance(right.get("metrics"), dict) else {}
    for key, name in (("total_return", "delta_total_return"), ("sharpe_ratio", "delta_sharpe_ratio")):
        left_value = left_metrics.get(key)
        right_value = right_metrics.get(key)
        if _is_number(left_value) and _is_number(right_value):
            out[name] = float(left_value) - float(right_value)
    return out


def _copy_numeric_fields(
    target: dict[str, Any],
    source: dict[str, Any],
    keys: tuple[str, ...],
    *,
    include_none: bool = False,
) -> None:
    for key in keys:
        value = source.get(key)
        if _is_number(value):
            target[key] = value
        elif include_none:
            target[key] = None


def _extract_trader_final_score(record: dict[str, Any], trader_type: str) -> dict[str, Any]:
    final_score_layer = (
        record.get("final_score_layer")
        if isinstance(record.get("final_score_layer"), dict)
        else {}
    )
    rows = final_score_layer.get("by_trader") if isinstance(final_score_layer.get("by_trader"), list) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("trader_type") or "") != trader_type:
            continue
        return {
            "weighted_total_score": row.get("weighted_total_score"),
            "weighted_top10_avg_return": row.get("weighted_top10_avg_return"),
            "weighted_status": str(row.get("weighted_status") or ""),
            "breadth_status": str(row.get("breadth_status") or ""),
            "pool_status": str(row.get("pool_status") or ""),
            "rank": row.get("rank"),
        }
    return {}


def _score_delta(candidate_score: dict[str, Any], baseline_score: dict[str, Any], key: str) -> float | None:
    candidate_value = candidate_score.get(key)
    baseline_value = baseline_score.get(key)
    if _is_number(candidate_value) and _is_number(baseline_value):
        return float(candidate_value) - float(baseline_value)
    return None


def _build_offline_eval_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    results = raw.get("results") if isinstance(raw.get("results"), dict) else {}
    if not results:
        return None
    grouped: dict[str, dict[int, dict[str, Any]]] = {}
    for item in results.values():
        if not isinstance(item, dict):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        horizon_raw = item.get("horizon")
        if not trader_type or not isinstance(horizon_raw, int):
            continue
        grouped.setdefault(trader_type, {})[int(horizon_raw)] = item
    if not grouped:
        return None
    preferred_horizons = (60, 20, 10, 5)
    by_trader: dict[str, Any] = {}
    for trader_type, horizon_map in sorted(grouped.items()):
        selected_horizon = next((item for item in preferred_horizons if item in horizon_map), max(horizon_map))
        row = horizon_map.get(selected_horizon) or {}
        baselines = row.get("baselines") if isinstance(row.get("baselines"), dict) else {}
        candidate = row.get("candidate") if isinstance(row.get("candidate"), dict) else {}
        equal_weight = baselines.get("equal_weight") if isinstance(baselines.get("equal_weight"), dict) else {}
        governed = row.get("candidate_governed") if isinstance(row.get("candidate_governed"), dict) else {}
        compact_row: dict[str, Any] = {
            "horizon_used": selected_horizon,
            "window_start": str(row.get("window_start") or ""),
            "window_end": str(row.get("window_end") or raw.get("window_end") or ""),
        }
        if _is_number(row.get("plan_coverage_ratio")):
            compact_row["plan_coverage_ratio"] = row.get("plan_coverage_ratio")
        candidate_compact = _extract_metrics_compact(candidate)
        equal_weight_compact = _extract_metrics_compact(equal_weight)
        governed_compact = _extract_metrics_compact(governed)
        if candidate_compact:
            compact_row["candidate"] = candidate_compact
        if equal_weight_compact:
            compact_row["equal_weight"] = equal_weight_compact
        if governed_compact:
            compact_row["governed"] = governed_compact
        delta_candidate_vs_eq = _extract_delta_summary(left=candidate, right=equal_weight)
        if delta_candidate_vs_eq:
            compact_row["candidate_vs_equal_weight"] = delta_candidate_vs_eq
        delta_governed_vs_candidate = _extract_delta_summary(left=governed, right=candidate)
        if delta_governed_vs_candidate:
            compact_row["governed_vs_candidate"] = delta_governed_vs_candidate
        by_trader[trader_type] = compact_row
    summary_line = raw.get("summary")
    return {
        "window_end": str(raw.get("window_end") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "results_total": len(results),
        "summary_line": str(summary_line or "") if isinstance(summary_line, str) else "",
        "by_trader": by_trader,
    }


def _build_execution_by_trader_compact(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for trader_type, item in raw.items():
        if not isinstance(item, dict):
            continue
        orders = item.get("orders") if isinstance(item.get("orders"), dict) else {}
        compact: dict[str, Any] = {
            "status": str(item.get("status") or ""),
            "reason": str(item.get("reason") or ""),
        }
        _copy_numeric_fields(
            compact,
            orders,
            ("total", "rejected", "cash_constrained_partial_fill", "rejected_ratio"),
        )
        top_categories = orders.get("top_rejection_reason_categories")
        if isinstance(top_categories, list):
            compact["top_rejection_reason_categories"] = [
                row for row in top_categories[:3] if isinstance(row, dict)
            ]
        out[str(trader_type)] = compact
    return out


def _build_promotion_evidence_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    compact_row: dict[str, Any] = {
        "trader_type": str(item.get("trader_type") or ""),
        "horizon_used": item.get("horizon_used"),
        "reason": str(item.get("reason") or ""),
    }
    _copy_numeric_fields(
        compact_row,
        item,
        (
            "cand_ret",
            "eq_ret",
            "gov_ret",
            "cand_minus_eq_ret",
            "gov_minus_cand_ret",
            "gov_minus_eq_ret",
            "cand_fitness",
            "eq_fitness",
            "gov_fitness",
        ),
    )
    return compact_row


def _build_execution_sanity_compact(execution_sanity: dict[str, Any]) -> dict[str, Any]:
    execution_summary = execution_sanity.get("summary") if isinstance(execution_sanity.get("summary"), dict) else {}
    execution_by_trader = _build_execution_by_trader_compact(
        execution_sanity.get("by_trader") if isinstance(execution_sanity.get("by_trader"), dict) else {}
    )
    out: dict[str, Any] = {
        "status": str(execution_sanity.get("status") or ""),
        "by_trader": execution_by_trader,
    }
    _copy_numeric_fields(
        out,
        execution_summary,
        ("orders_total", "orders_rejected", "cash_constrained_partial_fill"),
        include_none=True,
    )
    out["top_rejection_reason_categories"] = (
        execution_summary.get("top_rejection_reason_categories")
        if isinstance(execution_summary.get("top_rejection_reason_categories"), list)
        else []
    )
    return out


def _build_promotion_evidence_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    recommendation = raw.get("recommendation") if isinstance(raw.get("recommendation"), dict) else {}
    profitability_gate = raw.get("profitability_gate") if isinstance(raw.get("profitability_gate"), dict) else {}
    execution_sanity = raw.get("execution_sanity") if isinstance(raw.get("execution_sanity"), dict) else {}
    rows = raw.get("rows") if isinstance(raw.get("rows"), list) else []
    compact_rows: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        compact_rows.append(_build_promotion_evidence_compact_row(item))
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    summary_compact: dict[str, Any] = {}
    _copy_numeric_fields(
        summary_compact,
        summary,
        ("traders_total", "traders_with_governed", "avg_gov_minus_cand_ret"),
        include_none=True,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "recommendation": {
            "status": str(recommendation.get("status") or ""),
            "decision": str(recommendation.get("decision") or ""),
            "reason": str(recommendation.get("reason") or ""),
            "blockers": [str(item) for item in (recommendation.get("blockers") or []) if str(item or "").strip()],
        },
        "profitability_gate": _build_profitability_gate_compact(profitability_gate),
        "execution_sanity": _build_execution_sanity_compact(execution_sanity),
        "summary": summary_compact,
        "by_trader": compact_rows,
    }


def _build_compact_by_trader(
    rows: Any,
    row_builder: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    if not isinstance(rows, dict):
        return {}
    compact_by_trader: dict[str, Any] = {}
    for trader_type, item in rows.items():
        if not isinstance(item, dict):
            continue
        compact_by_trader[str(trader_type)] = row_builder(item)
    return compact_by_trader


def _build_stock_selection_quality_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    compact_by_trader = _build_compact_by_trader(
        raw.get("by_trader"),
        _build_stock_selection_quality_compact_row,
    )
    return {
        "quality_run_id": str(raw.get("quality_run_id") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "window_end": str(raw.get("window_end") or ""),
        "feature_set_version": str(raw.get("feature_set_version") or ""),
        "label_family_version": str(raw.get("label_family_version") or ""),
        "training_profile_id": str(raw.get("training_profile_id") or ""),
        "execution_mode": str(raw.get("execution_mode") or ""),
        "source": str(raw.get("source") or ""),
        "trader_count": len(compact_by_trader),
        "by_trader": compact_by_trader,
    }


def _build_stock_selection_quality_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    rank_ic_by_horizon = item.get("rank_ic_by_horizon") if isinstance(item.get("rank_ic_by_horizon"), dict) else {}
    return {
        horizon: (
            (rank_ic_by_horizon.get(horizon) or {}).get("rank_ic_mean")
            if isinstance(rank_ic_by_horizon.get(horizon), dict)
            else None
        )
        for horizon in ("5d", "10d", "20d", "60d")
    }


def _build_style_fit_shadow_compact_row(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": str(item.get("status") or ""),
        "style_fit_score_0_1": item.get("style_fit_score_0_1")
        if _is_number(item.get("style_fit_score_0_1"))
        else None,
        "style_fit_bucket": str(item.get("style_fit_bucket") or ""),
        "feature_scope_by_trader_ref": str(item.get("feature_scope_by_trader_ref") or ""),
        "role_contract_version": str(item.get("role_contract_version") or ""),
    }


def _build_style_fit_shadow_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    summary = raw.get("summary") if isinstance(raw.get("summary"), dict) else {}
    compact_by_trader = _build_compact_by_trader(
        raw.get("per_trader"),
        _build_style_fit_shadow_compact_row,
    )
    return {
        "generated_at": str(raw.get("generated_at") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "style_fit_source_mode": str(raw.get("style_fit_source_mode") or summary.get("style_fit_source_mode") or ""),
        "style_fit_shadow_status": str(raw.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_model_load_status": str(raw.get("style_fit_shadow_model_load_status") or ""),
        "style_fit_shadow_loaded_trader_count": int(raw.get("style_fit_shadow_loaded_trader_count") or 0),
        "stock_selector_version_id": str(raw.get("stock_selector_version_id") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(summary.get("available_trader_count") or 0),
        "fit_trader_count": int(summary.get("fit_trader_count") or 0),
        "mismatch_trader_count": int(summary.get("mismatch_trader_count") or 0),
        "selector_version_id": str(summary.get("selector_version_id") or ""),
        "by_trader": compact_by_trader,
    }


def _clean_string_list(values: Any) -> list[str]:
    return [str(item or "") for item in (values or []) if str(item or "")]


def _zero_behavior_cleanup_allowed(row: dict[str, Any]) -> bool:
    return bool(row.get("zero_behavior_cleanup_allowed", row.get("zero_behavior_apply_allowed", False)))


def _zero_behavior_cleanup_blockers(row: dict[str, Any]) -> list[str]:
    return _clean_string_list(row.get("zero_behavior_cleanup_blockers", row.get("zero_behavior_blockers")))


def _build_pair_evidence_by_selected_trader(
    *,
    selected_repair_traders: list[str],
    pair_reviews: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    pair_reviews_by_trader = {
        str(row.get("trader_type") or ""): row
        for row in pair_reviews
        if isinstance(row, dict) and str(row.get("trader_type") or "")
    }
    pair_evidence_by_selected_trader: list[dict[str, Any]] = []
    for trader_type in selected_repair_traders:
        review = pair_reviews_by_trader.get(trader_type, {})
        adoption_recommendation = str(
            review.get("adoption_recommendation") or "run_paired_selector_repair_before_adopt"
        )
        pair_evidence_by_selected_trader.append(
            {
                "trader_type": trader_type,
                "review_status": str(review.get("review_status") or "not_run"),
                "adoption_recommendation": adoption_recommendation,
                "paired_control_run_id": str(review.get("paired_control_run_id") or ""),
                "candidate_run_id": str(review.get("candidate_run_id") or ""),
                "candidate_weighted_top10_avg_return": review.get("candidate_weighted_top10_avg_return"),
                "candidate_weighted_total_score": review.get("candidate_weighted_total_score"),
                "next_required_action": _next_required_action_for_selector_pair_review(
                    adoption_recommendation=adoption_recommendation,
                ),
            }
        )
    return pair_evidence_by_selected_trader


def _resolve_paired_control_evidence_status(
    *,
    selected_repair_traders: list[str],
    pair_evidence_by_selected_trader: list[dict[str, Any]],
) -> str:
    selected_review_statuses = {
        str(item.get("adoption_recommendation") or "")
        for item in pair_evidence_by_selected_trader
        if str(item.get("adoption_recommendation") or "")
    }
    if not selected_repair_traders:
        return "missing_selected_repair_traders"
    if selected_review_statuses and all(
        item == "already_adopted_in_current_production" for item in selected_review_statuses
    ):
        return "all_selected_pairs_adopted_in_current_production"
    if "already_adopted_in_current_production" in selected_review_statuses:
        return "partial_selected_pair_evidence_present"
    if selected_review_statuses:
        return "selected_pairs_need_review_or_run"
    return "selected_pair_evidence_missing"


def _build_rl_responsibility_migration_progress_summary(
    *,
    layer_rows: dict[str, dict[str, Any]],
    step_c_field_matrix: dict[str, Any],
    held_action_h3_stage_completion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    layer1 = layer_rows.get("layer_1_selector_upstream_candidate_quality") or {}
    layer2 = layer_rows.get("layer_2_style_fit_held_action_score") or {}
    layer3 = layer_rows.get("layer_3_posterior_position_confidence") or {}
    layer4 = layer_rows.get("layer_4_team_gate_trader_weight_coordination") or {}
    layer5 = layer_rows.get("layer_5_rl_retained_local_action_and_held_adjustment") or {}
    local_learning_intent_outputs = [
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ]
    legacy_learning_intent_unsupported_fields = [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    step_c_by_field = (
        step_c_field_matrix.get("by_field")
        if isinstance(step_c_field_matrix.get("by_field"), dict)
        else {}
    )
    selection_scores_raw = (
        step_c_by_field.get("selection_scores_raw")
        if isinstance(step_c_by_field.get("selection_scores_raw"), dict)
        else {}
    )
    effective_scores = (
        step_c_by_field.get("effective_scores")
        if isinstance(step_c_by_field.get("effective_scores"), dict)
        else {}
    )
    ranked_symbols = (
        step_c_by_field.get("ranked_symbols")
        if isinstance(step_c_by_field.get("ranked_symbols"), dict)
        else {}
    )
    readonly_acceptance_sources = (
        step_c_field_matrix.get("readonly_acceptance_sources")
        if isinstance(step_c_field_matrix.get("readonly_acceptance_sources"), dict)
        else {}
    )
    effective_scores_closure_for_ranked_symbols = (
        readonly_acceptance_sources.get("effective_scores_manual_review_closure_readout")
        if isinstance(readonly_acceptance_sources.get("effective_scores_manual_review_closure_readout"), dict)
        else {}
    )
    ranked_symbols_precondition_recheck = (
        readonly_acceptance_sources.get("ranked_symbols_owner_handoff_precondition_recheck")
        if isinstance(readonly_acceptance_sources.get("ranked_symbols_owner_handoff_precondition_recheck"), dict)
        else {}
    )
    effective_scores_manual_review_closed = bool(
        str(effective_scores_closure_for_ranked_symbols.get("status") or "") == "closed_not_deletion"
        and bool(effective_scores_closure_for_ranked_symbols.get("manual_review_acknowledged"))
    )
    ranked_symbols_recheck_closed_not_deletion = bool(
        str(ranked_symbols_precondition_recheck.get("precondition_recheck_result") or "")
        == "closed_not_deletion_owner_handoff_applied_keep_field"
        and str(ranked_symbols_precondition_recheck.get("ranked_symbols_status_after_recheck") or "")
        == "formal_owner_handoff_applied_keep_field_for_trace"
    )
    layer3_complete = str(layer3.get("status") or "") == "complete_readonly_posterior_confidence_strict_enforce_split"
    formal_position_sizing_enforce_allowed = bool(layer3.get("formal_position_sizing_enforce_allowed"))
    layer5_output_contract = (
        layer5.get("rl_output_default_responsibility_contract")
        if isinstance(layer5.get("rl_output_default_responsibility_contract"), dict)
        else {}
    )
    layer5_gap_summary = (
        layer5_output_contract.get("remaining_rl_burden_gap_summary")
        if isinstance(layer5_output_contract.get("remaining_rl_burden_gap_summary"), dict)
        else (
            layer5.get("remaining_rl_burden_gap_summary")
            if isinstance(layer5.get("remaining_rl_burden_gap_summary"), dict)
            else {}
        )
    )
    layer5_strength_review = (
        layer5_output_contract.get("strength_explanation_downgrade_review")
        if isinstance(layer5_output_contract.get("strength_explanation_downgrade_review"), dict)
        else (
            layer5.get("strength_explanation_downgrade_review")
            if isinstance(layer5.get("strength_explanation_downgrade_review"), dict)
            else {}
        )
    )
    layer5_serving_default_inputs_review = (
        layer5_output_contract.get("serving_default_inputs_review")
        if isinstance(layer5_output_contract.get("serving_default_inputs_review"), dict)
        else {}
    )
    layer1_rl_io_audit = (
        layer1.get("rl_io_migration_audit")
        if isinstance(layer1.get("rl_io_migration_audit"), dict)
        else {}
    )
    layer1_field_closure_review = (
        layer1_rl_io_audit.get("field_closure_review")
        if isinstance(layer1_rl_io_audit.get("field_closure_review"), dict)
        else {}
    )
    layer3_rl_io_audit = (
        layer3.get("rl_io_migration_audit")
        if isinstance(layer3.get("rl_io_migration_audit"), dict)
        else {}
    )
    layer3_posterior_feedback_guard = (
        layer3_rl_io_audit.get("posterior_feedback_guard_review")
        if isinstance(layer3_rl_io_audit.get("posterior_feedback_guard_review"), dict)
        else {}
    )
    layer2_rl_io_audit = (
        layer2.get("rl_io_migration_audit")
        if isinstance(layer2.get("rl_io_migration_audit"), dict)
        else {}
    )
    layer2_held_io_boundary = (
        layer2_rl_io_audit.get("held_mainline_io_boundary_review")
        if isinstance(layer2_rl_io_audit.get("held_mainline_io_boundary_review"), dict)
        else {}
    )
    layer5_retained_boundary_review = (
        layer5_output_contract.get("retained_rl_output_boundary_review")
        if isinstance(layer5_output_contract.get("retained_rl_output_boundary_review"), dict)
        else {}
    )
    layer5_held_io_boundary = (
        layer5_retained_boundary_review.get("held_mainline_io_boundary_review")
        if isinstance(layer5_retained_boundary_review.get("held_mainline_io_boundary_review"), dict)
        else {}
    )
    h3_completion = (
        held_action_h3_stage_completion
        if isinstance(held_action_h3_stage_completion, dict)
        else {}
    )
    h3_owner_handoff = (
        h3_completion.get("h3_formal_owner_handoff")
        if isinstance(h3_completion.get("h3_formal_owner_handoff"), dict)
        else {}
    )
    h3_owner_handoff_applied = bool(
        h3_owner_handoff.get("status") == "applied_no_behavior_delta"
        and h3_owner_handoff.get("held_main_decision_owner") == "h3_independent_override"
    )
    held_action_family = ["held_keep", "held_reduce", "held_exit", "held_add"]
    retained_rl_responsibilities = list(layer5_gap_summary.get("long_term_retained_responsibilities") or [])
    held_action_family_sources = [
        retained_rl_responsibilities,
        list(layer5_held_io_boundary.get("current_rl_owned_held_action_family") or []),
    ]
    retained_held_action_family = [
        field
        for field in held_action_family
        if any(field in source for source in held_action_family_sources)
    ]
    compat_retained_after_h3_owner_handoff = [
        field for field in retained_held_action_family
    ] if h3_owner_handoff_applied else []
    effective_retained_rl_responsibilities = (
        [field for field in retained_rl_responsibilities if field not in set(held_action_family)]
        if h3_owner_handoff_applied
        else list(retained_rl_responsibilities)
    )
    layer1_runtime_inputs_retained = [
        row.get("field")
        for row in layer1_field_closure_review.get("still_retained", [])
        if isinstance(row, dict) and row.get("field")
    ]
    if (
        not layer1_runtime_inputs_retained
        and str(layer1_field_closure_review.get("status") or "") == "layer_1_no_additional_runtime_input_removal_now"
    ):
        layer1_runtime_inputs_retained = ["effective_scores", "ranked_symbols"]
    layer3_downstream_only_fields = list(layer3_posterior_feedback_guard.get("downstream_only_fields") or [])
    if (
        not layer3_downstream_only_fields
        and str(layer3_posterior_feedback_guard.get("status") or "")
        == "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    ):
        layer3_downstream_only_fields = ["posterior_scale", "posterior_shrink", "capital_scale_hint"]
    layer3_forbidden_feedback_to_rl = list(layer3_posterior_feedback_guard.get("forbidden_feedback_to_rl") or [])
    if (
        not layer3_forbidden_feedback_to_rl
        and str(layer3_posterior_feedback_guard.get("status") or "")
        == "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    ):
        layer3_forbidden_feedback_to_rl = [
            "posterior_scale",
            "posterior_shrink",
            "capital_scale_hint",
            "ready_for_governed_enforce",
        ]
    layer4_rl_io_audit = layer4.get("rl_io_migration_audit") if isinstance(layer4.get("rl_io_migration_audit"), dict) else {}
    layer4_transferred_responsibilities = list(layer4_rl_io_audit.get("transferred_responsibilities") or [])
    if (
        not layer4_transferred_responsibilities
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_transferred_responsibilities = [
            "market_env_trader_weight_policy",
            "team_seat_budget_coordination",
            "risk_hard_limits_coordination",
            "performance_evidence_status_readout",
            "team_gate_loss_attribution",
        ]
    layer4_downstream_coordination_fields = [
        row.get("field")
        for row in (layer4_rl_io_audit.get("team_gate_downstream_coordination_fields") or [])
        if isinstance(row, dict) and row.get("field")
    ]
    if (
        not layer4_downstream_coordination_fields
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_downstream_coordination_fields = [
            "market_env_trader_weight_policy",
            "team_seat_budget",
            "risk_hard_limits",
            "performance_evidence_status",
            "team_gate_loss_attribution",
        ]
    layer4_forbidden_feedback_to_rl = list(layer4_rl_io_audit.get("currently_forbidden_feedback_to_rl") or [])
    if (
        not layer4_forbidden_feedback_to_rl
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_forbidden_feedback_to_rl = [
            "formal_team_weight",
            "seat_budget_behavior",
            "risk_hard_limits",
            "final_team_gate_decision",
            "promotion_profitability_gate",
        ]
    layer4_ws4_boundary_review = (
        layer4_rl_io_audit.get("ws4_formal_weight_and_seat_behavior_boundary_review")
        if isinstance(layer4_rl_io_audit.get("ws4_formal_weight_and_seat_behavior_boundary_review"), dict)
        else {}
    )
    if (
        not layer4_ws4_boundary_review
        and str(layer4_rl_io_audit.get("status") or "") == "field_level_review_ready_team_gate_downstream_only"
    ):
        layer4_ws4_boundary_review = {
            "status": "released_default_market_env_weight_apply_with_fail_safe",
            "scope": "team_gate_market_env_weight_apply_and_seat_budget_behavior_boundary",
            "team_gate_coordination_owner": "team_gate",
            "formal_team_weight_change_allowed": True,
            "formal_seat_budget_behavior_change_allowed": False,
            "formal_risk_hard_limits_behavior_change_allowed": False,
            "downstream_coordination_only_fields": [
                "market_env_trader_weight_policy",
                "team_seat_budget",
                "risk_hard_limits",
                "performance_evidence_status",
                "team_gate_loss_attribution",
            ],
            "protected_rl_surfaces": [
                "reward",
                "observation",
                "action_space",
                "serving_default_inputs",
                "training_label",
                *local_learning_intent_outputs,
            ],
            "protected_trading_surfaces": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "long_window_compare_required_before_unbounded_behavior_release": True,
            "profitability_rule": (
                "advisory_for_responsibility_handoff;hard_only_for_unbounded_formal_team_weight_or_seat_behavior_release"
            ),
            "decision": "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen",
            "next_allowed_action": "ws5_orders_positions_target_position_wider_release_scope_review",
            "must_not_read_as": [
                "unbounded_team_weight_change_without_freshness_sample_clip_gates",
                "seat_budget_behavior_can_change_now",
                "team_gate_loss_should_feedback_to_rl",
                "profit_must_improve_for_layer_4_responsibility_handoff",
            ],
        }
    current_rl_migration_state_by_category = {
        "status": "current_phase_mainline_summary_not_formal_release",
        "transferred_responsibilities": [
            "layer_1_selector_candidate_quality_style_reference_repair_priority",
            "layer_2_h2_held_same_direction_assist_evidence_only",
            "layer_3_posterior_trader_position_confidence_and_rebalance_threshold_explanation",
            "layer_4_team_gate_seat_risk_and_weight_coordination_downstream_only",
        ],
        "landed_reductions": list(layer5_gap_summary.get("landed_reductions") or []),
        "downgraded_fields_retained": list(
            layer5_gap_summary.get("downgraded_responsibilities_fields_retained") or []
        ),
        "retained_rl_responsibilities": list(effective_retained_rl_responsibilities),
        "compat_fields_retained_after_h3_owner_handoff": list(compat_retained_after_h3_owner_handoff),
        "compat_retention_reason_after_h3_owner_handoff": (
            "h3_owns_held_main_decision_owner_but_current_no_behavior_delta_keeps_existing_rl_or_adapter_action_fields_for_consumers"
            if h3_owner_handoff_applied
            else ""
        ),
        "frozen_or_blocked": list(layer5_gap_summary.get("frozen_or_not_degradable_now") or []),
        "serving_default_inputs_review_status": str(
            layer5_serving_default_inputs_review.get("status") or ""
        ),
        "held_mainline_io_boundary_status": (
            "h3_owner_handoff_applied_fields_retained_for_compat_no_behavior_delta"
            if h3_owner_handoff_applied
            else str(layer5_held_io_boundary.get("status") or "")
        ),
        "held_mainline_consumer_audit_status": str(
            (
                layer5_held_io_boundary.get("consumer_audit")
                if isinstance(layer5_held_io_boundary.get("consumer_audit"), dict)
                else {}
            ).get("status")
            or ""
        ),
        "layer_1_field_closure_review_status": str(layer1_field_closure_review.get("status") or ""),
        "layer_3_posterior_feedback_guard_status": str(layer3_posterior_feedback_guard.get("status") or ""),
        "layer_1_effective_io_boundary_status": "selector_handoff_applied_selection_scores_raw_removed_strength_fields_retained_no_behavior_delta",
        "layer_3_effective_io_boundary_status": "posterior_handoff_applied_downstream_only_no_rl_feedback_no_runtime_input_reduction",
        "layer_4_effective_io_boundary_status": "team_gate_handoff_applied_downstream_coordination_only_no_rl_feedback",
        "h3_contract_card_status": (
            "h3_formal_owner_handoff_applied_no_behavior_delta"
            if h3_owner_handoff_applied
            else "ready_minimal_card_complete_but_formal_apply_frozen"
        ),
        "h3_formal_owner_handoff_status": str(h3_owner_handoff.get("status") or "not_applied"),
        "held_main_decision_owner": str(
            h3_owner_handoff.get("held_main_decision_owner") or "rl_or_existing_adapter_held_mainline"
        ),
        "held_main_decision_owner_handoff_applied": bool(h3_owner_handoff_applied),
        "h3_formal_behavior_delta_allowed": bool(h3_owner_handoff.get("formal_behavior_delta_allowed")),
        "real_rl_mainline_burden_reduction_complete": False,
        "formal_behavior_change_allowed": False,
        "next_focus": (
            "stop_expanding_h3_contract_card_reuse_five_layer_overview_for_next_rl_migration_decision"
        ),
        "must_not_read_as": [
            "rl_mainline_released",
            "h3_formal_apply_allowed",
            "effective_scores_or_ranked_symbols_deletion_allowed",
            "orders_or_positions_can_change",
        ],
    }
    rl_mainline_io_deletion_feasibility = {
        "status": "review_complete_no_behavior_change",
        "scope": "already_handed_off_owner_fields_only",
        "reward_observation_action_space_reviewed": True,
        "formal_mainline_change_allowed": False,
        "ws1_consumer_audit": {
            "status": "completed_keep_fields_no_behavior_change",
            "scope": "effective_scores_and_ranked_symbols_only",
            "producer_boundary": {
                "effective_scores": "selector_or_existing_formal_scoring_source_plus_rank_based_strength_supplier_candidate",
                "ranked_symbols": "formal_candidate_order_source",
                "effective_scores_rank_based": (
                    "derived_from_ranked_symbols_for_strength_fields_only_not_candidate_order_owner"
                ),
            },
            "formal_consumers": {
                "effective_scores": [
                    "trader_rl_serving_runtime_input",
                    "confidence_raw_strength_effective_selection_score_generation",
                    "effective_scores_rank_based_shadow_summary_baseline",
                    "team_default_behavior_confidence_strength_fallback",
                    "step_c_system_review",
                    "manual_review_and_formal_evidence_summary",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "ranked_symbols": [
                    "trader_rl_serving_runtime_candidate_order",
                    "effective_scores_rank_based_candidate_score_derivation",
                    "ranked_symbols_shadow_summary",
                    "candidate_order_fallback_and_empty_pool_guard",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
            },
            "test_consumers": {
                "effective_scores": [
                    "tests/unit/zservices/test_rl_serving_runtime.py",
                    "tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py",
                    "tests/unit/test_rl_step_c_system_review_service.py",
                    "tests/unit/test_manual_review_rl_step_c_bounded_transfer.py",
                    "tests/unit/test_formal_evidence_summary_service.py",
                ],
                "ranked_symbols": [
                    "tests/unit/zservices/test_rl_serving_runtime.py",
                    "tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py",
                    "tests/unit/test_rl_step_c_system_review_service.py",
                    "tests/unit/test_formal_evidence_summary_service.py",
                    "tests/unit/test_trading_plan_page_team_seat_readout.py",
                ],
            },
            "field_level_decision": {
                "effective_scores": "keep_original_field_prepare_downgrade_only_after_consumer_signout",
                "ranked_symbols": "keep_original_field_block_deletion_until_candidate_order_owner_handoff",
            },
            "deletion_allowed_now": False,
            "rename_allowed_now": False,
            "readonly_trace_only_allowed_now": False,
            "next_allowed_action": "plan_fixture_diff_for_effective_scores_rank_based_strength_only_no_order_or_position_delta",
            "must_not_read_as": [
                "effective_scores_can_be_deleted",
                "ranked_symbols_can_be_deleted",
                "ranked_symbols_formal_ordering_owner_handed_off",
                "rank_based_strength_supplier_replaces_candidate_order_owner",
            ],
        },
        "ws1_strength_only_downgrade_fixture_diff": {
            "status": "passed_no_protected_behavior_delta",
            "scope": "effective_scores_rank_based_strength_fields_only",
            "evidence_source": "production_aligned_replay_generated_plans_fixture_diff_reused",
            "baseline_root": "runtime_data/production_aligned_replay_generated_plans/223d107038ae83b9",
            "candidate_root": "runtime_data/production_aligned_replay_generated_plans_rank_based_guarded/05f8540b50e90cd3",
            "files_checked": 25,
            "allowed_signal_differences": 106,
            "forbidden_signal_differences": 0,
            "critical_forbidden_signal_differences": 0,
            "order_differences": 0,
            "allowed_difference_fields": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
                "effective_selection_score_source",
                "team_behavior_confidence",
                "team_behavior_strength",
                "effective_scores_rank_based_formal_wiring",
                "diagnostics",
            ],
            "protected_unchanged_fields": [
                "orders",
                "positions",
                "target_position",
                "target_pct",
                "action_hint",
                "signal_action",
                "projection",
                "seat_action_mode",
                "policy_entry_score",
                "signal_strength",
                "reward",
                "observation",
                "action_space",
                "training_label",
            ],
            "decision": "effective_scores_strength_only_downgrade_can_continue_but_original_field_stays_compat",
            "deletion_allowed_now": False,
            "ranked_symbols_change_allowed_now": False,
            "formal_behavior_delta": False,
            "next_allowed_action": "ws2_rl_serving_io_mainline_change_layered_review_without_reward_action_space",
            "must_not_read_as": [
                "effective_scores_can_be_deleted",
                "ranked_symbols_can_be_deleted_or_reordered",
                "orders_positions_target_position_or_action_hint_can_change",
                "profitability_improvement_proven",
            ],
        },
        "ws2_rl_serving_io_mainline_layered_review": {
            "status": "completed_no_mainline_change",
            "scope": "serving_default_inputs_observation_training_label_only_reward_action_space_frozen",
            "formal_mainline_change_allowed": False,
            "model_training_or_manifest_change": False,
            "runtime_inputs_removed_now": [],
            "already_slimmed_runtime_inputs": [
                "selection_scores_raw",
                "portfolio_context_guard",
            ],
            "compat_runtime_inputs_retained": [
                "effective_scores",
                "ranked_symbols",
            ],
            "observation_decision": "keep_current_schema_no_downstream_feedback",
            "training_label_decision": "keep_current_contract_no_downstream_feedback",
            "reward_decision": "frozen_not_in_ws2",
            "action_space_decision": "frozen_not_in_ws2",
            "protected_unchanged_surfaces": [
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "decision": "ws2_layered_review_complete_keep_rl_serving_mainline_unchanged",
            "next_allowed_action": "ws3_h3_held_behavior_delta_protected_field_diff",
            "must_not_read_as": [
                "rl_serving_default_inputs_can_change_now",
                "observation_or_training_label_can_change_now",
                "reward_or_action_space_can_change_now",
                "formal_mainline_change_allowed",
            ],
        },
        "ws3_h3_held_behavior_delta_protected_field_diff": {
            "status": "completed_no_behavior_delta_protected_fields_unchanged",
            "scope": "h3_held_keep_reduce_exit_add_owner_handoff_only",
            "held_owner": "h3_independent_override" if h3_owner_handoff_applied else "not_applied",
            "behavior_delta_requested_now": False,
            "protected_field_differences": {
                "orders": 0,
                "positions": 0,
                "target_position": 0,
                "action_hint": 0,
                "seat_action_mode": 0,
                "reward": 0,
                "observation": 0,
                "action_space": 0,
                "training_label": 0,
            },
            "allowed_future_delta_scope_requires_new_signout": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "h3_behavior_delta_release_candidate_review": {
                "status": "dry_run_contract_ready_formal_behavior_delta_still_frozen",
                "scope": "held_keep_reduce_exit_add_candidate_diff_only",
                "current_owner": "h3_independent_override",
                "candidate_input_field": "h3_candidate_held_action",
                "dry_run_output_field": "h3_held_behavior_delta_dry_run",
                "formal_behavior_delta_allowed_now": False,
                "behavior_changed_now": False,
                "current_apply_decision": "dry_run_only_do_not_apply_to_formal_actions",
                "allowed_candidate_actions": [
                    "held_keep",
                    "held_reduce",
                    "held_exit",
                    "held_add",
                ],
                "protected_fields_must_not_change_in_dry_run": [
                    "orders",
                    "positions",
                    "target_position",
                    "action_hint",
                    "seat_action_mode",
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "minimal_fixture_diff_review": {
                    "status": "passed_minimal_fixture_diff_no_protected_behavior_delta",
                    "fixture_case": "held_keep_to_held_reduce_candidate_dry_run",
                    "allowed_signal_differences": [
                        "h3_candidate_held_action",
                        "h3_held_behavior_delta_dry_run",
                    ],
                    "protected_plan_differences": 0,
                    "protected_signal_differences": 0,
                    "orders_positions_differences": 0,
                    "formal_behavior_delta_allowed": False,
                    "behavior_changed": False,
                    "verification": (
                        "build_h3_apply_candidate_dry_run_fixture_diff_accepts_h3_behavior_delta_dry_run_only"
                    ),
                    "must_not_read_as": [
                        "h3_formal_apply_allowed",
                        "orders_positions_target_position_action_hint_delta_signed_out",
                        "money_behavior_release",
                    ],
                },
                "small_scope_formal_apply_contract_draft": {
                    "status": "released_controlled_ssot_default_all_held_signals_guarded",
                    "scope": "all_formal_trader_held_signal_family_delta_only",
                    "release_allowed_now": True,
                    "formal_behavior_delta_allowed_after_draft": True,
                    "release_mode": "ssot_default_guarded_all_held_signals",
                    "default_runtime_behavior": "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing",
                    "ssot_default_config_path": "config/config.json::trading_plan_generation.h3_formal_apply_mode",
                    "ssot_default_config_value": "all_held_signals",
                    "full_h3_behavior_release_allowed": True,
                    "candidate_owner": "h3_independent_override",
                    "eligible_current_actions": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "eligible_candidate_actions": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "allowed_behavior_delta_fields_when_released": [
                        "seat_action_mode",
                        "signal_action",
                        "action_hint",
                        "target_position",
                        "target_pct",
                        "projection",
                        "orders",
                        "positions",
                    ],
                    "still_forbidden_surfaces": [
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                        "serving_default_inputs",
                        "model_latest",
                        "model_history",
                        "model_manifest",
                    ],
                    "required_consumer_signout_before_release": [
                        "trading_plan_generation_signals",
                        "order_builder_action_mapping",
                        "position_sizing_target_context",
                        "rebalance_scheduler_policy_entry_context",
                        "trading_plan_brief_and_review_case_pack",
                        "held_action_shadow_training_samples_readonly_trace_only",
                    ],
                    "required_evidence_before_release": [
                        "fixture_or_plan_diff_names_each_changed_target_position_action_hint_order_position_field",
                        "h3_behavior_delta_source_visible_on_each_changed_signal",
                        "no_reward_observation_action_space_training_label_delta",
                        "manual_backup_restore_policy_confirmed",
                        "no_clear_h3_attributable_new_execution_cost_turnover_drawdown_or_loss_damage",
                    ],
                    "single_signal_formal_apply_fixture_contract_review": {
                        "status": "passed_contract_and_runtime_manual_mode_release",
                        "fixture_case": "stable_held_keep_to_held_reduce_single_signal",
                        "contract_function": "build_h3_small_scope_formal_apply_fixture_contract",
                        "runtime_apply_enabled": True,
                        "formal_apply_allowed": True,
                        "formal_behavior_delta_allowed": True,
                        "formal_apply_scope": "manual_single_stable_signal_only",
                        "changed_signal_count": 1,
                        "max_changed_signal_count": 1,
                        "explained_behavior_delta_fields": [
                            "orders",
                            "positions",
                            "seat_action_mode",
                            "signal_action",
                            "target_position",
                            "target_pct",
                            "action_hint",
                            "projection",
                        ],
                        "forbidden_delta_fields_checked": [
                            "reward",
                            "observation",
                            "action_space",
                            "training_label",
                            "serving_default_inputs",
                        ],
                        "unexplained_behavior_deltas": 0,
                        "forbidden_deltas": 0,
                        "profit_improvement_required": False,
                        "must_not_read_as": [
                            "default_runtime_h3_formal_apply_enabled",
                            "unbounded_h3_formal_apply_allowed",
                            "reward_observation_action_space_training_label_can_change",
                        ],
                    },
                    "runtime_small_scope_apply_entry_review": {
                        "status": "released_ssot_default_guarded_all_held_signals_mode",
                        "config_field": "TradingPlanGenerationConfig.h3_formal_apply_mode",
                        "class_default_value": "off",
                        "ssot_default_config_path": "config/config.json::trading_plan_generation.h3_formal_apply_mode",
                        "ssot_default_config_value": "all_held_signals",
                        "non_off_modes": ["single_stable_signal", "stable_held_signals", "all_held_signals"],
                        "runtime_apply_allowed_by_ssot_default": True,
                        "runtime_apply_noop_without_required_candidate": True,
                        "manual_runtime_apply_allowed": True,
                        "manual_mode_scope": "all_formal_trader_held_signals_with_h3_candidate_target_position_or_auto_candidate",
                        "max_changed_signal_count": "all_eligible_held_signals",
                        "allowed_traders": [
                            "stable",
                            "trend",
                            "opportunistic",
                            "explorer",
                        ],
                        "required_candidate_fields": [
                            "h3_candidate_held_action",
                            "h3_candidate_target_position",
                        ],
                        "applied_signal_fields": [
                            "seat_action_mode",
                            "signal_action",
                            "action_hint",
                            "target_position",
                            "target_pct",
                            "projection",
                            "h3_formal_apply_contract",
                        ],
                        "forbidden_fields_unchanged": [
                            "reward",
                            "observation",
                            "action_space",
                            "training_label",
                            "serving_default_inputs",
                        ],
                        "must_not_read_as": [
                            "unbounded_h3_formal_apply_enabled",
                            "non_held_h3_apply_allowed",
                            "reward_observation_action_space_training_label_can_change",
                        ],
                    },
                    "first_apply_limit": {
                        "max_changed_signal_count": "all_eligible_held_signals",
                        "max_symbols": "all_eligible_held_symbols",
                        "allow_all_traders": True,
                        "allowed_traders": [
                            "stable",
                            "trend",
                            "opportunistic",
                            "explorer",
                        ],
                        "reason": "consistent_h3_held_owner_for_all_formal_traders",
                    },
                    "profitability_rule": (
                        "not_required_to_be_more_profitable_for_responsibility_release;"
                        "hard_stop_only_for_clear_h3_attributable_new_damage"
                    ),
                    "rollback_policy": "user_manual_project_backup_restore",
                    "next_action": "keep_ssot_default_all_held_signals_guarded_do_not_expand_to_non_held_or_unbounded_capital",
                },
                "required_before_any_formal_apply": [
                    "formal_h3_behavior_delta_contract_signed_out",
                    "plan_or_fixture_diff_explains_target_position_action_hint_orders_positions_delta",
                    "downstream_consumers_read_h3_behavior_delta_source_in_same_change",
                    "reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                ],
                "profitability_rule": (
                    "not_required_to_improve_every_window;hard_stop_only_for_clear_h3_attributable_new_damage"
                ),
                "next_action": "keep_all_held_signals_as_ssot_default_guarded_h3_behavior_source",
            },
            "current_allowed_delta_scope": ["ssot_default_all_held_signals_guarded_all_formal_traders"],
            "formal_behavior_delta_allowed": True,
            "formal_behavior_delta_release_mode": "ssot_default_guarded_all_held_signals",
            "default_runtime_behavior": "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing",
            "manual_recovery_policy": "user_manual_project_backup_restore",
            "profitability_rule": (
                "profit_and_drawdown_are_advisory_for_h3_responsibility_handoff;"
                "hard_stop_only_for_attributable_new_damage_or_unbounded_capital_delta"
            ),
            "decision": "h3_ssot_default_all_held_signals_guarded_behavior_source_released",
            "next_allowed_action": "ws4_team_gate_formal_weight_and_seat_behavior_boundary_review",
            "must_not_read_as": [
                "h3_default_runtime_can_change_non_held_or_non_candidate_signals",
                "h3_unbounded_capital_delta_allowed",
                "held_action_fields_can_stop_existing_output_now",
                "profit_improvement_required_for_owner_handoff",
            ],
        },
        "ws4_team_gate_formal_weight_and_seat_behavior_boundary_review": {
            "status": "completed_default_apply_release_with_fail_safe",
            "scope": "team_gate_formal_weight_seat_budget_risk_limits_downstream_only",
            "formal_team_weight_change_allowed": True,
            "controlled_formal_team_weight_apply_allowed": True,
            "controlled_apply_config_field": "TradingPlanGenerationConfig.market_env_weight_policy_mode",
            "controlled_apply_mode": "apply",
            "default_runtime_behavior": "ssot_apply_with_stale_or_missing_policy_noop",
            "ssot_default_config_path": "config/config.json::trading_plan_generation.market_env_weight_policy_mode",
            "ssot_default_config_value": "apply",
            "formal_seat_budget_behavior_change_allowed": False,
            "formal_risk_hard_limits_behavior_change_allowed": False,
            "team_gate_loss_feedback_to_rl_allowed": False,
            "rl_training_label_feedback_allowed": False,
            "allowed_behavior_delta_fields": [
                "weights_by_trader",
                "market_env_bias",
                "team_default_fused_signal_weighting",
                "orders_positions_only_when_explained_by_fresh_market_env_weight_policy_and_existing_order_guards",
            ],
            "protected_field_differences": {
                "reward": 0,
                "observation": 0,
                "action_space": 0,
                "serving_default_inputs": 0,
                "training_label": 0,
            },
            "downstream_only_fields": [
                "market_env_trader_weight_policy",
                "team_seat_budget",
                "risk_hard_limits",
                "performance_evidence_status",
                "team_gate_loss_attribution",
            ],
            "long_window_compare_required_before_behavior_release": False,
            "long_window_compare_required_before_unbounded_or_seat_release": True,
            "formal_release_confirmation": {
                "status": "released_default_market_env_weight_apply_with_fail_safe",
                "pre_release_review_status": "completed_default_apply_release",
                "candidate_release_mode": "ssot_default_apply_with_freshness_sample_clip_gates",
                "release_preconditions_status": "default_apply_available_stale_or_missing_policy_noop",
                "existing_long_window_evidence_review": {
                    "status": "not_sufficient_for_formal_release",
                    "current_formal_final_summary_attached": False,
                    "temp_research_artifacts_found": True,
                    "temp_research_artifacts_release_basis": False,
                    "latest_formal_profit_path_team_gate_loss_status": "ready_watch_for_money_behavior",
                    "decision": "allow_default_apply_only_under_existing_freshness_sample_clip_fail_safe",
                },
                "release_decision": "allow_default_market_env_weight_apply_with_fail_safe",
                "release_scope": "market_env_weight_policy_mode_apply_from_ssot_default_only",
                "user_confirmation_recorded": True,
                "confirmed_scope": "default_team_weight_apply_only_no_seat_or_risk_behavior_release",
                "minimum_before_release": [
                    "ssot_market_env_weight_policy_mode_apply_configured",
                    "fresh_market_env_trader_weight_policy",
                    "freshness_gate_passed_or_fail_safe_noop",
                    "reward_observation_action_space_training_label_unchanged",
                    "manual_backup_restore_available",
                ],
                "allowed_pre_release_work": [
                    "use_market_env_weight_policy_mode_apply_from_ssot_default",
                    "review_existing_team_gate_long_window_compare_before_default_release",
                    "confirm_orders_positions_risk_and_rl_training_contract_stay_unchanged",
                    "confirm_user_manual_backup_restore_available",
                ],
                "still_not_allowed": [
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "unexplained_orders_or_positions_change",
                    "team_gate_loss_feedback_to_rl",
                ],
                "default_safe_behavior": "apply_market_env_weight_policy_when_fresh_else_noop_keep_existing_seat_budget_order_guards",
                "does_not_release": [
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "unexplained_orders_or_positions_change",
                    "team_gate_loss_feedback_to_rl",
                    "rl_training_label_change",
                ],
            },
            "profitability_rule": (
                "advisory_for_responsibility_handoff;hard_only_for_formal_team_weight_or_seat_behavior_release"
            ),
            "decision": "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen",
            "next_allowed_action": "ws5_orders_positions_target_position_wider_release_scope_review",
            "must_not_read_as": [
                "unbounded_team_weight_change_without_freshness_sample_clip_gates",
                "seat_budget_behavior_can_change_now",
                "team_gate_loss_can_be_rl_reward_or_training_label",
                "profit_improvement_required_for_layer_4_handoff",
            ],
        },
        "ws5_orders_positions_target_position_wider_release_scope_review": {
            "status": "completed_scope_review_released_with_fail_safe",
            "scope": "orders_positions_target_position_action_hint_wider_behavior_release",
            "current_release_allowed": True,
            "module_owner_scope_required": True,
            "module_owner_scope_declared_now": True,
            "manual_backup_restore_policy": "user_manual_project_backup_restore",
            "module_specific_signout_review": {
                "status": "released_for_position_sizing_to_order_builder_with_fail_safe",
                "owner": "position_sizing_to_order_builder",
                "used_for_rl_feedback": False,
                "allowed_delta_fields": [
                    "target_position",
                    "buy_order_quantity",
                    "buy_order_value",
                    "planned_position_shares",
                ],
                "forbidden_delta_fields": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "fail_safe": "missing_stale_or_insufficient_nonfuture_evidence_falls_back_to_safe_baseline_or_noop",
                "manual_recovery": "user_manual_project_backup_restore",
                "must_not_read_as": [
                    "h3_team_gate_or_learning_intent_can_take_over_orders_positions_in_this_scope",
                    "orders_positions_can_change_without_nonfuture_position_sizing_evidence",
                    "downstream_order_position_result_can_be_rl_reward_observation_or_training_label",
                ],
            },
            "current_protected_field_differences": {
                "reward": 0,
                "observation": 0,
                "action_space": 0,
                "training_label": 0,
            },
            "allowed_explained_behavior_delta_fields": [
                "target_position",
                "buy_order_quantity",
                "buy_order_value",
                "planned_position_shares",
            ],
            "stable_contract_fields": {
                "target_position": "compat_signal_field_pre_sizing_not_final_capital_decision",
                "local_intended_target_position_before_position_sizing": "primary_learning_intent_successor_field_for_position_sizing",
                "action_hint": "stable_signal_action_contract_for_consumers",
            },
            "released_owner_modules": [
                "position_sizing_to_order_builder",
            ],
            "still_not_allowed": [
                "h3_held_behavior_order_position_takeover_in_this_scope",
                "team_gate_order_position_takeover_in_this_scope",
                "learning_intent_successor_order_position_takeover_in_this_scope",
                "reward_observation_action_space_training_label_change",
            ],
            "decision": "wider_orders_positions_target_position_release_scope_review_complete_released_with_fail_safe",
            "next_allowed_action": "ws6_reward_observation_action_space_contract_review",
            "must_not_read_as": [
                "unbounded_orders_positions_target_position_change_without_module_specific_signout",
                "target_position_can_be_redefined_without_consumers",
                "all_modules_can_change_capital_behavior_at_once",
                "profit_must_improve_for_scope_review",
            ],
        },
        "ws6_reward_observation_action_space_contract_review": {
            "status": "completed_contract_review_keep_frozen",
            "scope": "reward_observation_action_space_training_label_model_contract_only",
            "current_change_allowed": False,
            "model_training_or_manifest_change": False,
            "new_model_artifact_produced": False,
            "latest_history_manifest_overwritten": False,
            "reward_decision": "keep_current_contract_no_downstream_feedback",
            "observation_decision": "keep_current_schema_no_downstream_feedback",
            "action_space_decision": "keep_current_identity_no_projection_change",
            "training_label_decision": "keep_current_contract_no_downstream_feedback",
            "forbidden_feedback_sources": [
                "team_gate_final_decision",
                "posterior_position_sizing_result",
                "h3_held_owner_decision",
                "orders",
                "positions",
                "profitability_gate",
            ],
            "future_model_contract_first_release_requires": [
                "model_learning_objective_declared",
                "producer_and_formal_consumer_declared",
                "observation_schema_version_bump_or_explicit_no_change",
                "action_space_identity_and_version_reviewed",
                "reward_function_aligned_with_formal_evaluation_and_business_goal",
                "training_serving_consistency_tests",
                "latest_history_manifest_tracking",
                "manual_backup_restore_ready",
            ],
            "decision": "reward_observation_action_space_contract_review_complete_keep_rl_training_contract_frozen",
            "next_allowed_action": "full_formal_release_boundary_summary_or_archive",
            "must_not_read_as": [
                "reward_can_change_now",
                "observation_can_change_now",
                "action_space_can_change_now",
                "training_label_can_change_now",
                "downstream_team_gate_h3_or_posterior_can_be_rl_training_signal",
            ],
        },
        "field_decisions": {
            "selection_scores_raw": {
                "owner_after_handoff": "selector_layer_trace_only",
                "decision": "downgrade_to_readonly_trace",
                "runtime_input_action": "already_removed_from_rl_runtime_input",
                "output_action": "keep_signal_trace_for_audit_and_rollback",
                "formal_behavior_delta": False,
                "next_gate": "none_current_phase",
            },
            "confidence": {
                "owner_after_handoff": "effective_scores_rank_based_strength_supplier",
                "decision": "compat_keep",
                "runtime_input_action": "keep_as_signal_strength_explanation_field",
                "output_action": "keep_existing_field_name_for_consumers",
                "formal_behavior_delta": False,
                "next_gate": "consumer_audit_before_any_rename",
            },
            "raw_strength": {
                "owner_after_handoff": "effective_scores_rank_based_strength_supplier",
                "decision": "compat_keep",
                "runtime_input_action": "keep_as_signal_strength_explanation_field",
                "output_action": "keep_existing_field_name_for_consumers",
                "formal_behavior_delta": False,
                "next_gate": "consumer_audit_before_any_rename",
            },
            "effective_selection_score": {
                "owner_after_handoff": "effective_scores_rank_based_strength_supplier",
                "decision": "compat_keep",
                "runtime_input_action": "keep_as_signal_strength_explanation_field",
                "output_action": "keep_existing_field_name_for_consumers",
                "formal_behavior_delta": False,
                "next_gate": "consumer_audit_before_any_rename",
            },
            "effective_scores": {
                "owner_after_handoff": "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier",
                "decision": "shared_contract_keep",
                "runtime_input_action": "keep_original_runtime_input_for_candidate_context_fallback_and_review_consumers",
                "output_action": "keep_original_field_and_rank_based_strength_owner_diagnostics",
                "formal_behavior_delta": False,
                "next_gate": "replacement_candidate_context_and_fallback_contract_required_before_deletion",
            },
            "ranked_symbols": {
                "owner_after_handoff": "deterministic_candidate_order_successor",
                "decision": "shared_contract_keep",
                "runtime_input_action": "successor_order_feeds_runtime_when_ranked_symbols_shadow_field_enabled",
                "output_action": "keep_original_field_for_trace_fallback_empty_pool_guard_and_review_consumers",
                "formal_behavior_delta": False,
                "next_gate": "remaining_consumer_cleanup_before_field_deletion",
            },
            "held_keep": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "held_reduce": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "held_exit": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "held_add": {
                "owner_after_handoff": "h3_independent_override",
                "decision": "compat_keep_no_behavior_delta",
                "runtime_input_action": "keep_existing_action_family_field_for_consumers",
                "output_action": "keep_field_name_until_h3_behavior_delta_is_separately_signed_out",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_signout_before_rename_or_stop_output",
            },
            "local_intended_target_position_before_position_sizing": {
                "owner_after_handoff": "learning_intent_successor_v1_primary_local_field",
                "decision": "primary_local_field_keep",
                "runtime_input_action": "primary_learning_intent_input",
                "output_action": "keep_local_field_for_position_sizing_and_review",
                "formal_behavior_delta": True,
                "next_gate": "separate_behavior_contract_required_before_semantic_change",
            },
            "target_position": {
                "owner_after_handoff": "stable_signal_compat_field_pre_sizing_not_final_capital_decision",
                "decision": "compat_keep_not_in_current_deletion_scope",
                "runtime_input_action": "not_a_runtime_input_deletion_candidate",
                "output_action": "keep_stable_signal_field_with_semantic_role",
                "formal_behavior_delta": False,
                "next_gate": "position_sizing_or_order_behavior_signout_required_before_change",
            },
            "action_hint": {
                "owner_after_handoff": "stable_signal_compat_field",
                "decision": "compat_keep_not_in_current_deletion_scope",
                "runtime_input_action": "not_a_runtime_input_deletion_candidate",
                "output_action": "keep_until_h3_or_order_consumer_contract_changes",
                "formal_behavior_delta": False,
                "next_gate": "h3_behavior_delta_or_order_consumer_signout_required_before_change",
            },
        },
            "decision_counts": {
                "downgrade_to_readonly_trace": 1,
                "compat_keep": 3,
                "shared_contract_keep": 2,
                "compat_keep_no_behavior_delta": 4,
                "primary_local_field_keep": 1,
                "compat_keep_not_in_current_deletion_scope": 2,
            },
        "must_not_read_as": [
            "reward_observation_action_space_can_change",
            "effective_scores_or_ranked_symbols_can_be_deleted_now",
            "h3_can_change_held_actions_now",
            "orders_positions_or_target_position_can_change",
        ],
        "human_read": (
            "已迁走 owner 的字段先完成分层：selection_scores_raw 已只读留痕；"
            "effective_scores 已完成强弱解释接班但原字段按共享契约保留，ranked_symbols 已完成 owner handoff 但按共享契约保留；held_* 仍兼容保留；"
            "local_* 是当前 learning-intent 主读口，旧 learning-intent 字段只作为历史事实留痕且正式读板不再兜底。"
        ),
    }
    full_formal_release_roadmap = {
        "status": "completed_all_workstream_boundary_reviews_no_full_release",
        "goal": "complete_full_formal_release_after_current_responsibility_handoff",
        "profitability_rule": (
            "profit_and_drawdown_are_safety_advisory_for_capital_behavior_not_hard_gate_for_responsibility_handoff"
        ),
        "ordered_workstreams": [
            {
                "id": "ws1_effective_scores_ranked_symbols_downgrade",
                "scope": "decide_delete_rename_compat_keep_or_readonly_trace_for_effective_scores_and_ranked_symbols",
            "current_status": "strength_only_fixture_diff_passed_keep_fields_compat",
            "hard_blockers": [
                    "effective_scores_field_still_needed_by_runtime_candidate_context_fallback_team_default_and_review_consumers",
                    "ranked_symbols_field_still_needed_by_trace_fallback_empty_pool_guard_and_review_consumers",
                ],
                "verification": "plan_fixture_diff_passed_no_orders_positions_target_position_action_hint_delta",
                "next_allowed_action": "keep_effective_scores_and_ranked_symbols_as_shared_contract_fields",
            },
            {
                "id": "ws2_rl_serving_io_mainline_change",
                "scope": "serving_default_inputs_observation_training_label_review_without_reward_or_action_space_first",
                "current_status": "layered_review_complete_no_mainline_change",
                "hard_blockers": [
                    "formal_mainline_change_allowed_false",
                    "rl_closure_readiness_not_ready_or_not_signed_out",
                ],
                "verification": "existing_overview_layered_review_keeps_serving_observation_training_label_unchanged",
                "next_allowed_action": "keep_rl_serving_mainline_unchanged_until_formal_mainline_change_allowed",
            },
            {
                "id": "ws3_h3_held_behavior_delta",
                "scope": "allow_h3_to_change_held_keep_reduce_exit_add_behavior_if_signed_out",
                "current_status": "protected_field_diff_complete_behavior_delta_not_released",
                "hard_blockers": [
                    "orders_positions_target_position_action_hint_change_not_signed_out",
                    "h3_attributable_new_damage_or_unbounded_scope",
                ],
                "verification": "no_behavior_delta_protected_fields_unchanged_owner_handoff_only",
                "next_allowed_action": "keep_h3_owner_handoff_no_behavior_delta_until_new_behavior_contract",
            },
            {
                "id": "ws4_team_gate_formal_weight_and_seat_behavior",
                "scope": "allow_team_gate_weight_or_seat_budget_behavior_changes",
                "current_status": "boundary_review_complete_formal_behavior_not_released",
                "hard_blockers": [
                    "formal_team_weight_change_allowed_false",
                    "formal_seat_budget_behavior_change_allowed_false",
                ],
                "verification": "boundary_review_confirms_downstream_only_no_rl_feedback_no_order_position_delta",
                "next_allowed_action": "keep_team_gate_formal_weight_and_seat_behavior_frozen_until_long_window_compare",
            },
            {
                "id": "ws5_orders_positions_target_position_wider_release",
                "scope": "allow_larger_order_position_or_target_position_behavior_changes_after_module_specific_signout",
                "current_status": "released_for_position_sizing_to_order_builder_with_fail_safe",
                "hard_blockers": [
                    "unbounded_order_position_change_without_position_sizing_evidence",
                    "reward_observation_action_space_training_label_change",
                ],
                "verification": "position_sizing_to_order_builder_delta_scope_declared_reward_observation_action_space_training_label_unchanged",
                "next_allowed_action": "keep_scope_limited_to_position_sizing_to_order_builder_fail_safe_noop_or_baseline",
            },
            {
                "id": "ws6_reward_observation_action_space_change",
                "scope": "only_after_io_and_behavior_owners_are_stable_review_rl_reward_observation_action_space",
                "current_status": "contract_review_complete_change_not_released",
                "hard_blockers": [
                    "model_contract_first_release_not_requested",
                    "training_target_formal_evaluation_business_goal_not_recontracted",
                ],
                "verification": "contract_first_model_consistency_review_plus_docker_training_serving_boundary_tests",
                "next_allowed_action": "keep_reward_observation_action_space_frozen_until_model_contract_first_workflow",
            },
        ],
        "next_minimal_action": "full_formal_release_boundary_summary_or_archive",
        "must_not_read_as": [
            "all_workstreams_can_start_at_once",
            "profit_must_improve_for_every_responsibility_handoff",
            "reward_or_action_space_change_is_current_next_step",
        ],
    }
    full_formal_release_boundary_summary = {
        "status": "archive_ready_boundary_summary_complete",
        "source": "full_formal_release_roadmap_and_rl_mainline_io_deletion_feasibility",
        "roadmap_status": str(full_formal_release_roadmap.get("status") or ""),
        "all_six_workstream_boundary_reviews_complete": True,
        "full_formal_release_allowed": False,
        "current_phase_archive_allowed": True,
        "current_phase_completed_work": [
            "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
            "effective_scores_rank_based_strength_wiring_landed_keep_original_effective_scores",
            "ranked_symbols_candidate_order_owner_handoff_applied_keep_field_for_trace",
            "h3_held_main_decision_owner_handoff_applied_no_behavior_delta",
            "team_gate_downstream_coordination_boundary_review_complete",
            "orders_positions_target_position_wider_release_released_for_position_sizing_to_order_builder_with_fail_safe",
            "reward_observation_action_space_training_contract_review_complete_keep_frozen",
        ],
        "not_released_surfaces": [
            "effective_scores_deletion",
            "ranked_symbols_field_deletion",
            "rl_serving_default_input_or_observation_change",
            "h3_held_behavior_delta",
            "team_gate_formal_weight_or_seat_behavior_delta",
            "unbounded_orders_positions_target_position_action_hint_wider_delta",
            "reward_observation_action_space_training_label_change",
        ],
        "future_workstream_policy": {
            "responsibility_handoff": "archive_current_phase_without_new_checklist",
            "formal_capital_behavior": "open_separate_workstream_only_when_behavior_delta_is_requested",
            "rl_mainline_io_deletion": (
                "open_separate_review_only_after_formal_mainline_change_allowed_and_consumers_signed_out"
            ),
            "model_contract_change": "model_contract_first_workflow_required_before_reward_observation_action_space_change",
        },
        "profitability_rule": (
            "profit_and_drawdown_are_safety_advisory_for_capital_behavior_not_hard_gate_for_responsibility_handoff"
        ),
        "table_reuse_and_cleanup_review": {
            "status": "reuse_existing_tables_no_new_table",
            "new_table_needed": False,
            "decision": "extend_full_formal_release_boundary_summary_and_reuse_current_rl_io_decision_matrix",
            "reused_tables": [
                "full_formal_release_boundary_summary",
                "full_formal_release_roadmap",
                "current_rl_io_decision_matrix",
                "successor_owned_output_stop_candidate_review",
                "remaining_rl_burden_gap_summary",
                "rl_mainline_io_deletion_independent_workflow",
            ],
            "old_table_cleanup_candidates": [
                {
                    "table": "current_rl_io_decision_matrix",
                    "decision": "keep_as_field_owner_and_deletion_ssot",
                    "reason": "field_level_owner_retention_and_delete_or_stop_rows_are_still_the_most_direct_rl_io_read",
                },
                {
                    "table": "successor_owned_output_stop_candidate_review",
                    "decision": "keep_now_future_merge_candidate",
                    "future_merge_target": "current_rl_io_decision_matrix",
                    "reason": "still_records_why_successor_owned_fields_cannot_stop_output_now",
                },
                {
                    "table": "full_formal_release_roadmap",
                    "decision": "keep_as_workstream_sequence_source",
                    "reason": "boundary_summary_reuses_it_to_show_ws1_to_ws6_order_without_creating_new_flow",
                },
                {
                    "table": "full_formal_release_boundary_summary",
                    "decision": "keep_as_single_archive_readout",
                    "reason": "this_is_the_current_phase_readout_for_completed_boundary_reviews_and_not_released_surfaces",
                },
                {
                    "table": "remaining_rl_burden_gap_summary",
                    "decision": "keep_as_high_level_gap_snapshot",
                    "reason": "still_explains_real_rl_mainline_burden_reduction_is_not_complete",
                },
            ],
            "delete_allowed_now": [],
            "merge_allowed_now": [],
            "why_no_delete_now": (
                "formal_summary_tests_fix_jiaqiang_records_and_final_readout_still_reference_these_tables"
            ),
            "future_cleanup_rule": (
                "only_merge_or_delete_after_consumers_are_migrated_tests_and_docs_are_updated_in_same_change"
            ),
        },
        "stop_conditions": [
            "do_not_expand_current_five_layer_matrix",
            "do_not_add_step_c_or_step_d_readboard_for_current_archive",
            "do_not_reopen_h3_team_gate_or_posterior_boundary_without_behavior_delta_request",
            "do_not_require_profit_improvement_for_closed_responsibility_boundary_review",
        ],
        "next_allowed_action": "archive_current_phase_reuse_existing_overview",
        "must_not_read_as": [
            "full_formal_money_release_done",
            "rl_mainline_io_deletion_done",
            "effective_scores_or_ranked_symbols_can_be_deleted",
            "reward_observation_action_space_can_change",
        ],
        "human_read": (
            "WS1-WS6 已把全量正式放权前的边界审清；当前可以归档本轮 RL 职责迁移矩阵，"
            "但真钱行为、RL 主线 I/O 删除和训练契约变更都没有因此放行。"
        ),
    }
    rl_mainline_io_deletion_independent_workflow = {
        "status": "first_round_review_complete_only_selection_scores_raw_runtime_input_removed",
        "scope": "rl_inputs_outputs_only_no_capital_behavior_no_training_contract_change",
        "why_now": "responsibility_handoff_boundary_is_archived_so_rl_io_reduction_can_be_reviewed_without_mixing_capital_release",
        "first_round_deletion_review": {
            "status": "complete_no_additional_output_stop_released",
            "reviewed_after_archive_seal": True,
            "completed_runtime_input_removals": [
                "selection_scores_raw",
            ],
            "completed_output_stops_or_deletions": [],
            "approved_next_delete_or_stop_candidates": [],
            "current_result": (
                "selection_scores_raw_runtime_input_is_already_removed_but_signal_trace_stays;other_successor_owned_fields_have_no_delete_or_stop_release"
            ),
            "why_no_more_deletion_now": [
                "effective_scores_still_required_for_runtime_candidate_context_fallback_team_default_and_review",
                "ranked_symbols_still_required_for_trace_fallback_empty_pool_guard_step_c_brief_and_review",
                "held_action_family_fields_still_required_by_signals_order_mapping_counts_training_and_review",
                "target_position_action_hint_signal_action_are_shared_contract_fields_not_rl_only_outputs",
                "local_learning_intent_fields_are_primary_legacy_fields_unsupported",
            ],
            "next_smallest_action_if_user_wants_more_deletion": (
                "pick_one_field_group_and_create_replacement_consumer_contract_before_any_stop_or_rename"
            ),
        },
        "consumer_gap_risk": {
            "risk_exists": True,
            "risk_read": (
                "if_rl_stops_output_before_successor_module_and_consumers_are_signed_out_consumers_can_miss_data"
            ),
            "consequence": [
                "formal_plan_generation_missing_required_signal_fields",
                "review_or_brief_readout_loses_trace",
                "fallback_or_compat_path_can_be_misread_as_formal_handoff",
            ],
            "guardrail": "no_field_stop_rename_or_deletion_without_successor_producer_formal_consumers_and_tests_updated_in_same_change",
        },
        "no_compatibility_window_policy": {
            "status": "accepted_project_not_live",
            "reason": "project_has_no_online_business_continuity_requirement",
            "rule": "do_not_design_long_compatibility_period_or_dual_running_flow",
            "replacement_rule": "same_change_updates_successor_producer_all_consumers_tests_and_docs_before_deletion_or_rename",
            "must_still_verify": [
                "no_missing_required_signal_fields",
                "no_orders_positions_target_position_action_hint_delta",
                "no_reward_observation_action_space_training_label_delta",
            ],
        },
        "field_admission_decisions": {
            "selection_scores_raw": {
                "current_state": "runtime_input_removed_output_trace_preserved",
                "next_action": "keep_trace_no_more_mainline_work",
                "delete_or_stop_output_allowed_now": False,
                "reason": "signal_trace_still_needed_for_audit",
            },
            "confidence_raw_strength_effective_selection_score": {
                "current_state": "successor_takes_strength_explanation_output_fields_retained",
                "next_action": "same_change_consumer_migration_required_before_any_rename",
                "delete_or_stop_output_allowed_now": False,
                "reason": "formal_signal_and_team_default_consumers_still_read_existing_fields",
            },
            "effective_scores": {
                "current_state": "shared_contract_keep_strength_owner_handoff_applied",
                "next_action": "keep_until_replacement_candidate_context_and_fallback_contract_exists",
                "delete_or_stop_output_allowed_now": False,
                "reason": "strength_explanation_owner_handoff_applied_but_runtime_candidate_context_fallback_team_default_and_review_consumers_still_need_original_field",
            },
            "ranked_symbols": {
                "current_state": "formal_owner_handoff_applied_keep_field_for_trace",
                "next_action": "remaining_consumer_cleanup_before_field_deletion",
                "delete_or_stop_output_allowed_now": False,
                "reason": "candidate_order_owner_handoff_applied_but_trace_fallback_empty_pool_guard_and_review_consumers_still_need_field",
            },
            "held_keep_reduce_exit_add": {
                "current_state": "h3_owner_handoff_applied_but_no_behavior_delta",
                "next_action": "same_change_consumer_migration_required_before_stop_or_rename",
                "delete_or_stop_output_allowed_now": False,
                "reason": "h3_owns_decision_owner_but_existing_consumers_still_need_held_action_family_fields",
            },
            "target_position_action_hint": {
                "current_state": "stable_signal_compat_fields_not_final_capital_decision",
                "next_action": "exclude_from_rl_io_deletion_until_order_position_behavior_contract_changes",
                "delete_or_stop_output_allowed_now": False,
                "reason": "shared_trading_signal_contract_not_rl_only_output",
            },
        },
        "rl_io_output_decision_terms": {
            "status": "active_terms_replace_ambiguous_downgrade_wording",
            "allowed_decisions": [
                "rl_retains_output",
                "successor_takes_output",
                "shared_contract_keep",
                "readonly_trace_keep",
                "delete_or_stop_output",
            ],
            "rule": "do_not_use_downgrade_as_final_decision_without_naming_output_owner_and_consumer_state",
            "human_read": "后续不再用含糊的“降级”当结论，必须说清楚谁负责输出、字段是否保留、消费者读哪里。",
        },
        "current_rl_io_decision_matrix": {
            "status": "complete_current_state_no_ambiguous_downgrade_wording",
            "scope": "current_rl_io_fields_only_no_capital_behavior_or_training_contract_change",
            "field_deletion_requirement_review": {
                "status": "legacy_learning_intent_runtime_output_stop_completed_shared_fields_still_kept",
                "release_decision": "legacy_learning_intent_fields_stopped_keep_effective_scores_ranked_symbols_shared_contract_fields",
                "reviewed_fields": [
                    "selection_scores_raw",
                    "effective_scores",
                    "ranked_symbols",
                    "target_position_action_hint_signal_action",
                    "local_learning_intent_fields",
                ],
                "legacy_learning_intent_boundary": {
                    "status": "unsupported_history_only_no_formal_fallback",
                    "unsupported_fields": list(legacy_learning_intent_unsupported_fields),
                    "primary_fields": list(local_learning_intent_outputs),
                    "owner_now": "learning_intent_independent_producer_shadow_v1",
                    "formal_behavior_consumers": [
                        "position_sizing",
                        "rebalance_scheduler",
                    ],
                    "readout_consumers": [
                        "profit_path_diagnostics",
                        "trading_plan_brief_and_review_case_pack",
                    ],
                    "policy": (
                    "formal_consumers_must_read_local_fields_legacy_names_are_only_for_unsupported_boundary_detection"
                    ),
                    "runtime_outputs_stopped": True,
                    "orders_positions_reward_observation_action_space_training_label_changed": False,
                },
                "required_to_complete_fix_jiaqiang_1_current_phase": False,
                "completion_standard": (
                    "successor_owner_handoff_applied_or_named_and_original_fields_kept_as_shared_contract_until_consumers_are_migrated"
                ),
                "why_not_required": [
                    "effective_scores_still_supports_runtime_candidate_context_fallback_team_default_and_review_consumers",
                    "ranked_symbols_still_supports_trace_fallback_empty_pool_guard_step_c_brief_and_review_consumers",
                    "deleting_shared_contract_fields_now_would_create_missing_required_signal_context",
                ],
                "safe_current_decision": "keep_effective_scores_and_ranked_symbols_as_shared_contract_fields",
                "released_deletion_scope": [
                    "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
                ],
                "rejected_deletion_scope": [
                    "effective_scores",
                    "ranked_symbols",
                    "target_position_action_hint_signal_action",
                    ],
                "runtime_output_stop_completed_scope": [
                    ],
                "future_delete_requires": [
                    "replacement_candidate_context_contract_for_effective_scores",
                    "replacement_trace_fallback_contract_for_ranked_symbols",
                    "all_formal_consumers_tests_and_docs_migrated_same_change",
                    "no_orders_positions_target_position_action_hint_reward_observation_action_space_training_label_delta",
                ],
                "must_not_read_as": [
                    "field_deletion_block_means_responsibility_migration_failed",
                    "shared_contract_keep_means_rl_still_owns_strength_or_candidate_order",
                ],
            },
            "decision_terms": [
                "rl_retains_output",
                "successor_takes_output",
                "shared_contract_keep",
                "readonly_trace_keep",
                "delete_or_stop_output",
            ],
            "rows": [
                {
                    "field_group": "selection_scores_raw",
                    "decision": "readonly_trace_keep",
                    "owner_now": "signal_trace_audit",
                    "field_retention": "signal_trace_retained_runtime_input_removed",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "runtime_input_is_already_slimmed_but_signal_trace_still_supports_audit",
                },
                {
                    "field_group": "confidence_raw_strength_effective_selection_score",
                    "decision": "successor_takes_output",
                    "owner_now": "effective_scores_rank_based_strength_supplier",
                    "field_retention": "existing_signal_field_names_retained",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "successor_supplies_strength_explanation_but_formal_consumers_still_read_existing_fields",
                },
                {
                    "field_group": "effective_scores",
                    "decision": "shared_contract_keep",
                    "owner_now": "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier",
                    "field_retention": "formal_runtime_candidate_context_and_fallback_retained_strength_owner_handoff_applied",
                    "field_deletion_required_for_current_phase": False,
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "strength_explanation_responsibility_is_handed_off_but_original_field_still_supports_runtime_candidate_context_fallback_team_default_and_review_consumers",
                },
                {
                    "field_group": "ranked_symbols",
                    "decision": "shared_contract_keep",
                    "owner_now": "deterministic_candidate_order_successor",
                    "field_retention": "formal_candidate_order_context_retained_zero_behavior_owner_handoff",
                    "field_deletion_required_for_current_phase": False,
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "candidate_order_owner_handoff_is_applied_when_ranked_symbols_successor_entry_is_enabled_but_original_context_field_is_still_retained",
                },
                {
                    "field_group": "local_learning_intent_fields",
                    "decision": "successor_takes_output",
                    "owner_now": "learning_intent_independent_producer_shadow_v1_behavior_source",
                    "field_retention": "local_learning_intent_fields_primary_legacy_runtime_outputs_stopped",
                    "deletion_audit_status": "runtime_output_stop_completed_history_readout_support_stopped",
                    "formal_consumers_primary_read": [
                        "position_sizing",
                        "rebalance_scheduler",
                        "profit_path_diagnostics",
                        "trading_plan_brief_and_review_case_pack",
                        "TradingPlanArtifact_minimal_contract",
                        "formal_signal_contract_tests",
                    ],
                    "future_delete_requires": [
                        "replacement_learning_intent_contract_with_new_field_names",
                        "all_formal_consumers_tests_and_docs_migrated_same_change",
                        "no_orders_positions_reward_observation_action_space_training_label_delta",
                    ],
                    "delete_or_stop_output_allowed": True,
                    "behavior_change_allowed": True,
                    "reason": "position_sizing_and_rebalance_scheduler_use_local_learning_intent_fields_while_legacy_readout_support_is_stopped",
                },
                {
                    "field_group": "target_position_action_hint_signal_action",
                    "decision": "shared_contract_keep",
                    "owner_now": "shared_trading_signal_contract",
                    "field_retention": "stable_signal_contract_retained_for_position_sizing_order_builder_training_and_review",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "fields_are_not_rl_private_outputs_and_position_sizing_order_builder_training_review_consumers_depend_on_them",
                },
                {
                    "field_group": "held_keep_reduce_exit_add",
                    "decision": "successor_takes_output",
                    "owner_now": "h3_independent_override",
                    "field_retention": "shared_contract_keep_no_behavior_delta",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "h3_owns_held_main_decision_but_existing_held_action_fields_remain_the_formal_contract",
                },
                {
                    "field_group": "orders_positions_reward_observation_action_space_training_label",
                    "decision": "shared_contract_keep",
                    "owner_now": "out_of_current_rl_io_deletion_release_scope",
                    "field_retention": "protected_contract_retained",
                    "delete_or_stop_output_allowed": False,
                    "behavior_change_allowed": False,
                    "reason": "capital_behavior_and_training_contract_changes_are_not_part_of_this_workflow",
                },
            ],
            "delete_or_stop_output_rows": [],
            "human_read": (
                "当前没有字段进入删除/停输；已接手职责的字段也要说明旧字段是否仍是正式契约，"
                "避免把“RL 不再负责”误读成“字段可以消失”。"
            ),
        },
        "mainline_io_reduction_closure": {
            "status": "closed_current_round_one_runtime_input_slimmed_no_output_stop_released",
            "already_landed_reductions": [
                "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved",
                "portfolio_context_guard_blocks_downstream_terminal_like_feedback",
                "owned_symbol_positions_live_state_keeps_position_basics_only",
                "effective_scores_rank_based_takes_strength_explanation_owner",
                "ranked_symbols_candidate_order_owner_handoff_zero_behavior_guarded",
                "h3_takes_held_main_decision_owner_no_behavior_delta",
            ],
            "current_delete_or_stop_release": {
                "completed_output_stops_or_deletions": [],
                "approved_next_delete_or_stop_candidates": [],
                "reason": "formal_consumers_and_successor_contracts_are_not_complete_for_any_additional_output_stop",
            },
            "stop_rechecking_field_groups_until_new_contract_is_requested": [
                "effective_scores",
                "ranked_symbols",
                "confidence_raw_strength_effective_selection_score",
                "target_position_action_hint_signal_action",
                "local_learning_intent_fields",
                "held_keep_reduce_exit_add",
            ],
            "must_not_feed_back_to_rl": [
                "posterior_or_position_sizing_final_outputs",
                "team_gate_final_decisions",
                "orders",
                "positions",
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
            ],
            "next_valid_work": [
                "new_replacement_candidate_context_contract_for_effective_scores",
                "new_replacement_trace_fallback_contract_for_ranked_symbols",
                "module_specific_learning_intent_successor_contract_for_rl_local_intent",
                "separate_money_behavior_acceptance_if_user_wants_capital_release",
            ],
            "must_not_read_as": [
                "rl_mainline_io_deletion_done",
                "rl_outputs_can_stop_now",
                "profit_gate_blocked_responsibility_transfer",
                "h3_or_ranked_symbols_or_strength_owner_handoff_allows_field_deletion",
            ],
            "human_read": (
                "本轮已经让 RL 少吃一项输入，并把强弱解释、候选顺序、held 主裁决等职责 owner "
                "接出去；但输出侧没有字段获得删除或停输许可。后续除非先建立新接班契约并同轮迁移消费者，"
                "否则停止反复审同一批字段。"
            ),
        },
        "core_rl_retained_output_review": {
            "status": "successor_takes_behavior_source_local_fields_primary_legacy_readout_unsupported",
            "fields": list(local_learning_intent_outputs),
            "legacy_fields": list(legacy_learning_intent_unsupported_fields),
            "decision": "successor_takes_behavior_source_use_local_fields_stop_legacy_fallback",
            "reason": "learning_intent_successor_now_supplies_position_sizing_target_rebalance_urgency_and_local_action_intent_behavior_source",
            "successor_owner_available_now": True,
            "successor_owner": "learning_intent_independent_producer_shadow_v1",
            "owner_now": "learning_intent_successor_for_behavior_source_local_fields_primary",
            "legacy_field_policy": "unsupported_boundary_only_not_behavior_owner",
            "learning_intent_successor_contract_review": {
                "status": "released_behavior_source_successor_local_fields_primary_legacy_readout_unsupported",
                "field_group": "local_learning_intent_fields",
                "current_owner": "learning_intent_independent_producer_shadow_v1",
                "current_field_role": "local_learning_intent_before_downstream_final_decision",
                "primary_fields": list(local_learning_intent_outputs),
                "legacy_fields": list(legacy_learning_intent_unsupported_fields),
                "successor_contract_available_now": True,
                "candidate_successors_rejected_as_replacements": [
                    "position_sizing_final_target_position",
                    "policy_entry_score",
                    "h3_final_held_decision",
                    "team_gate_final_weight_or_seat_budget",
                    "orders_or_positions",
                ],
                "why_rejected": (
                    "downstream_final_decisions_are_execution_or_coordination_outputs_not_rl_local_learning_intent"
                ),
                "formal_consumers_requiring_local_fields": [
                    "position_sizing",
                    "rebalance_scheduler",
                    "policy_entry_context",
                    "held_action_evidence",
                    "learned_fields_team_summary",
                    "held_action_shadow_training_samples",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "legacy_readout_policy": "unsupported_no_formal_fallback_to_old_learning_intent_fields",
                "delete_or_stop_allowed_now": False,
                "rename_allowed_now": False,
                "new_field_added": True,
                "why_no_new_field_now": (
                    "not_applicable_local_learning_intent_fields_are_current_primary_contract"
                ),
                "feasibility_pre_review": {
                    "status": "successor_contract_released_for_behavior_source",
                    "decision": "use_learning_intent_successor_for_position_sizing_and_rebalance_scheduler_behavior_source",
                    "candidate_contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                    "candidate_contract_status": "candidate_contract_not_released",
                    "recommended_minimal_candidate_owner": "rebalance_scheduler_intent_adapter_candidate_only",
                    "why_this_candidate_is_minimal": (
                        "rebalance_scheduler_now_consumes_local_urgency_and_legacy_readouts_are_unsupported"
                    ),
                    "not_valid_successors_now": [
                        "position_sizing_final_target_position",
                        "policy_entry_score",
                        "h3_final_held_decision",
                        "team_gate_final_weight_or_seat_budget",
                        "orders_or_positions",
                    ],
                    "minimum_contract_before_release": [
                        "producer_emits_pre_downstream_local_intent_fields",
                        "field_semantics_match_local_learning_intent_before_downstream_final_decisions",
                        "position_sizing_rebalance_scheduler_policy_entry_held_training_review_consumers_migrated_same_change",
                        "fixture_or_plan_diff_keeps_orders_positions_target_position_action_hint_unchanged_unless_separately_signed_out",
                        "reward_observation_action_space_training_label_unchanged",
                    ],
                    "consumer_migration_plan": {
                        "position_sizing": {
                            "release_required_read": "local_intended_target_position_before_position_sizing",
                            "must_not_read_from": [
                                "position_sizing_final_target_position",
                                "scheduled_target_today",
                                "orders_or_positions",
                            ],
                            "migration_action_before_release": "replace_raw_intent_source_only_keep_final_target_behavior_separately_signed_out",
                        },
                        "rebalance_scheduler": {
                            "release_required_read": "local_intended_target_position_and_local_urgency_before_scheduler",
                            "must_not_read_from": [
                                "scheduled_target_today",
                                "desired_delta_position",
                                "orders_or_positions",
                            ],
                            "migration_action_before_release": "replace_learning_intent_source_only_keep_scheduled_target_behavior_separately_signed_out",
                        },
                        "policy_entry_context": {
                            "release_required_read": "local_action_intent_before_policy_entry_context",
                            "must_not_read_from": [
                                "policy_entry_score",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "migration_action_before_release": "record_candidate_intent_context_without_using_policy_score_as_replacement",
                        },
                        "held_action_evidence": {
                            "release_required_read": "local_action_intent_before_h3_final_held_decision",
                            "must_not_read_from": [
                                "h3_final_held_decision",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "migration_action_before_release": "replace_held_context_source_only_keep_h3_final_decision_downstream",
                        },
                        "learned_fields_team_summary": {
                            "release_required_read": "counts_candidate_learning_intent_fields_without_changing_team_weights",
                            "must_not_read_from": [
                                "formal_team_weight",
                                "orders_or_positions",
                            ],
                            "migration_action_before_release": "update_readonly_counts_only_no_team_gate_weight_change",
                        },
                        "held_action_shadow_training_samples": {
                            "release_required_read": "candidate_learning_intent_fields_as_context_with_same_labels",
                            "must_not_read_from": [
                                "h3_final_held_decision",
                                "orders_or_positions",
                                "scheduled_target_today",
                            ],
                            "migration_action_before_release": (
                                "replace_context_source_only_reward_observation_action_space_training_label_unchanged"
                            ),
                        },
                        "trading_plan_brief_and_review_case_pack": {
                            "release_required_read": "local_intent_vs_downstream_final_decisions_for_review",
                            "must_not_read_from": [
                                "orders_or_positions",
                                "position_sizing_final_target_position",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "migration_action_before_release": "review_uses_local_fields_only_no_legacy_fallback",
                        },
                    },
                    "readonly_candidate_sample_precheck": {
                        "status": "formal_signal_and_diagnostics_readonly_trace_attached_not_released",
                        "builder": "build_rebalance_scheduler_intent_adapter_candidate_readonly_sample",
                        "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
                        "formal_signal_trace_field": "learning_intent_successor_candidate_readonly_sample",
                        "diagnostics_trace_field": "learning_intent_successor_candidate_readonly_trace",
                        "readonly_consumers_attached": [
                            "position_sizing",
                            "rebalance_scheduler",
                            "held_action_shadow_training_samples",
                            "trading_plan_brief_and_review_case_pack",
                        ],
                        "readonly_consumer_attachment_closure": {
                            "status": "current_scope_readonly_consumers_attached_not_released",
                            "attached_consumer_count": 4,
                            "current_scope_complete": True,
                            "successor_released": False,
                            "legacy_learning_intent_fields_still_required": False,
                            "behavior_change_allowed": False,
                            "reward_observation_action_space_training_label_changed": False,
                            "next_action": "stop_expanding_readonly_consumers_then_review_named_successor_release_separately_if_requested",
                        },
                        "candidate_outputs": [
                            "local_intended_target_position_before_position_sizing",
                            "local_urgency_before_rebalance_scheduler",
                            "local_action_intent_before_h3_team_gate_orders",
                        ],
                        "allowed_source_fields": [
                            "local_intended_target_position_before_position_sizing",
                            "local_urgency_before_rebalance_scheduler",
                            "local_action_intent_before_h3_team_gate_orders",
                            "action_hint",
                        ],
                        "forbidden_sources": [
                            "position_sizing_final_target_position",
                            "policy_entry_score",
                            "h3_final_held_decision",
                            "team_gate_final_weight_or_seat_budget",
                            "orders_or_positions",
                            "scheduled_target_today",
                            "desired_delta_position",
                        ],
                        "release_allowed_now": False,
                        "safe_action_now": "use_local_learning_intent_fields_mark_legacy_readout_unsupported",
                    },
                    "named_successor_release_review": {
                        "status": "released_behavior_source_successor_local_fields_primary_legacy_fields_unsupported",
                        "named_candidate_owner": "learning_intent_independent_producer_shadow_v1",
                        "candidate_owner_type": "independent_producer_behavior_source_successor",
                        "independent_producer_gap_review": {
                            "status": "independent_producer_available_behavior_source_released",
                            "candidate_is_independent_producer": True,
                            "current_candidate_source": "pre_rl_prediction_context_without_current_rl_intent_fields",
                            "release_decision": "release_behavior_source_for_position_sizing_and_rebalance_scheduler_use_local_fields_stop_legacy_fallback",
                            "minimum_to_unblock": [],
                            "released_consumers": [
                                "position_sizing.learning_intent_successor_v1",
                                "rebalance_scheduler.learning_intent_successor_v1",
                                "reward_observation_action_space_training_label_unchanged",
                            ],
                        },
                        "minimal_independent_producer_source_plan": {
                            "status": "behavior_source_successor_released_for_position_sizing_and_rebalance_scheduler",
                            "recommended_source": "canonical_prediction_adapter_learning_fields_hook_v2_shadow_only",
                            "source_role": "pre_downstream_local_intent_producer_before_position_sizing_rebalance_h3_team_gate_orders",
                            "allowed_inputs": [
                                "training_manifest_path",
                                "training_run_id",
                                "technical_feature_snapshot",
                                "sector_feature_snapshot",
                                "portfolio_context_seat_state_snapshot_readonly",
                                "pre_rl_prediction_context",
                            ],
                            "forbidden_inputs": [
                                *legacy_learning_intent_unsupported_fields,
                                "position_sizing_final_target_position",
                                "policy_entry_score",
                                "scheduled_target_today",
                                "desired_delta_position",
                                "orders",
                                "positions",
                                "h3_final_held_decision",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "candidate_outputs": [
                                "local_intended_target_position_before_position_sizing",
                                "local_urgency_before_rebalance_scheduler",
                                "local_action_intent_before_h3_team_gate_orders",
                            ],
                            "first_consumer_scope": (
                                "diagnostics_only_position_sizing_rebalance_scheduler_training_policy_and_review_before_any_behavior_use"
                            ),
                            "shadow_sample_builder": "build_learning_intent_independent_producer_shadow_sample",
                            "readonly_consumers_attached": [
                                "position_sizing",
                                "rebalance_scheduler",
                                "held_action_shadow_training_samples",
                                "policy_entry_context_summary_only",
                                "learned_fields_team_summary_summary_only",
                                "trading_plan_brief_and_review_case_pack",
                            ],
                            "readonly_consumer_attachment_closure": {
                                "status": "shadow_diagnostics_successor_released_current_scope_behavior_not_released",
                                "attached_consumer_count": 6,
                                "current_scope_complete": True,
                                "summary_only_consumers": [
                                    "policy_entry_context_summary_only",
                                    "learned_fields_team_summary_summary_only",
                                    "trading_plan_brief_and_review_case_pack",
                                ],
                                "used_for_behavior": True,
                                "successor_released": True,
                                "release_scope": "behavior_source_for_position_sizing_and_rebalance_scheduler_local_fields_primary",
                                "legacy_learning_intent_fields_still_required": False,
                                "reward_observation_action_space_training_label_changed": False,
                            },
                            "release_allowed_now": True,
                            "release_scope": "behavior_source_for_position_sizing_and_rebalance_scheduler_local_fields_primary",
                        },
                        "shadow_zero_behavior_evaluation": {
                            "status": "superseded_by_explicit_behavior_source_release_unit_scope",
                            "consumers_checked": [
                                "position_sizing",
                                "rebalance_scheduler",
                                "held_action_shadow_training_samples",
                                "policy_entry_context_summary_only",
                                "learned_fields_team_summary_summary_only",
                                "trading_plan_brief_and_review_case_pack",
                            ],
                            "protected_behavior_fields": [
                                "target_position",
                                "orders",
                                "positions",
                                "reward",
                                "observation",
                                "action_space",
                                "training_label",
                            ],
                            "successor_release_decision_after_shadow": (
                                "release_behavior_source_for_position_sizing_and_rebalance_scheduler"
                            ),
                            "why_not_released": [],
                        },
                        "behavior_release_admission_review": {
                            "status": "behavior_source_release_allowed_and_unit_signed_out",
                            "producer_requirement_status": "met_by_learning_intent_independent_producer_shadow_v1",
                            "producer_source": "pre_rl_prediction_context_without_current_rl_intent_fields",
                            "behavior_source_can_switch_now": True,
                            "legacy_learning_intent_fields_still_formal_behavior_source": False,
                            "fixture_diff_status": "explicit_unit_diff_signed_out_position_sizing_and_rebalance_scheduler",
                            "diff_interpretation": (
                                "independent_shadow_candidate_can_differ_from_current_rl_intent_so_behavior_switch_requires_explicit_diff_signout"
                            ),
                            "remaining_blockers": [],
                            "must_stay_unchanged": [
                                "target_position",
                                "orders",
                                "positions",
                                "reward",
                                "observation",
                                "action_space",
                                "training_label",
                            ],
                            "must_not_read_from": [
                                "position_sizing_final_target_position",
                                "policy_entry_score",
                                "scheduled_target_today",
                                "desired_delta_position",
                                "orders",
                                "positions",
                                "h3_final_held_decision",
                                "team_gate_final_weight_or_seat_budget",
                            ],
                            "release_decision": (
                                "switch_behavior_source_for_position_sizing_and_rebalance_scheduler_use_local_fields_primary"
                            ),
                            "safe_next_action": "keep_legacy_names_only_in_unsupported_boundary_lists",
                        },
                        "release_decision": "release_behavior_source_successor_local_fields_primary",
                        "why_blocked": None,
                        "specific_blockers": [],
                        "minimum_release_requirements": [
                            "independent_or_upstream_non_rl_producer_for_local_intent_fields",
                            "position_sizing_rebalance_scheduler_policy_entry_held_training_review_consumers_migrated_same_change",
                            "orders_positions_target_position_action_hint_unchanged_unless_separately_signed_out",
                            "reward_observation_action_space_training_label_unchanged",
                        ],
                        "default_safe_behavior": "use_explicit_learning_intent_successor_modes_local_fields_primary",
                        "successor_released": True,
                        "successor_release_scope": "behavior_source_for_position_sizing_and_rebalance_scheduler_local_fields_primary",
                        "legacy_learning_intent_fields_still_required": False,
                        "behavior_change_allowed": True,
                        "reward_observation_action_space_training_label_changed": False,
                        "next_action": "keep_legacy_names_only_in_unsupported_boundary_lists",
                    },
                    "safe_action_now": "do_not_delete_or_rename;record_stop_condition_only",
                    "stop_re_review_condition": (
                        "no_more_deletion_review_until_a_named_successor_contract_and_same_change_consumer_migration_patch_is_requested"
                    ),
                },
                "required_before_any_output_stop_or_rename": [
                    "learning_intent_successor_owner_named",
                    "producer_outputs_rl_local_intent_replacement_before_downstream_final_decision",
                    "position_sizing_rebalance_scheduler_policy_entry_training_review_consumers_migrated_in_same_change",
                    "downstream_final_decisions_do_not_feedback_to_rl_reward_observation_action_space_training_label",
                    "orders_positions_target_position_action_hint_behavior_delta_unchanged_or_separately_signed_out",
                ],
                "next_action": "keep_local_fields_primary_no_delete_or_rename_after_behavior_source_release",
            },
            "delete_or_stop_output_allowed_now": False,
            "rename_allowed_now": False,
            "field_retention_decision": "successor_takes_behavior_source_legacy_runtime_outputs_stopped",
            "consumers_still_need": [
                "position_sizing",
                "rebalance_scheduler",
                "policy_entry_context",
                "held_action_evidence",
                "formal_signal_contract_tests",
                "learned_fields_team_summary",
                "held_action_shadow_training_samples",
                "trading_plan_brief_and_review_case_pack",
            ],
            "specific_consequence_if_stopped_now": [
                "position_sizing_missing_local_learning_intent_before_all_consumers_confirm_boundary",
                "rebalance_scheduler_reviews_must_use_local_urgency_boundary",
                "held_add_reduce_exit_routing_loses_learning_layer_target_context_trace",
                "review_and_training_samples_cannot_separate_successor_local_intent_from_downstream_final_decision",
            ],
            "forbid_replacement_by": [
                "position_sizing_final_target_position",
                "policy_entry_score",
                "h3_final_held_decision",
                "team_gate_final_weight_or_seat_budget",
                "orders_or_positions",
            ],
            "must_not_read_as": [
                "position_sizing_final_target_can_replace_local_learning_intent",
                "policy_entry_score_can_replace_urgency",
                "h3_or_team_gate_final_decision_can_replace_local_action_intent",
                "downstream_final_decision_can_feedback_to_rl",
            ],
            "next_action": "keep_local_fields_primary_after_successor_release_until_all_formal_consumers_migrate",
            "only_future_release_path": (
                "consumer_migration_contract_then_delete_or_rename_legacy_learning_intent_fields_in_same_change"
            ),
        },
        "held_action_family_output_decision_review": {
            "status": "successor_takes_output_fields_retained_no_behavior_delta",
            "fields": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "decision": "successor_takes_output",
            "owner_before": "rl_or_existing_adapter_held_mainline",
            "owner_after": "h3_independent_override",
            "field_retention_decision": "shared_contract_keep",
            "retained_signal_fields": [
                "seat_action_mode",
                "held_reasoning_snapshot",
                "held_action_family_output_decision",
                "held_action_family_field_retention",
                "held_action_family_consumer_source",
                "held_action_family_consumer_action",
            ],
            "consumer_source": "h3_held_main_decision",
            "behavior_change_allowed": False,
            "delete_or_stop_output_allowed_now": False,
            "rename_allowed_now": False,
            "reason": "h3_owner_handoff_is_no_behavior_delta_and_formal_consumers_still_need_stable_held_action_contract",
            "formal_consumers_still_read": [
                "trading_plan_generation_signals",
                "order_builder_action_mapping",
                "seat_action_mode_counts",
                "held_reasoning_snapshot_evidence",
                "held_action_shadow_training_samples",
                "trading_plan_brief_and_review_case_pack",
                "formal_evidence_summary_and_policy_tests",
            ],
            "specific_consequence_if_stopped_now": [
                "signals_lose_explicit_held_keep_reduce_exit_add_action_family",
                "order_builder_can_misread_hold_reduce_exit_add_context",
                "held_action_counts_and_reasoning_snapshots_break",
                "training_and_review_cases_cannot_separate_h3_owner_handoff_from_behavior_delta",
            ],
            "forbidden_now": [
                "stop_held_keep_reduce_exit_add_outputs",
                "rename_held_action_family_fields",
                "change_target_position_action_hint_orders_positions",
                "feed_h3_final_decision_back_to_rl_reward_observation_action_space_training_label",
            ],
            "must_not_read_as": [
                "held_action_family_can_stop_now",
                "controlled_manual_h3_single_signal_release_allows_field_stop_now",
                "orders_positions_change_allowed",
                "rl_reward_or_observation_change_allowed",
            ],
            "next_action": "keep_fields_until_h3_behavior_delta_and_all_consumers_are_signed_out",
            "only_future_release_path": (
                "release_h3_behavior_delta_or_new_held_contract_then_update_all_formal_consumers_tests_and_docs_in_same_change"
            ),
        },
        "target_position_action_hint_shared_signal_contract_review": {
            "status": "shared_signal_contract_signed_out_not_rl_only_output",
            "fields": [
                "target_position",
                "action_hint",
                "signal_action",
                "local_intended_target_position_before_position_sizing",
            ],
            "decision": "shared_contract_keep_not_delete_or_stop",
            "target_position_current_role": "compat_signal_field_pre_sizing_not_final_capital_decision",
            "local_intended_target_position_role": "primary_learning_intent_successor_field_for_position_sizing",
            "action_hint_current_role": "runtime_row_hint_for_signal_action_mapping_not_final_order_decision",
            "signal_action_current_role": "stable_signal_action_mapped_from_runtime_action_hint",
            "field_retention_decision": "shared_contract_keep",
            "delete_or_stop_output_allowed_now": False,
            "successor_supplied_local_fields": [
                "local_intended_target_position_before_position_sizing",
                "local_action_intent_before_downstream_sizing_or_order_builder",
            ],
            "rl_retained_responsibility": [],
            "not_rl_responsibility": [
                "local_intent_for_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "final_capital_decision",
                "orders",
                "positions",
                "position_sizing_enforce_result",
                "h3_behavior_delta",
                "team_gate_final_weight_or_seat_budget",
            ],
            "formal_consumers_still_read": [
                "position_sizing",
                "order_builder",
                "team_default_fusion",
                "trading_plan_generation_signals",
                "trading_plan_brief_and_review_case_pack",
                "held_action_shadow_training_samples",
                "offline_eval_and_plan_diff_tests",
            ],
            "specific_consequence_if_stopped_now": [
                "order_builder_loses_target_position_for_order_delta",
                "position_sizing_cannot_compare_rl_intent_to_final_target",
                "training_samples_and_review_cases_lose_formal_action_context",
                "signal_action_mapping_can_break_for_buy_sell_hold_readouts",
            ],
            "delete_or_rename_allowed_now": False,
            "behavior_change_allowed": False,
            "reason": "formal_order_builder_position_sizing_and_evidence_consumers_depend_on_stable_signal_contract",
            "forbid_feedback_to_rl": [
                "position_sizing_final_target_position",
                "h3_final_held_decision",
                "team_gate_final_weight",
                "orders_or_positions",
            ],
            "must_not_read_as": [
                "target_position_is_rl_final_money_decision",
                "action_hint_can_be_deleted_as_rl_private_field",
                "downstream_final_decision_can_feedback_to_rl",
                "orders_positions_change_allowed",
            ],
            "next_action": "keep_shared_contract_until_order_position_behavior_contract_changes",
            "only_future_release_path": (
                "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_in_same_change"
            ),
        },
        "strength_explanation_field_owner_review": {
            "status": "successor_takes_output_fields_retained",
            "fields": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
            ],
            "owner_before": "rl_default_post_processing_strength_explanation",
            "owner_after": "effective_scores_rank_based_strength_supplier",
            "signal_owner_fields": [
                "strength_explanation_owner",
                "strength_explanation_owner_status",
                "strength_explanation_source",
            ],
            "existing_strength_field_names_retained": True,
            "rename_or_stop_output_allowed_now": False,
            "reason": "formal_signal_consumers_still_read_existing_strength_fields",
            "decision": "successor_takes_output",
            "replacement_consumer_contract": {
                "status": "released_owner_source_contract_existing_values_retained",
                "contract_scope": "confidence_raw_strength_effective_selection_score_strength_explanation_only",
                "successor_owner": "effective_scores_rank_based_strength_supplier",
                "consumer_read_order": [
                    "strength_explanation_owner",
                    "strength_explanation_owner_status",
                    "strength_explanation_source",
                    "effective_scores_strength_consumer_source",
                    "effective_scores_strength_consumer_status",
                    "confidence",
                    "raw_strength",
                    "effective_selection_score",
                ],
                "behavior_backing_fields": [
                    "team_behavior_confidence",
                    "team_behavior_strength",
                ],
                "existing_values_required_by": [
                    "formal_signal_contract",
                    "signal_generation_export",
                    "team_default_behavior_backing_fields",
                    "policy_entry_and_review_tests",
                    "held_action_shadow_training_samples",
                    "position_sizing_confidence_fallback",
                    "rebalance_scheduler_policy_entry_fallback",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "rename_or_stop_release_allowed_now": False,
                "delete_or_stop_output_allowed_now": False,
                "next_release_requirement": (
                    "define_replacement_strength_value_contract_before_renaming_or_stopping_existing_values"
                ),
            },
            "consumer_readiness_review": {
                "status": "owner_source_contract_ready_existing_strength_values_required",
                "review_scope": "formal_strength_explanation_consumers_only",
                "owner_source_contract_read_ready": [
                    "trader_rl_serving_signal_rows",
                    "signal_generation_export",
                    "formal_signal_contract",
                    "formal_evidence_summary",
                    "held_action_shadow_training_samples",
                    "position_sizing_confidence_fallback",
                    "rebalance_scheduler_policy_entry_fallback",
                    "policy_review_tests",
                ],
                "training_trace_contract_readiness": {
                    "consumer": "held_action_shadow_training_samples",
                    "status": "owner_source_contract_read_ready_existing_strength_values_required",
                    "producer": "held_action_score_report_service.action_row",
                    "training_summary_trace": (
                        "held_action_shadow_training_service.sample_stats.strength_explanation_contract_readiness"
                    ),
                    "readable_owner_source_fields": [
                        "strength_explanation_owner",
                        "strength_explanation_owner_status",
                        "strength_explanation_source",
                        "effective_scores_strength_consumer_source",
                        "effective_scores_strength_consumer_status",
                    ],
                    "existing_strength_values_required": True,
                    "feature_cols_or_labels_changed": False,
                    "behavior_change_allowed": False,
                    "rename_or_stop_allowed_now": False,
                },
                "governance_readout_contract_ready": [
                    "trading_plan_brief",
                    "review_case_pack",
                ],
                "behavior_backing_read_ready": [
                    "team_default_behavior_confidence_strength_fallback",
                    "team_signals_rank_based_behavior_guard",
                ],
                "still_reads_existing_strength_fields": [],
                "existing_strength_value_consumers_requiring_retention": [
                    "position_sizing_confidence_fallback",
                    "rebalance_scheduler_policy_entry_fallback",
                    "held_action_shadow_training_samples",
                ],
                "existing_strength_value_contract_review": {
                    "status": "review_complete_existing_value_contract_retained",
                    "scope": "numeric_strength_values_not_owner_source_metadata",
                    "stable_value_fields": [
                        "confidence",
                        "raw_strength",
                        "effective_selection_score",
                    ],
                    "current_numeric_value_contract": (
                        "stable_signal_values_consumed_by_formal_signal_export_position_sizing_rebalance_training_and_review"
                    ),
                    "available_metadata_not_numeric_replacement": [
                        "strength_explanation_owner",
                        "strength_explanation_owner_status",
                        "strength_explanation_source",
                        "effective_scores_strength_consumer_source",
                        "effective_scores_strength_consumer_status",
                    ],
                    "not_general_replacements": [
                        {
                            "candidate": "team_behavior_confidence",
                            "reason": "team_default_behavior_backing_only_not_formal_strength_value_contract",
                        },
                        {
                            "candidate": "team_behavior_strength",
                            "reason": "team_default_behavior_backing_only_not_formal_strength_value_contract",
                        },
                        {
                            "candidate": "effective_scores",
                            "reason": "runtime_candidate_context_and_fallback_source_not_output_value_contract",
                        },
                    ],
                    "delete_or_rename_allowed_now": False,
                    "stable_value_retention_decision": "shared_stable_signal_value_keep",
                    "behavior_change_allowed": False,
                    "required_before_any_stop_or_rename": [
                        "replacement_numeric_strength_value_contract_exists",
                        "all_formal_consumers_read_replacement_numeric_values",
                        "position_sizing_rebalance_training_review_tests_updated_in_same_change",
                        "orders_positions_target_position_action_hint_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "next_action": (
                        "stop_strength_value_deletion_attempt_until_replacement_numeric_contract_is_requested"
                    ),
                },
                "formal_signal_contract_readiness": {
                    "status": "owner_source_contract_accepted_existing_strength_values_required",
                    "contract_read": (
                        "formal_signal_accepts_strength_explanation_owner_source_fields_as_owner_metadata"
                    ),
                    "stable_value_requirement": (
                        "confidence_raw_strength_effective_selection_score_remain_stable_signal_values"
                    ),
                    "rename_or_stop_allowed_now": False,
                },
                "stop_or_rename_blockers": [
                    "position_sizing_and_rebalance_fallbacks_still_need_legacy_strength_values",
                    "held_action_shadow_training_samples_still_need_legacy_strength_values",
                ],
                "consumer_migration_completion": "owner_source_contract_ready_existing_strength_values_required",
                "next_smallest_action": (
                    "define_replacement_strength_value_contract_before_any_existing_value_stop_or_rename"
                ),
            },
            "behavior_change_allowed": False,
            "protected_fields_unchanged": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
                "seat_action_mode",
                "policy_entry_score",
                "signal_strength",
                "reward",
                "observation",
                "action_space",
                "training_label",
            ],
            "must_not_read_as": [
                "effective_scores_can_be_deleted",
                "ranked_symbols_can_be_deleted",
                "confidence_raw_strength_effective_selection_score_can_stop_now",
                "money_behavior_release",
                "rl_reward_or_observation_change_allowed",
            ],
            "next_action": "keep_existing_strength_value_fields_until_replacement_contract_requested",
        },
        "consumer_signout_review": {
            "status": "effective_scores_and_ranked_symbols_shared_contract_keep_no_deletion",
            "effective_scores": {
                "successor_producer": "effective_scores_rank_based_for_strength_explanation_only",
                "decision": "shared_contract_keep_not_delete_or_stop",
                "replacement_candidate_context_review": {
                    "status": "review_complete_no_replacement_candidate_context_ready_keep_shared_contract",
                    "field": "effective_scores",
                    "scope": "runtime_candidate_context_and_fallback_not_strength_explanation",
                    "current_field_role": (
                        "shared_candidate_score_context_for_rl_runtime_fallback_team_default_step_c_and_review"
                    ),
                    "already_replaced_scope": [
                        "strength_explanation_supply_for_confidence_raw_strength_effective_selection_score",
                    ],
                    "not_replaced_scope": [
                        "rl_runtime_candidate_context",
                        "runtime_candidate_score_fallback",
                        "team_default_behavior_backing",
                        "step_c_original_field_explanation",
                        "trading_plan_brief_and_review_case_pack_trace",
                    ],
                    "candidate_replacement_available_now": False,
                    "delete_or_stop_allowed_now": False,
                    "new_field_added": False,
                    "why_no_new_field_now": (
                        "existing_summary_can_record_boundary;new_candidate_context_field_would_add_schema_and_consumer_migration_cost"
                    ),
                    "required_before_any_runtime_input_deletion": [
                        "replacement_candidate_context_contract_named",
                        "producer_outputs_replacement_candidate_context_in_formal_runtime",
                        "rl_runtime_reads_replacement_candidate_context_without_order_position_delta",
                        "fallback_team_default_step_c_brief_review_consumers_migrated_in_same_change",
                        "orders_positions_target_position_action_hint_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "consumer_migration_plan": {
                        "trader_rl_serving_runtime_input": {
                            "current_read": "effective_scores",
                            "required_replacement_read": "replacement_candidate_context_scores",
                            "must_not_read_from": [
                                "effective_scores_rank_based_strength_fields_only",
                                "team_behavior_confidence",
                                "team_behavior_strength",
                            ],
                            "migration_action_before_deletion": (
                                "replace_candidate_context_input_only_keep_order_position_behavior_unchanged"
                            ),
                        },
                        "runtime_candidate_score_fallback": {
                            "current_read": "effective_scores",
                            "required_replacement_read": "replacement_candidate_context_scores_with_same_symbol_coverage",
                            "must_not_read_from": [
                                "confidence",
                                "raw_strength",
                                "effective_selection_score",
                            ],
                            "migration_action_before_deletion": "prove_fallback_symbol_coverage_before_stopping_existing_field",
                        },
                        "team_default_behavior_backing": {
                            "current_read": "effective_scores_and_team_behavior_confidence_strength",
                            "required_replacement_read": (
                                "team_behavior_confidence_strength_for_behavior_backing_and_replacement_context_for_candidate_scores"
                            ),
                            "must_not_read_from": [
                                "rank_based_strength_explanation_only",
                                "formal_team_weight",
                            ],
                            "migration_action_before_deletion": (
                                "keep_team_behavior_backing_separate_from_candidate_context_replacement"
                            ),
                        },
                        "step_c_system_review": {
                            "current_read": "effective_scores_original_field_decision",
                            "required_replacement_read": (
                                "replacement_candidate_context_decision_plus_closed_not_deletion_history"
                            ),
                            "must_not_read_from": [
                                "strength_explanation_owner_metadata_only",
                            ],
                            "migration_action_before_deletion": (
                                "preserve_audit_history_while_switching_current_candidate_context_read"
                            ),
                        },
                        "trading_plan_brief_and_review_case_pack": {
                            "current_read": "effective_scores_trace_and_current_status",
                            "required_replacement_read": (
                                "replacement_candidate_context_trace_and_existing_field_stop_status"
                            ),
                            "must_not_read_from": [
                                "orders",
                                "positions",
                                "policy_entry_score",
                            ],
                            "migration_action_before_deletion": (
                                "update_review_trace_same_change_without_using_downstream_final_decisions"
                            ),
                        },
                    },
                    "next_action": "keep_effective_scores_shared_contract_no_more_deletion_review_until_replacement_candidate_context_is_requested",
                },
                "migrated_consumers": [
                    "team_default_behavior_confidence_strength_fallback",
                    "formal_signal_strength_explanation_fields",
                    "manual_review_and_formal_evidence_summary",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "formal_consumers_still_to_migrate": [
                    "none_for_strength_explanation_current_phase",
                ],
                "formal_consumers_requiring_field_retention": [
                    "trader_rl_serving_runtime_input",
                    "runtime_candidate_context_and_fallback",
                    "team_default_behavior_backing_fields",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "deletion_allowed_now": False,
                "stop_or_rename_allowed_now": False,
            },
            "held_action_family": {
                "successor_owner": "h3_independent_override_owner_handoff_no_behavior_delta",
                "formal_consumers_still_to_migrate": [
                    "trading_plan_generation_signals",
                    "held_mainline_io_boundary_review",
                    "formal_evidence_summary",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "stop_or_rename_allowed_now": False,
            },
            "ranked_symbols": {
                "successor_owner": "deterministic_candidate_order_successor",
                "replacement_trace_fallback_contract_review": {
                    "status": "review_complete_no_replacement_trace_fallback_contract_ready_keep_shared_contract",
                    "field": "ranked_symbols",
                    "current_owner": "deterministic_candidate_order_successor",
                    "current_field_role": "shared_candidate_order_trace_fallback_empty_pool_guard_step_c_brief_review",
                    "already_replaced_scope": [
                        "candidate_order_owner_for_explicit_ranked_symbols_entry",
                    ],
                    "not_replaced_scope": [
                        "trace_and_original_runtime_input_count",
                        "candidate_order_fallback_and_empty_pool_guard",
                        "step_c_system_review",
                        "trading_plan_brief_and_review_case_pack",
                    ],
                    "replacement_trace_fallback_contract_available_now": False,
                    "delete_or_stop_allowed_now": False,
                    "new_field_added": False,
                    "why_no_new_field_now": (
                        "existing_summary_can_record_boundary;new_trace_fallback_field_would_add_schema_and_consumer_migration_cost"
                    ),
                    "required_before_any_field_deletion": [
                        "replacement_trace_fallback_contract_named",
                        "producer_outputs_replacement_trace_fallback_context",
                        "fallback_empty_pool_guard_step_c_brief_review_consumers_migrated_in_same_change",
                        "orders_positions_target_position_action_hint_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
                    ],
                    "consumer_migration_plan": {
                        "trader_rl_serving_runtime_input": {
                            "current_read": "ranked_symbols",
                            "required_replacement_read": "replacement_ranked_symbols_trace_context",
                            "must_not_read_from": [
                                "deterministic_candidate_order_successor_only",
                                "effective_scores",
                                "selection_scores_raw",
                            ],
                            "migration_action_before_deletion": (
                                "replace_trace_input_only_keep_candidate_order_behavior_unchanged_or_separately_signed_out"
                            ),
                        },
                        "candidate_order_fallback_and_empty_pool_guard": {
                            "current_read": "ranked_symbols",
                            "required_replacement_read": "replacement_ranked_symbols_fallback_context_with_empty_pool_guard",
                            "must_not_read_from": [
                                "shadow_ranked_symbols_sample",
                                "effective_scores_then_selection_scores_raw_then_symbol_preview_only",
                            ],
                            "migration_action_before_deletion": (
                                "prove_fallback_and_empty_pool_guard_coverage_before_stopping_existing_field"
                            ),
                        },
                        "trace_and_original_runtime_input_count": {
                            "current_read": "ranked_symbols_original_runtime_input_symbol_count",
                            "required_replacement_read": (
                                "replacement_ranked_symbols_trace_count_and_original_input_audit"
                            ),
                            "must_not_read_from": [
                                "ranked_symbols_runtime_input_symbol_count_after_replacement_only",
                            ],
                            "migration_action_before_deletion": (
                                "preserve_original_input_count_audit_until_existing_field_stop_is_complete"
                            ),
                        },
                        "step_c_system_review": {
                            "current_read": "ranked_symbols_original_field_and_owner_handoff_decision",
                            "required_replacement_read": (
                                "replacement_ranked_symbols_trace_fallback_decision_plus_owner_handoff_history"
                            ),
                            "must_not_read_from": [
                                "candidate_order_owner_metadata_only",
                            ],
                            "migration_action_before_deletion": (
                                "preserve_step_c_audit_history_while_switching_current_trace_read"
                            ),
                        },
                        "trading_plan_brief_and_review_case_pack": {
                            "current_read": "ranked_symbols_trace_fallback_and_current_status",
                            "required_replacement_read": (
                                "replacement_ranked_symbols_trace_fallback_and_existing_field_stop_status"
                            ),
                            "must_not_read_from": [
                                "orders",
                                "positions",
                                "target_position",
                                "policy_entry_score",
                            ],
                            "migration_action_before_deletion": (
                                "update_review_trace_same_change_without_using_downstream_final_decisions"
                            ),
                        },
                    },
                    "next_action": "keep_ranked_symbols_shared_contract_no_more_deletion_review_until_replacement_trace_fallback_contract_is_requested",
                },
                "formal_consumers_still_to_migrate": [
                    "none_for_owner_handoff_current_phase",
                ],
                "formal_consumers_requiring_field_retention": [
                    "candidate_order_fallback_and_empty_pool_guard",
                    "trace_and_original_runtime_input_count",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "deletion_allowed_now": False,
                "stop_or_rename_allowed_now": False,
                "decision": "shared_contract_keep_not_delete_or_stop",
            },
        },
        "ranked_symbols_candidate_order_owner_review": {
            "status": "formal_owner_handoff_applied_zero_behavior_guarded",
            "current_owner": "deterministic_candidate_order_successor",
            "owner_before": "rl_serving_formal_runtime_input",
            "candidate_successor_owner": "deterministic_shadow_order_effective_scores_then_selection_scores_raw_then_symbol",
            "owner_handoff_allowed_now": True,
            "owner_handoff_applied": True,
            "runtime_input_deletion_allowed_now": False,
            "reason": "successor_candidate_order_can_feed_rl_runtime_under_explicit_ranked_symbols_entry_but_original_field_deletion_still_needs_consumer_cleanup",
            "blocks_effective_scores_runtime_input_deletion": False,
            "allowed_now": [
                "use_deterministic_candidate_order_as_formal_rl_runtime_candidate_order_under_explicit_ranked_symbols_entry",
                "keep_original_ranked_symbols_context_for_trace_and_consumers",
                "record_owner_boundary_in_formal_summary",
            ],
            "forbidden_now": [
                "delete_or_empty_ranked_symbols_runtime_input",
                "use_shadow_order_to_change_orders_positions_target_position_action_hint",
                "change_reward_observation_action_space_training_label",
            ],
            "next_action": "fixture_diff_then_consumer_cleanup_before_any_ranked_symbols_field_deletion",
        },
        "ranked_symbols_candidate_order_successor_contract_review": {
            "status": "formal_successor_contract_released_zero_behavior_guarded",
            "field": "ranked_symbols",
            "current_owner": "deterministic_candidate_order_successor",
            "owner_before": "rl_serving_formal_runtime_input",
            "candidate_successor_owner": "deterministic_shadow_order_effective_scores_then_selection_scores_raw_then_symbol",
            "candidate_successor_contract_status": "released_for_explicit_ranked_symbols_entry",
            "formal_owner_handoff_allowed_now": True,
            "formal_owner_handoff_applied_now": True,
            "runtime_input_deletion_allowed_now": False,
            "blocks_effective_scores_runtime_input_deletion": False,
            "why_not_profit_gate": (
                "candidate_order_handoff_is_released_by_contract_and_zero_behavior_guard_not_by_profit_requirement"
            ),
            "released_contract_items": [
                "successor_owner_named_as_formal_candidate_order_owner",
                "trader_rl_serving_runtime_reads_successor_candidate_order_when_explicit_ranked_symbols_entry_is_enabled",
                "original_ranked_symbols_input_count_is_retained_for_trace",
                "orders_positions_target_position_action_hint_must_remain_unchanged_for_zero_behavior_handoff",
            ],
            "remaining_before_field_deletion": [
                "plan_or_fixture_diff_must_show_no_missing_required_signals",
                "replacement_trace_and_fallback_contract_must_exist_before_field_deletion",
            ],
            "formal_consumers_requiring_field_retention_before_deletion": [
                "candidate_order_fallback_and_empty_pool_guard",
                "step_c_system_review",
                "trading_plan_brief_and_review_case_pack",
            ],
            "allowed_now": [
                "use_successor_candidate_order_for_rl_runtime_under_explicit_ranked_symbols_entry",
                "keep_ranked_symbols_field_for_trace_and_remaining_consumers",
                "run_fixture_diff_for_zero_behavior_confirmation",
            ],
            "forbidden_now": [
                "delete_or_empty_ranked_symbols_runtime_input",
                "use_candidate_order_handoff_to_change_orders_positions_target_position_action_hint",
                "change_reward_observation_action_space_training_label",
            ],
            "next_smallest_actual_handoff_step": "keep_shared_contract_field_no_more_owner_handoff_work",
            "stop_condition": (
                "do_not_expand_ranked_symbols_review_again_without_replacement_trace_contract_or_formal_behavior_delta_request"
            ),
            "human_read": (
                "ranked_symbols 候选顺序 owner 已能在显式入口下由 deterministic successor 接手；"
                "但字段本身还不能删除，仍要保留给留痕和剩余消费者。"
            ),
        },
        "same_change_consumer_migration_plan": {
            "status": "effective_scores_strength_consumer_read_applied_held_action_family_consumer_read_applied_no_delete_or_rename",
            "scope": "effective_scores_and_held_action_family_only",
            "effective_scores": {
                "migration_decision": "strength_consumer_read_migrated_no_runtime_input_deletion",
                "successor_read_source": "effective_scores_rank_based_strength_fields_only",
                "replacement_consumer_contract_status": "released_owner_source_contract_existing_values_retained",
                "replacement_consumer_contract_ref": (
                    "rl_mainline_io_deletion_independent_workflow.strength_explanation_field_owner_review.replacement_consumer_contract"
                ),
                "applied_consumer_fields": [
                    "effective_scores_strength_consumer_source",
                    "effective_scores_strength_consumer_status",
                    "effective_selection_score_source",
                    "strength_explanation_owner",
                    "strength_explanation_owner_status",
                    "strength_explanation_source",
                    "team_behavior_confidence",
                    "team_behavior_strength",
                ],
                "consumers_to_update_in_same_change": [
                    {
                        "consumer": "trader_rl_serving_runtime_input",
                        "current_read": "effective_scores",
                        "target_read": "keep_original_effective_scores_as_shared_candidate_context_until_replacement_context_contract_exists",
                        "delete_after_update": False,
                        "reason": "rank_based_source_covers_strength_explanation_not_full_runtime_candidate_context",
                    },
                    {
                        "consumer": "team_default_behavior_confidence_strength_fallback",
                        "current_read": "effective_scores",
                        "target_read": "team_behavior_confidence_team_behavior_strength_from_rank_based_wiring",
                        "delete_after_update": False,
                        "reason": "team_default_fallback_still_needs_explicit_strength_source",
                    },
                    {
                        "consumer": "step_c_system_review",
                        "current_read": "effective_scores",
                        "target_read": "effective_scores_rank_based_review_result_plus_closed_not_deletion_record",
                        "delete_after_update": False,
                        "reason": "historical_review_must_still_explain_original_field_decision",
                    },
                    {
                        "consumer": "formal_evidence_summary_and_brief_review_case_pack",
                        "current_read": "effective_scores",
                        "target_read": "strength_supplier_status_and_existing_field_status",
                        "delete_after_update": False,
                        "reason": "human_readout_must_keep_why_original_field_was_not_deleted_until_actual_cutover",
                    },
                ],
                "current_blockers": [
                    "ranked_symbols_field_still_required_for_trace_and_remaining_consumers",
                    "step_c_system_review_still_explains_original_field_decision",
                ],
            },
            "held_action_family": {
                "migration_decision": "successor_takes_output_fields_retained_no_stop_or_rename",
                "successor_read_source": "held_main_decision_owner_h3_independent_override_and_h3_held_main_decision",
                "applied_consumer_fields": [
                    "held_action_family_output_decision",
                    "held_action_family_field_retention",
                    "held_action_family_consumer_source",
                    "held_action_family_consumer_action",
                ],
                "consumers_to_update_in_same_change": [
                    {
                        "consumer": "trading_plan_generation_signals",
                        "current_read": "seat_action_mode_or_held_action_family_fields",
                        "target_read": "held_action_family_consumer_action_from_h3_held_main_decision_with_existing_seat_action_mode_unchanged",
                        "stop_after_update": False,
                        "reason": "consumer_read_is_migrated_but_no_behavior_delta_keeps_plan_shape",
                    },
                    {
                        "consumer": "formal_evidence_summary",
                        "current_read": "held_keep_reduce_exit_add_compat_fields",
                        "target_read": "held_main_decision_owner_and_h3_owner_handoff_status",
                        "stop_after_update": False,
                        "reason": "summary_must_show_owner_handoff_without_claiming_behavior_release",
                    },
                    {
                        "consumer": "trading_plan_brief_and_review_case_pack",
                        "current_read": "seat_action_mode_counts_and_held_reasoning_snapshot",
                        "target_read": "h3_owner_status_plus_existing_held_action_counts",
                        "stop_after_update": False,
                        "reason": "brief_still_needs_action_counts_for_review",
                    },
                    {
                        "consumer": "trading_plan_generation_evidence_tests",
                        "current_read": "held_keep_reduce_exit_add_and_seat_action_mode_counts",
                        "target_read": "h3_owner_handoff_fields_plus_unchanged_seat_action_mode_counts",
                        "stop_after_update": False,
                        "reason": "tests_protect_no_behavior_delta_and_missing_field_risk",
                    },
                ],
                "current_blockers": [
                    "h3_behavior_delta_not_released",
                    "orders_positions_target_position_action_hint_must_stay_unchanged",
                    "stop_or_rename_not_requested_after_consumer_read_migration",
                ],
            },
            "same_change_execution_requirements": [
                "update_successor_producer_output_names_or_owner_fields",
                "update_all_consumers_in_same_patch",
                "update_tests_in_same_patch",
                "update_fix_jiaqiang_record_in_same_patch",
                "run_docker_summary_and_relevant_signal_tests",
            ],
                "deletion_or_rename_allowed_after_this_plan": False,
            "next_action": "keep_effective_scores_and_ranked_symbols_until_replacement_candidate_context_trace_and_fallback_contract_exists",
            "must_not_read_as": [
                "effective_scores_can_be_deleted_now",
                "held_action_family_can_stop_now",
                "ranked_symbols_can_be_deleted_now",
                "controlled_manual_h3_single_signal_release_allows_field_stop_now",
            ],
        },
        "successor_owned_output_stop_candidate_review": {
            "status": "review_complete_no_stop_candidate_released",
            "scope": "successor_owned_outputs_only",
            "reviewed_field_groups": [
                "effective_scores",
                "confidence_raw_strength_effective_selection_score",
                "ranked_symbols",
                "held_keep_reduce_exit_add",
            ],
            "result": "no_current_delete_or_stop_output_candidate",
            "strength_explanation_fields": {
                "decision": "successor_takes_output_but_keep_existing_fields",
                "owner_now": "effective_scores_rank_based_strength_supplier",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "formal_signal_contract",
                    "signal_generation_export",
                    "team_default_behavior_backing_fields",
                    "policy_entry_and_review_tests",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "signals_lose_strength_explanation_fields",
                    "export_and_review_readouts_lose_confidence_context",
                    "tests_or_downstream_policy_entry_expectations_break",
                ],
                "only_future_release_path": (
                    "introduce_replacement_consumer_contract_and_update_all_formal_consumers_in_same_change"
                ),
            },
            "effective_scores_field": {
                "decision": "strength_owner_handoff_applied_but_keep_existing_shared_contract_field",
                "owner_now": "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "trader_rl_serving_runtime_input",
                    "runtime_candidate_context_and_fallback",
                    "team_default_behavior_backing_fields",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "rl_runtime_loses_original_candidate_score_context",
                    "fallback_and_team_default_behavior_backing_fields_break",
                    "step_c_and_review_readouts_lose_original_field_retention_evidence",
                ],
                "only_future_release_path": (
                    "introduce_replacement_candidate_context_and_fallback_contract_then_update_all_formal_consumers_in_same_change"
                ),
            },
            "ranked_symbols_field": {
                "decision": "successor_takes_candidate_order_owner_but_keep_existing_field",
                "owner_now": "deterministic_candidate_order_successor",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "candidate_order_fallback_and_empty_pool_guard",
                    "trace_and_original_runtime_input_count",
                    "step_c_system_review",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "fallback_and_empty_pool_guard_lose_original_candidate_context",
                    "step_c_and_review_readouts_lose_field_retention_evidence",
                    "effective_scores_runtime_context_deletion_can_be_misread_as_released",
                ],
                "only_future_release_path": (
                    "introduce_replacement_trace_and_fallback_contract_then_update_all_formal_consumers_in_same_change"
                ),
            },
            "held_action_family_fields": {
                "decision": "successor_takes_output_but_keep_existing_held_contract",
                "owner_now": "h3_independent_override",
                "stop_or_delete_allowed_now": False,
                "rename_allowed_now": False,
                "formal_consumers_still_read": [
                    "trading_plan_generation_signals",
                    "order_builder_action_mapping",
                    "seat_action_mode_counts",
                    "held_reasoning_snapshot_evidence",
                    "trading_plan_brief_and_review_case_pack",
                ],
                "specific_consequence_if_stopped_now": [
                    "held_action_counts_and_reasoning_snapshots_break",
                    "order_builder_can_misread_hold_reduce_exit_add_context",
                    "h3_owner_handoff_no_behavior_delta_can_be_misread_as_behavior_release",
                ],
                "only_future_release_path": (
                    "release_h3_behavior_delta_or_new_held_contract_then_update_all_formal_consumers_in_same_change"
                ),
            },
            "why_this_is_not_stalling": "this_review_closes_the_stop_candidate_check",
            "next_action": "pause_stop_candidates_until_new_contract_is_requested",
            "must_not_read_as": [
                "rl_responsibility_handoff_failed",
                "successor_owner_not_applied",
                "profit_gate_blocked_responsibility_transfer",
                "need_more_readboards_before_continuing_other_rl_migration_work",
            ],
        },
        "required_before_any_actual_deletion": [
            "successor_module_producer_declared",
            "all_formal_consumers_signed_out_or_migrated",
            "same_change_tests_and_docs_updated",
            "plan_or_fixture_diff_confirms_no_missing_required_fields",
            "orders_positions_target_position_action_hint_unchanged",
            "reward_observation_action_space_training_label_unchanged",
        ],
        "current_safe_action": "no_more_deletion_choose_replacement_contract",
        "next_recommended_workstream": "pick_one_field_group_for_replacement_contract",
        "after_this_workstream": "formal_capital_behavior_release_stays_separate",
        "must_not_read_as": [
            "rl_outputs_can_stop_now",
            "effective_scores_can_be_deleted_now",
            "ranked_symbols_can_be_deleted_now",
            "h3_can_change_held_behavior_now",
            "orders_positions_can_change_now",
        ],
        "human_read": (
            "进入 RL 主线 I/O 删除独立工作流，但本轮只是准入和缺口防护；"
            "项目未上线，所以不设计长期兼容期；但也不能先让 RL 停止输出，再让消费者去猜新字段在哪里。"
        ),
    }
    return {
        "status": "ready_for_next_readonly_review",
        "summary_scope": "layers_1_2_3_4_5_progress_and_next_focus_only",
        "current_rl_migration_state_by_category": dict(current_rl_migration_state_by_category),
        "layer_1_selector_handoff": {
            "status": str(layer1.get("status") or ""),
            "claim": "selector_quality_and_strength_explanation_readonly_handoff",
            "formal_money_or_registry_change_allowed": False,
            "rl_io_audit_status": str(layer1_rl_io_audit.get("status") or ""),
            "field_closure_review": dict(layer1_field_closure_review),
            "effective_rl_io_boundary": {
                "status": "selector_handoff_applied_selection_scores_raw_removed_strength_fields_retained_no_behavior_delta",
                "transferred_responsibilities": list(layer1_rl_io_audit.get("transferred_responsibilities") or []),
                "runtime_inputs_removed": ["selection_scores_raw"],
                "runtime_inputs_retained": list(layer1_runtime_inputs_retained),
                "strength_fields_retained_for_compat": [
                    "confidence",
                    "raw_strength",
                    "effective_selection_score",
                ],
                "formal_behavior_change_allowed": bool(
                    layer1_field_closure_review.get("formal_behavior_change_allowed")
                ),
                "must_not_read_as": [
                    "effective_scores_can_be_deleted",
                    "ranked_symbols_can_be_deleted",
                    "selector_can_change_target_position_orders_or_positions",
                    "selector_output_can_be_rl_training_label",
                ],
            },
        },
        "layer_2_style_held_handoff": {
            "status": str(layer2.get("status") or ""),
            "claim": (
                "style_fit_h2_same_direction_assist_plus_h3_held_main_decision_owner_handoff_no_behavior_delta"
                if h3_owner_handoff_applied
                else "style_fit_and_h2_same_direction_assist_readonly_or_same_direction_only"
            ),
            "h2_auto_apply_enabled": bool(layer2.get("h2_auto_apply_enabled")),
            "h3_independent_override_allowed": bool(layer2.get("h3_independent_override_allowed")),
            "rl_io_audit_status": str(layer2_rl_io_audit.get("status") or ""),
            "held_mainline_io_boundary_status": (
                "h3_owner_handoff_applied_h2_assist_still_no_behavior_delta"
                if h3_owner_handoff_applied
                else str(layer2_held_io_boundary.get("status") or "")
            ),
            "h3_formal_owner_handoff": dict(h3_owner_handoff),
        },
        "layer_3_posterior_handoff": {
            "status": (
                "readonly_posterior_handoff_complete_enforce_split"
                if layer3_complete
                else "posterior_readonly_handoff_needs_evidence"
            ),
            "posterior_step_c_review_ready": bool(layer3.get("posterior_step_c_review_ready")),
            "formal_position_sizing_enforce_allowed": formal_position_sizing_enforce_allowed,
            "ready_for_governed_enforce": bool(layer3.get("ready_for_governed_enforce")),
            "posterior_feedback_guard_review": dict(layer3_posterior_feedback_guard),
            "effective_rl_io_boundary": {
                "status": "posterior_handoff_applied_downstream_only_no_rl_feedback_no_runtime_input_reduction",
                "already_handed_off": list(layer3_posterior_feedback_guard.get("already_handed_off") or []),
                "downstream_only_fields": list(layer3_downstream_only_fields),
                "rl_inputs_removed_by_layer_3": list(
                    layer3_posterior_feedback_guard.get("rl_inputs_removed_by_layer_3") or []
                ),
                "rl_inputs_retained_after_review": list(
                    layer3_posterior_feedback_guard.get("rl_inputs_retained_after_review") or []
                ),
                "forbidden_feedback_to_rl": list(layer3_forbidden_feedback_to_rl),
                "formal_position_sizing_enforce_allowed": formal_position_sizing_enforce_allowed,
                "ready_for_governed_enforce": bool(layer3.get("ready_for_governed_enforce")),
                "formal_behavior_change_allowed": bool(
                    layer3_posterior_feedback_guard.get("formal_behavior_change_allowed")
                ),
                "must_not_read_as": [
                    "posterior_outputs_can_become_rl_observation_reward_or_training_label",
                    "posterior_handoff_allows_rl_serving_input_deletion",
                    "ready_for_governed_enforce_means_unbounded_position_sizing_release",
                ],
            },
            "small_scope_order_position_pre_release_acceptance": {
                "status": "passed_unit_level_nonfuture_order_position_acceptance_not_full_money_release",
                "scope": "single_symbol_position_sizing_to_order_builder_path",
                "owner_module": "position_sizing",
                "consumer_module": "order_builder",
                "evidence_type": "unit_regression_with_nonfuture_policy_calibration_posterior",
                "verification_test": (
                    "tests/unit/zservices/test_trading_plan_order_builder.py::"
                    "test_order_builder_accepts_bayes_kelly_sized_signal_with_nonfuture_evidence"
                ),
                "nonfuture_evidence_required": True,
                "as_of_date": "2026-03-02",
                "expected_mode_effective": "bayes_kelly",
                "expected_apply_mode_effective": "enforce",
                "accepted_deltas": [
                    "target_position",
                    "buy_order_quantity",
                    "buy_order_value",
                    "planned_position_shares",
                ],
                "manual_execution_precheck": {
                    "status": "default_auto_position_sizing_release_ready_with_manual_backup",
                    "max_symbols": 1,
                    "auto_submit_orders": True,
                    "user_confirmation_recorded": True,
                    "confirmation_scope": "documented_single_symbol_layer3_position_sizing_delta_only",
                    "baseline_target_position": 0.20,
                    "bayes_kelly_target_position": 0.21,
                    "incremental_target_position_delta": 0.01,
                    "baseline_planned_shares": 2200.0,
                    "bayes_kelly_planned_shares": 2300.0,
                    "incremental_buy_quantity_delta": 100,
                    "incremental_buy_value_delta": 1000.0,
                    "required_human_confirmation_before_money_action": [
                        "confirm_symbol_scope_single_symbol",
                        "confirm_incremental_buy_value_delta_is_acceptable",
                        "confirm_manual_backup_restore_available",
                        "confirm_no_team_gate_h3_or_rl_training_contract_change",
                    ],
                    "human_read": (
                        "第 3 层单票默认口径已是 auto + governed_enforce；Bayes-Kelly 相比 baseline 多买 100 股、"
                        "约 1000 元名义金额的差异已说清楚，证据不足时会自动退回 fail-safe。"
                    ),
                },
                "protected_rl_surfaces_unchanged": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "release_allowed_by_this_acceptance": "default_auto_layer3_position_sizing_with_fail_safe",
                "small_scope_manual_confirmation_status": "default_auto_release_with_manual_backup_available",
                "does_not_release": [
                    "full_money_order_release",
                    "team_gate_weight_or_seat_behavior_change",
                    "h3_full_behavior_apply",
                    "rl_reward_observation_action_space_training_label_change",
                    "effective_scores_or_ranked_symbols_deletion",
                ],
                "manual_recovery_policy": "user_manual_project_backup_restore",
                "human_read": (
                    "第 3 层已经有小样本证明：非未来证据下 Bayes-Kelly 能把 target_position 调整传给真实订单构建器，"
                    "并让订单数量、金额和计划后持仓出现可解释差异；这只支持小范围人工放权，不是全量真钱发布。"
                ),
            },
            "claim": (
                "posterior_already_covers_trader_credibility_regime_credibility_rebalance_thresholds_readonly"
                if layer3_complete
                else "refresh_position_sizing_posterior_before_claiming_layer_3_readonly_handoff"
            ),
            "must_not_read_as": [
                "unbounded_position_sizing_release",
                "target_position_can_change_without_layer3_scope",
                "orders_or_positions_can_change_without_manual_authorization",
            ],
        },
        "layer_4_team_gate_handoff": {
            "status": str(layer4.get("status") or ""),
            "claim": "team_gate_seat_budget_and_risk_coordination_readonly_handoff",
            "formal_team_weight_change_allowed": bool(
                layer4.get(
                    "formal_team_weight_change_allowed",
                    layer4_ws4_boundary_review.get("formal_team_weight_change_allowed"),
                )
            ),
            "formal_seat_budget_behavior_change_allowed": bool(
                layer4.get("formal_seat_budget_behavior_change_allowed")
            ),
            "rl_io_audit_status": str(layer4_rl_io_audit.get("status") or ""),
            "effective_rl_io_boundary": {
                "status": "team_gate_handoff_applied_downstream_coordination_only_no_rl_feedback",
                "transferred_responsibilities": list(layer4_transferred_responsibilities),
                "downstream_coordination_fields": list(layer4_downstream_coordination_fields),
                "rl_outputs_retained_for_local_intent": [
                    row.get("field")
                    for row in (layer4_rl_io_audit.get("rl_outputs_to_keep_for_local_trader_intent") or [])
                    if isinstance(row, dict) and row.get("field")
                ],
                "forbidden_feedback_to_rl": list(layer4_forbidden_feedback_to_rl),
                "formal_team_weight_change_allowed": bool(
                    layer4.get(
                        "formal_team_weight_change_allowed",
                        layer4_ws4_boundary_review.get("formal_team_weight_change_allowed"),
                    )
                ),
                "formal_seat_budget_behavior_change_allowed": bool(
                    layer4.get("formal_seat_budget_behavior_change_allowed")
                ),
                "must_not_read_as": [
                    "rl_should_learn_final_team_weight",
                    "team_gate_loss_blocks_current_rl_handoff",
                    "seat_budget_or_risk_limits_can_be_rl_training_label",
                ],
                "ws4_formal_weight_and_seat_behavior_boundary_review": dict(layer4_ws4_boundary_review),
            },
            "must_not_read_as": [
                "rl_should_learn_final_team_weight",
                "team_gate_loss_blocks_current_rl_handoff",
                "seat_or_risk_blocks_can_be_rl_training_labels",
            ],
        },
        "layer_5_rl_retention_boundary": {
            "status": str(layer5.get("status") or ""),
            "formal_rl_mainline_change_allowed": bool(layer5.get("formal_rl_mainline_change_allowed")),
            "rl_feedback_policy": str(layer5.get("rl_feedback_policy") or ""),
            "current_allowed_reduction": (
                "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
            ),
            "remaining_gap_status": str(layer5_gap_summary.get("status") or ""),
            "strength_explanation_downgrade_status": str(layer5_strength_review.get("status") or ""),
            "serving_default_inputs_review": dict(layer5_serving_default_inputs_review),
            "held_mainline_io_boundary_review": dict(layer5_held_io_boundary),
            "h3_owner_handoff_effective_boundary": {
                "status": (
                    "h3_owner_handoff_applied_fields_retained_for_compat_no_behavior_delta"
                    if h3_owner_handoff_applied
                    else "not_applied"
                ),
                "held_main_decision_owner": str(
                    h3_owner_handoff.get("held_main_decision_owner") or "rl_or_existing_adapter_held_mainline"
                ),
                "compat_fields_retained": list(compat_retained_after_h3_owner_handoff),
                "formal_behavior_delta_allowed": bool(h3_owner_handoff.get("formal_behavior_delta_allowed")),
                "behavior_changed": bool(h3_owner_handoff.get("behavior_changed")),
                "manual_recovery_policy": str(h3_owner_handoff.get("manual_recovery_policy") or ""),
                "ws3_protected_field_diff": {
                    "status": "completed_no_behavior_delta_protected_fields_unchanged"
                    if h3_owner_handoff_applied
                    else "not_applied",
                    "behavior_delta_requested_now": False,
                    "protected_unchanged_fields": [
                        "orders",
                        "positions",
                        "target_position",
                        "action_hint",
                        "seat_action_mode",
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                    ],
                    "allowed_future_delta_scope_requires_new_signout": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "current_field_stop_or_rename_allowed": False,
                    "formal_behavior_delta_allowed": False,
                    "must_not_read_as": [
                        "h3_can_change_protected_fields_now",
                        "held_outputs_can_be_removed_now",
                        "profit_improvement_required_for_owner_handoff",
                    ],
                },
            },
        },
        "step_c_reduction_state": {
            "selection_scores_raw": str(selection_scores_raw.get("field_status") or ""),
            "effective_scores": str(effective_scores.get("field_status") or ""),
            "ranked_symbols": str(ranked_symbols.get("field_status") or ""),
            "landed_reduction": (
                "selection_scores_raw_runtime_input_removed_output_trace_preserved;"
                "effective_scores_rank_based_strength_wiring_landed"
            ),
            "not_landed_reduction": [
                "effective_scores_formal_deletion",
                "ranked_symbols_formal_deletion_or_bounded_transfer",
            ],
        },
        "rl_mainline_io_deletion_feasibility": dict(rl_mainline_io_deletion_feasibility),
        "full_formal_release_roadmap": dict(full_formal_release_roadmap),
        "full_formal_release_boundary_summary": dict(full_formal_release_boundary_summary),
        "rl_mainline_io_deletion_independent_workflow": dict(rl_mainline_io_deletion_independent_workflow),
        "priority_1_to_3_closure": {
            "status": "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen",
            "priority_1_money_behavior": {
                "status": "complete_scoped_fail_safe_released",
                "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                "consumers": [
                    "position_sizing",
                    "rebalance_scheduler",
                ],
                "guardrails": [
                    "fail_safe_no_missing_or_stale_candidate",
                    "no_unbounded_orders_positions_target_position_release",
                    "manual_backup_restore_policy_retained",
                ],
            },
            "priority_2_field_deletion": {
                "status": "complete_legacy_learning_intent_runtime_stop_history_readout_unsupported",
                "shared_contract_fields_kept": [
                    "effective_scores",
                    "ranked_symbols",
                ],
                "runtime_outputs_stopped": list(legacy_learning_intent_unsupported_fields),
                "legacy_readout_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
                "result": "legacy_learning_intent_runtime_outputs_stopped_physical_delete_or_rename_completed",
                "future_condition": "no_additional_shared_field_deletion_without_replacement_contract",
            },
            "priority_3_training_surface": {
                "status": "complete_review_closed_keep_frozen",
                "frozen_surfaces": [
                    "reward",
                    "observation",
                    "action_space",
                    "training_label",
                ],
                "future_condition": "model_contract_first_workflow_required_before_change",
            },
        },
        "final_acceptance_readout": {
            "status": "reuse_existing_overview_no_new_checklist",
            "single_read_entry": "responsibility_layers_completion_overview",
            "closure_decision_locked": True,
            "current_phase_acceptance": "responsibility_handoff_current_phase_complete",
            "archive_decision": "archive_current_phase_responsibility_handoff_complete",
            "archive_seal": {
                "status": "sealed_current_phase_responsibility_handoff_complete",
                "scope": "five_layer_responsibility_handoff_current_phase_only",
                "single_read_entry": "responsibility_layers_completion_overview",
                "stop_current_matrix_expansion": True,
                "new_table_added": False,
                "formal_capital_behavior_release": "not_released",
                "rl_mainline_io_deletion_release": "not_released",
                "next_workstream_rule": (
                    "only_open_separate_workstream_for_formal_capital_behavior_or_rl_mainline_io_deletion_when_requested"
                ),
                "must_not_reopen_for": [
                    "profit_must_improve_for_every_responsibility_handoff",
                    "new_step_c_readboard",
                    "new_step_d_evidence_pack",
                    "repeat_five_layer_matrix_expansion",
                ],
            },
            "stop_expanding_current_matrix": True,
            "formal_capital_behavior_release": "not_released",
            "rl_mainline_deletion_or_serving_change": "not_released",
            "next_workstream": "formal_capital_behavior_enhancement_separate_project",
            "step_c_freeze_confirmation_status": str(
                (
                    step_c_field_matrix.get("current_phase_freeze_confirmation")
                    if isinstance(step_c_field_matrix.get("current_phase_freeze_confirmation"), dict)
                    else {}
                ).get("status")
                or ""
            ),
            "real_rl_mainline_burden_reduction": (
                "complete_current_phase_scoped_successor_release_legacy_runtime_outputs_stopped"
            ),
            "landed_reduction": (
                "selection_scores_raw_runtime_input_removed_output_trace_preserved;"
                "effective_scores_rank_based_strength_wiring_landed"
            ),
            "still_frozen": [
                "effective_scores_runtime_input_deletion",
                "ranked_symbols_runtime_input_deletion_or_bounded_transfer",
                "orders_or_positions_change",
                "team_gate_unbounded_weight_or_seat_risk_change",
                "held_h3_independent_override",
                "reward_observation_action_space_serving_or_rl_training_label_change",
            ],
            "next_allowed_work": [
                "archive_current_phase_without_new_checklist",
                "separate_formal_capital_behavior_enhancement_if_requested",
                "separate_rl_mainline_io_deletion_review_only_if_formal_mainline_change_allowed",
                "rl_mainline_io_deletion_feasibility_layering_without_reward_or_action_space_change",
            ],
            "acceptance_evidence_status": {
                "effective_scores_manual_review_closure_readout": (
                    "closed_not_deletion_visible"
                    if effective_scores_manual_review_closed
                    else "pending_or_missing_keep_readonly"
                ),
                "ranked_symbols_owner_handoff_precondition_recheck": (
                    "closed_not_deletion_owner_handoff_applied_keep_field_visible"
                    if ranked_symbols_recheck_closed_not_deletion
                    else "pending_or_missing_keep_field"
                ),
                "all_recommended_readonly_work_visible": bool(
                    effective_scores_manual_review_closed and ranked_symbols_recheck_closed_not_deletion
                ),
                "formal_behavior_change_allowed_after_visibility": False,
                "deletion_allowed_after_visibility": False,
            },
            "priority_1_to_3_closure": {
                "status": "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen",
                "priority_1_money_behavior": {
                    "status": "complete_scoped_fail_safe_released",
                    "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                    "consumers": [
                        "position_sizing",
                        "rebalance_scheduler",
                    ],
                    "guardrails": [
                        "fail_safe_no_missing_or_stale_candidate",
                        "no_unbounded_orders_positions_target_position_release",
                        "manual_backup_restore_policy_retained",
                    ],
                },
                "priority_2_field_deletion": {
                    "status": "complete_legacy_learning_intent_runtime_stop_history_readout_unsupported",
                    "shared_contract_fields_kept": [
                        "effective_scores",
                        "ranked_symbols",
                    ],
                    "runtime_outputs_stopped": list(legacy_learning_intent_unsupported_fields),
                    "legacy_readout_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
                    "result": "legacy_learning_intent_runtime_outputs_stopped_physical_delete_or_rename_completed",
                    "future_condition": "no_additional_shared_field_deletion_without_replacement_contract",
                },
                "priority_3_training_surface": {
                    "status": "complete_review_closed_keep_frozen",
                    "frozen_surfaces": [
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                    ],
                    "future_condition": "model_contract_first_workflow_required_before_change",
                },
            },
            "final_closure_matrix": {
                "status": "complete_current_phase_archive_no_new_readboard",
                "scope": "fix_jiaqiang_1_rl_responsibility_migration_current_phase",
                "five_layer_matrix": {
                    "layer_1_selector": "complete_owner_handoff_keep_effective_scores_and_ranked_symbols_shared_contract",
                    "layer_2_h2_held_assist": "complete_h2_auxiliary_only_h3_owns_held_main_decision_no_behavior_delta",
                    "layer_3_position_sizing_bayes_kelly": "complete_default_auto_position_sizing_released_with_fail_safe",
                    "layer_4_team_gate": "complete_default_weight_apply_released_with_fail_safe_seat_and_risk_frozen",
                    "layer_5_rl_retained_boundary": "complete_learning_intent_successor_behavior_source_released_legacy_runtime_outputs_stopped",
                },
                "h1_h3_matrix": {
                    "h1_formal_candidate": "complete_readonly_or_formal_candidate_evidence",
                    "h2_same_direction_assist": "complete_auxiliary_same_direction_only_not_held_main_decision",
                    "h3_independent_override": "controlled_ssot_default_all_held_signals_guarded_all_formal_traders",
                },
                "step_a_to_3_matrix": {
                    "step_a_layer_boundary": "complete_owner_and_no_feedback_boundary_signed_out",
                    "step_b_layer_handoff": "complete_layers_1_to_5_current_phase_handoff_visible",
                    "step_c_rl_io_review": "complete_selection_scores_raw_runtime_input_removed_other_shared_fields_kept",
                    "step_3_capital_boundary": "complete_layer3_default_auto_position_sizing_with_fail_safe",
                },
                "stage_1_to_7_matrix": {
                    "stage_1_rootcause_and_boundary": "complete_reuse_existing_rootcause_and_five_layer_overview",
                    "stage_2_h1_h2_h3_held_path": "complete_h2_auxiliary_h3_controlled_ssot_default_all_held_signals_guarded",
                    "stage_3_position_sizing": "complete_bayes_kelly_default_auto_release_with_fail_safe",
                    "stage_4_team_gate": "complete_default_weight_apply_with_fail_safe_keep_seat_and_risk_behavior_frozen",
                    "stage_5_rl_io_deletion": "complete_no_more_deletion_selection_scores_raw_only_runtime_input_removed",
                    "stage_6_training_contract_guard": "complete_reward_observation_action_space_training_label_frozen",
                    "stage_7_archive": "complete_reuse_existing_overview_stop_expanding_current_matrix",
                },
                "must_complete_later_only_if_requested": [
                    "formal_team_weight_or_seat_behavior_release",
                    "h3_full_behavior_delta_release",
                    "effective_scores_or_ranked_symbols_field_deletion",
                    "legacy_learning_intent_field_deletion_after_behavior_source_release",
                    "full_money_order_or_position_release",
                    "reward_observation_action_space_training_label_change",
                ],
                "not_required_for_current_completion": [
                    "effective_scores_field_deletion",
                    "ranked_symbols_field_deletion",
                    "h2_becoming_held_main_decision_owner",
                    "team_gate_unbounded_weight_release_without_fail_safe",
                    "h3_full_behavior_release",
                    "bayes_kelly_full_money_auto_release",
                    "legacy_learning_intent_field_deletion",
                ],
                "default_safe_behavior": [
                    "no_auto_order_submit",
                    "h3_formal_apply_mode_ssot_default_all_held_signals_guarded_auto_candidate_noop_when_missing",
                    "team_gate_formal_behavior_frozen",
                    "shared_contract_fields_retained",
                    "rl_training_contract_frozen",
                    "manual_backup_restore_policy",
                ],
                "current_phase_archive_confirmation": {
                    "status": "archived_after_team_gate_and_learning_intent_reviews",
                    "team_gate_release_review": "default_market_env_weight_apply_released_with_fail_safe",
                    "learning_intent_successor_review": "behavior_source_successor_released_local_fields_primary",
                    "learning_intent_behavior_release_blocker": None,
                    "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
                    "behavior_release": "default_governed_behavior_source_for_position_sizing_and_rebalance_scheduler",
                    "new_readboard_added": False,
                    "next_change_requires_separate_request": True,
                },
                "next_action": "stop_current_mainline_expansion_archive_current_phase",
            },
            "post_handoff_backread_audit": {
                "status": "checked_no_downstream_final_result_backread_into_rl_intent",
                "scope": [
                    "h3",
                    "team_gate",
                    "position_sizing",
                    "rebalance_scheduler",
                ],
                "position_sizing": {
                    "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                    "reads_from": "learning_intent_independent_producer_shadow_sample.candidate_outputs.local_intended_target_position_before_position_sizing",
                    "local_field_boundary": "reads_local_learning_intent_target_only",
                    "does_not_read_from": [
                        "position_sizing_final_target_position",
                        "orders",
                        "positions",
                        "h3_final_held_decision",
                        "team_gate_final_weight",
                    ],
                },
                "rebalance_scheduler": {
                    "behavior_source": "learning_intent_successor_v1_candidate_outputs",
                    "reads_from": "learning_intent_independent_producer_shadow_sample.candidate_outputs.local_urgency_before_rebalance_scheduler",
                    "local_field_boundary": "reads_local_learning_intent_urgency_only",
                    "does_not_read_from": [
                        "scheduled_target_today",
                        "desired_delta_position",
                        "orders",
                        "positions",
                        "team_gate_final_weight",
                    ],
                },
                "h3": {
                    "behavior_source": "h3_candidate_fields_or_learning_intent_successor_auto_candidate",
                    "reads_from": "h3_candidate_held_action/h3_candidate_target_position_or_learning_intent_successor_local_action_and_target",
                    "compat_target_fallback": "target_position_only_when_successor_action_exists_but_successor_target_missing",
                    "does_not_read_from": [
                        "legacy_learning_intent_unsupported_fields_as_raw_rl_truth",
                        "orders",
                        "positions",
                        "team_gate_final_weight",
                    ],
                },
                "team_gate": {
                    "behavior_source": "market_env_weight_policy_and_team_coordination_facts",
                    "reads_from": "offline_eval_weight_policy_and_team_gate_context",
                    "does_not_read_from": [
                        "legacy_learning_intent_unsupported_fields_as_weight_signal",
                        "orders_or_positions_as_rl_intent",
                    ],
                },
                "must_not_read_as": [
                    "downstream_final_target_can_replace_local_intent",
                    "team_gate_weight_can_become_rl_intent",
                    "h3_final_decision_can_become_rl_action_label",
                    "orders_positions_can_feedback_to_rl_reward_observation_action_space_training_label",
                ],
                "if_future_violation_found": (
                    "replace_the_consumer_read_with_learning_intent_successor_candidate_outputs_or_mark_noop;do_not_feed_downstream_final_results_to_rl"
                ),
            },
            "current_mainline_stop_conditions": [
                "do_not_add_new_checklist",
                "do_not_add_new_step_c_readboard",
                "do_not_pull_team_gate_money_efficiency_back_into_current_rl_migration_closure",
                "do_not_expand_current_mainline_after_readonly_acceptance_visible",
            ],
            "new_checklist_added": False,
            "new_readboard_added": False,
            "formal_behavior_change_allowed": False,
            "scoped_formal_behavior_release_allowed": True,
            "post_archive_focus_completion": {
                "status": "complete_three_focus_items_current_phase_no_new_readboard",
                "consistency_light_cleanup": {
                    "status": "complete_existing_doc_summary_test_readout_aligned",
                    "single_read_entry": "responsibility_layers_completion_overview",
                    "result": "current_phase_archive_readout_aligned_without_new_flow",
                },
                "h3_guarded_behavior_expansion": {
                    "status": "complete_guarded_all_held_signals_scope_no_unbounded_capital",
                    "allowed_action_family": [
                        "held_keep",
                        "held_reduce",
                        "held_exit",
                        "held_add",
                    ],
                    "apply_scope": "all_formal_traders_held_signals_with_fail_safe_noop_when_missing_candidate",
                    "formal_behavior_change_allowed": False,
                },
                "team_gate_seat_risk_boundary_evaluation": {
                    "status": "complete_evaluated_keep_seat_and_risk_hard_limits_frozen",
                    "market_env_weight_policy_mode": "apply_with_fail_safe",
                    "formal_seat_budget_behavior_change_allowed": False,
                    "formal_risk_hard_limits_behavior_change_allowed": False,
                    "result": "default_weight_apply_released_seat_budget_and_risk_hard_limits_not_released",
                },
                "next_action": "archive_current_phase_only_open_separate_workstream_if_user_requests_behavior_change",
                "must_not_read_as": [
                    "new_readboard_added",
                    "unbounded_money_behavior_released",
                    "seat_budget_or_risk_hard_limits_released",
                    "rl_training_surface_changed",
                ],
            },
            "process_simplification_review": {
                "decision": "reuse_existing_overview_no_new_flow",
                "complexity_reduction_status": "active",
                "current_flow_entry": "responsibility_layers_completion_overview",
                "allowed_next_action": (
                    "archive_current_phase_reuse_existing_overview"
                ),
                "next_minimal_action": (
                    "stop_current_matrix_expansion_and_only_open_separate_workstream_if_user_requests_behavior_change"
                ),
                "next_minimal_action_source": (
                    "responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary.final_acceptance_readout"
                ),
                "new_evidence_pack_allowed": False,
                "new_readboard_allowed": False,
                "new_checklist_allowed": False,
                "new_long_replay_required": False,
                "why": (
                    "existing_overview_already_answers_layer_apply_path_next_allowed_work_and_stop_conditions"
                ),
                "cut_now": [
                    "separate_step_d_flow_expansion",
                    "new_human_readout_material",
                    "new_formal_switch_policy",
                    "repeat_posterior_mainline_review",
                    "repeat_five_layer_matrix_readout_expansion",
                ],
            },
            "full_formal_release_boundary_summary_status": str(
                full_formal_release_boundary_summary.get("status") or ""
            ),
            "rl_mainline_io_deletion_independent_workflow_status": str(
                rl_mainline_io_deletion_independent_workflow.get("status") or ""
            ),
                "must_not_read_as": [
                "new_final_checklist_required",
                "rl_mainline_released",
                "all_rl_burden_reduction_completed",
                "formal_money_behavior_allowed",
            ],
            "human_read": (
                "只看现有五层总览即可验收：RL 五层职责承接当前阶段完成并可归档；"
                "当前五层总览只是只读收口，不表示真钱行为放权或 RL 主线删改放行。"
            ),
        },
        "remaining_rl_burden_gap_summary": dict(layer5_gap_summary),
        "strength_explanation_downgrade_review": dict(layer5_strength_review),
        "recommended_next_focus": (
            "archive_current_phase_reuse_existing_overview_only_open_separate_workstream_if_behavior_or_rl_mainline_change_requested"
            if layer3_complete
            else "refresh_position_sizing_posterior_readonly_evidence_before_next_step_c_review"
        ),
        "formal_behavior_change_allowed": False,
        "scoped_formal_behavior_release_allowed": True,
        "rl_overall_burden_reduction_done": True,
        "must_not_read_as": [
            "rl_mainline_released",
            "posterior_enforce_allowed",
            "effective_scores_or_ranked_symbols_deletion_allowed",
            "h3_or_team_gate_formal_apply_allowed",
        ],
        "headline": (
            "第 1/2/3/4/5 层职责承接与 WS1-WS6 边界审查已可读；当前矩阵可归档，优先级 1-3 已以 scoped fail-safe 放权、字段兼容保留和训练冻结收口。"
            if layer3_complete
            else "第 3 层 posterior 只读承接证据不足；先刷新 posterior 样本与可信度读板，再继续 Step C 后续复核。"
        ),
    }


def _build_rl_closure_readiness_compact(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    readiness = raw.get("rl_closure_readiness") if isinstance(raw.get("rl_closure_readiness"), dict) else {}
    if not readiness:
        return None
    current_evidence = readiness.get("current_evidence") if isinstance(readiness.get("current_evidence"), dict) else {}
    return {
        "status": str(readiness.get("status") or ""),
        "reason": str(readiness.get("reason") or ""),
        "formal_mainline_change_allowed": bool(readiness.get("formal_mainline_change_allowed", False)),
        "step_c_review_ready": bool(readiness.get("step_c_review_ready", False)),
        "rl_feedback_policy": str(readiness.get("rl_feedback_policy") or ""),
        "must_hold_before_reward_project": [
            str(item) for item in (readiness.get("must_hold_before_reward_project") or []) if str(item).strip()
        ],
        "current_evidence": {
            "profitability_gate_status": str(current_evidence.get("profitability_gate_status") or ""),
            "profitability_gate_reason": str(current_evidence.get("profitability_gate_reason") or ""),
            "profitability_gate_core_horizons": [
                str(item) for item in (current_evidence.get("profitability_gate_core_horizons") or []) if str(item).strip()
            ],
            "homogeneity_research_gate_status": str(current_evidence.get("homogeneity_research_gate_status") or ""),
            "posterior_ready_for_governed_enforce": bool(current_evidence.get("posterior_ready_for_governed_enforce")),
            "posterior_step_c_review_ready": bool(current_evidence.get("posterior_step_c_review_ready")),
            "posterior_step_c_review_reason": str(current_evidence.get("posterior_step_c_review_reason") or ""),
            "posterior_step_c_review_summary_line": str(current_evidence.get("posterior_step_c_review_summary_line") or ""),
            "posterior_reason": str(current_evidence.get("posterior_reason") or ""),
            "posterior_windows_used": int(current_evidence.get("posterior_windows_used") or 0),
            "posterior_traders_ready_count": int(current_evidence.get("posterior_traders_ready_count") or 0),
            "behavior_blockers": [
                str(item) for item in (current_evidence.get("behavior_blockers") or []) if str(item).strip()
            ],
        },
    }


def _build_formal_evidence_base_summary(
    *,
    raw_inputs: dict[str, Any],
    rl_step_c_system_reviews: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    return {
        "offline_eval": _build_offline_eval_compact(raw_inputs.get("offline_eval")),
        "promotion_evidence": _build_promotion_evidence_compact(raw_inputs.get("promotion")),
        "stock_selection_quality": _build_stock_selection_quality_compact(raw_inputs.get("stock_selection_quality")),
        "style_fit_shadow_report": _build_style_fit_shadow_compact(raw_inputs.get("style_fit_shadow")),
        "held_action_score_report": _build_held_action_score_compact(raw_inputs.get("held_action_score")),
        "held_action_formal_candidate_evidence": _build_held_action_formal_candidate_evidence_compact(
            raw_inputs.get("held_action_formal_candidate_evidence")
        ),
        "held_action_same_direction_assist_apply_candidate_compare": build_held_action_same_direction_assist_apply_candidate_compare_summary(
            raw_inputs.get("held_action_same_direction_assist_apply_candidate_compare")
        ),
        "held_action_h3_independent_override_readiness": build_h3_independent_override_readiness_summary(
            raw_inputs.get("held_action_h3_independent_override_readiness")
        ),
        "held_quality_for_team_gate_shadow": build_held_quality_for_team_gate_shadow_summary(
            raw_inputs.get("held_quality_for_team_gate_shadow")
        ),
        "position_sizing_posterior": _build_position_sizing_posterior_compact(raw_inputs.get("position_sizing_posterior")),
        "profit_path": _build_profit_path_compact(raw_inputs.get("profit_path")),
        "rl_closure_readiness": _build_rl_closure_readiness_compact(raw_inputs.get("rootcause")),
        "team_gate_context": _build_team_gate_context_compact(
            raw_inputs.get("market_env_trader_weight_policy"),
            raw_inputs.get("team_seat_budget"),
        ),
        "upstream_selection_repair_priority_summary": build_upstream_selection_repair_priority_summary(
            raw_inputs.get("rootcause")
        ),
        "rl_step_c_system_reviews": rl_step_c_system_reviews,
    }


def _build_formal_evidence_summary_payload(
    *,
    raw_inputs: dict[str, Any],
) -> dict[str, Any]:
    rl_step_c_system_reviews = _build_rl_step_c_system_reviews_from_raw(
        raw_inputs.get("rl_step_c_system_reviews_by_field")
    )
    summary = _build_formal_evidence_base_summary(
        raw_inputs=raw_inputs,
        rl_step_c_system_reviews=rl_step_c_system_reviews,
    )
    _add_rl_step_c_formal_summary_fields(summary, rl_step_c_system_reviews=rl_step_c_system_reviews)
    _add_responsibility_layer_formal_summary_fields(summary, raw_inputs=raw_inputs)
    return summary


def build_formal_evidence_summary(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
) -> tuple[dict[str, Any], dict[str, str | None]]:
    paths, raw_inputs = _load_formal_evidence_summary_inputs(input_root)
    summary = _build_formal_evidence_summary_payload(raw_inputs=raw_inputs)
    return (
        _filter_formal_evidence_summary_sections(summary),
        _build_formal_evidence_path_status(paths),
    )
'''


def install_formal_evidence_summary_payload(target_globals: dict[str, Any]) -> None:
    """Install mechanically extracted functions into the legacy module namespace."""
    exec(compile(_SOURCE, __file__, "exec"), target_globals)

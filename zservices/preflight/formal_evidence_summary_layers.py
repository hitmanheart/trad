"""
文件路径：zservices/preflight/formal_evidence_summary_layers.py
文件名：formal_evidence_summary_layers.py
文件职责：Formal evidence summary 拆分模块：机械迁出 zservices/preflight/formal_evidence_summary_service.py 的 layers 函数簇，保持原模块命名空间与行为契约不变。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TypedDict

from zservices.governance.manual_review_item_ids import rl_step_c_bounded_transfer_item_id
from zservices.preflight.formal_evidence_summary_held_action import _add_held_action_formal_summary_fields
from zservices.preflight.formal_evidence_summary_rl_migration import (
    _build_pair_evidence_by_selected_trader,
    _build_rl_responsibility_migration_progress_summary,
    _clean_string_list,
    _resolve_paired_control_evidence_status,
)
from zservices.preflight.formal_evidence_summary_step_c import (
    _build_selector_capability_top_weaknesses,
    _build_selector_repair_next_hypotheses,
    _build_selector_repair_pair_reviews,
    _build_selector_repair_production_candidates,
    _build_step_c_field_matrix_for_overview,
    _resolve_selector_pair_review_next_step,
)
from zservices.preflight.formal_evidence_summary_team_gate import _build_position_sizing_posterior_compact
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)

JsonDict = dict[str, object]


def _as_dict(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _json_int_or_raise(value: object, default: int = 0) -> int:
    candidate = value or default
    if not isinstance(candidate, (str, bytes, bytearray, int, float)):
        raise TypeError(f"expected JSON scalar for int conversion, got {type(candidate).__name__}")
    return int(candidate)


class ResponsibilityLayerOverviewRow(TypedDict):
    status: str
    apply_path: str
    completed_current_phase: bool
    system_evidence_status: str
    blockers: list[str]
    headline: str


def build_responsibility_layer_1_completion_summary(
    *,
    stock_selection_quality: Mapping[str, object] | None,
    style_fit_shadow_report: Mapping[str, object] | None,
    upstream_selection_repair_priority: Mapping[str, object] | None,
) -> JsonDict:
    quality = stock_selection_quality if isinstance(stock_selection_quality, dict) else {}
    style_fit = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    repair_priority = (
        upstream_selection_repair_priority
        if isinstance(upstream_selection_repair_priority, dict)
        else {}
    )
    style_summary = _as_dict(style_fit.get("summary"))

    quality_trader_count = _json_int_or_raise(quality.get("trader_count"), len(_as_dict(quality.get("by_trader"))))
    style_fit_available_count = _json_int_or_raise(
        style_fit.get("available_trader_count")
        or style_summary.get("available_trader_count")
    )
    style_fit_loaded_count = _json_int_or_raise(style_fit.get("style_fit_shadow_loaded_trader_count"), 0)
    style_fit_source_mode = str(style_fit.get("style_fit_source_mode") or style_summary.get("style_fit_source_mode") or "")
    repair_priority_status = str(repair_priority.get("status") or "")
    priority_rows = _as_list(repair_priority.get("priority_rows"))

    blockers: list[str] = []
    if not quality:
        blockers.append("stock_selection_quality_missing")
    if quality and quality_trader_count < 4:
        blockers.append("stock_selection_quality_not_4_trader")
    if not str(quality.get("feature_set_version") or ""):
        blockers.append("selector_feature_set_version_missing")
    if not style_fit:
        blockers.append("style_fit_shadow_report_missing")
    if style_fit and style_fit_source_mode != "supervised":
        blockers.append("style_fit_source_not_supervised")
    if style_fit and style_fit_available_count < 4:
        blockers.append("style_fit_not_4_trader")
    if style_fit and style_fit_loaded_count > 0 and style_fit_loaded_count < 4:
        blockers.append("style_fit_model_not_4_trader")
    if repair_priority_status != "ready":
        blockers.append("upstream_selection_repair_priority_not_ready")
    if repair_priority_status == "ready" and not priority_rows:
        blockers.append("upstream_selection_repair_priority_rows_missing")

    soft_warnings: list[str] = []
    if bool(style_fit.get("formal_use_allowed", False)):
        soft_warnings.append("style_fit_shadow_formal_use_allowed_unexpected")
    style_fit_mismatch_count = _json_int_or_raise(
        style_fit.get("mismatch_trader_count")
        or style_summary.get("mismatch_trader_count")
    )
    if style_fit_mismatch_count > 0:
        soft_warnings.append(f"style_fit_mismatch_trader_count={style_fit_mismatch_count}")
    if quality and str(quality.get("execution_mode") or "") != "training_runtime":
        soft_warnings.append(f"stock_selection_quality_execution_mode={str(quality.get('execution_mode') or 'missing')}")

    selector_responsibility_review_ready = not blockers
    status = (
        "complete_readonly_selector_responsibility_strict_money_split"
        if selector_responsibility_review_ready
        else "in_progress"
    )
    rl_io_migration_audit = {
        "status": "field_level_review_ready_no_additional_deletion",
        "scope": "layer_1_selector_upstream_candidate_quality",
        "rule": "selector_handoff_does_not_imply_deleting_all_candidate_fields",
        "transferred_responsibilities": [
            "upstream_candidate_quality_review",
            "trader_style_fit_reference",
            "upstream_repair_priority_order",
        ],
        "rl_inputs_to_review_before_next_reduction": [
            {
                "field": "selection_scores_raw",
                "current_decision": "runtime_input_removed_signal_trace_preserved",
                "reason": "zero_behavior_cleanup_landed;formal_signal_audit_trace_still_kept",
            },
            {
                "field": "effective_scores",
                "current_decision": "keep_formal_input_not_deletion",
                "reason": "rank_based_strength_supplier_wiring_landed_but_original_field_has_consumers",
            },
            {
                "field": "ranked_symbols",
                "current_decision": "formal_owner_handoff_applied_keep_field_for_trace",
                "reason": "candidate_order_owner_handoff_applied_but_field_still_needed_by_trace_fallback_and_review_consumers",
            },
        ],
        "rl_outputs_to_review_before_next_reduction": [
            {
                "field": "confidence",
                "current_decision": "keep_with_rank_based_strength_wiring_guard",
                "reason": "selector_strength_explanation_can_feed_strength_fields_but_not_orders_or_positions",
            },
            {
                "field": "raw_strength",
                "current_decision": "keep_with_rank_based_strength_wiring_guard",
                "reason": "selector_strength_explanation_can_feed_strength_fields_but_not_orders_or_positions",
            },
            {
                "field": "effective_selection_score",
                "current_decision": "keep_rank_based_strength_trace_not_deletion",
                "reason": "serves_explanation_and_audit_after_strength_supplier_handoff",
            },
            {
                "field": "target_position",
                "current_decision": "keep_stable_signal_field_not_selector_output",
                "reason": "must_not_be_read_as_selector_or_rl_final_decision",
            },
        ],
        "field_closure_review": {
            "status": "layer_1_no_additional_runtime_input_removal_now",
            "already_landed": [
                "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved",
                "confidence_raw_strength_effective_selection_score_strength_responsibility_downgraded_fields_retained",
            ],
            "still_retained": [
                {
                    "field": "effective_scores",
                    "reason": "formal_rl_serving_input_and_fallback_after_rank_based_strength_wiring",
                    "deletion_allowed": False,
                },
                {
                    "field": "ranked_symbols",
                    "reason": "candidate_order_context_and_rank_based_derivation_context_still_blocked_readonly",
                    "deletion_allowed": False,
                },
            ],
            "candidate_inputs_for_removal": [],
            "next_before_any_additional_reduction": [
                "consumer_audit_for_effective_scores_and_ranked_symbols",
                "plan_level_no_delta_fixture_for_orders_positions_target_position_action_hint",
                "manual_signout_if_runtime_input_or_formal_behavior_changes",
            ],
            "formal_behavior_change_allowed": False,
            "must_not_read_as": [
                "effective_scores_can_be_deleted_after_strength_wiring",
                "ranked_symbols_can_be_deleted_after_selection_scores_raw_cleanup",
                "selector_handoff_unblocks_order_or_position_changes",
            ],
        },
        "must_not_read_as": [
            "effective_scores_can_be_deleted",
            "ranked_symbols_can_be_deleted",
            "selector_strength_can_change_target_position",
            "selector_handoff_means_rl_mainline_released",
        ],
    }
    return {
        "responsibility_layer": "layer_1_selector_upstream_candidate_quality",
        "owner_modules": [
            "strategies/stock_selector_lgbm_ranker.py",
            "zservices/training/stock_selection_quality_service.py",
            "zservices/preflight/style_fit_shadow_report_service.py",
            "tools/run_stock_selector_quality_repair.py",
        ],
        "completion_scope": "current_phase_readonly_selector_quality_style_fit_and_repair_priority",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "selector_responsibility_review_ready": selector_responsibility_review_ready,
        "formal_selector_model_change_allowed": False,
        "formal_selector_registry_change_allowed": False,
        "formal_selector_money_improvement_confirmed": False,
        "stock_selection_quality_ready": bool(quality) and quality_trader_count >= 4,
        "stock_selection_quality_trader_count": quality_trader_count,
        "feature_set_version": str(quality.get("feature_set_version") or ""),
        "label_family_version": str(quality.get("label_family_version") or ""),
        "training_profile_id": str(quality.get("training_profile_id") or ""),
        "style_fit_ready": bool(style_fit) and style_fit_source_mode == "supervised" and style_fit_available_count >= 4,
        "style_fit_source_mode": style_fit_source_mode,
        "style_fit_available_trader_count": style_fit_available_count,
        "style_fit_shadow_loaded_trader_count": style_fit_loaded_count,
        "style_fit_fit_trader_count": _json_int_or_raise(
            style_fit.get("fit_trader_count") or style_summary.get("fit_trader_count"),
            0,
        ),
        "style_fit_mismatch_trader_count": style_fit_mismatch_count,
        "upstream_selection_repair_priority_status": repair_priority_status,
        "upstream_selection_repair_priority_summary": str(repair_priority.get("summary_line") or ""),
        "rl_io_migration_audit": rl_io_migration_audit,
        "priority_traders": [
            str(row.get("trader_type") or "") for row in priority_rows if isinstance(row, dict) and str(row.get("trader_type") or "")
        ],
        "behavior_delta_scope": (
            "readonly_selector_quality_style_fit_repair_priority_only;"
            "no_selector_training_or_registry_change"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_selector_model_change_allowed=false",
            "formal_selector_registry_change_allowed=false",
            "formal_selector_money_improvement_confirmed=false",
            "no_order_change",
            "no_target_position_change",
            "no_rl_training_label_feedback",
            "selector_pair_evidence_required_before_money_claim",
        ],
        "rollback_plan": "ignore_responsibility_layer_1_completion_card_keep_existing_selector_registry_and_quality_reports",
        "system_evidence_status": "not_blocking_readonly_completion"
        if selector_responsibility_review_ready
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "soft_warnings": soft_warnings,
        "headline": (
            "第 1 层当前阶段已完成：selector 已有 stock_selection_quality、监督式 style_fit 和上游修题优先级读板；正式模型/registry 改动与真钱改善结论仍需 pair 证据另行放行。"
            if selector_responsibility_review_ready
            else "第 1 层当前阶段尚未完成：先补齐 stock_selection_quality、监督式 style_fit 和上游修题优先级读板。"
        ),
    }


def build_responsibility_layer_1_capability_handoff_summary(
    *,
    stock_selection_quality: Mapping[str, object] | None,
    style_fit_shadow_report: Mapping[str, object] | None,
    upstream_selection_repair_priority: Mapping[str, object] | None,
    responsibility_layer_1_completion: Mapping[str, object] | None,
    stock_selector_factor_matrix: Mapping[str, object] | None = None,
    rl_step_c_effective_scores_system_review: Mapping[str, object] | None = None,
    manual_review_ack: Mapping[str, object] | None = None,
) -> JsonDict:
    quality = stock_selection_quality if isinstance(stock_selection_quality, dict) else {}
    style_fit = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    repair_priority = (
        upstream_selection_repair_priority
        if isinstance(upstream_selection_repair_priority, dict)
        else {}
    )
    completion = responsibility_layer_1_completion if isinstance(responsibility_layer_1_completion, dict) else {}
    priority_rows = _as_list(repair_priority.get("priority_rows"))
    per_trader = _as_dict(style_fit.get("per_trader"))
    mismatch_traders = [
        str(trader)
        for trader, row in per_trader.items()
        if isinstance(row, dict) and str(row.get("style_fit_bucket") or "") == "mismatch"
    ]
    if not mismatch_traders:
        mismatch_traders = [
            str(row.get("trader_type") or "")
            for row in priority_rows
            if isinstance(row, dict) and str(row.get("trader_type") or "")
        ][:0]

    top_weaknesses = _build_selector_capability_top_weaknesses(
        priority_rows=priority_rows,
        per_trader=per_trader,
    )

    blockers: list[str] = []
    if completion.get("status") != "complete_readonly_selector_responsibility_strict_money_split":
        blockers.append("responsibility_layer_1_completion_not_ready")
    if not quality:
        blockers.append("stock_selection_quality_missing")
    if not style_fit:
        blockers.append("style_fit_shadow_report_missing")
    if repair_priority.get("status") != "ready":
        blockers.append("upstream_selection_repair_priority_not_ready")
    if not top_weaknesses:
        blockers.append("top_selector_weaknesses_missing")

    ready = not blockers
    selected_repair_traders = [
        str(row.get("trader_type") or "") for row in top_weaknesses if str(row.get("trader_type") or "")
    ]
    pair_reviews = _build_selector_repair_pair_reviews(
        stock_selector_factor_matrix=_as_dict(stock_selector_factor_matrix),
        selected_repair_traders=selected_repair_traders,
    )
    production_candidates = _build_selector_repair_production_candidates(pair_reviews=pair_reviews)
    negative_pair_reviews = [
        row for row in pair_reviews if isinstance(row, dict) and row.get("adoption_recommendation") == "do_not_adopt"
    ]
    adopted_pair_reviews = [
        row
        for row in pair_reviews
        if isinstance(row, dict)
        and row.get("adoption_recommendation") == "already_adopted_in_current_production"
    ]
    next_hypotheses = _build_selector_repair_next_hypotheses(
        selected_repair_traders=selected_repair_traders,
        rejected_pair_reviews=negative_pair_reviews,
    )
    recommended_next_action, pair_review_status = _resolve_selector_pair_review_next_step(
        ready=ready,
        selected_repair_traders=selected_repair_traders,
        pair_reviews=pair_reviews,
        production_candidates=production_candidates,
        negative_pair_reviews=negative_pair_reviews,
        adopted_pair_reviews=adopted_pair_reviews,
    )
    pair_evidence_by_selected_trader = _build_pair_evidence_by_selected_trader(
        selected_repair_traders=selected_repair_traders,
        pair_reviews=pair_reviews,
    )
    paired_control_evidence_status = _resolve_paired_control_evidence_status(
        selected_repair_traders=selected_repair_traders,
        pair_evidence_by_selected_trader=pair_evidence_by_selected_trader,
    )
    responsibility_scope_validation = {
        "scope": "layer_1_selector_candidate_quality_style_fit_repair_priority",
        "status": "passed" if ready else "blocked",
        "responsibilities_in_scope": [
            "candidate_quality_review",
            "trader_style_matching_review",
            "next_trader_repair_priority_order",
        ],
        "evidence_in_scope": [
            "stock_selection_quality_ready",
            "supervised_style_fit_loaded",
            "upstream_selection_repair_priority_ready",
            "selected_repair_traders_present",
        ],
        "selected_repair_traders_covered": bool(selected_repair_traders),
        "selected_repair_traders": selected_repair_traders,
        "priority_handoff_claim": "selected_repair_priority_is_covered" if selected_repair_traders else "",
        "paired_control_evidence_status": paired_control_evidence_status,
        "pair_evidence_by_selected_trader": pair_evidence_by_selected_trader,
        "out_of_scope_hard_gates": [
            "final_portfolio_return",
            "downstream_position_sizing",
            "team_gate_formal_weight",
            "execution_constraint_loss",
            "formal_selector_registry_change",
        ],
        "does_not_claim": [
            "formal_selector_money_improvement",
            "formal_selector_registry_change_allowed",
            "rl_overall_burden_reduction_done",
        ],
        "headline": (
            "第 1 层只按 selector 职责验收：找票质量、风格分票和修题优先级已由现有读板接住；"
            "paired-control 只判断具体修法是否可 adopt，不否定修题优先级已接住。"
            if ready
            else "第 1 层 selector 职责范围证据未齐：先补 stock_selection_quality、style_fit 或修题优先级读板。"
        ),
    }
    effective_scores_review = (
        rl_step_c_effective_scores_system_review
        if isinstance(rl_step_c_effective_scores_system_review, dict)
        else {}
    )
    bounded_transfer_review = _as_dict(effective_scores_review.get("bounded_transfer_review"))
    behavior_delta_scope = _as_dict(bounded_transfer_review.get("behavior_delta_scope"))
    effective_scores_ready_for_review = bool(
        str(effective_scores_review.get("field") or "") == "effective_scores"
        and str(effective_scores_review.get("apply_path") or "") == "bounded_responsibility_transfer"
        and str(effective_scores_review.get("apply_path_status") or "") == "ready_for_bounded_transfer_review"
        and bool(bounded_transfer_review)
    )
    manual_review_item_id = (
        rl_step_c_bounded_transfer_item_id(effective_scores_review)
        if effective_scores_ready_for_review
        else ""
    )
    ack_payload = manual_review_ack if isinstance(manual_review_ack, dict) else {}
    ack_entries = _as_dict(ack_payload.get("ack"))
    ack_entry = _as_dict(ack_entries.get(manual_review_item_id)) if manual_review_item_id else {}
    manual_review_acknowledged = bool(
        manual_review_item_id
        and isinstance(ack_entries, dict)
        and manual_review_item_id in ack_entries
    )
    manual_review_status = (
        "closed_not_deletion"
        if manual_review_acknowledged
        else "pending_manual_review"
        if effective_scores_ready_for_review
        else "missing_review_card"
    )
    manual_review_closure_readout = {
        "status": manual_review_status,
        "manual_review_item_id": manual_review_item_id,
        "ack_state_source": "runtime_data/manual_review_ack.json",
        "acknowledged": bool(manual_review_acknowledged),
        "ack_at": str(ack_entry.get("ack_at") or ""),
        "ack_note_present": bool(str(ack_entry.get("note") or "").strip()),
        "required_ack_meaning": str(
            _as_dict(bounded_transfer_review.get("manual_review_closure_contract")).get("ack_meaning")
            or "effective_scores_bounded_transfer_review_closed_not_deletion"
        ),
        "closes_only": [
            "manual_review_pending_item",
            "strength_explanation_supplier_review_notice",
        ],
        "does_not_unlock": [
            "delete_effective_scores_runtime_input",
            "change_orders_or_positions",
            "change_reward_observation_action_space_or_rl_training_label",
            "enable_formal_rl_mainline_change",
        ],
        "next_allowed_work_after_ack": (
            "ranked_symbols_readonly_precondition_recheck_only"
            if manual_review_acknowledged
            else "manual_review_strength_explanation_supplier_only"
            if effective_scores_ready_for_review
            else "build_or_refresh_effective_scores_bounded_transfer_review"
        ),
        "formal_deletion_allowed_after_ack": False,
        "formal_behavior_apply_allowed_after_ack": False,
        "headline": (
            "effective_scores 人工评审 ack 已闭环：只关闭强弱解释供货方提醒，不允许删除字段或改变正式行为。"
            if manual_review_acknowledged
            else "effective_scores 人工评审待确认：ack 后也只关闭提醒，不允许删除字段或改变正式行为。"
            if effective_scores_ready_for_review
            else "effective_scores 人工评审卡缺失：先刷新有界职责迁移复核卡。"
        ),
    }
    strength_explanation_supplier_review = {
        "scope": "layer_1_selector_strength_explanation_supplier_readonly",
        "status": (
            "manual_review_closed_not_deletion"
            if manual_review_acknowledged
            else "ready_for_manual_review_not_deletion"
            if effective_scores_ready_for_review
            else "missing_effective_scores_bounded_transfer_review"
        ),
        "source_field": "effective_scores",
        "source_of_truth": str(
            bounded_transfer_review.get("source_of_truth")
            or "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
        ),
        "owner_module": str(bounded_transfer_review.get("owner_module") or ""),
        "replacement_source": str(bounded_transfer_review.get("replacement_source") or ""),
        "replacement_policy": str(bounded_transfer_review.get("replacement_policy") or ""),
        "allowed_changes": [
            str(item)
            for item in _as_list(behavior_delta_scope.get("allowed_changes"))
            if str(item).strip()
        ],
        "forbidden_changes": [
            str(item)
            for item in _as_list(behavior_delta_scope.get("forbidden_changes"))
            if str(item).strip()
        ],
        "ready_for_formal_deletion": bool(effective_scores_review.get("ready_for_formal_deletion")),
        "formal_behavior_apply_allowed": bool(effective_scores_review.get("formal_behavior_apply_allowed")),
        "manual_review_required": bool(bounded_transfer_review.get("manual_review_required")),
        "manual_review_item_id": manual_review_item_id,
        "manual_review_acknowledged": bool(manual_review_acknowledged),
        "manual_review_status": manual_review_status,
        "manual_review_closure_readout": manual_review_closure_readout,
        "ack_meaning": str(
            _as_dict(bounded_transfer_review.get("manual_review_closure_contract")).get("ack_meaning")
            or ""
        ),
        "does_not_claim": [
            "effective_scores_formal_deletion_allowed",
            "orders_or_positions_change_allowed",
            "rl_reward_observation_action_space_change_allowed",
            "formal_selector_registry_change_allowed",
            "rl_mainline_released",
        ],
        "next_required_action": (
            "ranked_symbols_readonly_precondition_recheck_only"
            if manual_review_acknowledged
            else "manual_review_strength_explanation_supplier_only"
            if effective_scores_ready_for_review
            else "build_or_refresh_effective_scores_bounded_transfer_review"
        ),
        "headline": (
            "第 1 层强弱解释供货候选已完成人工已读闭环：ack 只表示 effective_scores 强弱解释供货方评审已读，不允许删除 effective_scores 或改变正式行为。"
            if manual_review_acknowledged
            else "第 1 层强弱解释供货候选已可人工评审：rank_based_effective_score_v1 只允许接住 confidence/raw_strength/effective_selection_score 解释层，不允许删除 effective_scores 或改变正式行为。"
            if effective_scores_ready_for_review
            else "第 1 层强弱解释供货候选未齐：先刷新 effective_scores 的有界职责迁移复核卡。"
        ),
    }
    return {
        "responsibility_layer": "layer_1_selector_upstream_candidate_quality",
        "status": "ready_for_selector_repair_plan_readonly" if ready else "in_progress",
        "apply_path": "bounded_responsibility_transfer",
        "capability_scope": "selector_candidate_quality_style_fit_repair_priority",
        "responsibility_scope_validation": responsibility_scope_validation,
        "strength_explanation_supplier_review": strength_explanation_supplier_review,
        "script_added": False,
        "new_latest_or_history_added": False,
        "existing_evidence_sufficient_for_next_step": ready,
        "formal_selector_model_change_allowed": False,
        "formal_selector_registry_change_allowed": False,
        "formal_selector_money_claim_allowed": False,
        "source_of_truth": [
            "runtime_data/stock_selection_quality_last.json",
            f"runtime_data/{STYLE_FIT_OUT_LAST_RELATIVE_PATH.as_posix()}",
            "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::quality_section.upstream_selection_repair_priority",
            "runtime_data/stock_selector_factor_matrix.json::experiment_records",
            "formal_evidence_summary.responsibility_layer_1_completion",
        ],
        "selected_repair_traders": selected_repair_traders,
        "top_weaknesses": top_weaknesses,
        "selector_repair_pair_review_status": pair_review_status,
        "tested_selector_repair_pair_reviews": pair_reviews,
        "rejected_selector_repair_hypotheses": negative_pair_reviews,
        "selector_repair_next_hypotheses": next_hypotheses,
        "selector_repair_production_candidates": production_candidates,
        "style_fit_mismatch_traders": mismatch_traders,
        "quality_run_id": str(quality.get("quality_run_id") or ""),
        "feature_set_version": str(quality.get("feature_set_version") or ""),
        "label_family_version": str(quality.get("label_family_version") or ""),
        "training_profile_id": str(quality.get("training_profile_id") or ""),
        "style_fit_source_mode": str(style_fit.get("style_fit_source_mode") or ""),
        "style_fit_shadow_loaded_trader_count": int(style_fit.get("style_fit_shadow_loaded_trader_count") or 0),
        "recommended_next_action": recommended_next_action,
        "rl_responsibility_transfer_progress": [
            "selector_owns_candidate_quality_review",
            "style_fit_owns_trader_style_matching_review",
            "upstream_repair_priority_owns_next_trader_repair_order",
        ],
        "behavior_delta_scope": (
            "readonly_selector_capability_handoff_plan_only;"
            "no_selector_training_registry_or_formal_trading_change"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "script_added=false",
            "new_latest_or_history_added=false",
            "formal_selector_model_change_allowed=false",
            "formal_selector_registry_change_allowed=false",
            "formal_selector_money_claim_allowed=false",
            "no_order_change",
            "no_target_position_change",
            "no_rl_reward_observation_serving_feedback",
        ],
        "rollback_plan": "ignore_responsibility_layer_1_capability_handoff_keep_existing_layer_1_completion_card",
        "system_evidence_status": "ready_for_readonly_selector_repair_plan" if ready else "missing_layer_1_capability_evidence",
        "blockers": blockers,
        "headline": (
            "第 1 层能力交接可继续推进：现有读板足够指出优先修题 trader，下一步用既有 selector 修题链做配对验证；当前不新增脚本、不改正式 registry。"
            if ready
            else "第 1 层能力交接暂不能推进：先补齐 selector 质量、监督式 style_fit 或上游修题优先级证据。"
        ),
    }


def build_responsibility_layer_2_completion_summary(
    *,
    style_fit_shadow_report: Mapping[str, object] | None,
    held_action_score_report: Mapping[str, object] | None,
    held_action_formal_candidate_evidence: Mapping[str, object] | None,
    held_action_same_direction_assist_gate: Mapping[str, object] | None,
    held_action_same_direction_assist_apply_request: Mapping[str, object] | None,
) -> JsonDict:
    style_fit = style_fit_shadow_report if isinstance(style_fit_shadow_report, dict) else {}
    held_shadow = held_action_score_report if isinstance(held_action_score_report, dict) else {}
    held_candidate = (
        held_action_formal_candidate_evidence
        if isinstance(held_action_formal_candidate_evidence, dict)
        else {}
    )
    h2_gate = (
        held_action_same_direction_assist_gate
        if isinstance(held_action_same_direction_assist_gate, dict)
        else {}
    )
    h2_request = (
        held_action_same_direction_assist_apply_request
        if isinstance(held_action_same_direction_assist_apply_request, dict)
        else {}
    )

    style_fit_ready = bool(style_fit)
    held_shadow_ready = bool(held_shadow) and not bool(held_shadow.get("formal_use_allowed")) and str(held_shadow.get("evidence_mode") or "") in {
        "diagnostic",
        "formal_candidate",
        "shadow",
        "supervised_shadow",
    }
    held_formal_candidate_ready = bool(held_candidate) and str(held_candidate.get("evidence_mode") or "") in {
        "formal_candidate",
        "supervised_formal_candidate",
    }
    h2_readboard_ready = bool(h2_gate) and bool(h2_request) and str(h2_request.get("next_stage") or "") == "h2_same_direction_assist"
    h3_frozen = True
    blockers: list[str] = []
    if not style_fit_ready:
        blockers.append("style_fit_readboard_missing")
    if not held_shadow_ready:
        blockers.append("held_action_score_shadow_missing")
    if not held_formal_candidate_ready:
        blockers.append("held_action_formal_candidate_missing")
    if not h2_readboard_ready:
        blockers.append("h2_same_direction_assist_readboard_missing")
    status = "complete_h0_to_h2_readonly_assist_h3_frozen" if not blockers and h3_frozen else "in_progress"
    h2_auto_apply_enabled = bool(h2_request.get("auto_apply_enabled"))
    h2_request_status = str(h2_request.get("request_status") or "")
    formal_traders = ["stable", "trend", "opportunistic", "explorer"]
    h2_candidate_by_trader = (
        _as_dict(held_candidate.get("h2_candidate_by_trader"))
    )
    h2_readiness_by_trader = (
        _as_dict(held_candidate.get("same_direction_assist_readiness_by_trader"))
    )
    h2_candidate_traders: list[str] = []
    h2_missing_traders: list[str] = []
    h2_trader_rows: dict[str, JsonDict] = {}
    for trader in formal_traders:
        readiness = _as_dict(h2_readiness_by_trader.get(trader))
        stage = str(readiness.get("same_direction_assist_stage") or "")
        candidate = bool(h2_candidate_by_trader.get(trader)) or stage == "h2_candidate"
        if candidate:
            h2_candidate_traders.append(trader)
        else:
            h2_missing_traders.append(trader)
        h2_trader_rows[trader] = {
            "h2_candidate": candidate,
            "same_direction_assist_stage": stage,
            "used_for_behavior": False,
            "behavior_scope": "h2_auxiliary_evidence_only_no_order_or_target_delta",
        }
    h2_trader_coverage_summary = {
        "status": "all_formal_traders_have_h2_candidate_trace" if not h2_missing_traders else "partial_h2_candidate_trace",
        "formal_traders": formal_traders,
        "candidate_traders": h2_candidate_traders,
        "missing_candidate_traders": h2_missing_traders,
        "candidate_trader_count": len(h2_candidate_traders),
        "formal_trader_count": len(formal_traders),
        "by_trader": h2_trader_rows,
        "must_not_read_as": [
            "h2_owns_held_main_decision",
            "h2_can_override_h3_or_rl_mainline",
            "h2_can_change_orders_positions_or_target_position",
        ],
    }
    h2_same_direction_assist_effect_summary = {
        "status": "assist_path_visible_no_capital_behavior_delta",
        "assist_owner": "held_action_same_direction_assist",
        "assisted_owner": "h3_independent_override_or_existing_held_mainline",
        "used_for_behavior": False,
        "can_change_target_position": False,
        "can_change_orders_or_positions": False,
        "h2_gate_status": str(h2_gate.get("status") or ""),
        "h2_request_status": h2_request_status,
        "h2_blocking_reason": str(h2_request.get("blocking_reason") or h2_gate.get("reason") or ""),
        "human_read": (
            "H2 只说明正式 held 动作是否有同方向证据支持；"
            "真正接走 held 主裁决的是 H3，不是 H2。"
        ),
    }
    rl_io_migration_audit = {
        "status": "field_level_review_ready_h2_assist_only_h3_frozen",
        "scope": "layer_2_style_fit_held_action_score",
        "rule": "h2_same_direction_assist_does_not_replace_rl_held_main_decision",
        "transferred_responsibilities": [
            "style_fit_reference",
            "held_action_score_readonly_explanation",
            "h2_same_direction_assist_when_formal_mainline_already_has_same_direction_held_action",
        ],
        "h2_assist_evidence_fields": [
            {
                "field": "held_action_same_direction_assist",
                "current_decision": "keep_as_formal_assist_evidence_only",
                "reason": "h2_can_explain_or_confirm_same_direction_held_action_but_must_not_override_mainline",
            },
            {
                "field": "held_action_score",
                "current_decision": "keep_as_shadow_or_formal_candidate_score_evidence",
                "reason": "score_supports_h2_assist_readout_not_h3_independent_override",
            },
            {
                "field": "held_reasoning_snapshot",
                "current_decision": "keep_as_explanation_and_audit_trace",
                "reason": "downstream_review_needs_why_held_keep_reduce_exit_add_was_seen",
            },
        ],
        "rl_outputs_to_keep_for_held_mainline": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "current_decision": "keep_as_local_learning_intent_held_candidate",
                "reason": "h2_assist_does_not_own_base_held_target_or_exit_reduce_add_size",
            },
            {
                "field": "local_urgency_before_rebalance_scheduler",
                "current_decision": "keep_as_local_learning_intent_execution_urgency",
                "reason": "h2_assist_does_not_set_execution_urgency",
            },
            {
                "field": "action_hint",
                "current_decision": "keep_as_stable_signal_action_contract",
                "reason": "formal_consumers_still_depend_on_rl_mainline_action_shape",
            },
            {
                "field": "seat_action_mode",
                "current_decision": "keep_as_adapter_or_downstream_action_mode",
                "reason": "h2_may_read_held_mode_but_must_not_become_owner_of_held_main_decision",
            },
            {
                "field": "held_keep/held_reduce/held_exit/held_add",
                "current_decision": "compat_keep_after_h3_owner_handoff",
                "reason": "h2_same_direction_assist_does_not_own_held_main_decision;h3_owner_handoff_or_guarded_apply_owns_the_migration_path",
            },
        ],
        "currently_forbidden_changes": [
            "change_target_position",
            "change_orders",
            "change_positions",
            "change_formal_holding_decision",
            "enable_h3_independent_override",
            "change_team_gate_formal_weight",
            "feedback_held_action_score_to_rl_label",
            "change_reward_observation_action_space_serving_default_inputs_or_training_label",
        ],
        "h3_frozen_fields_or_behaviors": [
            "formal_holding_decision_override",
            "h3_independent_override",
            "team_gate_formal_weight",
            "rl_mainline_feedback",
        ],
        "held_mainline_io_boundary_review": {
            "status": "h2_assist_only_rl_held_mainline_outputs_retained",
            "h2_evidence_only_fields": [
                "held_action_same_direction_assist",
                "held_action_score",
                "held_reasoning_snapshot",
            ],
            "rl_mainline_outputs_retained_now": [
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
                "action_hint",
                "seat_action_mode",
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "future_h3_handoff_fields": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "future_h3_handoff_requires": [
                "formal_held_main_decision_owner_contract",
                "four_trader_shared_schema_and_consumers",
                "allowed_behavior_delta_scope_for_action_hint_seat_action_mode_target_position",
                "rl_inputs_outputs_removed_or_retained_written_before_apply",
                "no_reward_observation_action_space_serving_or_training_label_feedback",
            ],
            "field_rename_or_stop_output_allowed_now": False,
            "h3_handoff_relation": {
                "status": "h3_is_separate_held_main_decision_owner_path",
                "h2_role": "same_direction_assist_only",
                "h3_role": "held_main_decision_owner_handoff_and_guarded_apply",
                "why_keep_h2_auxiliary": (
                    "H2 用来解释和约束同方向 held 证据，避免把所有解释压力继续压回 RL；"
                    "它不替代 H3，也不直接改真钱订单。"
                ),
            },
            "must_not_read_as": [
                "h2_same_direction_assist_owns_held_main_decision",
                "held_action_score_can_replace_rl_action_hint",
                "held_keep_reduce_exit_add_can_be_removed_from_rl_outputs_now",
            ],
        },
        "next_allowed_action": "audit_consumers_before_downgrading_any_rl_held_input_or_output",
        "must_not_read_as": [
            "h2_assist_replaces_rl_held_mainline",
            "held_action_score_can_change_target_position",
            "h3_frozen_blocks_h2_same_direction_assist",
            "rl_held_outputs_can_be_deleted_now",
        ],
    }
    return {
        "responsibility_layer": "layer_2_style_fit_held_action_score",
        "owner_modules": [
            "style_fit",
            "zservices/preflight/held_action_score_report_service.py",
            "zservices/preflight/held_action_formal_candidate_evidence_service.py",
            "zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py",
        ],
        "completion_scope": "current_phase_h0_to_h2_readonly_or_same_direction_assist",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "style_fit_ready": style_fit_ready,
        "held_shadow_ready": held_shadow_ready,
        "held_formal_candidate_ready": held_formal_candidate_ready,
        "h2_readboard_ready": h2_readboard_ready,
        "h2_auto_apply_enabled": h2_auto_apply_enabled,
        "h2_request_status": h2_request_status,
        "h2_gate_status": str(h2_gate.get("status") or ""),
        "h2_blocking_reason": str(h2_request.get("blocking_reason") or h2_gate.get("reason") or ""),
        "h2_trader_coverage_summary": h2_trader_coverage_summary,
        "h2_same_direction_assist_effect_summary": h2_same_direction_assist_effect_summary,
        "h3_main_decision_path": {
            "status": "separate_h3_owner_or_guarded_apply_path",
            "h2_dependency": "h2_can_supply_auxiliary_same_direction_evidence_but_is_not_required_to_be_main_owner",
            "recommended_focus": "keep_h2_auxiliary_then_verify_h3_all_held_signals_guarded_apply",
        },
        "h3_independent_override_allowed": False,
        "h3_freeze_reason": "legacy_layer2_status_kept_for_compat;h3_release_state_is_reported_by_held_action_h3_stage_completion_and_h3_behavior_delta_release_candidate_review",
        "rl_io_migration_audit": rl_io_migration_audit,
        "behavior_delta_scope": (
            "style_fit_small_weight_sorting_and_held_same_direction_assist_only;"
            "no_target_position_or_order_override"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_holding_decision_override=false",
            "no_order_change",
            "no_target_position_change",
            "no_rl_training_label_feedback",
        ],
        "rollback_plan": "disable_h2_same_direction_assist_keep_h0_h1_readonly_evidence",
        "system_evidence_status": "not_blocking_readonly_completion"
        if status.startswith("complete_")
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "headline": (
            "第 2 层当前阶段已完成：style_fit 与 held_action_score 已形成 H0-H2 只读/同方向辅助闭环，H3 主裁决状态由独立 H3 摘要承接。"
            if status.startswith("complete_")
            else "第 2 层当前阶段尚未完成：先补齐 style_fit、held shadow、formal_candidate 与 H2 读板。"
        ),
    }


def build_responsibility_layer_3_completion_summary(
    *,
    position_sizing_posterior: Mapping[str, object] | None,
) -> JsonDict:
    posterior: Mapping[str, object] = position_sizing_posterior if isinstance(position_sizing_posterior, dict) else {}
    if posterior and "trader_credibility_summary" not in posterior:
        posterior = _build_position_sizing_posterior_compact(posterior) or {}
    trader_credibility = _as_dict(posterior.get("trader_credibility_summary"))
    regime_credibility = _as_dict(posterior.get("regime_conditional_credibility"))
    rebalance_thresholds = _as_dict(posterior.get("rebalance_evidence_thresholds"))

    windows_used = _json_int_or_raise(posterior.get("windows_used"))
    traders_ready_count = _json_int_or_raise(posterior.get("traders_ready_count"))
    trader_credibility_status = str(trader_credibility.get("status") or "")
    regime_status = str(regime_credibility.get("status") or "")
    rebalance_status = str(rebalance_thresholds.get("status") or "")
    ready_for_governed_enforce = bool(posterior.get("ready_for_governed_enforce"))
    enforce_reason = str(posterior.get("reason") or "")

    blockers: list[str] = []
    if not posterior:
        blockers.append("position_sizing_posterior_missing")
    if windows_used <= 0:
        blockers.append("posterior_windows_missing")
    if traders_ready_count <= 0:
        blockers.append("posterior_trader_ready_missing")
    if trader_credibility_status != "ready":
        blockers.append("trader_credibility_summary_not_ready")
    if rebalance_status != "readonly_diagnostic":
        blockers.append("rebalance_evidence_thresholds_not_readonly")

    soft_warnings: list[str] = []
    if regime_status and regime_status != "ready":
        soft_warnings.append(f"regime_conditional_credibility_status={regime_status}")
    elif not regime_status:
        soft_warnings.append("regime_conditional_credibility_missing")

    posterior_step_c_review_ready = not blockers
    status = (
        "complete_readonly_posterior_confidence_strict_enforce_split"
        if posterior_step_c_review_ready
        else "in_progress"
    )
    rl_io_migration_audit = {
        "status": "field_level_review_required_after_responsibility_handoff",
        "scope": "layer_3_posterior_position_confidence",
        "rule": "responsibility_handoff_does_not_imply_immediate_field_deletion",
        "transferred_responsibilities": [
            "trader_credibility_summary",
            "position_confidence",
            "posterior_scale",
            "rebalance_evidence_thresholds",
        ],
        "rl_inputs_to_review_before_next_reduction": [
            {
                "field": "effective_scores",
                "current_decision": "keep_until_step_c_formal_deletion_ready",
                "reason": "still_used_by_strength_explanation_and_step_c_boundary;rank_based_supplier_landed_not_deletion",
            },
            {
                "field": "ranked_symbols",
                "current_decision": "keep_blocked_readonly_shadow_only",
                "reason": "candidate_order_input_still_has_formal_consumers_and_contract_block",
            },
            {
                "field": "selection_scores_raw",
                "current_decision": "runtime_input_removed_signal_trace_preserved",
                "reason": "zero_behavior_cleanup_landed_but_signal_audit_trace_still_kept",
            },
        ],
        "rl_outputs_to_review_before_next_reduction": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "current_decision": "keep_as_rl_local_intent",
                "reason": "position_sizing_needs_base_local_intent_before_posterior_scaling",
            },
            {
                "field": "target_position",
                "current_decision": "keep_stable_signal_output_for_now",
                "reason": "formal_order_and_position_consumers_still_depend_on_stable_signal_shape",
            },
            {
                "field": "posterior_scale",
                "current_decision": "owned_by_position_sizing_not_rl_output",
                "reason": "layer_3_output_may_change_position_sizing_but_must_not_feed_back_to_rl_training",
            },
            {
                "field": "posterior_shrink",
                "current_decision": "owned_by_position_sizing_not_rl_output",
                "reason": "layer_3_output_may_change_position_sizing_but_must_not_feed_back_to_rl_training",
            },
            {
                "field": "capital_scale_hint",
                "current_decision": "forbid_feedback_to_rl",
                "reason": "final_capital_scale_hint_is_downstream_decision_not_rl_learning_target",
            },
        ],
        "posterior_feedback_guard_review": {
            "status": "posterior_outputs_downstream_only_no_rl_runtime_input_reduction",
            "already_handed_off": [
                "trader_credibility_summary",
                "position_confidence",
                "posterior_scale",
                "rebalance_evidence_thresholds",
            ],
            "downstream_only_fields": [
                "posterior_scale",
                "posterior_shrink",
                "capital_scale_hint",
            ],
            "rl_inputs_removed_by_layer_3": [],
            "rl_inputs_retained_after_review": [
                "effective_scores",
                "ranked_symbols",
                "portfolio_context.seat_state_snapshot",
            ],
            "forbidden_feedback_to_rl": [
                "posterior_scale",
                "posterior_shrink",
                "capital_scale_hint",
                "ready_for_governed_enforce",
            ],
            "candidate_inputs_for_removal": [],
            "formal_behavior_change_allowed": False,
            "must_not_read_as": [
                "posterior_handoff_allows_rl_serving_input_deletion",
                "posterior_scale_can_become_rl_observation_or_training_label",
                "capital_scale_hint_can_feedback_to_rl",
            ],
        },
        "next_allowed_action": "audit_consumers_before_deleting_or_stopping_any_rl_input_output",
        "must_not_read_as": [
            "all_related_rl_inputs_can_be_removed",
            "all_related_rl_outputs_can_be_removed",
            "posterior_outputs_can_feedback_to_rl",
        ],
    }
    return {
        "responsibility_layer": "layer_3_posterior_position_confidence",
        "owner_modules": [
            "zservices/trading/score_return_calibration_service.py",
            "zservices/trading/position_sizing_posterior_service.py",
            "zservices/trading/position_sizing_mode_policy_service.py",
        ],
        "completion_scope": "current_phase_readonly_posterior_confidence_and_strict_enforce_split",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "posterior_step_c_review_ready": posterior_step_c_review_ready,
        "formal_position_sizing_enforce_allowed": ready_for_governed_enforce,
        "ready_for_governed_enforce": ready_for_governed_enforce,
        "enforce_reason": enforce_reason,
        "windows_used": windows_used,
        "traders_ready_count": traders_ready_count,
        "trader_credibility_status": trader_credibility_status,
        "regime_conditional_credibility_status": regime_status,
        "rebalance_evidence_thresholds_status": rebalance_status,
        "rl_io_migration_audit": rl_io_migration_audit,
        "behavior_delta_scope": (
            "readonly_trader_credibility_regime_credibility_rebalance_thresholds_only;"
            "formal_position_sizing_enforce_stays_strict"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_position_size_override=false",
            "no_order_change",
            "no_target_position_change",
            "no_team_gate_formal_weight_change",
            "no_rl_training_label_feedback",
            "ready_for_governed_enforce_remains_strict",
        ],
        "rollback_plan": "ignore_responsibility_layer_3_completion_card_keep_position_sizing_posterior_latest",
        "system_evidence_status": "not_blocking_readonly_completion"
        if posterior_step_c_review_ready
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "soft_warnings": soft_warnings,
        "headline": (
            "第 3 层当前阶段已完成：posterior 已承担 trader 可信度、regime 条件可信度和调仓阈值解释的只读职责；正式仓位 enforce 仍按 ready_for_governed_enforce 严格放行。"
            if posterior_step_c_review_ready
            else "第 3 层当前阶段尚未完成：先补齐 posterior 样本、trader 可信度摘要与只读调仓阈值。"
        ),
    }


def build_responsibility_layer_4_completion_summary(
    *,
    team_gate_context: Mapping[str, object] | None,
) -> JsonDict:
    team_gate = team_gate_context if isinstance(team_gate_context, dict) else {}
    policy_status = str(team_gate.get("policy_status") or "")
    seat_budget_status = str(team_gate.get("seat_budget_status") or "")
    seat_apply_mode = str(team_gate.get("seat_apply_mode_effective") or "")
    performance_evidence_status = str(team_gate.get("performance_evidence_status") or "")
    risk_hard_limits_status = str(team_gate.get("risk_hard_limits_status") or "")
    risk_hard_limits_permission_mode = str(team_gate.get("risk_hard_limits_permission_mode") or "")
    risk_hard_limits_global_risk_blocked = bool(team_gate.get("risk_hard_limits_global_risk_blocked"))
    risk_hard_limits_allow_new_buy = team_gate.get("risk_hard_limits_allow_new_buy")
    risk_hard_limits_readable = bool(team_gate.get("risk_hard_limits_readable"))
    policy_quality_status = str(team_gate.get("policy_quality_status") or "")
    policy_quality_source_type = str(team_gate.get("policy_quality_source_type") or "")
    policy_quality_window_end_latest = str(team_gate.get("policy_quality_window_end_latest") or "")
    policy_quality_window_count = int(team_gate.get("policy_quality_window_count") or 0)
    policy_quality_sample_count_total = int(team_gate.get("policy_quality_sample_count_total") or 0)
    policy_quality_sample_count_by_environment = _as_dict(
        team_gate.get("policy_quality_sample_count_by_environment")
    )
    policy_quality_sample_count_by_trader = _as_dict(team_gate.get("policy_quality_sample_count_by_trader"))
    policy_quality_min_sample_count_by_trader = int(
        team_gate.get("policy_quality_min_sample_count_by_trader") or 0
    )
    policy_quality_all_expected_traders_have_samples = bool(
        team_gate.get("policy_quality_all_expected_traders_have_samples")
    )
    policy_quality_producer_contract = str(team_gate.get("policy_quality_producer_contract") or "")
    policy_environment_count = int(team_gate.get("policy_environment_count") or 0)
    seat_count = int(team_gate.get("seat_count") or 0)
    active_seat_count = int(team_gate.get("active_seat_count") or 0)
    limited_seat_count = int(team_gate.get("limited_seat_count") or 0)
    frozen_seat_count = int(team_gate.get("frozen_seat_count") or 0)
    policy_trader_types = [
        str(item or "") for item in _as_list(team_gate.get("policy_trader_types")) if str(item or "")
    ]

    blockers: list[str] = []
    if not team_gate:
        blockers.append("team_gate_context_missing")
    if policy_status != "ok":
        blockers.append("market_env_trader_weight_policy_not_ok")
    if policy_environment_count <= 0:
        blockers.append("market_env_policy_environment_buckets_missing")
    if seat_budget_status not in {"success", "ok"}:
        blockers.append("team_seat_budget_not_ready")
    if seat_count <= 0:
        blockers.append("team_seat_budget_seats_missing")
    risk_hard_limits_readonly_usable = risk_hard_limits_status in {"ok", "pass", "success", "risk_capped"} or (
        risk_hard_limits_status == "unknown"
        and risk_hard_limits_readable
        and risk_hard_limits_permission_mode in {"normal", "capped_reentry", "capped_reentry_l1", "capped_reentry_l2"}
        and bool(risk_hard_limits_allow_new_buy)
        and not risk_hard_limits_global_risk_blocked
    )
    if risk_hard_limits_status and not risk_hard_limits_readonly_usable:
        blockers.append("risk_hard_limits_not_ok")

    soft_warnings: list[str] = []
    if seat_apply_mode != "preview":
        soft_warnings.append(f"seat_apply_mode_effective={seat_apply_mode or 'missing'}")
    if performance_evidence_status and performance_evidence_status != "ok":
        soft_warnings.append(f"performance_evidence_status={performance_evidence_status}")
    if risk_hard_limits_status == "risk_capped":
        soft_warnings.append("risk_hard_limits_status=risk_capped")
    if risk_hard_limits_status == "unknown" and risk_hard_limits_readonly_usable:
        soft_warnings.append(
            f"risk_hard_limits_status=unknown_permission_mode={risk_hard_limits_permission_mode}"
        )
    if frozen_seat_count > 0:
        soft_warnings.append(f"frozen_seat_count={frozen_seat_count}")
    if len(policy_trader_types) and len(policy_trader_types) < 4:
        soft_warnings.append(f"policy_trader_type_count={len(policy_trader_types)}")

    team_gate_coordination_review_ready = not blockers
    status = (
        "complete_readonly_team_coordination_strict_apply_split"
        if team_gate_coordination_review_ready
        else "in_progress"
    )
    rl_io_migration_audit = {
        "status": "field_level_review_ready_team_gate_downstream_only",
        "scope": "layer_4_team_gate_trader_weight_coordination",
        "rule": "team_gate_handoff_does_not_make_rl_responsible_for_final_team_decision",
        "transferred_responsibilities": [
            "market_env_trader_weight_policy",
            "team_seat_budget_coordination",
            "risk_hard_limits_coordination",
            "performance_evidence_status_readout",
            "team_gate_loss_attribution",
        ],
        "team_gate_downstream_coordination_fields": [
            {
                "field": "market_env_trader_weight_policy",
                "current_decision": "owned_by_team_gate_not_rl",
                "reason": "environment_level_trader_weighting_is_team_coordination_not_single_trader_intent",
            },
            {
                "field": "team_seat_budget",
                "current_decision": "owned_by_seat_budget_or_team_gate_not_rl",
                "reason": "seat_cash_limits_and_freeze_state_are_downstream_execution_constraints",
            },
            {
                "field": "risk_hard_limits",
                "current_decision": "owned_by_risk_or_team_gate_not_rl",
                "reason": "risk_caps_permission_mode_and_global_blocks_must_not_become_rl_training_targets",
            },
            {
                "field": "performance_evidence_status",
                "current_decision": "keep_as_team_gate_release_context_only",
                "reason": "profitability_or_performance_status_can_gate_team_apply_but_must_not_label_rl_actions",
            },
            {
                "field": "team_gate_loss_attribution",
                "current_decision": "keep_as_profit_path_diagnostic_only",
                "reason": "team_gate_loss_points_to_later_money_repair_not_current_rl_io_change",
            },
        ],
        "rl_outputs_to_keep_for_local_trader_intent": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "current_decision": "keep_as_local_learning_intent_before_downstream_sizing",
                "reason": "team_gate_consumes_or_coordinates_intent_but_does_not_own_base_trader_intent",
            },
            {
                "field": "local_urgency_before_rebalance_scheduler",
                "current_decision": "keep_as_local_learning_intent_execution_urgency",
                "reason": "team_gate_may_constrain_execution_but_must_not_relabel_rl_urgency",
            },
            {
                "field": "local_action_intent_before_h3_team_gate_orders",
                "current_decision": "keep_as_local_learning_intent_action_intent",
                "reason": "final_team_fusion_does_not_replace_trader_local_action_reasoning",
            },
            {
                "field": "held_keep/held_reduce/held_exit/held_add",
                "current_decision": "keep_as_rl_local_held_action_family",
                "reason": "team_gate_can_coordinate_exposure_but_not_become_held_main_decision_owner",
            },
        ],
        "currently_forbidden_feedback_to_rl": [
            "formal_team_weight",
            "seat_budget_behavior",
            "risk_hard_limits",
            "final_team_gate_decision",
            "promotion_profitability_gate",
            "team_gate_loss",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "serving_default_inputs",
            "training_label",
        ],
        "currently_forbidden_changes": [
            "unbounded_formal_team_weight_change_without_fresh_policy",
            "change_seat_budget_behavior",
            "change_risk_hard_limits",
            "change_target_position",
            "change_orders",
            "change_positions",
            "feedback_team_gate_result_to_rl_label",
            "make_rl_responsible_for_team_gate_money_loss",
        ],
        "next_allowed_action": "audit_consumers_before_downgrading_rl_team_or_execution_related_inputs_outputs",
        "must_not_read_as": [
            "team_gate_loss_blocks_current_rl_handoff",
            "rl_should_learn_final_team_weight",
            "seat_or_risk_blocks_can_be_rl_training_labels",
            "team_gate_coordination_replaces_rl_local_intent",
            "unbounded_formal_team_weight_change_allowed",
        ],
        "ws4_formal_weight_and_seat_behavior_boundary_review": {
            "status": "completed_guarded_apply_default_no_mode_switch",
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
                "local_intended_target_position_before_position_sizing",
                "local_urgency_before_rebalance_scheduler",
                "local_action_intent_before_h3_team_gate_orders",
            ],
            "protected_trading_surfaces": [
                "orders",
                "positions",
                "target_position",
                "action_hint",
            ],
            "long_window_compare_required_before_unbounded_behavior_release": True,
            "formal_release_confirmation": {
                "status": "guarded_apply_default_released",
                "pre_release_review_status": "default_guarded_apply_active",
                "candidate_release_mode": "formal_single_path_guarded_apply",
                "release_preconditions_status": "default_guarded_apply_no_mode_switch",
                "existing_long_window_evidence_review": {
                    "status": "not_sufficient_for_formal_release",
                    "current_formal_final_summary_attached": False,
                    "temp_research_artifacts_found": True,
                    "temp_research_artifacts_release_basis": False,
                    "latest_formal_profit_path_team_gate_loss_status": "ready_watch_for_money_behavior",
                    "decision": "guarded_apply_default_active_keep_unbounded_scope_frozen",
                },
                "release_decision": "market_env_weight_guarded_apply_default_released",
                "user_confirmation_recorded": True,
                "confirmed_scope": "layer4_team_gate_guarded_apply_default_no_mode_switch",
                "minimum_before_unbounded_release": [
                    "long_window_compare_reviewed_for_unbounded_weight_or_seat_behavior",
                    "bottom_safety_gates_passed_for_orders_positions_and_risk",
                    "seat_budget_and_risk_delta_scope_signed_out_if_requested",
                    "reward_observation_action_space_training_label_unchanged",
                    "manual_backup_restore_available",
                ],
                "allowed_default_release_work": [
                    "monitor_guarded_apply_policy_quality_and_freshness",
                    "review_existing_team_gate_long_window_compare_before_any_unbounded_release",
                    "keep_existing_seat_budget_order_guards",
                    "confirm_reward_observation_action_space_training_label_unchanged",
                ],
                "still_not_allowed": [
                    "unbounded_formal_team_weight_change_without_freshness_sample_clip_gates",
                    "seat_budget_behavior_change",
                    "risk_hard_limits_behavior_change",
                    "orders_or_positions_change",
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
                "advisory_for_responsibility_handoff;hard_only_for_unbounded_formal_team_weight_or_seat_behavior_release"
            ),
            "decision": "team_gate_default_weight_guarded_apply_keep_seat_and_risk_behavior_frozen",
            "next_allowed_action": "ws5_orders_positions_target_position_wider_release_scope_review",
            "must_not_read_as": [
                "unbounded_team_weight_change_without_freshness_sample_clip_gates",
                "seat_budget_behavior_can_change_now",
                "team_gate_loss_should_feedback_to_rl",
                "profit_must_improve_for_layer_4_responsibility_handoff",
            ],
        },
    }
    return {
        "responsibility_layer": "layer_4_team_gate_trader_weight_coordination",
        "owner_modules": [
            "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py",
            "zservices/trading/team_seat_budget_snapshot_service.py",
            "zservices/trading/team_gate_long_window_compare_service.py",
        ],
        "completion_scope": "current_phase_readonly_team_coordination_and_strict_apply_split",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "team_gate_coordination_review_ready": team_gate_coordination_review_ready,
        "formal_team_weight_change_allowed": True,
        "formal_seat_budget_behavior_change_allowed": False,
        "formal_team_gate_behavior_release_status": "default_market_env_weight_guarded_apply",
        "formal_team_gate_behavior_release_decision": (
            "market_env_weight_guarded_apply_default_released"
        ),
        "policy_status": policy_status,
        "policy_quality_status": policy_quality_status,
        "policy_quality_source_type": policy_quality_source_type,
        "policy_quality_window_end_latest": policy_quality_window_end_latest,
        "policy_quality_window_count": policy_quality_window_count,
        "policy_quality_sample_count_total": policy_quality_sample_count_total,
        "policy_quality_sample_count_by_environment": policy_quality_sample_count_by_environment,
        "policy_quality_sample_count_by_trader": policy_quality_sample_count_by_trader,
        "policy_quality_min_sample_count_by_trader": policy_quality_min_sample_count_by_trader,
        "policy_quality_all_expected_traders_have_samples": policy_quality_all_expected_traders_have_samples,
        "policy_quality_producer_contract": policy_quality_producer_contract,
        "policy_environment_count": policy_environment_count,
        "policy_trader_types": policy_trader_types,
        "environment": str(team_gate.get("environment") or ""),
        "risk_level": str(team_gate.get("risk_level") or ""),
        "seat_budget_status": seat_budget_status,
        "seat_apply_mode_effective": seat_apply_mode,
        "seat_count": seat_count,
        "active_seat_count": active_seat_count,
        "limited_seat_count": limited_seat_count,
        "frozen_seat_count": frozen_seat_count,
        "performance_evidence_status": performance_evidence_status,
        "risk_hard_limits_status": risk_hard_limits_status,
        "risk_hard_limits_permission_mode": risk_hard_limits_permission_mode,
        "risk_hard_limits_global_risk_blocked": risk_hard_limits_global_risk_blocked,
        "risk_hard_limits_allow_new_buy": bool(risk_hard_limits_allow_new_buy),
        "risk_hard_limits_readable": risk_hard_limits_readable,
        "rl_io_migration_audit": rl_io_migration_audit,
        "behavior_delta_scope": (
            "default_market_env_weight_policy_guarded_apply;"
            "seat_budget_and_risk_behavior_change_stay_strict"
        ),
        "risk_bounds": [
            "market_env_weight_policy_guarded_apply_no_mode_switch",
            "formal_seat_budget_behavior_change_allowed=false",
            "no_order_change",
            "no_target_position_change",
            "no_unbounded_team_gate_formal_weight_change",
            "no_rl_training_label_feedback",
            "team_gate_long_window_compare_required_before_unbounded_apply",
        ],
        "rollback_plan": "ignore_responsibility_layer_4_completion_card_keep_existing_team_gate_and_seat_budget_outputs",
        "system_evidence_status": "not_blocking_readonly_completion"
        if team_gate_coordination_review_ready
        else "missing_current_phase_evidence",
        "blockers": blockers,
        "soft_warnings": soft_warnings,
        "headline": (
            "第 4 层当前阶段已完成：Team Gate 已有市场环境权重策略、席位预算和风险边界职责；当前默认团队权重走受门禁 apply，席位和风险硬线继续冻结。"
            if team_gate_coordination_review_ready
            else "第 4 层当前阶段尚未完成：先补齐市场环境权重策略、席位预算和风险边界读板。"
        ),
    }


def build_responsibility_layer_5_completion_summary(
    *,
    rl_closure_readiness: Mapping[str, object] | None,
) -> JsonDict:
    closure = rl_closure_readiness if isinstance(rl_closure_readiness, dict) else {}
    closure_status = str(closure.get("status") or "")
    closure_reason = str(closure.get("reason") or "")
    formal_rl_mainline_change_allowed = bool(closure.get("formal_mainline_change_allowed"))
    rl_feedback_policy = str(closure.get("rl_feedback_policy") or "")

    blockers: list[str] = []
    if not closure:
        blockers.append("rl_closure_readiness_missing")
    if not closure_status:
        blockers.append("rl_closure_status_missing")

    boundary_review_ready = not blockers
    status = "complete_rl_retention_boundary_readonly" if boundary_review_ready else "in_progress"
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
    long_term_retained_outputs = [
        *local_learning_intent_outputs,
        "held_keep",
        "held_reduce",
        "held_exit",
        "held_add",
    ]
    retained_rl_output_boundary_review = {
        "status": "current_phase_local_learning_intent_primary_legacy_readout_unsupported",
        "scope": "local_learning_intent_fields_and_held_action_family",
        "must_keep_as_rl_local_intent_now": [
            {
                "field": "local_intended_target_position_before_position_sizing",
                "reason": "learning_intent_successor_primary_position_intent_before_position_sizing",
                "future_downgrade_allowed": False,
            },
            {
                "field": "local_urgency_before_rebalance_scheduler",
                "reason": "learning_intent_successor_primary_local_pacing_before_rebalance_scheduler",
                "future_downgrade_allowed": False,
            },
            {
                "field": "local_action_intent_before_h3_team_gate_orders",
                "reason": "learning_intent_successor_primary_action_intent_before_h3_team_gate_orders",
                "future_downgrade_allowed": False,
            },
        ],
        "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
        "legacy_learning_intent_fallback_policy": "legacy_fields_unsupported_for_formal_readouts_not_rl_behavior_owner",
        "held_action_family_keep_as_rl_mainline_now": [
            "held_keep",
            "held_reduce",
            "held_exit",
            "held_add",
        ],
        "held_action_family_reason": (
            "h2_is_same_direction_assist_only_and_h3_formal_override_is_frozen;"
            "therefore_held_main_action_family_stays_with_rl_or_existing_adapter_mainline"
        ),
        "future_downgrade_only_after": [
            "h3_or_current_behavior_source_has_formal_held_main_decision_contract",
            "allowed_behavior_delta_scope_explicitly_names_held_keep_reduce_exit_add",
            "orders_positions_target_position_and_action_hint_release_is_separately_signed_out",
            "rollback_uses_existing_backup_restore_or_disable_switch",
            "reward_observation_action_space_serving_default_inputs_and_training_label_boundaries_are_preserved_or_explicitly_recontracted",
        ],
        "h3_future_handoff_readiness_policy": {
            "status": "designed_not_applied",
            "minimal_responsibility_handoff_card_fields": {
                "identity": [
                    "owner_module",
                    "handoff_scope",
                    "apply_path",
                    "status",
                ],
                "responsibility_scope": [
                    "covered_actions",
                    "covered_traders",
                    "decision_owner_before",
                    "decision_owner_after_candidate",
                    "not_covered_actions",
                ],
                "contracts_and_consumers": [
                    "schema_version",
                    "latest_path",
                    "history_path",
                    "manifest_or_trace_id",
                    "formal_summary_consumer",
                    "brief_consumer",
                    "review_case_pack_consumer",
                ],
                "behavior_delta_boundary": [
                    "allowed_behavior_delta_fields",
                    "forbidden_behavior_delta_fields",
                    "conflict_case_policy",
                    "orders_positions_target_position_action_hint_scope",
                ],
                "rl_io_boundary": [
                    "rl_inputs_removed_or_retained",
                    "rl_outputs_removed_or_retained",
                    "forbidden_feedback_to_rl",
                    "reward_observation_action_space_training_label_policy",
                ],
                "safety_and_recovery": [
                    "rollback_or_disable_path",
                    "backup_restore_reference",
                    "isolation_compare_required_before_formal_apply",
                    "manual_signout_required_for_capital_behavior",
                ],
                "money_gate_readout": [
                    "advisory_status",
                    "clear_new_damage_check",
                    "must_not_block_responsibility_handoff_without_attributable_damage",
                ],
            },
            "responsibility_gate": [
                "owner_module_and_scope_explicit_for_held_keep_reduce_exit_add",
                "shared_schema_and_consumers_cover_stable_trend_opportunistic_explorer",
                "latest_history_manifest_or_readboard_entry_exists",
                "allowed_and_forbidden_behavior_delta_fields_are_explicit",
                "conflict_cases_are_explained_not_silently_overwritten",
                "rl_feedback_forbidden_for_final_h3_or_team_gate_decisions",
                "rollback_or_disable_path_uses_existing_backup_restore_or_switch",
            ],
            "money_gate_role": (
                "advisory_for_responsibility_handoff;hard_only_for_unbounded_capital_release_or_clear_new_damage"
            ),
            "must_not_require": [
                "each_responsibility_migration_must_be_more_profitable",
                "all_windows_must_improve",
                "single_window_profit_fail_blocks_role_handoff",
                "h3_profitability_score_replaces_responsibility_boundary_review",
            ],
            "hard_stop_only_if": [
                "missing_owner_or_scope",
                "missing_latest_history_manifest_or_consumer_contract",
                "unexplained_order_position_or_target_position_delta_outside_declared_scope",
                "cannot_disable_or_restore_previous_behavior",
                "clear_new_execution_cost_turnover_drawdown_or_loss_damage_attributable_to_h3",
                "rl_reward_observation_action_space_or_training_label_is_changed_without_recontracting",
            ],
            "release_path": "bounded_responsibility_transfer_before_any_capital_behavior_expansion",
            "formal_apply_allowed_now": False,
        },
        "current_degradable_outputs": [],
        "current_degradable_explanation_only": [
            "held_reasoning_snapshot",
            "held_action_same_direction_assist",
        ],
        "held_mainline_io_boundary_review": {
            "status": "rl_retains_held_mainline_until_h3_or_current_behavior_source_formal_handoff",
            "consumer_audit_status": "formal_consumers_found_keep_fields_until_h3_handoff_plan",
            "current_rl_owned_intent_fields": [],
            "current_local_learning_intent_fields_primary": list(local_learning_intent_outputs),
            "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
            "current_rl_owned_held_action_family": [
                "held_keep",
                "held_reduce",
                "held_exit",
                "held_add",
            ],
            "compat_signal_fields_not_final_decision": [
                "target_position",
                "action_hint",
                "seat_action_mode",
            ],
            "already_downgraded_explanation_fields": [
                "held_reasoning_snapshot",
                "held_action_same_direction_assist",
            ],
            "consumer_audit": {
                "status": "completed_minimal_static_audit_keep_fields",
                "field_groups": {
                    "target_position": {
                        "current_role": "stable_signal_field_pre_sizing_or_post_sizing_compat",
                        "formal_consumers": [
                            "trading_plan_generation_service_order_builder",
                            "trading_plan_generation_service_position_sizing",
                            "trading_plan_generation_service_team_signals",
                            "offline_eval_and_plan_contract_tests",
                        ],
                        "current_decision": "keep_field_do_not_rename_or_delete",
                    },
                    "action_hint": {
                        "current_role": "stable_action_contract_for_signal_and_held_training_evidence",
                        "formal_consumers": [
                            "trader_rl_serving_signal_adapter",
                            "held_action_shadow_training_service",
                            "formal_evidence_step_c_stability_checks",
                        ],
                        "current_decision": "keep_field_do_not_reown_to_h2",
                    },
                    "seat_action_mode": {
                        "current_role": "adapter_or_downstream_held_mode_and_seat_budget_context",
                        "formal_consumers": [
                            "held_action_same_direction_assist_attachment",
                            "team_signals_owner_metadata_copy",
                            "team_seat_budget_and_evidence_snapshots",
                            "held_action_shadow_training_service",
                        ],
                        "current_decision": "keep_field_do_not_treat_as_rl_final_capital_decision",
                    },
                    "held_action_family": {
                        "fields": [
                            "held_keep",
                            "held_reduce",
                            "held_exit",
                            "held_add",
                        ],
                        "current_role": "rl_or_existing_adapter_mainline_held_action_family",
                        "formal_consumers": [
                            "held_action_h3_readiness_contract",
                            "project_contracts_and_formal_evidence_summary",
                            "held_add_experiment_and_compare_diagnostics",
                        ],
                        "current_decision": "keep_rl_output_until_h3_or_current_behavior_source_contract_signed_out",
                    },
                },
                "next_before_any_field_change": [
                    "trace_each_formal_consumer_with_plan_level_fixture",
                    "declare_field_keep_rename_or_stop_output_policy",
                    "prove_orders_positions_target_position_action_hint_scope_is_explicit",
                    "manual_capital_behavior_signout_if_behavior_can_change",
                ],
                "formal_behavior_change_allowed": False,
                "field_rename_or_deletion_allowed_now": False,
            },
            "future_degradation_path": (
                "h3_or_current_behavior_source_may_take_held_main_action_family_only_after_contract_consumer_audit_and_capital_behavior_signout"
            ),
            "current_output_stop_or_rename_allowed": False,
            "must_not_read_as": [
                "target_position_is_rl_final_capital_decision",
                "action_hint_or_seat_action_mode_can_be_reowned_by_h2_without_h3_contract",
                "held_action_family_can_stop_rl_output_now",
            ],
        },
        "forbidden_now": [
            "downgrade_local_urgency_before_rebalance_scheduler",
            "downgrade_local_intended_target_position_before_position_sizing",
            "move_held_main_decision_to_h2",
            "enable_h3_formal_override",
            "let_team_gate_or_posterior_become_rl_action_label",
        ],
        "must_not_read_as": [
            "rl_retained_outputs_can_be_deleted",
            "held_main_decision_already_migrated",
            "urgency_can_be_replaced_by_downstream_policy_entry_score",
            "team_gate_final_decision_can_feedback_to_rl",
        ],
    }
    future_degradable_outputs: list[JsonDict] = []
    downgraded_outputs_fields_retained = [
        {
            "field": "selection_scores_raw",
            "current_status": "runtime_input_removed_output_trace_preserved",
            "downgraded_responsibility": "rl_runtime_input_removed",
            "condition": "zero_behavior_cleanup_only",
        },
        {
            "field": "confidence",
            "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
            "downgraded_responsibility": "rank_based_supplier_provides_signal_explanation_confidence",
            "condition": "no_order_position_delta_and_effective_scores_not_deleted",
        },
        {
            "field": "raw_strength",
            "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
            "downgraded_responsibility": "rank_based_supplier_provides_signal_explanation_raw_strength",
            "condition": "no_reward_observation_action_space_serving_change",
        },
        {
            "field": "effective_selection_score",
            "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
            "downgraded_responsibility": "rank_based_supplier_provides_signal_explanation_effective_selection_score",
            "condition": "formal_behavior_apply_allowed_false_until_separate_signout",
        },
    ]
    not_degradable_now_outputs = [
        "effective_scores",
        "ranked_symbols",
        "target_position",
        "action_hint",
        "orders",
        "positions",
        "reward",
        "observation",
        "action_space",
        "serving_default_inputs",
        "training_label",
    ]
    serving_default_inputs_review = {
        "status": "current_phase_input_slimming_audited_no_serving_default_change",
        "already_slimmed_runtime_inputs": [
            {
                "field": "selection_scores_raw",
                "runtime_effect": "removed_before_predict_trader_rl_target_rows",
                "signal_trace": "preserved_as_selection_score_raw",
                "evidence": "rl_serving_summary.zero_behavior_cleaned_input_fields",
            },
            {
                "field": "portfolio_context",
                "runtime_effect": "sanitized_by_rl_portfolio_context_guard",
                "allowed_runtime_keys": ["seat_state_snapshot"],
                "blocked_feedback": [
                    "terminal_order_or_position_like_fields",
                    "team_gate_final_decision",
                    "posterior_final_capital_scale_hint",
                    "policy_entry_final_target_or_scheduled_target_fields",
                    "reward_observation_action_space_training_label_or_serving_default_inputs",
                ],
            },
        ],
        "still_retained_or_frozen_inputs": [
            {
                "field": "effective_scores",
                "reason": "original_strength_input_and_fallback_still_required_after_rank_based_strength_wiring",
                "deletion_allowed": False,
            },
            {
                "field": "ranked_symbols",
                "reason": "readonly_shadow_only_and_not_ready_for_bounded_transfer",
                "deletion_allowed": False,
            },
        ],
        "not_candidates_for_this_review": [
            "reward",
            "observation",
            "action_space",
            "training_label",
        ],
        "ws2_layered_review": {
            "status": "completed_no_serving_mainline_change",
            "scope": "serving_default_inputs_observation_training_label_review_without_reward_or_action_space_change",
            "model_change": False,
            "training_change": False,
            "latest_history_manifest_change": False,
            "producer": "existing_rl_training_and_serving_runtime",
            "formal_consumer": "trading_plan_generation_rl_serving_adapter",
            "runtime_inputs_removed_now": [],
            "runtime_inputs_already_slimmed": [
                "selection_scores_raw",
                "portfolio_context_guarded_to_allowed_runtime_keys",
            ],
            "runtime_inputs_keep_for_compat_or_fallback": [
                "effective_scores",
                "ranked_symbols",
            ],
            "observation_contract_decision": "keep_current_observation_schema_no_feedback_from_downstream_decisions",
            "training_label_decision": "keep_current_training_label_contract_no_team_gate_or_posterior_or_h3_feedback",
            "reward_decision": "not_reviewed_keep_frozen_until_ws6",
            "action_space_decision": "not_reviewed_keep_frozen_until_ws6",
            "failure_recovery": "keep_existing_serving_defaults_and_ignore_this_readout",
            "formal_serving_mainline_change_allowed": False,
            "next_allowed_action": "ws3_h3_held_behavior_delta_protected_field_diff",
            "must_not_read_as": [
                "serving_default_inputs_can_change",
                "observation_schema_can_change",
                "training_label_can_change",
                "reward_or_action_space_can_change",
                "downstream_final_decisions_can_feedback_to_rl",
            ],
        },
        "candidate_inputs_for_removal": [],
        "formal_serving_default_change_allowed": False,
        "orders_positions_or_target_position_change_allowed": False,
        "next_minimal_action": "keep_existing_runtime_guard_and_do_not_expand_serving_input_cleanup_without_field_consumer_audit",
        "must_not_read_as": [
            "serving_default_inputs_can_change",
            "effective_scores_can_be_deleted",
            "ranked_symbols_can_be_deleted_or_migrated",
            "rl_reward_observation_action_space_or_training_label_can_change",
        ],
    }
    remaining_rl_burden_gap_summary = {
        "status": "partial_reduction_landed_mainline_burden_reduction_not_complete",
        "already_handed_off_responsibilities": [
            {
                "layer": "layer_1_selector_upstream_candidate_quality",
                "responsibilities": [
                    "upstream_candidate_quality_review",
                    "trader_style_fit_reference",
                    "upstream_repair_priority_order",
                ],
                "rl_io_effect": "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
            },
            {
                "layer": "layer_2_style_fit_held_action_score",
                "responsibilities": [
                    "style_fit_reference",
                    "held_action_score_readonly_explanation",
                    "h2_same_direction_assist",
                ],
                "rl_io_effect": "h2_assist_evidence_only_rl_held_mainline_outputs_retained",
            },
            {
                "layer": "layer_3_posterior_position_confidence",
                "responsibilities": [
                    "trader_credibility_summary",
                    "position_confidence",
                    "posterior_scale",
                    "rebalance_evidence_thresholds",
                ],
                "rl_io_effect": "posterior_and_sizing_outputs_forbid_feedback_to_rl",
            },
            {
                "layer": "layer_4_team_gate_trader_weight_coordination",
                "responsibilities": [
                    "market_env_trader_weight_policy",
                    "team_seat_budget_coordination",
                    "risk_hard_limits_coordination",
                    "team_gate_loss_attribution",
                ],
                "rl_io_effect": "team_gate_downstream_decisions_forbid_feedback_to_rl",
            },
        ],
        "landed_reductions": [
            "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
            "effective_scores_rank_based_strength_wiring_landed_not_deletion",
            "confidence_raw_strength_effective_selection_score_default_responsibility_downgraded_fields_retained",
        ],
        "future_degradable_candidates": [],
        "downgraded_responsibilities_fields_retained": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "long_term_retained_responsibilities": list(long_term_retained_outputs),
        "frozen_or_not_degradable_now": list(not_degradable_now_outputs),
        "next_minimal_review": (
            "reuse_existing_step_c_field_matrix_and_rl_output_default_responsibility_contract_no_new_readboard"
        ),
        "formal_behavior_change_allowed": False,
        "rl_mainline_burden_reduction_complete": False,
        "must_not_read_as": [
            "rl_mainline_burden_reduction_done",
            "effective_scores_or_ranked_symbols_can_be_deleted",
            "target_position_or_action_hint_can_change",
            "orders_or_positions_can_change",
            "reward_observation_action_space_serving_or_training_label_can_change",
        ],
    }
    strength_explanation_downgrade_review = {
        "status": "default_strength_explanation_responsibility_downgraded_fields_retained",
        "scope": "confidence_raw_strength_effective_selection_score_only",
        "handoff_owner": "effective_scores_rank_based_strength_supplier",
        "already_landed": [
            "rank_based_effective_score_v1_can_supply_confidence",
            "rank_based_effective_score_v1_can_supply_raw_strength",
            "rank_based_effective_score_v1_can_supply_effective_selection_score",
        ],
        "current_decision": (
            "rl_default_strength_explanation_responsibility_downgraded_to_rank_based_supplier;"
            "fields_remain_stable_signal_outputs"
        ),
        "consumer_boundary": {
            "allowed_to_use_rank_based_supplier": [
                "signal_explanation_confidence",
                "signal_explanation_raw_strength",
                "signal_explanation_effective_selection_score",
            ],
            "must_keep_behavior_backing_fields": [
                "team_behavior_confidence",
                "team_behavior_strength",
            ],
            "must_keep_original_field_or_fallback": [
                "effective_scores",
            ],
        },
        "allowed_changes": [
            "confidence",
            "raw_strength",
            "effective_selection_score",
        ],
        "forbidden_changes": [
            "target_position",
            "action_hint",
            "policy_entry_score",
            "signal_strength",
            "seat_action_mode",
            "orders",
            "positions",
            "reward",
            "observation",
            "action_space",
            "serving_default_inputs",
            "training_label",
            "ranked_symbols",
            "effective_scores_deletion",
        ],
        "next_minimal_action": "keep_monitoring_existing_overview_no_new_readboard",
        "formal_behavior_change_allowed": False,
        "field_deletion_allowed": False,
        "must_not_read_as": [
            "effective_scores_can_be_deleted",
            "ranked_symbols_can_be_changed",
            "rl_mainline_burden_reduction_done",
            "orders_or_positions_can_change",
            "money_behavior_release",
        ],
    }
    return {
        "responsibility_layer": "layer_5_rl_retained_local_action_and_held_adjustment",
        "owner_modules": [
            "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py",
            "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py",
            "strategies/ai_traders/trader_runtime_base.py",
            "zservices/training/rl_training_runtime.py",
        ],
        "completion_scope": "current_phase_rl_retention_boundary_readonly_no_mainline_change",
        "status": status,
        "apply_path": "bounded_responsibility_transfer",
        "rl_retention_boundary_review_ready": boundary_review_ready,
        "rl_closure_status": closure_status,
        "rl_closure_reason": closure_reason,
        "formal_rl_mainline_change_allowed": formal_rl_mainline_change_allowed,
        "step_c_review_ready": bool(closure.get("step_c_review_ready")),
        "rl_feedback_policy": rl_feedback_policy,
        "retained_responsibilities": list(long_term_retained_outputs),
        "transferred_or_external_responsibilities": [
            "upstream_candidate_selection",
            "trader_style_fit",
            "posterior_position_confidence",
            "team_gate_trader_weight_coordination",
            "promotion_and_profitability_final_decision",
            "execution_gate_final_decision",
        ],
        "forbidden_feedback_to_rl": [
            "final_upstream_candidate_decision",
            "final_team_gate_decision",
            "final_promotion_evidence_decision",
            "final_profitability_gate_decision",
            "final_capital_scale_hint",
            "final_execution_gate_decision",
            "h3_independent_override_final_decision",
        ],
        "rl_output_default_responsibility_contract": {
            "status": "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion",
            "retained_rl_outputs": list(long_term_retained_outputs),
            "long_term_retained_outputs": list(long_term_retained_outputs),
            "legacy_learning_intent_unsupported_fields": list(legacy_learning_intent_unsupported_fields),
            "retained_rl_output_boundary_review": dict(retained_rl_output_boundary_review),
            "future_degradable_outputs": list(future_degradable_outputs),
            "downgraded_outputs_fields_retained": list(downgraded_outputs_fields_retained),
            "not_degradable_now_outputs": list(not_degradable_now_outputs),
            "serving_default_inputs_review": dict(serving_default_inputs_review),
            "remaining_rl_burden_gap_summary": dict(remaining_rl_burden_gap_summary),
            "strength_explanation_downgrade_review": dict(strength_explanation_downgrade_review),
            "downgrade_policy": (
                "responsibility_can_move_before_field_deletion;formal_behavior_change_requires_separate_signout"
            ),
            "stable_signal_outputs_keep_for_now": [
                "target_position",
                "action_hint",
            ],
            "strength_explanation_outputs_transferred_to_rank_based_supplier": [
                "confidence",
                "raw_strength",
                "effective_selection_score",
            ],
            "downstream_owned_outputs_not_rl_default": [
                "policy_entry_score",
                "seat_action_mode",
                "seat_budget_ok",
                "budget_block_reason",
                "final_target_position",
                "desired_delta_position",
                "scheduled_target_today",
                "orders",
                "positions",
            ],
            "current_allowed_reduction": (
                "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
            ),
            "effective_scores_rank_based_strength_wiring_landed": True,
            "output_reduction_allowed": False,
            "default_responsibility_expansion_allowed": False,
            "next_review_focus": "validate_no_order_position_delta_then_keep_effective_scores_deletion_blocked",
            "must_not_read_as": [
                "rl_output_deletion_done",
                "effective_scores_can_be_deleted",
                "target_position_or_action_hint_can_change",
                "final_decisions_can_feedback_to_rl",
            ],
        },
        "remaining_rl_burden_gap_summary": dict(remaining_rl_burden_gap_summary),
        "strength_explanation_downgrade_review": dict(strength_explanation_downgrade_review),
        "retained_rl_output_boundary_review": dict(retained_rl_output_boundary_review),
        "behavior_delta_scope": (
            "readonly_rl_retention_boundary_only;"
            "no_reward_observation_serving_training_label_or_action_space_change"
        ),
        "risk_bounds": [
            "behavior_changed=false",
            "formal_rl_mainline_change_allowed_follows_rl_closure_readiness",
            "no_reward_change",
            "no_observation_change",
            "no_serving_change",
            "no_training_label_change",
            "no_action_space_change",
            "no_final_decision_feedback_to_rl",
        ],
        "rollback_plan": "ignore_responsibility_layer_5_completion_card_keep_existing_rl_incumbent_basket_serving",
        "system_evidence_status": "not_blocking_readonly_retention_boundary"
        if boundary_review_ready
        else "missing_rl_retention_boundary_evidence",
        "blockers": blockers,
        "headline": (
            "第 5 层当前阶段已完成：RL 保留层边界已写清，RL 继续承担 trader 内局部动作与 held 微调；正式 RL 主线是否允许变更仍只看 rl_closure_readiness。"
            if boundary_review_ready
            else "第 5 层当前阶段尚未完成：先补齐 rl_closure_readiness，避免误删 RL 保留职责。"
        ),
    }


def _build_responsibility_layer_overview_row(row: Mapping[str, object]) -> ResponsibilityLayerOverviewRow:
    status = str(row.get("status") or "missing")
    completed = bool(status.startswith("complete_"))
    return {
        "status": status,
        "apply_path": str(row.get("apply_path") or ""),
        "completed_current_phase": completed,
        "system_evidence_status": str(row.get("system_evidence_status") or ""),
        "blockers": _clean_string_list(row.get("blockers") or []),
        "headline": str(row.get("headline") or ""),
    }


def build_responsibility_layers_completion_overview(
    *,
    responsibility_layer_1_completion: Mapping[str, object] | None,
    responsibility_layer_2_completion: Mapping[str, object] | None,
    responsibility_layer_3_completion: Mapping[str, object] | None,
    responsibility_layer_4_completion: Mapping[str, object] | None,
    responsibility_layer_5_completion: Mapping[str, object] | None,
    held_action_h3_stage_completion: Mapping[str, object] | None,
    rl_step_c_system_reviews: Mapping[str, object] | None = None,
) -> JsonDict:
    layer_rows = {
        "layer_1_selector_upstream_candidate_quality": (
            responsibility_layer_1_completion if isinstance(responsibility_layer_1_completion, dict) else {}
        ),
        "layer_2_style_fit_held_action_score": (
            responsibility_layer_2_completion if isinstance(responsibility_layer_2_completion, dict) else {}
        ),
        "layer_3_posterior_position_confidence": (
            responsibility_layer_3_completion if isinstance(responsibility_layer_3_completion, dict) else {}
        ),
        "layer_4_team_gate_trader_weight_coordination": (
            responsibility_layer_4_completion if isinstance(responsibility_layer_4_completion, dict) else {}
        ),
        "layer_5_rl_retained_local_action_and_held_adjustment": (
            responsibility_layer_5_completion if isinstance(responsibility_layer_5_completion, dict) else {}
        ),
    }
    h3 = held_action_h3_stage_completion if isinstance(held_action_h3_stage_completion, dict) else {}
    by_layer: dict[str, ResponsibilityLayerOverviewRow] = {}
    completed_layers: list[str] = []
    incomplete_layers: list[str] = []
    for layer_key, row in layer_rows.items():
        overview_row = _build_responsibility_layer_overview_row(row)
        completed = bool(overview_row.get("completed_current_phase"))
        if completed:
            completed_layers.append(layer_key)
        else:
            incomplete_layers.append(layer_key)
        by_layer[layer_key] = overview_row

    h3_status = str(h3.get("status") or "missing")
    h3_formal_still_frozen = (
        not bool(h3.get("formal_apply_allowed"))
        and not bool(h3.get("global_h3_enable_allowed"))
        and not bool(h3.get("team_gate_formal_weight_allowed"))
        and not bool(h3.get("rl_mainline_feedback_allowed"))
    )
    h3_frozen = h3_status in {
        "complete_readonly_h3_research_scaffold_formal_override_frozen",
        "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen",
    } and h3_formal_still_frozen
    all_layers_completed = len(completed_layers) == 5
    status = "complete_all_five_layers_current_phase_readonly_overview" if all_layers_completed else "in_progress"
    current_phase_closure_status = (
        "complete_responsibility_handoff_current_phase" if all_layers_completed else "in_progress"
    )
    current_phase_closure_read = (
        "all_five_layers_responsibility_handoff_current_phase_complete_"
        "scoped_capital_behavior_released_rl_mainline_delete_training_frozen"
        if all_layers_completed
        else "not_all_layers_current_phase_complete"
    )
    layer5_row = layer_rows["layer_5_rl_retained_local_action_and_held_adjustment"]
    output_default_contract = (
        layer5_row.get("rl_output_default_responsibility_contract")
        if isinstance(layer5_row.get("rl_output_default_responsibility_contract"), dict)
        else {}
    )
    legacy_learning_intent_unsupported_fields = [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    step_c_field_matrix = _build_step_c_field_matrix_for_overview(_as_dict(rl_step_c_system_reviews))
    return {
        "status": status,
        "current_phase_closure_status": current_phase_closure_status,
        "current_phase_closure_read": current_phase_closure_read,
        "rl_responsibility_migration_current_phase": (
            "complete_responsibility_handoff_current_phase" if all_layers_completed else "in_progress"
        ),
        "current_phase_archive_seal_status": (
            "sealed_current_phase_responsibility_handoff_complete"
            if all_layers_completed
            else "not_sealed"
        ),
        "current_phase_archive_single_read_entry": "responsibility_layers_completion_overview",
        "current_phase_archive_stop_expanding_matrix": bool(all_layers_completed),
        "formal_capital_behavior_release": "scoped_default_fail_safe_released_not_unbounded",
        "rl_mainline_deletion_or_serving_change": "closed_no_additional_delete_or_stop_release",
        "next_workstream": "archive_current_phase_only_open_new_contract_for_unbounded_release_field_delete_or_training_change",
        "handoff_first_burden_reduction_contract": {
            "status": "current_phase_scoped_burden_reduction_complete_not_field_deletion",
            "handoff_required_before_reduction": True,
            "sequence": [
                "non_rl_responsibility_handoff_first",
                "then_reduce_rl_input_output_or_default_responsibility",
                "scoped_money_behavior_uses_existing_fail_safe_evidence",
            ],
            "minimum_landed_reduction": (
                "selection_scores_raw_zero_behavior_runtime_input_cleanup_plus_"
                "effective_scores_rank_based_strength_wiring"
            ),
            "current_allowed_claim": (
                "selection_scores_raw_runtime_input_removed_signal_trace_preserved;"
                "effective_scores_rank_based_strength_wiring_landed_not_deletion;"
                "learning_intent_successor_behavior_source_released;"
                "h3_guarded_all_held_signals_owner_handoff;"
                "team_gate_default_weight_guarded_apply;"
                "position_sizing_default_auto_fail_safe"
            ),
            "scoped_formal_behavior_release_allowed": True,
            "formal_behavior_change_allowed": False,
            "must_not_read_as": [
                "field_deletion_done",
                "rl_overall_burden_reduction_done",
                "unbounded_formal_behavior_change_allowed",
                "money_weakness_blocks_readonly_handoff",
            ],
        },
        "post_handoff_rl_io_review_policy": {
            "status": "required_for_each_layer_after_responsibility_handoff",
            "rule": "each_migrated_responsibility_must_classify_related_rl_inputs_outputs",
            "required_decisions": [
                "keep_for_rl_retained_responsibility",
                "compat_keep_successor_supplied",
                "keep_for_formal_consumer_or_audit_or_rollback",
                "downgrade_to_readonly_trace",
                "remove_from_rl_runtime_input",
                "stop_rl_output_or_rename_intent_vs_final",
                "forbid_feedback_to_rl",
            ],
            "current_layer3_readout": (
                layer_rows["layer_3_posterior_position_confidence"].get("rl_io_migration_audit")
                if isinstance(
                    layer_rows["layer_3_posterior_position_confidence"].get("rl_io_migration_audit"),
                    dict,
                )
                else {}
            ),
            "applies_to_layers": [
                "layer_1_selector_upstream_candidate_quality",
                "layer_2_style_fit_held_action_score",
                "layer_3_posterior_position_confidence",
                "layer_4_team_gate_trader_weight_coordination",
                "layer_5_rl_retained_local_action_and_held_adjustment",
            ],
            "must_not_read_as": [
                "responsibility_handoff_means_delete_field_immediately",
                "unchanged_field_means_responsibility_not_migrated",
                "downstream_final_decision_can_feedback_to_rl",
            ],
        },
        "rl_output_default_responsibility_contract": dict(output_default_contract)
        if output_default_contract
        else {
            "status": "missing_layer_5_output_default_contract",
            "output_reduction_allowed": False,
            "default_responsibility_expansion_allowed": False,
            "must_not_read_as": [
                "rl_output_reduction_done",
                "target_position_or_action_hint_can_change",
                "final_decisions_can_feedback_to_rl",
            ],
        },
        "target_position_semantic_contract": {
            "status": "stable_signal_field_not_rl_final_decision",
            "field": "target_position",
            "signal_semantic_field": "target_position_semantic",
            "signal_role_field": "target_position_role",
            "expected_signal_role": "compat_signal_field_pre_sizing_not_final_capital_decision",
            "human_read": (
                "target_position 是正式 signal 的稳定仓位字段，可能承载 RL 原始意图和下游 sizing 调整后的结果；"
                "不得把它简单读成 RL 最终仓位裁决。"
            ),
            "rl_intent_field": "local_intended_target_position_before_position_sizing",
            "rl_intent_role_field": "local_intended_target_position_role",
            "expected_rl_intent_role": "primary_local_learning_intent_field_for_position_sizing",
            "position_sizing_adjustment_fields": [
                "posterior_scale",
                "posterior_shrink",
                "final_target_position",
            ],
            "producer_boundary": [
                "rl_serving_may_seed_trader_intent",
                "position_sizing_may_adjust_target_position_within_authorized_scope",
                "order_builder_consumes_stable_signal_shape",
            ],
            "must_not_read_as": [
                "rl_final_capital_decision",
                "selector_output",
                "posterior_output_can_feedback_to_rl",
                "safe_to_delete_without_consumer_audit",
            ],
        },
        "apply_path": "bounded_responsibility_transfer",
        "script_added": False,
        "new_latest_or_history_added": False,
        "overview_scope": "readonly_summary_of_existing_layer_completion_cards",
        "layers_total": 5,
        "completed_layer_count": len(completed_layers),
        "incomplete_layer_count": len(incomplete_layers),
        "completed_layers": completed_layers,
        "incomplete_layers": incomplete_layers,
        "all_layers_current_phase_completed": all_layers_completed,
        "h3_stage_status": h3_status,
        "h3_formal_override_frozen": h3_frozen,
        "formal_behavior_change_allowed": False,
        "scoped_formal_behavior_release_allowed": True,
        "rl_overall_burden_reduction_claim_allowed": False,
        "rl_overall_burden_reduction_done": False,
        "by_layer": by_layer,
        "step_c_field_matrix": step_c_field_matrix,
        "priority_1_to_3_closure": {
            "status": "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen",
            "priority_1_money_behavior": {
                "status": "complete_scoped_fail_safe_released",
                "behavior_source": "formal_default_upstream_target_plus_static_urgency_local_candidates_compare_diagnostics_only",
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
        "reward_duty_alignment_review": {
            "status": "completed_keep_current_reward_contract_frozen",
            "scope": "readonly_reward_observation_action_space_training_label_alignment_review",
            "current_change_allowed": False,
            "current_reward_scope": [
                "net_return_or_fee_adjusted_env_reward",
                "turnover_penalty",
                "invalid_action_penalty",
                "risk_pressure_reward_scale",
                "holding_count_penalty_when_configured",
            ],
            "migrated_responsibilities_must_not_be_rewarded_or_penalized_in_rl": [
                "selector_candidate_quality_or_style_fit",
                "h3_held_main_owner_decision",
                "position_sizing_final_target_or_order_size",
                "team_gate_final_weight_seat_budget_or_risk_hard_limit",
                "orders_or_positions_final_result",
            ],
            "protected_surfaces": [
                "reward",
                "observation",
                "action_space",
                "training_label",
                "serving_default_inputs",
            ],
            "existing_guardrail_contracts": [
                "get_held_action_rl_feedback_policy_contract",
                "validate_held_action_rl_feedback_request",
                "rl_serving_runtime_safe_context_drops_terminal_like_keys",
                "ws6_reward_observation_action_space_contract_review",
            ],
            "decision": "reward_matches_current_frozen_training_contract_no_downstream_feedback",
            "future_reward_change_requires": "model_contract_first_workflow",
            "must_not_read_as": [
                "reward_can_be_changed_now",
                "rl_should_learn_h3_or_team_gate_or_position_sizing_final_outputs",
                "downstream_profit_or_order_result_can_be_training_label",
                "training_contract_change_is_part_of_current_archive",
            ],
        },
        "rl_responsibility_migration_progress_summary": _build_rl_responsibility_migration_progress_summary(
            layer_rows=layer_rows,
            step_c_field_matrix=step_c_field_matrix,
            held_action_h3_stage_completion=h3,
        ),
        "read_first_order": [
            "responsibility_layers_completion_overview",
            "responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary",
            "responsibility_layers_completion_overview.step_c_field_matrix",
            "responsibility_layer_1_completion",
            "responsibility_layer_2_completion",
            "held_action_h3_stage_completion",
            "responsibility_layer_3_completion",
            "responsibility_layer_4_completion",
            "responsibility_layer_5_completion",
            "rl_closure_readiness",
            "rl_step_c_next_apply_candidate",
        ],
        "risk_bounds": [
            "readonly_overview_only",
            "no_new_script",
            "no_new_latest_or_history",
            "no_order_change",
            "no_target_position_change",
            "no_team_gate_formal_weight_change",
            "no_rl_reward_observation_serving_change",
            "not_a_claim_that_unbounded_rl_mainline_deletion_is_done",
        ],
        "blockers": [] if all_layers_completed else incomplete_layers,
        "headline": (
            "五层职责迁移当前阶段已有完整只读总览：第 1-5 层边界卡齐备，H3 正式独立覆盖仍冻结；这不是正式交易行为放行。"
            if all_layers_completed
            else "五层职责迁移总览尚未完成：先补齐缺失层的完成卡，再判断下一步 apply_path。"
        ),
    }


def _add_responsibility_layer_formal_summary_fields(
    summary: dict[str, object],
    *,
    raw_inputs: Mapping[str, object],
) -> None:
    summary["responsibility_layer_1_completion"] = build_responsibility_layer_1_completion_summary(
        stock_selection_quality=_as_dict(summary.get("stock_selection_quality")),
        style_fit_shadow_report=_as_dict(summary.get("style_fit_shadow_report")),
        upstream_selection_repair_priority=_as_dict(summary.get("upstream_selection_repair_priority_summary")),
    )
    summary["responsibility_layer_1_capability_handoff"] = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality=_as_dict(summary.get("stock_selection_quality")),
        style_fit_shadow_report=_as_dict(summary.get("style_fit_shadow_report")),
        upstream_selection_repair_priority=_as_dict(summary.get("upstream_selection_repair_priority_summary")),
        responsibility_layer_1_completion=_as_dict(summary.get("responsibility_layer_1_completion")),
        stock_selector_factor_matrix=_as_dict(raw_inputs.get("stock_selector_factor_matrix")),
        rl_step_c_effective_scores_system_review=_as_dict(summary.get("rl_step_c_effective_scores_system_review")),
        manual_review_ack=_as_dict(raw_inputs.get("manual_review_ack")),
    )
    _add_held_action_formal_summary_fields(summary)
    summary["responsibility_layer_3_completion"] = build_responsibility_layer_3_completion_summary(
        position_sizing_posterior=_as_dict(summary.get("position_sizing_posterior")),
    )
    summary["responsibility_layer_4_completion"] = build_responsibility_layer_4_completion_summary(
        team_gate_context=_as_dict(summary.get("team_gate_context")),
    )
    summary["responsibility_layer_5_completion"] = build_responsibility_layer_5_completion_summary(
        rl_closure_readiness=_as_dict(summary.get("rl_closure_readiness")),
    )
    summary["responsibility_layers_completion_overview"] = build_responsibility_layers_completion_overview(
        responsibility_layer_1_completion=_as_dict(summary.get("responsibility_layer_1_completion")),
        responsibility_layer_2_completion=_as_dict(summary.get("responsibility_layer_2_completion")),
        responsibility_layer_3_completion=_as_dict(summary.get("responsibility_layer_3_completion")),
        responsibility_layer_4_completion=_as_dict(summary.get("responsibility_layer_4_completion")),
        responsibility_layer_5_completion=_as_dict(summary.get("responsibility_layer_5_completion")),
        held_action_h3_stage_completion=_as_dict(summary.get("held_action_h3_stage_completion")),
        rl_step_c_system_reviews=_as_dict(summary.get("rl_step_c_system_reviews")),
    )





SERVICE_EXPORT_NAMES: tuple[str, ...] = (
    "STYLE_FIT_OUT_LAST_RELATIVE_PATH",
    "_json_int_or_raise",
    "build_responsibility_layer_1_completion_summary",
    "build_responsibility_layer_1_capability_handoff_summary",
    "build_responsibility_layer_2_completion_summary",
    "build_responsibility_layer_3_completion_summary",
    "build_responsibility_layer_4_completion_summary",
    "build_responsibility_layer_5_completion_summary",
    "_build_responsibility_layer_overview_row",
    "build_responsibility_layers_completion_overview",
    "_add_responsibility_layer_formal_summary_fields",
)

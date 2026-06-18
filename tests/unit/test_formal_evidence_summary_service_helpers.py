"""
文件路径：tests/unit/test_formal_evidence_summary_service_helpers.py
文件名：test_formal_evidence_summary_service_helpers.py
文件职责：承接 formal_evidence_summary 大型测试输入 payload，减少主测试文件的重复脚手架。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from zservices.preflight.formal_evidence_summary_service import (
    build_responsibility_layer_1_capability_handoff_summary,
)
from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_h3_independent_override_runtime_prerequisites(runtime: Path) -> None:
    write_json(
        runtime / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {
            "evidence_mode": "supervised",
            "summary": {"available_trader_count": 4},
        },
    )
    write_json(
        runtime / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {
            "evidence_mode": "supervised_shadow",
            "formal_use_allowed": False,
            "summary": {"available_trader_count": 4, "held_action_count": 2},
        },
    )
    write_json(
        runtime / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "same_direction_assist_stage": "h1_formal_candidate",
            "examples": [
                {
                    "source_kind": "official",
                    "as_of_date": "2026-03-06",
                    "trader_type": "stable",
                    "symbol": "000001.SZ",
                    "formal_plan_action_hint": "reduce",
                    "model_action_hint": "reduce",
                    "same_direction_with_formal_plan": True,
                    "formal_candidate_allowed": True,
                    "score_source": "supervised_pending_rule_degraded_read",
                    "score_source_semantics": "supervised_shadow_pending_readback_only",
                    "score_source_human_read": "监督 shadow 仍未就绪，本行继续沿用 rule shadow 读板；该状态只表示待训/样本不足，不表示正式业务降级。",
                    "model_readiness": "insufficient_samples",
                }
            ],
            "h2_readiness_summary": {
                "current_stage": "h1_formal_candidate",
                "next_stage": "h2_same_direction_assist",
                "uniform_contract_required": True,
                "apply_mode": "auto_when_compare_passed",
                "eligible_trader_count": 1,
                "eligible_traders": ["stable"],
                "blocked_traders": ["trend", "opportunistic", "explorer"],
            },
            "h2_candidate_by_trader": {"stable": True},
            "by_trader": {"stable": {"h2_candidate": True}},
        },
    )
    write_json(
        runtime / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        {
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": True,
        },
    )
    write_json(runtime / "trading_plan_offline_eval_last.json", {"results": {}, "by_trader": {"stable": {}}})
    write_json(runtime / "promotion_evidence_last.json", {"recommendation": {"decision": "no_action"}})
    write_json(
        runtime / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )


def write_h3_independent_override_readiness_sources(runtime: Path) -> None:
    write_json(
        runtime / "tmp" / "held_action_h3_independent_override_readiness_last.json",
        {
            "schema_version": "held_action_h3_independent_override_readiness_v0",
            "status": "blocked_h3_frozen",
            "current_stage": "h3_research_readiness",
            "apply_path": "capital_behavior_change",
            "rl_feedback_policy": "forbid_direct_feedback_except_auxiliary_context_experiment",
            "default_rl_feedback_allowed": False,
            "global_h3_enable_allowed": False,
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "all_trader_enable_policy": "all_or_none",
            "summary": {"headline": "H3 frozen", "ready_trader_count": 0, "blocked_trader_count": 4},
            "global_blockers": ["h3_compare_not_ready"],
            "forbidden_rl_feedback_surfaces": ["reward", "observation", "training_label", "serving"],
            "forbidden_override_scope": [
                "formal_holding_decision",
                "order_generation",
                "target_position",
                "accounting_ledger",
                "team_gate_formal_weight",
                "rl_training_label",
                "rl_reward",
                "rl_observation",
                "rl_serving",
            ],
            "evidence_refs": {
                "held_action_shadow_manifest": "runtime_data/held_action_shadow_supervised/demo_manifest.json",
            },
            "consumer_boundaries": {
                "allowed": ["formal_evidence_summary", "trading_plan_brief", "review_case_pack"],
                "forbidden": ["formal holding decision", "order generation"],
            },
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_h3_independent_override_readiness_last.json",
                "history_dir": "runtime_data/tmp/held_action_h3_independent_override_readiness_history",
            },
            "rollback_plan": "ignore_h3_readiness_keep_h0_h2_outputs",
            "shared_feature_cols": ["confidence_0_1", "return_5d"],
            "feature_scope_mode": "shared_held_factors_plus_trader_specific_features",
            "by_trader": {
                "stable": {
                    "h3_candidate": False,
                    "readiness_status": "blocked",
                    "sample_count": 10,
                    "feature_count": 2,
                    "readiness_block_reasons": ["h3_compare_not_ready"],
                }
            },
        },
    )
    write_json(
        runtime / "tmp" / "held_quality_for_team_gate_shadow_last.json",
        {
            "status": "shadow_ready",
            "current_stage": "h3_team_gate_held_shadow",
            "apply_path": "capital_behavior_change",
            "rl_feedback_policy": "forbid_direct_feedback_except_auxiliary_context_experiment",
            "default_rl_feedback_allowed": False,
            "team_gate_shadow_allowed": True,
            "team_gate_formal_weight_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "summary": {"headline": "shadow only", "usable_trader_count": 1, "blocked_trader_count": 3},
            "global_blockers": ["team_gate_formal_weight_change_forbidden"],
            "by_trader": {
                "stable": {
                    "held_action_count": 2,
                    "same_direction_count": 1,
                    "conflict_count": 1,
                }
            },
        },
    )


def layer1_handoff_common_kwargs(
    *,
    style_fit_per_trader: dict[str, Any],
    priority_rows: list[dict[str, Any]],
    stock_selection_quality: dict[str, Any] | None = None,
    stock_selector_factor_matrix: dict[str, Any] | None = None,
    rl_step_c_effective_scores_system_review: dict[str, Any] | None = None,
    manual_review_ack: dict[str, Any] | None = None,
    summary_line: str = "",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "stock_selection_quality": stock_selection_quality
        if isinstance(stock_selection_quality, dict)
        else {
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        "style_fit_shadow_report": {
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": copy.deepcopy(style_fit_per_trader),
        },
        "upstream_selection_repair_priority": {
            "status": "ready",
            "summary_line": summary_line,
            "priority_rows": copy.deepcopy(priority_rows),
        },
        "responsibility_layer_1_completion": {
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
    }
    if isinstance(stock_selector_factor_matrix, dict):
        payload["stock_selector_factor_matrix"] = copy.deepcopy(stock_selector_factor_matrix)
    if isinstance(rl_step_c_effective_scores_system_review, dict):
        payload["rl_step_c_effective_scores_system_review"] = copy.deepcopy(
            rl_step_c_effective_scores_system_review
        )
    if isinstance(manual_review_ack, dict):
        payload["manual_review_ack"] = copy.deepcopy(manual_review_ack)
    return payload


def responsibility_layers_completion_overview_kwargs() -> dict[str, Any]:
    return {
        "responsibility_layer_1_completion": {
            "status": "complete_readonly_selector_responsibility_strict_money_split",
            "apply_path": "bounded_responsibility_transfer",
            "rl_io_migration_audit": {
                "status": "field_level_review_ready_no_additional_deletion",
                "field_closure_review": {
                    "status": "layer_1_no_additional_runtime_input_removal_now",
                    "candidate_inputs_for_removal": [],
                },
            },
            "blockers": [],
        },
        "responsibility_layer_2_completion": {
            "status": "complete_h0_to_h2_readonly_assist_h3_frozen",
            "apply_path": "bounded_responsibility_transfer",
            "rl_io_migration_audit": {
                "status": "field_level_review_ready_h2_assist_only_h3_frozen",
                "held_mainline_io_boundary_review": {
                    "status": "h2_assist_only_rl_held_mainline_outputs_retained",
                },
            },
            "blockers": [],
        },
        "responsibility_layer_3_completion": {
            "status": "complete_readonly_posterior_confidence_strict_enforce_split",
            "apply_path": "bounded_responsibility_transfer",
            "posterior_step_c_review_ready": True,
            "formal_position_sizing_enforce_allowed": False,
            "ready_for_governed_enforce": False,
            "rl_io_migration_audit": {
                "status": "field_level_review_required_after_responsibility_handoff",
                "rule": "responsibility_handoff_does_not_imply_immediate_field_deletion",
                "posterior_feedback_guard_review": {
                    "status": "posterior_outputs_downstream_only_no_rl_runtime_input_reduction",
                    "candidate_inputs_for_removal": [],
                },
            },
            "blockers": [],
        },
        "responsibility_layer_4_completion": {
            "status": "complete_readonly_team_coordination_strict_apply_split",
            "apply_path": "bounded_responsibility_transfer",
            "rl_io_migration_audit": {
                "status": "field_level_review_ready_team_gate_downstream_only",
            },
            "blockers": [],
        },
        "responsibility_layer_5_completion": {
            "status": "complete_rl_retention_boundary_readonly",
            "apply_path": "bounded_responsibility_transfer",
            "blockers": [],
            "rl_output_default_responsibility_contract": {
                "status": "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion",
                "retained_rl_outputs": ["trader_intended_target_position", "urgency"],
                "retained_rl_output_boundary_review": {
                    "status": "current_phase_all_retained_no_mainline_downgrade",
                    "current_degradable_outputs": [],
                    "held_mainline_io_boundary_review": {
                        "status": "rl_retains_held_mainline_until_h3_or_current_behavior_source_formal_handoff",
                        "consumer_audit": {
                            "status": "completed_minimal_static_audit_keep_fields",
                            "field_rename_or_deletion_allowed_now": False,
                        },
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
                        "current_output_stop_or_rename_allowed": False,
                    },
                },
                "future_degradable_outputs": [],
                "downgraded_outputs_fields_retained": [
                    {
                        "field": "confidence",
                        "current_status": "default_strength_explanation_responsibility_downgraded_keep_field",
                    },
                ],
                "stable_signal_outputs_keep_for_now": ["target_position", "action_hint"],
                "downstream_owned_outputs_not_rl_default": ["orders", "positions"],
                "remaining_rl_burden_gap_summary": {
                    "status": "partial_reduction_landed_mainline_burden_reduction_not_complete",
                    "landed_reductions": [
                        "selection_scores_raw_runtime_input_removed_signal_trace_preserved",
                        "effective_scores_rank_based_strength_wiring_landed_not_deletion",
                    ],
                    "future_degradable_candidates": [],
                    "downgraded_responsibilities_fields_retained": ["confidence"],
                    "long_term_retained_responsibilities": ["trader_intended_target_position"],
                    "frozen_or_not_degradable_now": ["effective_scores", "ranked_symbols"],
                    "rl_mainline_burden_reduction_complete": False,
                },
                "strength_explanation_downgrade_review": {
                    "status": "default_strength_explanation_responsibility_downgraded_fields_retained",
                    "allowed_changes": ["confidence"],
                    "forbidden_changes": ["target_position"],
                },
                "serving_default_inputs_review": {
                    "status": "current_phase_input_slimming_audited_no_serving_default_change",
                    "already_slimmed_runtime_inputs": [
                        {"field": "selection_scores_raw"},
                        {"field": "portfolio_context", "allowed_runtime_keys": ["seat_state_snapshot"]},
                    ],
                    "still_retained_or_frozen_inputs": [
                        {"field": "effective_scores", "deletion_allowed": False},
                        {"field": "ranked_symbols", "deletion_allowed": False},
                    ],
                    "not_candidates_for_this_review": [
                        "reward",
                        "observation",
                        "action_space",
                        "training_label",
                    ],
                    "candidate_inputs_for_removal": [],
                    "formal_serving_default_change_allowed": False,
                    "orders_positions_or_target_position_change_allowed": False,
                    "must_not_read_as": ["effective_scores_can_be_deleted"],
                },
                "current_allowed_reduction": "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring",
                "output_reduction_allowed": False,
                "default_responsibility_expansion_allowed": False,
                "must_not_read_as": [
                    "rl_output_reduction_done",
                    "target_position_or_action_hint_can_change",
                ],
            },
        },
        "held_action_h3_stage_completion": {
            "status": "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen",
            "formal_apply_allowed": False,
            "global_h3_enable_allowed": False,
            "team_gate_formal_weight_allowed": False,
            "rl_mainline_feedback_allowed": False,
            "h3_formal_owner_handoff": {
                "status": "applied_no_behavior_delta",
                "held_main_decision_owner": "h3_independent_override",
                "formal_behavior_delta_allowed": False,
                "behavior_changed": False,
                "manual_recovery_policy": "user_manual_project_backup_restore",
            },
        },
        "rl_step_c_system_reviews": {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_formal_deletion": True,
                "formal_behavior_apply_allowed": False,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "bounded_responsibility_transfer",
                "apply_path_status": "ready_for_bounded_transfer_review",
                "system_review_status": "blocked",
                "ready_for_formal_deletion": False,
                "formal_behavior_apply_allowed": False,
            },
            "ranked_symbols": {
                "field": "ranked_symbols",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "blocked_by_contract_sequence",
                "system_review_status": "blocked",
                "ready_for_formal_deletion": False,
                "formal_behavior_apply_allowed": False,
                "ranked_symbols_blocking_review": {
                    "status": "formal_owner_handoff_applied_keep_field_for_trace",
                    "deletion_allowed": False,
                    "readonly_precondition_recheck": {
                        "status": "checked",
                        "effective_scores_closure_visible": True,
                        "precondition_recheck_result": "closed_not_deletion_owner_handoff_applied_keep_field",
                        "ranked_symbols_status_after_recheck": (
                            "formal_owner_handoff_applied_keep_field_for_trace"
                        ),
                        "effective_scores_review_closure": {
                            "status": "closed_not_deletion",
                            "manual_review_acknowledged": True,
                            "required_ack_meaning": (
                                "effective_scores_bounded_transfer_review_closed_not_deletion"
                            ),
                        },
                    },
                    "deletion_allowed_after_precondition_recheck": False,
                    "bounded_transfer_review_allowed_after_precondition_recheck": True,
                    "formal_behavior_apply_allowed_after_precondition_recheck": False,
                },
            },
        },
    }


def h3_stage_completion_kwargs(*, checklist_closed: bool) -> dict[str, Any]:
    checklist: dict[str, Any]
    blockers: list[str]
    if checklist_closed:
        checklist = {
            "status": "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen",
            "all_required_items_closed": True,
            "closed_item_count": 5,
            "open_items": [],
            "formal_apply_allowed_after_checklist": False,
        }
        blockers = ["formal_h3_disabled_by_contract"]
    else:
        checklist = {
            "formal_apply_allowed_after_checklist": False,
        }
        blockers = ["formal_h3_disabled_by_contract", "h3_compare_not_ready"]

    return {
        "responsibility_layer_2_completion": {
            "status": "complete_h0_to_h2_readonly_assist_h3_frozen",
        },
        "held_action_h3_independent_override_readiness": {
            "status": "blocked_h3_frozen",
            "current_stage": "h3_research_readiness",
            "apply_path": "capital_behavior_change",
            "rl_feedback_policy": "forbid_direct_feedback_except_auxiliary_context_experiment",
            "default_rl_feedback_allowed": False,
            "global_h3_enable_allowed": False,
            "formal_apply_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "all_trader_enable_policy": "all_or_none",
            "ready_trader_count": 0,
            "blocked_trader_count": 4,
            "shared_feature_count": 3,
            "feature_scope_mode": "shared_held_factors_plus_trader_specific_features",
            "global_blockers": blockers,
            "responsibility_handoff_admission_review": {
                "status": "ready_for_responsibility_handoff_contract_review_not_formal_apply",
                "formal_apply_allowed": False,
                "formal_apply_precheck_minimal_checklist": checklist,
            },
        },
        "held_quality_for_team_gate_shadow": {
            "status": "shadow_ready",
            "current_stage": "h3_team_gate_held_shadow",
            "apply_path": "capital_behavior_change",
            "rl_feedback_policy": "forbid_direct_feedback_except_auxiliary_context_experiment",
            "default_rl_feedback_allowed": False,
            "team_gate_shadow_allowed": True,
            "team_gate_formal_weight_allowed": False,
            "behavior_changed": False,
            "formal_holding_decision_override": False,
            "usable_trader_count": 2,
            "blocked_trader_count": 2,
        },
    }


def h2_gate_summary_kwargs(
    *,
    eligible_traders: list[str],
    blocked_traders: list[str],
    promotion_evidence: dict[str, Any] | None = None,
    profit_path: dict[str, Any] | None = None,
    compare: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "held_action_formal_candidate_evidence": {
            "current_stage": "h1_formal_candidate",
            "eligible_traders": copy.deepcopy(eligible_traders),
            "blocked_traders": copy.deepcopy(blocked_traders),
            "uniform_contract_required": True,
            "apply_mode": "auto_when_compare_passed",
            "by_trader": {
                trader: {"h2_candidate": True} for trader in eligible_traders
            }
            | {trader: {"h2_candidate": False} for trader in blocked_traders},
        },
        "offline_eval": {"by_trader": {"stable": {"status": "ready"}}},
        "promotion_evidence": (
            copy.deepcopy(promotion_evidence)
            if isinstance(promotion_evidence, dict)
            else {"recommendation": {"decision": "no_action", "reason": ""}}
        ),
        "profit_path": (
            copy.deepcopy(profit_path)
            if isinstance(profit_path, dict)
            else {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}}
        ),
        "held_action_same_direction_assist_apply_candidate_compare": (
            copy.deepcopy(compare)
            if isinstance(compare, dict)
            else {
                "system_review_status": "passed",
                "formal_apply_candidate_allowed": True,
            }
        ),
    }
    return payload


def h2_apply_request_kwargs(
    *,
    assist_current_stage: str,
    eligible_traders: list[str],
    blocked_traders: list[str],
    gate_status: str,
    gate_reason: str,
    gate_formal_apply_candidate_allowed: bool,
    compare_formal_apply_candidate_allowed: bool,
    compare_blocking_reason: str,
    compare_soft_warnings: list[str],
) -> dict[str, Any]:
    return {
        "held_action_same_direction_assist": {
            "current_stage": assist_current_stage,
            "eligible_traders": copy.deepcopy(eligible_traders),
            "blocked_traders": copy.deepcopy(blocked_traders),
        },
        "held_action_same_direction_assist_gate": {
            "status": gate_status,
            "current_stage": "h1_formal_candidate",
            "next_stage": "h2_same_direction_assist",
            "reason": gate_reason,
            "formal_apply_candidate_allowed": gate_formal_apply_candidate_allowed,
            "eligible_traders": copy.deepcopy(eligible_traders),
            "blocked_traders": copy.deepcopy(blocked_traders),
        },
        "held_action_same_direction_assist_apply_candidate_compare": {
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": compare_formal_apply_candidate_allowed,
            "blocking_reason": compare_blocking_reason,
            "soft_warnings": copy.deepcopy(compare_soft_warnings),
        },
    }


def effective_scores_bounded_transfer_review(
    *,
    allowed_changes: list[str] | None = None,
    forbidden_changes: list[str] | None = None,
    include_owner_metadata: bool = False,
    generated_at: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "field": "effective_scores",
        "apply_path": "bounded_responsibility_transfer",
        "apply_path_status": "ready_for_bounded_transfer_review",
        "ready_for_formal_deletion": False,
        "formal_behavior_apply_allowed": False,
        "bounded_transfer_review": {
            "replacement_source": "effective_scores_rank_based",
            "replacement_policy": "rank_based_effective_score_v1",
            "behavior_delta_scope": {
                "allowed_changes": copy.deepcopy(allowed_changes)
                if isinstance(allowed_changes, list)
                else ["confidence", "raw_strength", "effective_selection_score"],
                "forbidden_changes": copy.deepcopy(forbidden_changes)
                if isinstance(forbidden_changes, list)
                else [
                    "target_position",
                    "action_hint",
                    "orders",
                    "positions",
                    "reward",
                    "observation",
                    "action_space",
                    "rl_training_label",
                ],
            },
            "manual_review_required": True,
            "manual_review_closure_contract": {
                "ack_meaning": "effective_scores_bounded_transfer_review_closed_not_deletion",
            },
        },
    }
    if include_owner_metadata:
        payload["bounded_transfer_review"]["owner_module"] = (
            "StockSelector effective scoring + RL post-processing diagnostics"
        )
        payload["bounded_transfer_review"]["source_of_truth"] = (
            "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
        )
    if isinstance(generated_at, str) and generated_at:
        payload["generated_at"] = generated_at
    return payload


def selector_repair_experiment_record(
    *,
    run_id: str,
    generated_at: str,
    paired_control_run_id: str,
    paired_control_role: str,
    trader_type: str,
    weighted_total_score: float,
    weighted_top10_avg_return: float,
    record_status: str,
    target_traders: list[str],
    weighted_status: str | None = None,
    experiment_domain: str | None = None,
    label_domain_experiment: str | None = None,
    trader_label_domain_experiment: str | None = None,
    feature_scope_experiment: str | None = None,
    stock_selection_quality_history_path: str | None = None,
    reference_kind: str | None = None,
    can_support_formal_adopt: bool | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "run_id": run_id,
        "generated_at": generated_at,
        "record_status": record_status,
        "paired_control_run_id": paired_control_run_id,
        "paired_control_role": paired_control_role,
        "target_traders": copy.deepcopy(target_traders),
        "final_score_layer": {
            "by_trader": [
                {
                    "trader_type": trader_type,
                    "weighted_total_score": weighted_total_score,
                    "weighted_top10_avg_return": weighted_top10_avg_return,
                }
            ]
        },
    }
    if isinstance(weighted_status, str) and weighted_status:
        record["final_score_layer"]["by_trader"][0]["weighted_status"] = weighted_status
    if isinstance(experiment_domain, str):
        record["experiment_domain"] = experiment_domain
    if isinstance(label_domain_experiment, str):
        record["label_domain_experiment"] = label_domain_experiment
    if isinstance(trader_label_domain_experiment, str):
        record["trader_label_domain_experiment"] = trader_label_domain_experiment
    if isinstance(feature_scope_experiment, str):
        record["feature_scope_experiment"] = feature_scope_experiment
    if isinstance(stock_selection_quality_history_path, str):
        record["stock_selection_quality_history_path"] = stock_selection_quality_history_path
    if isinstance(reference_kind, str):
        record["reference_kind"] = reference_kind
    if isinstance(can_support_formal_adopt, bool):
        record["can_support_formal_adopt"] = can_support_formal_adopt
    if isinstance(extra_fields, dict):
        record |= copy.deepcopy(extra_fields)
    return record


def selector_repair_baseline_record(
    *,
    run_id: str,
    generated_at: str,
    paired_control_run_id: str,
    trader_type: str,
    weighted_total_score: float,
    weighted_top10_avg_return: float,
    weighted_status: str | None = None,
    experiment_domain: str | None = None,
    stock_selection_quality_history_path: str | None = None,
    reference_kind: str | None = None,
    can_support_formal_adopt: bool | None = None,
) -> dict[str, Any]:
    return selector_repair_experiment_record(
        run_id=run_id,
        generated_at=generated_at,
        record_status="retrained_reference",
        experiment_domain=experiment_domain,
        paired_control_run_id=paired_control_run_id,
        paired_control_role="baseline_shared",
        target_traders=[],
        stock_selection_quality_history_path=stock_selection_quality_history_path,
        trader_type=trader_type,
        weighted_total_score=weighted_total_score,
        weighted_top10_avg_return=weighted_top10_avg_return,
        weighted_status=weighted_status,
        reference_kind=reference_kind,
        can_support_formal_adopt=can_support_formal_adopt,
    )


def selector_repair_candidate_record(
    *,
    run_id: str,
    generated_at: str,
    paired_control_run_id: str,
    paired_control_role: str,
    trader_type: str,
    weighted_total_score: float,
    weighted_top10_avg_return: float,
    record_status: str = "tested_success_pending_review",
    weighted_status: str | None = None,
    experiment_domain: str | None = None,
    label_domain_experiment: str | None = None,
    trader_label_domain_experiment: str | None = None,
    feature_scope_experiment: str | None = None,
    stock_selection_quality_history_path: str | None = None,
    reference_kind: str | None = None,
    can_support_formal_adopt: bool | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return selector_repair_experiment_record(
        run_id=run_id,
        generated_at=generated_at,
        record_status=record_status,
        experiment_domain=experiment_domain,
        label_domain_experiment=label_domain_experiment,
        trader_label_domain_experiment=trader_label_domain_experiment,
        feature_scope_experiment=feature_scope_experiment,
        paired_control_run_id=paired_control_run_id,
        paired_control_role=paired_control_role,
        target_traders=[trader_type],
        stock_selection_quality_history_path=stock_selection_quality_history_path,
        trader_type=trader_type,
        weighted_total_score=weighted_total_score,
        weighted_top10_avg_return=weighted_top10_avg_return,
        weighted_status=weighted_status,
        reference_kind=reference_kind,
        can_support_formal_adopt=can_support_formal_adopt,
        extra_fields=extra_fields,
    )


def selector_repair_current_production(
    *, trader_type: str, label_version: str
) -> dict[str, Any]:
    return {"label_version_by_trader": {trader_type: label_version}}


def negative_priority_row(
    *,
    trader_type: str,
    weighted_top10_avg_return: float,
    tail_negative_weeks: int | None = None,
    weighted_rank_ic_mean: float | None = None,
    reason: str | None = None,
    next_focus: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "trader_type": trader_type,
        "priority_tier": "high",
        "blocking_horizons": ["20d", "60d"],
        "weighted_top10_avg_return": weighted_top10_avg_return,
        "money_first_status": "negative",
    }
    if isinstance(tail_negative_weeks, int):
        row["tail_negative_weeks"] = tail_negative_weeks
    if isinstance(weighted_rank_ic_mean, float):
        row["weighted_rank_ic_mean"] = weighted_rank_ic_mean
    if isinstance(reason, str):
        row["reason"] = reason
    if isinstance(next_focus, str):
        row["next_focus"] = next_focus
    return row


def layer4_team_gate_context_base() -> dict[str, Any]:
    return {
        "policy_status": "ok",
        "policy_environment_count": 3,
        "policy_trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "environment": "trend_down",
        "risk_level": "medium",
        "seat_budget_status": "success",
        "seat_apply_mode_effective": "preview",
        "seat_count": 4,
        "active_seat_count": 0,
        "limited_seat_count": 0,
        "frozen_seat_count": 4,
        "performance_evidence_status": "ok",
    }


def assert_selector_pair_review(
    out: dict[str, Any],
    *,
    pair_review_status: str,
    recommended_next_action: str,
    review_status: str,
    adoption_recommendation: str,
) -> dict[str, Any]:
    review = out["tested_selector_repair_pair_reviews"][0]
    assert out["selector_repair_pair_review_status"] == pair_review_status
    assert out["recommended_next_action"] == recommended_next_action
    assert review["review_status"] == review_status
    assert review["adoption_recommendation"] == adoption_recommendation
    return review


def assert_formal_preset_trainable(
    hypothesis: dict[str, Any], *, evidence_strength: str
) -> None:
    assert hypothesis["formal_preset_precheck"]["status"] == (
        "formal_preset_trainable_by_default"
    )
    assert hypothesis["formal_preset_precheck"]["evidence_strength"] == evidence_strength


def build_layer1_selector_pair_handoff(
    *,
    style_fit_per_trader: dict[str, Any],
    priority_rows: list[dict[str, Any]],
    stock_selector_factor_matrix: dict[str, Any] | None = None,
    summary_line: str = "",
    stock_selection_quality: dict[str, Any] | None = None,
    rl_step_c_effective_scores_system_review: dict[str, Any] | None = None,
    manual_review_ack: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return build_responsibility_layer_1_capability_handoff_summary(
        **layer1_handoff_common_kwargs(
            style_fit_per_trader=style_fit_per_trader,
            priority_rows=priority_rows,
            stock_selection_quality=stock_selection_quality,
            stock_selector_factor_matrix=stock_selector_factor_matrix,
            rl_step_c_effective_scores_system_review=rl_step_c_effective_scores_system_review,
            manual_review_ack=manual_review_ack,
            summary_line=summary_line,
        )
    )


def selector_repair_matrix(
    *records: dict[str, Any], current_production: dict[str, Any] | None = None
) -> dict[str, Any]:
    payload: dict[str, Any] = {"experiment_records": copy.deepcopy(list(records))}
    if isinstance(current_production, dict):
        payload["current_production"] = copy.deepcopy(current_production)
    return payload


def selector_repair_matrix_opportunistic_negative_label_o() -> dict[str, Any]:
    return selector_repair_matrix(
        selector_repair_baseline_record(
            run_id="selector_quality_repair__baseline",
            generated_at="2026-04-21T18:26:22+00:00",
            experiment_domain="",
            paired_control_run_id="pair_label_o",
            stock_selection_quality_history_path="/app/runtime_data/baseline.json",
            trader_type="opportunistic",
            weighted_total_score=-0.0074,
            weighted_top10_avg_return=-0.0241,
            weighted_status="negative",
        ),
        selector_repair_candidate_record(
            run_id="selector_quality_repair__label_o",
            generated_at="2026-04-21T19:12:44+00:00",
            experiment_domain="label_domain",
            label_domain_experiment="label_o_tail_guard_007",
            trader_label_domain_experiment="label_o_tail_guard_007",
            paired_control_run_id="pair_label_o",
            paired_control_role="opportunistic_label_only_delta",
            stock_selection_quality_history_path="/app/runtime_data/candidate.json",
            trader_type="opportunistic",
            weighted_total_score=-0.0170,
            weighted_top10_avg_return=-0.0383,
            weighted_status="negative",
        ),
    )


def selector_repair_matrix_opportunistic_noise_band() -> dict[str, Any]:
    return selector_repair_matrix(
        selector_repair_baseline_record(
            run_id="selector_quality_repair__baseline",
            generated_at="2026-04-21T18:26:22+00:00",
            paired_control_run_id="pair_noise_band",
            trader_type="opportunistic",
            weighted_total_score=-0.0074,
            weighted_top10_avg_return=-0.0241,
        ),
        selector_repair_candidate_record(
            run_id="selector_quality_repair__noise_band",
            generated_at="2026-04-21T19:12:44+00:00",
            experiment_domain="label_domain",
            trader_label_domain_experiment="label_o_small_noise",
            paired_control_run_id="pair_noise_band",
            paired_control_role="opportunistic_label_only_delta",
            trader_type="opportunistic",
            weighted_total_score=-0.0078,
            weighted_top10_avg_return=-0.0250,
        ),
    )


def selector_repair_matrix_stable_negative() -> dict[str, Any]:
    return selector_repair_matrix(
        selector_repair_baseline_record(
            run_id="selector_quality_repair__stable_baseline",
            generated_at="2026-04-23T12:00:00+00:00",
            paired_control_run_id="pair_stable_negative",
            trader_type="stable",
            weighted_total_score=0.0075,
            weighted_top10_avg_return=0.0414,
        ),
        selector_repair_candidate_record(
            run_id="selector_quality_repair__stable_negative",
            generated_at="2026-04-23T12:15:42+00:00",
            experiment_domain="factor_domain",
            feature_scope_experiment="fscope_s",
            paired_control_run_id="pair_stable_negative",
            paired_control_role="stable_only_delta",
            trader_type="stable",
            weighted_total_score=-0.0296,
            weighted_top10_avg_return=-0.1101,
        ),
    )


def selector_repair_matrix_explorer_negative() -> dict[str, Any]:
    return selector_repair_matrix(
        selector_repair_baseline_record(
            run_id="selector_quality_repair__explorer_baseline",
            generated_at="2026-04-22T01:28:50+00:00",
            paired_control_run_id="pair_explorer_weak",
            trader_type="explorer",
            weighted_total_score=-0.0163,
            weighted_top10_avg_return=-0.0650,
        ),
        selector_repair_candidate_record(
            run_id="selector_quality_repair__explorer_weak",
            generated_at="2026-04-22T02:19:55+00:00",
            experiment_domain="label_domain",
            trader_label_domain_experiment="selector_explorer_repair_confirmation_v1",
            paired_control_run_id="pair_explorer_weak",
            paired_control_role="explorer_label_only_delta",
            trader_type="explorer",
            weighted_total_score=-0.0180,
            weighted_top10_avg_return=-0.0675,
        ),
    )


def selector_repair_matrix_opportunistic_positive_research() -> dict[str, Any]:
    return selector_repair_matrix(
        selector_repair_baseline_record(
            run_id="selector_quality_repair__baseline",
            generated_at="2026-04-23T05:28:51+00:00",
            paired_control_run_id="pair_research_positive",
            reference_kind="paired_control_formal_reference",
            can_support_formal_adopt=True,
            trader_type="opportunistic",
            weighted_total_score=-0.0074399056,
            weighted_top10_avg_return=-0.0240991213,
        ),
        selector_repair_candidate_record(
            run_id="selector_quality_repair__research_positive",
            generated_at="2026-04-23T06:23:27+00:00",
            record_status="research_only_tested_pending_review",
            experiment_domain="label_domain",
            label_domain_experiment="selector_opportunistic_style_horizon_weighting_v1",
            paired_control_run_id="pair_research_positive",
            paired_control_role="opportunistic_label_only_delta",
            reference_kind="paired_control_research_only_reference",
            can_support_formal_adopt=False,
            trader_type="opportunistic",
            weighted_total_score=0.0535496294,
            weighted_top10_avg_return=0.1027017950,
            extra_fields={
                "research_only_label_domain_experiment": (
                    "selector_opportunistic_style_horizon_weighting_v1"
                )
            },
        ),
    )


def selector_repair_matrix_opportunistic_current_production() -> dict[str, Any]:
    return selector_repair_matrix(
        selector_repair_candidate_record(
            run_id="selector_quality_repair__research_positive",
            generated_at="2026-04-23T06:23:27+00:00",
            record_status="research_only_tested_pending_review",
            experiment_domain="label_domain",
            label_domain_experiment="selector_opportunistic_style_horizon_weighting_v1",
            paired_control_run_id="pair_research_positive",
            paired_control_role="opportunistic_label_only_delta",
            trader_type="opportunistic",
            weighted_total_score=0.0535496294,
            weighted_top10_avg_return=0.1027017950,
            extra_fields={
                "research_only_label_domain_experiment": (
                    "selector_opportunistic_style_horizon_weighting_v1"
                )
            },
        ),
        current_production=selector_repair_current_production(
            trader_type="opportunistic",
            label_version="label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5",
        ),
    )

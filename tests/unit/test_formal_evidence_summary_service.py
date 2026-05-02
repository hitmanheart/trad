"""
文件路径：tests/unit/test_formal_evidence_summary_service.py
文件名：test_formal_evidence_summary_service.py
文件职责：保护 formal_evidence_summary 的最小申请摘要契约，避免 Step C / H2 读板回退成靠人脑拼接判断。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.formal_evidence_summary_service import (
    build_formal_evidence_summary,
    build_held_action_h3_stage_completion_summary,
    build_held_action_same_direction_assist_apply_request_summary,
    build_held_action_same_direction_assist_gate_summary,
    build_responsibility_layer_1_capability_handoff_summary,
    build_responsibility_layer_1_completion_summary,
    build_responsibility_layer_2_completion_summary,
    build_responsibility_layer_3_completion_summary,
    build_responsibility_layer_4_completion_summary,
    build_responsibility_layer_5_completion_summary,
    build_responsibility_layers_completion_overview,
    build_team_gate_context_summary,
    build_rl_step_c_next_apply_candidate_summary,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_rl_step_c_next_apply_candidate_summary_prefers_lightest_field_first() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "capability_gate_status": "passed",
                "capability_migration_ready": True,
                "formal_behavior_gate_status": "blocked",
                "formal_behavior_apply_allowed": False,
                "formal_behavior_blockers": ["rl_closure_readiness_not_ready"],
                "zero_behavior_gate_status": "passed",
                "zero_behavior_apply_allowed": True,
                "zero_behavior_blockers": [],
                "zero_behavior_scope": "formal_signals_orders_positions_unchanged",
                "money_gate_status": "passed",
                "money_gate_blockers": [],
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": False,
                "blocking_reason": "rl_closure_readiness_not_ready",
            },
            "effective_scores": {
                "field": "effective_scores",
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": False,
                "ready_for_formal_deletion": False,
                "blocking_reason": "rl_closure_readiness_not_ready",
            },
        }
    )

    assert out is not None
    assert out["field"] == "selection_scores_raw"
    assert out["apply_path"] == "readonly_or_zero_behavior"
    assert out["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert out["path_read"] == "zero_behavior_cleanup_runtime_input_removed_trace_preserved"
    assert "rl_mainline_released" in out["must_not_read_as"]
    assert out["request_status"] == "zero_behavior_ready_for_apply"
    assert out["path_blockers"] == []
    for retired_key in (
        "capability_migration_ready",
        "zero_behavior_apply_allowed",
        "formal_behavior_apply_allowed",
        "money_gate_status",
    ):
        assert retired_key not in out
    assert out["why_this_next"] == "lightest_candidate_first"
    assert out["next_action"] == "apply_zero_behavior_serving_cleanup"
    assert out["same_window_evidence_preparation"]["status"] == "not_needed_for_zero_behavior_apply"
    assert "serving 瘦身" in out["same_window_evidence_preparation"]["summary"]
    assert out["same_window_evidence_preparation"]["open_blockers"] == []
    assert "offline_eval_not_worse" in out["same_window_evidence_preparation"]["required_checks"]
    assert "rl_closure_readiness_allows_formal_mainline_change" in out["same_window_evidence_preparation"]["required_checks"]


def test_build_rl_step_c_next_apply_candidate_summary_keeps_heavy_field_shadow_only_after_first_cleanup() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "blocked_by_contract_sequence",
                "path_blockers": ["effective_scores_requires_explicit_contract_after_selection_scores_raw"],
                "capability_gate_status": "passed",
                "capability_migration_ready": True,
                "formal_behavior_gate_status": "blocked",
                "formal_behavior_blockers": ["rl_closure_readiness_not_ready"],
                "zero_behavior_gate_status": "passed",
                "zero_behavior_apply_allowed": True,
                "zero_behavior_blockers": [],
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": False,
                "blocking_reason": "effective_scores_requires_explicit_contract_after_selection_scores_raw",
            },
        }
    )

    assert out is not None
    assert out["field"] == "effective_scores"
    assert out["path_read"] == "readonly_or_zero_behavior:blocked_by_contract_sequence"
    assert out["request_status"] == "blocked_by_contract_sequence"
    assert out["next_action"] == "keep_heavy_field_shadow_only_until_contract_updates"
    assert out["path_blockers"] == ["effective_scores_requires_explicit_contract_after_selection_scores_raw"]
    assert out["ready_fields"] == ["selection_scores_raw"]
    assert out["ready_for_formal_deletion"] is False


def test_build_rl_step_c_next_apply_candidate_summary_exposes_bounded_transfer_review() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "bounded_responsibility_transfer",
                "apply_path_status": "ready_for_bounded_transfer_review",
                "path_blockers": [],
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": False,
                "formal_behavior_apply_allowed": False,
                "blocking_reason": "formal_behavior_blocked_but_bounded_transfer_review_allowed",
                "bounded_transfer_review": {
                    "owner_module": "StockSelector effective scoring + RL post-processing diagnostics",
                    "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
                    "replacement_source": "effective_scores_rank_based",
                    "replacement_policy": "rank_based_effective_score_v1",
                    "behavior_delta_scope": {
                        "allowed_changes": [
                            "confidence",
                            "raw_strength",
                            "effective_selection_score",
                        ],
                        "forbidden_changes": [
                            "target_position",
                            "action_hint",
                            "projection",
                            "seat_action_mode",
                            "orders",
                            "positions",
                            "reward",
                            "observation",
                            "action_space",
                            "rl_training_label",
                        ],
                    },
                    "rollback_plan": "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only",
                    "system_evidence_status": "review_ready_but_formal_behavior_blocked",
                    "formal_deletion_allowed": False,
                },
            },
        }
    )

    assert out is not None
    assert out["field"] == "effective_scores"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["apply_path_status"] == "ready_for_bounded_transfer_review"
    assert out["path_read"] == "bounded_transfer_manual_review_not_deletion"
    assert "formal_deletion_allowed" in out["must_not_read_as"]
    assert out["request_status"] == "bounded_transfer_ready_for_review"
    assert out["next_action"] == "review_bounded_responsibility_transfer"
    assert out["manual_decision_required"] is True
    assert out["path_blockers"] == []
    assert out["bounded_transfer_review"]["replacement_policy"] == "rank_based_effective_score_v1"
    assert out["bounded_transfer_review"]["formal_deletion_allowed"] is False
    assert out["bounded_transfer_review"]["behavior_delta_scope"]["allowed_changes"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "orders" in out["bounded_transfer_review"]["behavior_delta_scope"]["forbidden_changes"]
    assert "不得解读为可删除正式 RL serving 输入" in out["same_window_evidence_preparation"]["summary"]


def test_build_rl_step_c_next_apply_candidate_summary_marks_ranked_symbols_readonly_blocked() -> None:
    out = build_rl_step_c_next_apply_candidate_summary(
        {
            "selection_scores_raw": {
                "field": "selection_scores_raw",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "ready_for_zero_behavior_cleanup",
                "system_review_status": "passed_zero_behavior",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "effective_scores": {
                "field": "effective_scores",
                "apply_path": "bounded_responsibility_transfer",
                "apply_path_status": "ready_for_bounded_transfer_review",
                "system_review_status": "passed",
                "ready_for_deletion_discussion": True,
                "ready_for_formal_deletion": True,
            },
            "ranked_symbols": {
                "field": "ranked_symbols",
                "apply_path": "readonly_or_zero_behavior",
                "apply_path_status": "blocked_by_contract_sequence",
                "system_review_status": "blocked",
                "ready_for_deletion_discussion": False,
                "ready_for_formal_deletion": False,
                "blocking_reason": "ranked_symbols_readonly_shadow_only",
            },
        }
    )

    assert out is not None
    assert out["field"] == "ranked_symbols"
    assert out["path_read"] == "readonly_shadow_blocked_no_deletion_no_transfer"
    assert "candidate_order_can_be_removed" in out["must_not_read_as"]
    assert out["ready_for_formal_deletion"] is False
    assert out["request_status"] == "blocked_by_contract_sequence"


def test_build_h2_apply_request_summary_auto_enables_when_gate_and_compare_pass() -> None:
    out = build_held_action_same_direction_assist_apply_request_summary(
        held_action_same_direction_assist={
            "current_stage": "h1_formal_candidate",
            "eligible_traders": ["stable", "explorer"],
            "blocked_traders": ["trend", "opportunistic"],
        },
        held_action_same_direction_assist_gate={
            "status": "passed",
            "current_stage": "h1_formal_candidate",
            "next_stage": "h2_same_direction_assist",
            "reason": "",
            "formal_apply_candidate_allowed": True,
            "eligible_traders": ["stable", "explorer"],
            "blocked_traders": ["trend", "opportunistic"],
        },
        held_action_same_direction_assist_apply_candidate_compare={
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": True,
            "blocking_reason": "",
            "soft_warnings": ["not_all_traders_h2_candidate"],
        },
    )

    assert out is not None
    assert out["request_status"] == "auto_apply_active"
    assert out["formal_apply_candidate_allowed"] is True
    assert out["manual_decision_required"] is False
    assert out["auto_apply_enabled"] is True
    assert out["blocking_reason"] == ""
    assert out["next_action"] == "keep_same_direction_assist_auto_enabled"
    assert "自动进入正式同方向辅助层" in out["headline"]


def test_build_h2_apply_request_summary_blocks_when_compare_passed_but_gate_blocked() -> None:
    out = build_held_action_same_direction_assist_apply_request_summary(
        held_action_same_direction_assist={"current_stage": "h1_formal_candidate"},
        held_action_same_direction_assist_gate={
            "status": "blocked_pending_system_review",
            "current_stage": "h1_formal_candidate",
            "next_stage": "h2_same_direction_assist",
            "reason": "promotion_recommendation_blocked",
            "formal_apply_candidate_allowed": False,
            "eligible_traders": ["stable"],
            "blocked_traders": ["trend", "opportunistic", "explorer"],
        },
        held_action_same_direction_assist_apply_candidate_compare={
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": True,
            "blocking_reason": "",
            "soft_warnings": [],
        },
    )

    assert out is not None
    assert out["request_status"] == "blocked"
    assert out["formal_apply_candidate_allowed"] is False
    assert out["auto_apply_enabled"] is False
    assert out["blocking_reason"] == "promotion_recommendation_blocked"
    assert out["gate_status"] == "blocked_pending_system_review"
    assert "当前未自动进入正式同方向辅助层" in out["headline"]
    assert "compare 通过只代表证据来源可用" in out["headline"]


def test_build_h2_gate_summary_reflects_compare_passed_when_summary_exists() -> None:
    out = build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence={
            "current_stage": "h1_formal_candidate",
            "eligible_traders": ["stable", "explorer"],
            "blocked_traders": ["trend", "opportunistic"],
            "uniform_contract_required": True,
            "apply_mode": "auto_when_compare_passed",
            "by_trader": {
                "stable": {"h2_candidate": True},
                "explorer": {"h2_candidate": True},
                "trend": {"h2_candidate": False},
                "opportunistic": {"h2_candidate": False},
            },
        },
        offline_eval={"by_trader": {"stable": {"status": "ready"}}},
        promotion_evidence={"recommendation": {"decision": "no_action", "reason": ""}},
        profit_path={"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
        held_action_same_direction_assist_apply_candidate_compare={
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": True,
        },
    )

    assert out["status"] == "passed"
    assert out["reason"] == ""
    assert out["formal_apply_candidate_allowed"] is True
    assert out["compare_system_review_status"] == "passed"
    assert "same_direction_assist_compare_not_run" not in out["system_blockers"]


def test_build_h2_gate_summary_treats_profitability_fail_as_soft_advisory() -> None:
    out = build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence={
            "current_stage": "h1_formal_candidate",
            "eligible_traders": ["stable"],
            "blocked_traders": [],
            "uniform_contract_required": True,
            "apply_mode": "auto_when_compare_passed",
            "by_trader": {"stable": {"h2_candidate": True}},
        },
        offline_eval={"by_trader": {"stable": {"status": "ready"}}},
        promotion_evidence={
            "recommendation": {
                "decision": "propose_keep_default",
                "reason": "test_fixture",
                "warnings": ["profitability_gate_advisory:watch"],
                "formal_capital_action_allowed": True,
                "readonly_diagnostics_allowed": True,
            },
            "profitability_gate": {
                "status": "fail",
                "reason": "candidate_worse_than_equal_weight: horizons=[60]",
                "decision_level": "advisory",
                "attribution_status": "insufficient_exposure",
                "advisory_level": "watch",
                "release_mode_guidance": "observe_or_shadow_until_exposure_is_attributable",
                "blocks_formal_capital_action": False,
                "blocks_readonly_diagnostics": False,
            },
        },
        profit_path={"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
        held_action_same_direction_assist_apply_candidate_compare={
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": True,
        },
    )

    assert out["status"] == "passed"
    assert out["reason"] == ""
    assert out["formal_apply_candidate_allowed"] is True
    assert out["formal_capital_action_allowed"] is True
    assert out["readonly_diagnostics_allowed"] is True
    assert "profitability_gate_failed" not in out["system_blockers"]
    assert "profitability_gate_capital_block" not in out["system_capital_action_blockers"]
    assert "profitability_gate_advisory:watch" in out["system_warnings"]
    soft_gate = out["soft_gate_readout"]
    assert soft_gate["scope"] == "h2_same_direction_assist_profitability_advisory_only"
    assert soft_gate["profitability_gate_decision_level"] == "advisory"
    assert soft_gate["profitability_gate_advisory_level"] == "watch"
    assert soft_gate["release_mode_guidance"] == "observe_or_shadow_until_exposure_is_attributable"
    assert soft_gate["blocks_layer_2_current_phase_readonly_completion"] is False
    assert soft_gate["blocks_h2_readonly_assist_evidence"] is False
    assert soft_gate["blocks_h2_auto_apply_by_itself"] is False
    assert "promotion_recommendation_blocked" in soft_gate["must_not_read_as"]
    assert soft_gate["next_required_action"] == "keep_h2_readonly_assist_evidence_continue_gate_review"


def test_build_h2_gate_summary_keeps_profit_path_as_advisory_when_compare_is_safe() -> None:
    out = build_held_action_same_direction_assist_gate_summary(
        held_action_formal_candidate_evidence={
            "current_stage": "h1_formal_candidate",
            "eligible_traders": ["stable"],
            "blocked_traders": [],
            "uniform_contract_required": True,
            "apply_mode": "auto_when_compare_passed",
            "by_trader": {"stable": {"h2_candidate": True}},
        },
        offline_eval={"by_trader": {"stable": {"status": "ready"}}},
        promotion_evidence={
            "recommendation": {
                "decision": "propose_pause_and_investigate",
                "reason": "paper_trading_feedback_insufficient_days",
            },
            "profitability_gate": {"status": "pass"},
            "execution_sanity": {"status": "pass"},
        },
        profit_path={
            "results": {
                "loss_layer_summary": {
                    "dominant_loss_layers": ["upstream_selection_loss"],
                    "aggregate": {
                        "upstream_selection_loss": {
                            "status": "ready",
                            "loss_signal": "selection_weaker_than_equal_weight",
                            "metric_key": "team_minus_equal_weight_total_return",
                            "metric_value": -0.012541,
                            "headline": "team 相对等权 total_return 差值=-0.012541；说明当前票池整体仍在吃利润。",
                        }
                    },
                }
            }
        },
        held_action_same_direction_assist_apply_candidate_compare={
            "system_review_status": "blocked",
            "formal_apply_candidate_allowed": False,
            "blocking_reason": "promotion_recommendation_blocked",
            "candidate_compare": {
                "structural_contract_ok": True,
                "mainline_semantics_ok": True,
                "attribution_explained": True,
                "new_execution_failures": False,
                "new_drawdown_regression": False,
                "new_turnover_cost_regression": False,
            },
        },
    )

    assert out["status"] == "passed"
    assert out["reason"] == ""
    assert out["formal_apply_candidate_allowed"] is True
    assert out["compare_system_review_status"] == "blocked"
    assert "same_direction_assist_compare_not_run" not in out["system_blockers"]
    assert "same_direction_assist_compare_not_passed" not in out["system_blockers"]
    assert "promotion_recommendation_blocked" not in out["system_blockers"]
    assert "profit_path_has_dominant_loss_layers" not in out["system_blockers"]
    assert "promotion_recommendation_advisory" in out["system_warnings"]
    assert "profit_path_has_dominant_loss_layers" in out["system_warnings"]
    assert out["blocking_attribution"]["scope"] == "readonly_h2_apply_candidate_diagnostics_only"
    assert "layer_2_current_phase_readonly_completion" in out["blocking_attribution"]["does_not_block"]
    assert out["blocking_attribution"]["next_focus"] == ["upstream_selection_loss"]
    upstream_loss = out["blocking_attribution"]["loss_layer_attribution"]["upstream_selection_loss"]
    assert upstream_loss["metric_key"] == "team_minus_equal_weight_total_return"
    assert upstream_loss["metric_value"] == -0.012541
    assert upstream_loss["loss_signal"] == "selection_weaker_than_equal_weight"


def test_build_responsibility_layer_2_completion_freezes_h3_and_marks_current_phase_done() -> None:
    out = build_responsibility_layer_2_completion_summary(
        style_fit_shadow_report={
            "evidence_mode": "supervised",
            "available_trader_count": 4,
        },
        held_action_score_report={
            "evidence_mode": "supervised_shadow",
            "formal_use_allowed": False,
            "available_trader_count": 4,
        },
        held_action_formal_candidate_evidence={
            "evidence_mode": "formal_candidate",
            "same_direction_assist_stage": "h1_formal_candidate",
            "h2_candidate_by_trader": {"stable": True, "explorer": True},
        },
        held_action_same_direction_assist_gate={
            "status": "blocked_pending_system_review",
            "reason": "promotion_recommendation_blocked",
        },
        held_action_same_direction_assist_apply_request={
            "request_status": "blocked",
            "next_stage": "h2_same_direction_assist",
            "auto_apply_enabled": False,
            "blocking_reason": "promotion_recommendation_blocked",
        },
    )

    assert out["status"] == "complete_h0_to_h2_readonly_assist_h3_frozen"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["h2_auto_apply_enabled"] is False
    assert out["h2_request_status"] == "blocked"
    assert out["h3_independent_override_allowed"] is False
    h2_coverage = out["h2_trader_coverage_summary"]
    assert h2_coverage["status"] == "partial_h2_candidate_trace"
    assert h2_coverage["candidate_traders"] == ["stable", "explorer"]
    assert h2_coverage["missing_candidate_traders"] == ["trend", "opportunistic"]
    assert h2_coverage["by_trader"]["stable"]["used_for_behavior"] is False
    h2_effect = out["h2_same_direction_assist_effect_summary"]
    assert h2_effect["used_for_behavior"] is False
    assert h2_effect["can_change_orders_or_positions"] is False
    assert out["h3_main_decision_path"]["status"] == "separate_h3_owner_or_guarded_apply_path"
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_ready_h2_assist_only_h3_frozen"
    assert "held_action_same_direction_assist" in [
        row["field"] for row in io_audit["h2_assist_evidence_fields"]
    ]
    assert "held_keep/held_reduce/held_exit/held_add" in [
        row["field"] for row in io_audit["rl_outputs_to_keep_for_held_mainline"]
    ]
    held_boundary = io_audit["held_mainline_io_boundary_review"]
    assert held_boundary["status"] == "h2_assist_only_rl_held_mainline_outputs_retained"
    assert "held_action_same_direction_assist" in held_boundary["h2_evidence_only_fields"]
    assert "held_exit" in held_boundary["rl_mainline_outputs_retained_now"]
    assert held_boundary["field_rename_or_stop_output_allowed_now"] is False
    assert held_boundary["h3_handoff_relation"]["h3_role"] == (
        "held_main_decision_owner_handoff_and_guarded_apply"
    )
    assert "held_keep_reduce_exit_add_can_be_removed_from_rl_outputs_now" in held_boundary["must_not_read_as"]
    assert "change_target_position" in io_audit["currently_forbidden_changes"]
    assert "h3_independent_override" in io_audit["h3_frozen_fields_or_behaviors"]
    assert "h2_assist_replaces_rl_held_mainline" in io_audit["must_not_read_as"]
    assert "no_order_change" in out["risk_bounds"]
    assert out["blockers"] == []


def test_build_held_action_h3_stage_completion_marks_readonly_scaffold_done() -> None:
    out = build_held_action_h3_stage_completion_summary(
        responsibility_layer_2_completion={
            "status": "complete_h0_to_h2_readonly_assist_h3_frozen",
        },
        held_action_h3_independent_override_readiness={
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
            "global_blockers": ["formal_h3_disabled_by_contract", "h3_compare_not_ready"],
                "responsibility_handoff_admission_review": {
                    "status": "ready_for_responsibility_handoff_contract_review_not_formal_apply",
                    "formal_apply_allowed": False,
                    "formal_apply_precheck_minimal_checklist": {
                        "formal_apply_allowed_after_checklist": False,
                    },
                },
            },
        held_quality_for_team_gate_shadow={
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
    )

    assert out["status"] == "complete_readonly_h3_research_scaffold_formal_override_frozen"
    assert out["apply_path"] == "capital_behavior_change"
    assert out["step_statuses"]["step1_layer2_completion_kept"] == "passed"
    assert out["step_statuses"]["step2_h3_readiness_card"] == "passed"
    assert out["step_statuses"]["step3_team_gate_held_shadow"] == "passed"
    assert out["step_statuses"]["step4_rl_feedback_guard"] == "passed"
    assert out["step_statuses"]["step5_responsibility_handoff_checklist"] == (
        "frozen_pending_h3_compare_and_capital_behavior_gate"
    )
    assert out["global_h3_enable_allowed"] is False
    assert out["formal_apply_allowed"] is False
    assert out["responsibility_handoff_admission_review"]["status"] == (
        "ready_for_responsibility_handoff_contract_review_not_formal_apply"
    )
    assert out["responsibility_handoff_admission_review"]["formal_apply_precheck_minimal_checklist"][
        "formal_apply_allowed_after_checklist"
    ] is False
    assert out["team_gate_formal_weight_allowed"] is False
    assert out["rl_mainline_feedback_allowed"] is False
    assert out["h3_formal_owner_handoff"]["status"] == "not_applied"
    assert out["h3_formal_owner_handoff"]["held_main_decision_owner"] == "rl_or_existing_adapter_held_mainline"
    assert out["blockers"] == []
    assert "h3_compare_required_before_any_formal_request" in out["risk_bounds"]


def test_build_held_action_h3_stage_completion_marks_owner_handoff_no_behavior_delta() -> None:
    out = build_held_action_h3_stage_completion_summary(
        responsibility_layer_2_completion={
            "status": "complete_h0_to_h2_readonly_assist_h3_frozen",
        },
        held_action_h3_independent_override_readiness={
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
            "global_blockers": ["formal_h3_disabled_by_contract"],
            "responsibility_handoff_admission_review": {
                "status": "ready_for_responsibility_handoff_contract_review_not_formal_apply",
                "formal_apply_allowed": False,
                "formal_apply_precheck_minimal_checklist": {
                    "status": "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen",
                    "all_required_items_closed": True,
                    "closed_item_count": 5,
                    "open_items": [],
                    "formal_apply_allowed_after_checklist": False,
                },
            },
        },
        held_quality_for_team_gate_shadow={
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
    )

    assert out["status"] == "complete_h3_responsibility_handoff_checklist_formal_apply_still_frozen"
    assert out["h3_responsibility_handoff_checklist_closed"] is True
    assert out["held_main_decision_owner_handoff_applied"] is True
    owner_handoff = out["h3_formal_owner_handoff"]
    assert owner_handoff["status"] == "applied_no_behavior_delta"
    assert owner_handoff["held_main_decision_owner"] == "h3_independent_override"
    assert owner_handoff["behavior_changed"] is False
    assert owner_handoff["formal_behavior_delta_allowed"] is False
    assert owner_handoff["manual_recovery_policy"] == "user_manual_project_backup_restore"
    guarded_release = out["h3_guarded_behavior_release"]
    assert guarded_release["status"] == "released_ssot_default_guarded_all_held_signals_mode"
    assert guarded_release["release_mode"] == "ssot_default_guarded_all_held_signals"
    assert guarded_release["allowed_traders"] == ["stable", "trend", "opportunistic", "explorer"]
    assert "held_reduce" in guarded_release["eligible_action_family"]
    assert "target_position" in guarded_release["allowed_behavior_delta_fields_when_released"]
    assert "training_label" in guarded_release["still_forbidden_surfaces"]
    assert out["formal_apply_allowed"] is False


def test_build_responsibility_layer_1_completion_keeps_money_claim_strict() -> None:
    out = build_responsibility_layer_1_completion_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "execution_mode": "training_runtime",
            "trader_count": 4,
            "by_trader": {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}},
        },
        style_fit_shadow_report={
            "evidence_mode": "shadow",
            "formal_use_allowed": False,
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_model_load_status": "ok",
            "style_fit_shadow_loaded_trader_count": 4,
            "available_trader_count": 4,
            "fit_trader_count": 1,
            "mismatch_trader_count": 2,
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=explorer/opportunistic/trend/stable",
            "priority_rows": [
                {"trader_type": "explorer", "priority_tier": "high"},
                {"trader_type": "opportunistic", "priority_tier": "high"},
            ],
        },
    )

    assert out["responsibility_layer"] == "layer_1_selector_upstream_candidate_quality"
    assert out["status"] == "complete_readonly_selector_responsibility_strict_money_split"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["selector_responsibility_review_ready"] is True
    assert out["formal_selector_model_change_allowed"] is False
    assert out["formal_selector_registry_change_allowed"] is False
    assert out["formal_selector_money_improvement_confirmed"] is False
    assert out["priority_traders"] == ["explorer", "opportunistic"]
    assert out["blockers"] == []
    assert "selector_pair_evidence_required_before_money_claim" in out["risk_bounds"]
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_ready_no_additional_deletion"
    assert "upstream_candidate_quality_review" in io_audit["transferred_responsibilities"]
    assert {
        row["field"] for row in io_audit["rl_inputs_to_review_before_next_reduction"]
    } == {"selection_scores_raw", "effective_scores", "ranked_symbols"}
    assert {
        row["field"] for row in io_audit["rl_outputs_to_review_before_next_reduction"]
    } == {"confidence", "raw_strength", "effective_selection_score", "target_position"}
    closure = io_audit["field_closure_review"]
    assert closure["status"] == "layer_1_no_additional_runtime_input_removal_now"
    assert "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved" in closure["already_landed"]
    assert closure["candidate_inputs_for_removal"] == []
    assert closure["still_retained"][0]["field"] == "effective_scores"
    assert closure["still_retained"][0]["deletion_allowed"] is False
    assert closure["formal_behavior_change_allowed"] is False
    assert "ranked_symbols_can_be_deleted_after_selection_scores_raw_cleanup" in closure["must_not_read_as"]
    assert "selector_strength_can_change_target_position" in io_audit["must_not_read_as"]


def test_build_responsibility_layer_1_capability_handoff_reuses_existing_evidence_without_script() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {
                "explorer": {"style_fit_bucket": "mismatch"},
                "opportunistic": {"style_fit_bucket": "mismatch"},
            },
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=explorer/opportunistic",
            "priority_rows": [
                {
                    "trader_type": "explorer",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "tail_negative_weeks": 7,
                    "weighted_top10_avg_return": -0.0626,
                    "weighted_rank_ic_mean": 0.0635,
                    "money_first_status": "negative",
                    "reason": "selector_money_first_v2 加权真钱层为负",
                    "next_focus": "优先做该 trader 的 feature_scope 修订配对实验",
                },
                {
                    "trader_type": "opportunistic",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "tail_negative_weeks": 6,
                    "weighted_top10_avg_return": -0.0241,
                    "money_first_status": "negative",
                },
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        rl_step_c_effective_scores_system_review={
            "field": "effective_scores",
            "apply_path": "bounded_responsibility_transfer",
            "apply_path_status": "ready_for_bounded_transfer_review",
            "ready_for_formal_deletion": False,
            "formal_behavior_apply_allowed": False,
            "bounded_transfer_review": {
                "owner_module": "StockSelector effective scoring + RL post-processing diagnostics",
                "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
                "replacement_source": "effective_scores_rank_based",
                "replacement_policy": "rank_based_effective_score_v1",
                "behavior_delta_scope": {
                    "allowed_changes": [
                        "confidence",
                        "raw_strength",
                        "effective_selection_score",
                    ],
                    "forbidden_changes": [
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
        },
    )

    assert out["status"] == "ready_for_selector_repair_plan_readonly"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["script_added"] is False
    assert out["new_latest_or_history_added"] is False
    assert out["existing_evidence_sufficient_for_next_step"] is True
    assert out["selected_repair_traders"] == ["explorer", "opportunistic"]
    scope = out["responsibility_scope_validation"]
    assert scope["scope"] == "layer_1_selector_candidate_quality_style_fit_repair_priority"
    assert scope["status"] == "passed"
    assert scope["selected_repair_traders_covered"] is True
    assert scope["selected_repair_traders"] == ["explorer", "opportunistic"]
    assert scope["priority_handoff_claim"] == "selected_repair_priority_is_covered"
    assert scope["paired_control_evidence_status"] == "selected_pairs_need_review_or_run"
    assert scope["pair_evidence_by_selected_trader"] == [
        {
            "trader_type": "explorer",
            "review_status": "not_run",
            "adoption_recommendation": "run_paired_selector_repair_before_adopt",
            "paired_control_run_id": "",
            "candidate_run_id": "",
            "candidate_weighted_top10_avg_return": None,
            "candidate_weighted_total_score": None,
            "next_required_action": "run_or_reuse_paired_control_before_selector_adopt",
        },
        {
            "trader_type": "opportunistic",
            "review_status": "not_run",
            "adoption_recommendation": "run_paired_selector_repair_before_adopt",
            "paired_control_run_id": "",
            "candidate_run_id": "",
            "candidate_weighted_top10_avg_return": None,
            "candidate_weighted_total_score": None,
            "next_required_action": "run_or_reuse_paired_control_before_selector_adopt",
        },
    ]
    assert scope["responsibilities_in_scope"] == [
        "candidate_quality_review",
        "trader_style_matching_review",
        "next_trader_repair_priority_order",
    ]
    assert "final_portfolio_return" in scope["out_of_scope_hard_gates"]
    assert "team_gate_formal_weight" in scope["out_of_scope_hard_gates"]
    assert "formal_selector_money_improvement" in scope["does_not_claim"]
    strength_review = out["strength_explanation_supplier_review"]
    assert strength_review["status"] == "ready_for_manual_review_not_deletion"
    assert strength_review["replacement_source"] == "effective_scores_rank_based"
    assert strength_review["replacement_policy"] == "rank_based_effective_score_v1"
    assert strength_review["ready_for_formal_deletion"] is False
    assert strength_review["formal_behavior_apply_allowed"] is False
    assert strength_review["ack_meaning"] == "effective_scores_bounded_transfer_review_closed_not_deletion"
    assert strength_review["next_required_action"] == "manual_review_strength_explanation_supplier_only"
    assert "confidence" in strength_review["allowed_changes"]
    assert "orders" in strength_review["forbidden_changes"]
    assert "effective_scores_formal_deletion_allowed" in strength_review["does_not_claim"]
    assert "formal_selector_registry_change_allowed" in strength_review["does_not_claim"]
    assert out["top_weaknesses"][0]["weakness_type"] == "selector_money_first_negative"
    assert out["style_fit_mismatch_traders"] == ["explorer", "opportunistic"]
    assert out["formal_selector_model_change_allowed"] is False
    assert out["formal_selector_registry_change_allowed"] is False
    assert out["formal_selector_money_claim_allowed"] is False
    assert "no_rl_reward_observation_serving_feedback" in out["risk_bounds"]
    assert out["blockers"] == []


def test_build_responsibility_layer_1_capability_handoff_marks_effective_scores_ack_closed_not_deletion() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "by_trader": {"explorer": {"20d": -0.03}},
        },
        style_fit_shadow_report={
            "by_trader": {"explorer": {"style_fit_bucket": "mismatch"}},
        },
        upstream_selection_repair_priority={
            "selected_repair_traders": ["explorer"],
            "top_weaknesses": [{"trader_type": "explorer", "weakness_type": "selector_money_first_negative"}],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        rl_step_c_effective_scores_system_review={
            "field": "effective_scores",
            "apply_path": "bounded_responsibility_transfer",
            "apply_path_status": "ready_for_bounded_transfer_review",
            "generated_at": "2026-04-26T09:00:00+00:00",
            "ready_for_formal_deletion": False,
            "formal_behavior_apply_allowed": False,
            "bounded_transfer_review": {
                "replacement_source": "effective_scores_rank_based",
                "replacement_policy": "rank_based_effective_score_v1",
                "behavior_delta_scope": {
                    "allowed_changes": ["confidence", "raw_strength", "effective_selection_score"],
                    "forbidden_changes": ["orders", "positions", "reward", "observation", "action_space"],
                },
                "manual_review_required": True,
                "manual_review_closure_contract": {
                    "ack_meaning": "effective_scores_bounded_transfer_review_closed_not_deletion",
                },
            },
        },
        manual_review_ack={
            "version": 1,
            "ack": {
                "rl_step_c_bounded_transfer:effective_scores:2026-04-26T09:00:00+00:00": {
                    "ack_at": "2026-04-26T10:00:00+00:00",
                    "note": "reviewed strength supplier only",
                }
            },
        },
    )

    strength_review = out["strength_explanation_supplier_review"]
    assert strength_review["status"] == "manual_review_closed_not_deletion"
    assert strength_review["manual_review_item_id"] == (
        "rl_step_c_bounded_transfer:effective_scores:2026-04-26T09:00:00+00:00"
    )
    assert strength_review["manual_review_acknowledged"] is True
    assert strength_review["manual_review_status"] == "closed_not_deletion"
    assert strength_review["next_required_action"] == "ranked_symbols_readonly_precondition_recheck_only"
    closure_readout = strength_review["manual_review_closure_readout"]
    assert closure_readout["status"] == "closed_not_deletion"
    assert closure_readout["manual_review_item_id"] == (
        "rl_step_c_bounded_transfer:effective_scores:2026-04-26T09:00:00+00:00"
    )
    assert closure_readout["ack_state_source"] == "runtime_data/manual_review_ack.json"
    assert closure_readout["acknowledged"] is True
    assert closure_readout["ack_at"] == "2026-04-26T10:00:00+00:00"
    assert closure_readout["ack_note_present"] is True
    assert closure_readout["required_ack_meaning"] == (
        "effective_scores_bounded_transfer_review_closed_not_deletion"
    )
    assert "manual_review_pending_item" in closure_readout["closes_only"]
    assert "delete_effective_scores_runtime_input" in closure_readout["does_not_unlock"]
    assert closure_readout["next_allowed_work_after_ack"] == (
        "ranked_symbols_readonly_precondition_recheck_only"
    )
    assert closure_readout["formal_deletion_allowed_after_ack"] is False
    assert closure_readout["formal_behavior_apply_allowed_after_ack"] is False
    assert strength_review["ready_for_formal_deletion"] is False
    assert strength_review["formal_behavior_apply_allowed"] is False
    assert "effective_scores_formal_deletion_allowed" in strength_review["does_not_claim"]
    assert "rl_mainline_released" in strength_review["does_not_claim"]
    assert "人工已读闭环" in strength_review["headline"]


def test_build_responsibility_layer_1_capability_handoff_marks_negative_selector_pair_do_not_adopt() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {"opportunistic": {"style_fit_bucket": "mismatch"}},
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=opportunistic",
            "priority_rows": [
                {
                    "trader_type": "opportunistic",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "weighted_top10_avg_return": -0.0241,
                    "money_first_status": "negative",
                },
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        stock_selector_factor_matrix={
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__baseline",
                    "generated_at": "2026-04-21T18:26:22+00:00",
                    "record_status": "retrained_reference",
                    "experiment_domain": "",
                    "paired_control_run_id": "pair_label_o",
                    "paired_control_role": "baseline_shared",
                    "target_traders": [],
                    "stock_selection_quality_history_path": "/app/runtime_data/baseline.json",
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": -0.0074,
                                "weighted_top10_avg_return": -0.0241,
                                "weighted_status": "negative",
                            }
                        ]
                    },
                },
                {
                    "run_id": "selector_quality_repair__label_o",
                    "generated_at": "2026-04-21T19:12:44+00:00",
                    "record_status": "tested_success_pending_review",
                    "experiment_domain": "label_domain",
                    "label_domain_experiment": "label_o_tail_guard_007",
                    "trader_label_domain_experiment": "label_o_tail_guard_007",
                    "paired_control_run_id": "pair_label_o",
                    "paired_control_role": "opportunistic_label_only_delta",
                    "target_traders": ["opportunistic"],
                    "stock_selection_quality_history_path": "/app/runtime_data/candidate.json",
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": -0.0170,
                                "weighted_top10_avg_return": -0.0383,
                                "weighted_status": "negative",
                            }
                        ]
                    },
                },
            ]
        },
    )

    assert out["selector_repair_pair_review_status"] == "latest_selected_pairs_negative"
    assert out["recommended_next_action"] == "design_next_selector_repair_hypothesis_for_negative_pairs"
    assert out["tested_selector_repair_pair_reviews"][0]["review_status"] == "negative"
    assert out["tested_selector_repair_pair_reviews"][0]["adoption_recommendation"] == "do_not_adopt"
    assert out["tested_selector_repair_pair_reviews"][0]["pair_review_materiality_policy"] == (
        "selector_repair_pair_materiality_v1"
    )
    assert out["tested_selector_repair_pair_reviews"][0]["top10_delta_materiality"] == "material_negative"
    assert out["tested_selector_repair_pair_reviews"][0]["materiality_thresholds"] == {
        "weighted_top10_avg_return": 0.002,
        "weighted_total_score": 0.001,
    }
    assert abs(out["tested_selector_repair_pair_reviews"][0]["delta_weighted_top10_avg_return"] + 0.0142) < 1e-12
    assert out["rejected_selector_repair_hypotheses"][0]["trader_label_domain_experiment"] == "label_o_tail_guard_007"
    assert out["selector_repair_next_hypotheses"][0]["hypothesis_id"] == (
        "selector_opportunistic_style_horizon_weighting_v1"
    )
    assert out["selector_repair_next_hypotheses"][0]["implementation_status"] == (
        "formal_preset_ready"
    )
    assert out["selector_repair_next_hypotheses"][0]["proposed_label_contract"]["contract_status"] == (
        "formal_preset_trainable"
    )
    assert out["selector_repair_next_hypotheses"][0]["proposed_label_contract"]["return_horizon_weights"] == {
        "5d": 0.30,
        "10d": 0.35,
        "20d": 0.25,
        "60d": 0.10,
    }
    assert (
        "multi_horizon_label_builder_exists"
        in out["selector_repair_next_hypotheses"][0]["implementation_prerequisites"]
    )
    assert out["selector_repair_next_hypotheses"][0]["formal_preset_precheck"]["status"] == (
        "formal_preset_trainable_by_default"
    )
    assert out["selector_repair_next_hypotheses"][0]["formal_preset_precheck"]["evidence_strength"] == "formal_preset"
    assert out["selector_repair_next_hypotheses"][0]["formal_preset_precheck"]["dataset_precheck"] == {
        "status": "allowed_by_default",
        "required_allow_flag": "",
        "default_block_error": "",
        "dataset_semantics": (
            "shared_scan 与 iter_groups 两条入口可构建该正式多周期 label；"
            "未列入 formal family 的其他多周期标签仍需研究开关。"
        ),
    }
    assert out["selector_repair_next_hypotheses"][0]["formal_preset_precheck"]["training_precheck"] == {
        "status": "allowed_by_default",
        "required_allow_flag": "",
        "default_block_error": "",
        "training_semantics": (
            "正式训练入口不再因该 label family 返回 research_only 阻断；"
            "仍会在 manifest / factor matrix 中留痕 label family 与 paired control 来源。"
        ),
    }
    assert out["selector_repair_next_hypotheses"][0]["formal_selector_registry_change_allowed"] is False
    assert out["selector_repair_next_hypotheses"][0]["paired_control_training_allowed"] is True
    assert out["selector_repair_next_hypotheses"][0]["research_execution_entry_ready"] is True
    assert "label_o_tail_guard_007" in out["selector_repair_next_hypotheses"][0]["forbidden_repeats"]
    assert "selector_opportunistic_executable_quality_breakout_v1" in (
        out["selector_repair_next_hypotheses"][0]["forbidden_repeats"]
    )
    assert "selector_opportunistic_front_row_drawdown_guard_v1" in (
        out["selector_repair_next_hypotheses"][0]["forbidden_repeats"]
    )


def test_build_responsibility_layer_1_capability_handoff_keeps_noise_band_pair_out_of_do_not_adopt() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {"opportunistic": {"style_fit_bucket": "mismatch"}},
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=opportunistic",
            "priority_rows": [
                {
                    "trader_type": "opportunistic",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "weighted_top10_avg_return": -0.0241,
                    "money_first_status": "negative",
                }
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        stock_selector_factor_matrix={
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__baseline",
                    "generated_at": "2026-04-21T18:26:22+00:00",
                    "record_status": "retrained_reference",
                    "paired_control_run_id": "pair_noise_band",
                    "paired_control_role": "baseline_shared",
                    "target_traders": [],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": -0.0074,
                                "weighted_top10_avg_return": -0.0241,
                            }
                        ]
                    },
                },
                {
                    "run_id": "selector_quality_repair__noise_band",
                    "generated_at": "2026-04-21T19:12:44+00:00",
                    "record_status": "tested_success_pending_review",
                    "experiment_domain": "label_domain",
                    "trader_label_domain_experiment": "label_o_small_noise",
                    "paired_control_run_id": "pair_noise_band",
                    "paired_control_role": "opportunistic_label_only_delta",
                    "target_traders": ["opportunistic"],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": -0.0078,
                                "weighted_top10_avg_return": -0.0250,
                            }
                        ]
                    },
                },
            ]
        },
    )

    review = out["tested_selector_repair_pair_reviews"][0]
    assert out["selector_repair_pair_review_status"] == "pair_evidence_present_pending_review"
    assert out["recommended_next_action"] == "review_selector_repair_pair_evidence_before_any_adopt"
    assert review["review_status"] == "neutral_or_noise"
    assert review["adoption_recommendation"] == "design_next_hypothesis_or_keep_observing"
    assert review["top10_delta_materiality"] == "noise_band"
    assert review["total_score_delta_materiality"] == "noise_band"
    assert abs(review["delta_weighted_top10_avg_return"] + 0.0009) < 1e-12
    assert out["rejected_selector_repair_hypotheses"] == []
    assert out["selector_repair_next_hypotheses"] == []


def test_build_responsibility_layer_1_capability_handoff_surfaces_stable_next_hypothesis_after_negative_pair() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {"stable": {"style_fit_bucket": "neutral"}},
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=stable",
            "priority_rows": [
                {
                    "trader_type": "stable",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "weighted_top10_avg_return": -0.03,
                    "money_first_status": "negative",
                }
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        stock_selector_factor_matrix={
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__stable_baseline",
                    "generated_at": "2026-04-23T12:00:00+00:00",
                    "record_status": "retrained_reference",
                    "paired_control_run_id": "pair_stable_negative",
                    "paired_control_role": "baseline_shared",
                    "target_traders": [],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "stable",
                                "weighted_total_score": 0.0075,
                                "weighted_top10_avg_return": 0.0414,
                            }
                        ]
                    },
                },
                {
                    "run_id": "selector_quality_repair__stable_negative",
                    "generated_at": "2026-04-23T12:15:42+00:00",
                    "record_status": "tested_success_pending_review",
                    "experiment_domain": "factor_domain",
                    "feature_scope_experiment": "fscope_s",
                    "paired_control_run_id": "pair_stable_negative",
                    "paired_control_role": "stable_only_delta",
                    "target_traders": ["stable"],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "stable",
                                "weighted_total_score": -0.0296,
                                "weighted_top10_avg_return": -0.1101,
                            }
                        ]
                    },
                },
            ]
        },
    )

    review = out["tested_selector_repair_pair_reviews"][0]
    hypothesis = out["selector_repair_next_hypotheses"][0]
    assert out["selector_repair_pair_review_status"] == "latest_selected_pairs_negative"
    assert out["recommended_next_action"] == "design_next_selector_repair_hypothesis_for_negative_pairs"
    assert review["review_status"] == "negative"
    assert review["adoption_recommendation"] == "do_not_adopt"
    assert hypothesis["trader_type"] == "stable"
    assert hypothesis["hypothesis_id"] == "selector_stable_return_first_compounding_v1"
    assert hypothesis["proposed_change_kind"] == "implemented_manual_batch_after_s5_s6_negative_paired_control"
    assert hypothesis["implementation_status"] == "implemented_manual_preset_pending_paired_control"
    assert hypothesis["formal_preset_precheck"]["status"] == "formal_preset_trainable_by_default"
    assert hypothesis["formal_preset_precheck"]["evidence_strength"] == "s5_s6_negative_formal_paired_control"
    assert hypothesis["paired_control_training_allowed"] is True
    assert hypothesis["research_execution_entry_ready"] is True
    assert hypothesis["proposed_label_contract"]["contract_status"] == "formal_preset_trainable"
    assert hypothesis["proposed_label_contract"]["return_horizon_weights"] == {
        "5d": 0.05,
        "10d": 0.20,
        "20d": 0.45,
        "60d": 0.30,
    }
    assert hypothesis["proposed_label_contract"]["return_reward_caps"] == {}
    assert hypothesis["proposed_label_contract"]["paired_control_gate"]["weighted_top10_avg_return_delta_floor"] == 0.002
    assert len(hypothesis["paired_control_batch_candidates"]) == 3
    assert hypothesis["paired_control_batch_candidates"][1]["hypothesis_id"] == "selector_stable_mid_short_return_confirmation_v1"
    assert "stable_minus_crash_tail_v2" in hypothesis["forbidden_repeats"]
    assert "selector_stable_compounding_consistency_v1" in hypothesis["forbidden_repeats"]
    assert "selector_stable_drawdown_aware_compounding_quality_v2" in hypothesis["forbidden_repeats"]
    assert "selector_stable_short_mid_confirmation_floor_v1" in hypothesis["forbidden_repeats"]
    assert "selector_stable_high_certainty_trade_quality_v1" in hypothesis["forbidden_repeats"]
    assert "selector_stable_positive_rate_return_floor_v1" in hypothesis["forbidden_repeats"]


def test_build_responsibility_layer_1_capability_handoff_surfaces_explorer_new_multi_horizon_hypothesis() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {"explorer": {"style_fit_bucket": "mismatch"}},
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=explorer",
            "priority_rows": [
                {
                    "trader_type": "explorer",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "weighted_top10_avg_return": -0.0626,
                    "money_first_status": "negative",
                }
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        stock_selector_factor_matrix={
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__explorer_baseline",
                    "generated_at": "2026-04-22T01:28:50+00:00",
                    "record_status": "retrained_reference",
                    "paired_control_run_id": "pair_explorer_weak",
                    "paired_control_role": "baseline_shared",
                    "target_traders": [],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "explorer",
                                "weighted_total_score": -0.0163,
                                "weighted_top10_avg_return": -0.0650,
                            }
                        ]
                    },
                },
                {
                    "run_id": "selector_quality_repair__explorer_weak",
                    "generated_at": "2026-04-22T02:19:55+00:00",
                    "record_status": "tested_success_pending_review",
                    "experiment_domain": "label_domain",
                    "trader_label_domain_experiment": "selector_explorer_repair_confirmation_v1",
                    "paired_control_run_id": "pair_explorer_weak",
                    "paired_control_role": "explorer_label_only_delta",
                    "target_traders": ["explorer"],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "explorer",
                                "weighted_total_score": -0.0180,
                                "weighted_top10_avg_return": -0.0675,
                            }
                        ]
                    },
                },
            ]
        },
    )

    review = out["tested_selector_repair_pair_reviews"][0]
    hypothesis = out["selector_repair_next_hypotheses"][0]
    assert out["selector_repair_pair_review_status"] == "latest_selected_pairs_negative"
    assert out["recommended_next_action"] == "design_next_selector_repair_hypothesis_for_negative_pairs"
    assert review["review_status"] == "negative"
    assert review["adoption_recommendation"] == "do_not_adopt"
    assert hypothesis["trader_type"] == "explorer"
    assert hypothesis["hypothesis_id"] == "selector_explorer_repair_horizon_confirmation_v1"
    assert hypothesis["implementation_status"] == "formal_preset_ready"
    assert hypothesis["paired_control_training_allowed"] is True
    assert hypothesis["research_execution_entry_ready"] is True
    assert hypothesis["proposed_label_contract"]["return_horizon_weights"] == {
        "5d": 0.10,
        "10d": 0.30,
        "20d": 0.35,
        "60d": 0.25,
    }
    assert hypothesis["proposed_label_contract"]["hard_risk_guards"] == {
        "20d_return_floor": -0.04,
        "60d_return_floor": -0.08,
        "20d_max_drawdown_ceiling": 0.18,
        "60d_max_drawdown_ceiling": 0.28,
    }
    assert hypothesis["formal_preset_precheck"]["status"] == "formal_preset_trainable_by_default"
    assert "selector_explorer_repair_confirmation_v1" in hypothesis["forbidden_repeats"]
    assert "label_e_repair_tail_guard_008" in hypothesis["forbidden_repeats"]


def test_build_responsibility_layer_1_capability_handoff_marks_positive_research_as_production_candidate() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {"opportunistic": {"style_fit_bucket": "mismatch"}},
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "summary_line": "先修=opportunistic",
            "priority_rows": [
                {
                    "trader_type": "opportunistic",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "weighted_top10_avg_return": -0.0241,
                    "money_first_status": "negative",
                }
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        stock_selector_factor_matrix={
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__baseline",
                    "generated_at": "2026-04-23T05:28:51+00:00",
                    "record_status": "retrained_reference",
                    "paired_control_run_id": "pair_research_positive",
                    "paired_control_role": "baseline_shared",
                    "reference_kind": "paired_control_formal_reference",
                    "can_support_formal_adopt": True,
                    "target_traders": [],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": -0.0074399056,
                                "weighted_top10_avg_return": -0.0240991213,
                            }
                        ]
                    },
                },
                {
                    "run_id": "selector_quality_repair__research_positive",
                    "generated_at": "2026-04-23T06:23:27+00:00",
                    "record_status": "research_only_tested_pending_review",
                    "experiment_domain": "label_domain",
                    "label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                    "research_only_label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                    "paired_control_run_id": "pair_research_positive",
                    "paired_control_role": "opportunistic_label_only_delta",
                    "reference_kind": "paired_control_research_only_reference",
                    "can_support_formal_adopt": False,
                    "target_traders": ["opportunistic"],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": 0.0535496294,
                                "weighted_top10_avg_return": 0.1027017950,
                            }
                        ]
                    },
                },
            ]
        },
    )

    review = out["tested_selector_repair_pair_reviews"][0]
    assert out["selector_repair_pair_review_status"] == "positive_ready_for_production_candidate"
    assert out["recommended_next_action"] == "manual_adopt_positive_manifest_to_production"
    assert review["review_status"] == "positive_ready_for_production_candidate"
    assert review["adoption_recommendation"] == "manual_adopt_positive_manifest_to_production"
    assert out["selector_repair_next_hypotheses"] == []
    assert out["selector_repair_production_candidates"][0]["trader_type"] == "opportunistic"
    assert out["selector_repair_production_candidates"][0]["hypothesis_id"] == "selector_opportunistic_style_horizon_weighting_v1"


def test_build_responsibility_layer_1_capability_handoff_does_not_re_adopt_current_production() -> None:
    out = build_responsibility_layer_1_capability_handoff_summary(
        stock_selection_quality={
            "quality_run_id": "selector_quality_demo",
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        },
        style_fit_shadow_report={
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_loaded_trader_count": 4,
            "per_trader": {"opportunistic": {"style_fit_bucket": "mismatch"}},
        },
        upstream_selection_repair_priority={
            "status": "ready",
            "priority_rows": [
                {
                    "trader_type": "opportunistic",
                    "priority_tier": "high",
                    "blocking_horizons": ["20d", "60d"],
                    "weighted_top10_avg_return": -0.0241,
                    "money_first_status": "negative",
                }
            ],
        },
        responsibility_layer_1_completion={
            "status": "complete_readonly_selector_responsibility_strict_money_split",
        },
        stock_selector_factor_matrix={
            "current_production": {
                "label_version_by_trader": {
                    "opportunistic": "label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5"
                }
            },
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__research_positive",
                    "generated_at": "2026-04-23T06:23:27+00:00",
                    "record_status": "research_only_tested_pending_review",
                    "experiment_domain": "label_domain",
                    "label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                    "research_only_label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                    "paired_control_run_id": "pair_research_positive",
                    "paired_control_role": "opportunistic_label_only_delta",
                    "target_traders": ["opportunistic"],
                    "final_score_layer": {
                        "by_trader": [
                            {
                                "trader_type": "opportunistic",
                                "weighted_total_score": 0.0535496294,
                                "weighted_top10_avg_return": 0.1027017950,
                            }
                        ]
                    },
                },
            ],
        },
    )

    review = out["tested_selector_repair_pair_reviews"][0]
    assert out["selector_repair_pair_review_status"] == "selected_pairs_already_in_current_production"
    assert out["recommended_next_action"] == "monitor_current_selector_production_effect"
    assert review["review_status"] == "adopted_in_current_production"
    assert review["adoption_recommendation"] == "already_adopted_in_current_production"
    assert out["selector_repair_production_candidates"] == []
    assert out["selector_repair_next_hypotheses"] == []


def test_build_responsibility_layer_3_completion_splits_readonly_review_from_strict_enforce() -> None:
    out = build_responsibility_layer_3_completion_summary(
        position_sizing_posterior={
            "generated_at": "2026-04-21T04:39:37+00:00",
            "window_end_latest": "2026-04-17",
            "ready_for_governed_enforce": False,
            "reason": "too_few_windows_per_trader",
            "windows_used": 14,
            "traders_ready_count": 4,
            "trader_credibility_summary": {
                "status": "ready",
                "min_windows_per_trader": 12,
                "by_trader": {"stable": {"ready_horizons": 2}},
            },
            "regime_conditional_credibility": {
                "status": "missing_regime_labels",
                "regime_count": 0,
                "policy": "readonly_reference_only",
            },
            "rebalance_evidence_thresholds": {
                "status": "readonly_diagnostic",
                "threshold_source": "edge_lcb_positive_v0",
                "policy": "只读诊断，不直接触发换仓",
            },
        },
    )

    assert out["responsibility_layer"] == "layer_3_posterior_position_confidence"
    assert out["status"] == "complete_readonly_posterior_confidence_strict_enforce_split"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["posterior_step_c_review_ready"] is True
    assert out["formal_position_sizing_enforce_allowed"] is False
    assert out["ready_for_governed_enforce"] is False
    assert out["enforce_reason"] == "too_few_windows_per_trader"
    assert out["blockers"] == []
    assert "regime_conditional_credibility_status=missing_regime_labels" in out["soft_warnings"]
    assert "ready_for_governed_enforce_remains_strict" in out["risk_bounds"]
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_required_after_responsibility_handoff"
    assert "posterior_scale" in io_audit["transferred_responsibilities"]
    assert {
        row["field"] for row in io_audit["rl_inputs_to_review_before_next_reduction"]
    } == {"effective_scores", "ranked_symbols", "selection_scores_raw"}
    assert {
        row["field"] for row in io_audit["rl_outputs_to_review_before_next_reduction"]
    } == {
        "trader_intended_target_position",
        "target_position",
        "posterior_scale",
        "posterior_shrink",
        "capital_scale_hint",
    }
    guard = io_audit["posterior_feedback_guard_review"]
    assert guard["status"] == "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    assert "posterior_scale" in guard["downstream_only_fields"]
    assert guard["rl_inputs_removed_by_layer_3"] == []
    assert "portfolio_context.seat_state_snapshot" in guard["rl_inputs_retained_after_review"]
    assert "capital_scale_hint" in guard["forbidden_feedback_to_rl"]
    assert guard["candidate_inputs_for_removal"] == []
    assert guard["formal_behavior_change_allowed"] is False
    assert "posterior_outputs_can_feedback_to_rl" in io_audit["must_not_read_as"]


def test_build_responsibility_layer_4_completion_keeps_team_gate_apply_strict() -> None:
    out = build_responsibility_layer_4_completion_summary(
        team_gate_context={
            "policy_status": "ok",
            "policy_environment_count": 3,
            "policy_trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "environment": "trend_down",
            "risk_level": "medium",
            "seat_budget_status": "success",
            "seat_apply_mode_effective": "preview",
            "seat_count": 4,
            "active_seat_count": 3,
            "limited_seat_count": 1,
            "frozen_seat_count": 0,
            "performance_evidence_status": "ok",
            "risk_hard_limits_status": "ok",
        },
    )

    assert out["responsibility_layer"] == "layer_4_team_gate_trader_weight_coordination"
    assert out["status"] == "complete_readonly_team_coordination_strict_apply_split"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["team_gate_coordination_review_ready"] is True
    assert out["formal_team_weight_change_allowed"] is True
    assert out["formal_seat_budget_behavior_change_allowed"] is False
    assert out["formal_team_gate_behavior_release_status"] == (
        "released_default_market_env_weight_apply_with_fail_safe"
    )
    assert out["formal_team_gate_behavior_release_decision"] == (
        "allow_default_market_env_weight_apply_with_fail_safe"
    )
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_ready_team_gate_downstream_only"
    assert "market_env_trader_weight_policy" in io_audit["transferred_responsibilities"]
    assert "team_gate_loss_attribution" in io_audit["transferred_responsibilities"]
    assert "team_seat_budget" in [
        row["field"] for row in io_audit["team_gate_downstream_coordination_fields"]
    ]
    assert "risk_hard_limits" in [
        row["field"] for row in io_audit["team_gate_downstream_coordination_fields"]
    ]
    assert "local_intended_target_position_before_position_sizing" in [
        row["field"] for row in io_audit["rl_outputs_to_keep_for_local_trader_intent"]
    ]
    assert "formal_team_weight" in io_audit["currently_forbidden_feedback_to_rl"]
    assert "reward" in io_audit["currently_forbidden_feedback_to_rl"]
    assert "make_rl_responsible_for_team_gate_money_loss" in io_audit["currently_forbidden_changes"]
    assert "team_gate_loss_blocks_current_rl_handoff" in io_audit["must_not_read_as"]
    ws4_review = io_audit["ws4_formal_weight_and_seat_behavior_boundary_review"]
    release_confirmation = ws4_review["formal_release_confirmation"]
    assert release_confirmation["status"] == "released_default_market_env_weight_apply_with_fail_safe"
    assert release_confirmation["pre_release_review_status"] == (
        "default_apply_released_with_freshness_sample_clip_gates"
    )
    assert release_confirmation["candidate_release_mode"] == (
        "ssot_default_apply_with_freshness_sample_clip_gates"
    )
    assert release_confirmation["release_preconditions_status"] == (
        "default_apply_available_stale_or_missing_policy_noop"
    )
    existing_evidence = release_confirmation["existing_long_window_evidence_review"]
    assert existing_evidence["status"] == "not_sufficient_for_formal_release"
    assert existing_evidence["current_formal_final_summary_attached"] is False
    assert existing_evidence["temp_research_artifacts_release_basis"] is False
    assert existing_evidence["decision"] == (
        "allow_default_apply_keep_unbounded_team_weight_seat_and_risk_behavior_frozen"
    )
    assert release_confirmation["release_decision"] == (
        "allow_default_market_env_weight_apply_with_fail_safe"
    )
    assert release_confirmation["user_confirmation_recorded"] is True
    assert "long_window_compare_reviewed_for_unbounded_weight_or_seat_behavior" in (
        release_confirmation["minimum_before_unbounded_release"]
    )
    assert (
        "use_market_env_weight_policy_mode_apply_from_ssot_default"
        in release_confirmation["allowed_default_release_work"]
    )
    assert "unbounded_formal_team_weight_change_without_freshness_sample_clip_gates" in (
        release_confirmation["still_not_allowed"]
    )
    assert "unexplained_orders_or_positions_change" in release_confirmation["does_not_release"]
    assert out["blockers"] == []
    assert "team_gate_long_window_compare_required_before_unbounded_apply" in out["risk_bounds"]


def test_build_responsibility_layer_4_completion_accepts_risk_capped_for_readonly_stage() -> None:
    out = build_responsibility_layer_4_completion_summary(
        team_gate_context={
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
            "risk_hard_limits_status": "risk_capped",
        },
    )

    assert out["status"] == "complete_readonly_team_coordination_strict_apply_split"
    assert out["team_gate_coordination_review_ready"] is True
    assert out["formal_team_weight_change_allowed"] is True
    assert out["formal_seat_budget_behavior_change_allowed"] is False
    assert out["blockers"] == []
    assert "risk_hard_limits_status=risk_capped" in out["soft_warnings"]
    assert "frozen_seat_count=4" in out["soft_warnings"]


def test_build_team_gate_context_summary_surfaces_policy_quality_metadata() -> None:
    policy_raw = {
        "status": "ok",
        "generated_at": "2026-02-14T00:00:00Z",
        "window_end_latest": "2026-02-14",
        "market_env_latest": {
            "environment": "TREND_UP",
            "risk_level": "medium",
            "model_version": "quality_v1",
        },
        "quality": {
            "status": "ok",
            "source_type": "governed_safe_offline_eval_history",
            "window_end_latest": "2026-02-14",
            "window_count": 3,
            "sample_count_total": 6,
            "sample_count_by_environment": {"TREND_UP": 6},
            "sample_count_by_trader": {"stable": 2, "trend": 2, "opportunistic": 1, "explorer": 1},
            "min_sample_count_by_trader": 1,
            "all_expected_traders_have_samples": True,
            "producer_contract": "market_env_trader_weight_policy_quality_v1",
        },
        "policy": {"by_environment": {"TREND_UP": {"stable": 1}}},
        "inputs": {"trader_types": ["stable", "trend", "opportunistic", "explorer"]},
    }
    seat_budget_raw = {
        "status": "success",
        "apply_mode_effective": "preview",
        "reason": "ok",
        "seats": {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}},
        "performance_evidence": {"status": "ok"},
        "evidence_source_summary": {
            "risk_hard_limits": {
                "status": "ok",
                "permission_mode": "normal",
                "global_risk_blocked": False,
                "allow_new_buy": True,
            }
        },
        "change_reason_summary": {
            "frozen_seat_count": 0,
            "limited_seat_count": 1,
            "active_seat_count": 3,
        },
    }

    team_gate_context = build_team_gate_context_summary(policy_raw, seat_budget_raw)
    assert team_gate_context is not None
    assert team_gate_context["policy_quality_status"] == "ok"
    assert team_gate_context["policy_quality_source_type"] == "governed_safe_offline_eval_history"
    assert team_gate_context["policy_quality_window_end_latest"] == "2026-02-14"
    assert team_gate_context["policy_quality_sample_count_total"] == 6
    assert team_gate_context["policy_quality_sample_count_by_environment"] == {"TREND_UP": 6}
    assert team_gate_context["policy_quality_sample_count_by_trader"] == {
        "stable": 2,
        "trend": 2,
        "opportunistic": 1,
        "explorer": 1,
    }
    assert team_gate_context["policy_quality_all_expected_traders_have_samples"] is True
    assert team_gate_context["policy_quality_producer_contract"] == "market_env_trader_weight_policy_quality_v1"

    out = build_responsibility_layer_4_completion_summary(team_gate_context=team_gate_context)
    assert out["policy_quality_status"] == "ok"
    assert out["policy_quality_source_type"] == "governed_safe_offline_eval_history"
    assert out["policy_quality_window_end_latest"] == "2026-02-14"
    assert out["policy_quality_sample_count_total"] == 6
    assert out["policy_quality_all_expected_traders_have_samples"] is True
    assert out["policy_quality_producer_contract"] == "market_env_trader_weight_policy_quality_v1"


def test_build_responsibility_layer_4_completion_accepts_readable_unknown_normal_risk_for_readonly_stage() -> None:
    out = build_responsibility_layer_4_completion_summary(
        team_gate_context={
            "policy_status": "ok",
            "policy_environment_count": 4,
            "policy_trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "environment": "low_volatility",
            "risk_level": "medium",
            "seat_budget_status": "success",
            "seat_apply_mode_effective": "preview",
            "seat_count": 4,
            "active_seat_count": 0,
            "limited_seat_count": 4,
            "frozen_seat_count": 0,
            "performance_evidence_status": "ok",
            "risk_hard_limits_status": "unknown",
            "risk_hard_limits_permission_mode": "normal",
            "risk_hard_limits_global_risk_blocked": False,
            "risk_hard_limits_allow_new_buy": True,
            "risk_hard_limits_readable": True,
        },
    )

    assert out["status"] == "complete_readonly_team_coordination_strict_apply_split"
    assert out["team_gate_coordination_review_ready"] is True
    assert out["formal_team_weight_change_allowed"] is True
    assert out["formal_seat_budget_behavior_change_allowed"] is False
    assert out["blockers"] == []
    assert "risk_hard_limits_status=unknown_permission_mode=normal" in out["soft_warnings"]


def test_build_responsibility_layer_5_completion_keeps_rl_retention_boundary_readonly() -> None:
    out = build_responsibility_layer_5_completion_summary(
        rl_closure_readiness={
            "status": "not_ready",
            "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
            "formal_mainline_change_allowed": False,
            "step_c_review_ready": True,
            "rl_feedback_policy": "readonly_shadow_only",
        },
    )

    assert out["responsibility_layer"] == "layer_5_rl_retained_local_action_and_held_adjustment"
    assert out["status"] == "complete_rl_retention_boundary_readonly"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["rl_retention_boundary_review_ready"] is True
    assert out["formal_rl_mainline_change_allowed"] is False
    assert "local_intended_target_position_before_position_sizing" in out["retained_responsibilities"]
    assert "held_exit" in out["retained_responsibilities"]
    assert "final_team_gate_decision" in out["forbidden_feedback_to_rl"]
    output_contract = out["rl_output_default_responsibility_contract"]
    assert output_contract["status"] == "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion"
    assert "local_intended_target_position_before_position_sizing" in output_contract["retained_rl_outputs"]
    assert "trader_intended_target_position" in output_contract["legacy_learning_intent_unsupported_fields"]
    assert output_contract["long_term_retained_outputs"] == output_contract["retained_rl_outputs"]
    retained_review = output_contract["retained_rl_output_boundary_review"]
    assert retained_review["status"] == "current_phase_local_learning_intent_primary_legacy_readout_unsupported"
    assert retained_review["current_degradable_outputs"] == []
    assert "held_add" in retained_review["held_action_family_keep_as_rl_mainline_now"]
    assert "h2_is_same_direction_assist_only" in retained_review["held_action_family_reason"]
    assert "h3_or_successor_owner_has_formal_held_main_decision_contract" in retained_review["future_downgrade_only_after"]
    h3_policy = retained_review["h3_future_handoff_readiness_policy"]
    assert h3_policy["status"] == "designed_not_applied"
    assert h3_policy["money_gate_role"] == (
        "advisory_for_responsibility_handoff;hard_only_for_unbounded_capital_release_or_clear_new_damage"
    )
    assert "owner_module_and_scope_explicit_for_held_keep_reduce_exit_add" in h3_policy["responsibility_gate"]
    card_fields = h3_policy["minimal_responsibility_handoff_card_fields"]
    assert "owner_module" in card_fields["identity"]
    assert "covered_actions" in card_fields["responsibility_scope"]
    assert "latest_path" in card_fields["contracts_and_consumers"]
    assert "allowed_behavior_delta_fields" in card_fields["behavior_delta_boundary"]
    assert "forbidden_feedback_to_rl" in card_fields["rl_io_boundary"]
    assert "rollback_or_disable_path" in card_fields["safety_and_recovery"]
    assert "must_not_block_responsibility_handoff_without_attributable_damage" in card_fields["money_gate_readout"]
    assert "each_responsibility_migration_must_be_more_profitable" in h3_policy["must_not_require"]
    assert "single_window_profit_fail_blocks_role_handoff" in h3_policy["must_not_require"]
    assert "missing_owner_or_scope" in h3_policy["hard_stop_only_if"]
    assert h3_policy["formal_apply_allowed_now"] is False
    assert "downgrade_urgency" in retained_review["forbidden_now"]
    assert "held_reasoning_snapshot" in retained_review["current_degradable_explanation_only"]
    held_boundary = retained_review["held_mainline_io_boundary_review"]
    assert held_boundary["status"] == "rl_retains_held_mainline_until_h3_or_successor_formal_handoff"
    assert held_boundary["consumer_audit_status"] == "formal_consumers_found_keep_fields_until_h3_handoff_plan"
    assert "held_add" in held_boundary["current_rl_owned_held_action_family"]
    assert "target_position" in held_boundary["compat_signal_fields_not_final_decision"]
    assert "held_action_same_direction_assist" in held_boundary["already_downgraded_explanation_fields"]
    consumer_audit = held_boundary["consumer_audit"]
    assert consumer_audit["status"] == "completed_minimal_static_audit_keep_fields"
    assert "trading_plan_generation_service_order_builder" in consumer_audit["field_groups"]["target_position"]["formal_consumers"]
    assert "held_action_shadow_training_service" in consumer_audit["field_groups"]["action_hint"]["formal_consumers"]
    assert "team_seat_budget_and_evidence_snapshots" in consumer_audit["field_groups"]["seat_action_mode"]["formal_consumers"]
    assert consumer_audit["field_groups"]["held_action_family"]["current_decision"] == (
        "keep_rl_output_until_h3_or_successor_contract_signed_out"
    )
    assert consumer_audit["field_rename_or_deletion_allowed_now"] is False
    assert held_boundary["current_output_stop_or_rename_allowed"] is False
    assert "held_action_family_can_stop_rl_output_now" in held_boundary["must_not_read_as"]
    assert output_contract["future_degradable_outputs"] == []
    assert {
        item["field"] for item in output_contract["downgraded_outputs_fields_retained"]
    } == {
        "selection_scores_raw",
        "confidence",
        "raw_strength",
        "effective_selection_score",
    }
    assert "ranked_symbols" in output_contract["not_degradable_now_outputs"]
    assert output_contract["downgrade_policy"] == (
        "responsibility_can_move_before_field_deletion;formal_behavior_change_requires_separate_signout"
    )
    strength_downgrade = output_contract["strength_explanation_downgrade_review"]
    assert strength_downgrade["status"] == "default_strength_explanation_responsibility_downgraded_fields_retained"
    assert strength_downgrade["scope"] == "confidence_raw_strength_effective_selection_score_only"
    assert strength_downgrade["handoff_owner"] == "effective_scores_rank_based_strength_supplier"
    assert "confidence" in strength_downgrade["allowed_changes"]
    assert "target_position" in strength_downgrade["forbidden_changes"]
    assert "effective_scores_deletion" in strength_downgrade["forbidden_changes"]
    assert strength_downgrade["field_deletion_allowed"] is False
    assert strength_downgrade["formal_behavior_change_allowed"] is False
    assert "team_behavior_confidence" in strength_downgrade["consumer_boundary"]["must_keep_behavior_backing_fields"]
    gap = output_contract["remaining_rl_burden_gap_summary"]
    assert gap["status"] == "partial_reduction_landed_mainline_burden_reduction_not_complete"
    assert "selection_scores_raw_runtime_input_removed_signal_trace_preserved" in gap["landed_reductions"]
    assert "effective_scores_rank_based_strength_wiring_landed_not_deletion" in gap["landed_reductions"]
    assert gap["future_degradable_candidates"] == []
    assert "confidence" in gap["downgraded_responsibilities_fields_retained"]
    assert "local_intended_target_position_before_position_sizing" in gap["long_term_retained_responsibilities"]
    assert "ranked_symbols" in gap["frozen_or_not_degradable_now"]
    assert gap["rl_mainline_burden_reduction_complete"] is False
    assert "rl_mainline_burden_reduction_done" in gap["must_not_read_as"]
    assert "target_position" in output_contract["stable_signal_outputs_keep_for_now"]
    assert "orders" in output_contract["downstream_owned_outputs_not_rl_default"]
    assert output_contract["current_allowed_reduction"] == "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
    serving_review = output_contract["serving_default_inputs_review"]
    assert serving_review["status"] == "current_phase_input_slimming_audited_no_serving_default_change"
    assert serving_review["already_slimmed_runtime_inputs"][0]["field"] == "selection_scores_raw"
    assert serving_review["already_slimmed_runtime_inputs"][1]["field"] == "portfolio_context"
    assert serving_review["already_slimmed_runtime_inputs"][1]["allowed_runtime_keys"] == [
        "seat_state_snapshot"
    ]
    assert "policy_entry_final_target_or_scheduled_target_fields" in (
        serving_review["already_slimmed_runtime_inputs"][1]["blocked_feedback"]
    )
    assert "reward_observation_action_space_training_label_or_serving_default_inputs" in (
        serving_review["already_slimmed_runtime_inputs"][1]["blocked_feedback"]
    )
    assert serving_review["candidate_inputs_for_removal"] == []
    assert serving_review["formal_serving_default_change_allowed"] is False
    assert serving_review["orders_positions_or_target_position_change_allowed"] is False
    ws2_serving = serving_review["ws2_layered_review"]
    assert ws2_serving["status"] == "completed_no_serving_mainline_change"
    assert ws2_serving["model_change"] is False
    assert ws2_serving["training_change"] is False
    assert ws2_serving["latest_history_manifest_change"] is False
    assert ws2_serving["runtime_inputs_removed_now"] == []
    assert "selection_scores_raw" in ws2_serving["runtime_inputs_already_slimmed"]
    assert "effective_scores" in ws2_serving["runtime_inputs_keep_for_compat_or_fallback"]
    assert ws2_serving["observation_contract_decision"] == (
        "keep_current_observation_schema_no_feedback_from_downstream_decisions"
    )
    assert ws2_serving["training_label_decision"] == (
        "keep_current_training_label_contract_no_team_gate_or_posterior_or_h3_feedback"
    )
    assert ws2_serving["reward_decision"] == "not_reviewed_keep_frozen_until_ws6"
    assert ws2_serving["action_space_decision"] == "not_reviewed_keep_frozen_until_ws6"
    assert ws2_serving["formal_serving_mainline_change_allowed"] is False
    assert "effective_scores_can_be_deleted" in serving_review["must_not_read_as"]
    assert output_contract["downgraded_outputs_fields_retained"][1]["current_status"] == (
        "default_strength_explanation_responsibility_downgraded_keep_field"
    )
    assert output_contract["output_reduction_allowed"] is False
    assert output_contract["default_responsibility_expansion_allowed"] is False
    assert "target_position_or_action_hint_can_change" in output_contract["must_not_read_as"]
    assert "no_reward_change" in out["risk_bounds"]
    assert out["blockers"] == []


def test_build_responsibility_layers_completion_overview_reuses_existing_cards_without_script() -> None:
    out = build_responsibility_layers_completion_overview(
        responsibility_layer_1_completion={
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
        responsibility_layer_2_completion={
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
        responsibility_layer_3_completion={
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
        responsibility_layer_4_completion={
            "status": "complete_readonly_team_coordination_strict_apply_split",
            "apply_path": "bounded_responsibility_transfer",
            "rl_io_migration_audit": {
                "status": "field_level_review_ready_team_gate_downstream_only",
            },
            "blockers": [],
        },
        responsibility_layer_5_completion={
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
                        "status": "rl_retains_held_mainline_until_h3_or_successor_formal_handoff",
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
        held_action_h3_stage_completion={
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
        rl_step_c_system_reviews={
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
                        "deletion_allowed_after_precondition_recheck": False,
                            "bounded_transfer_review_allowed_after_precondition_recheck": True,
                        "formal_behavior_apply_allowed_after_precondition_recheck": False,
                    },
                },
            },
        },
    )

    assert out["status"] == "complete_all_five_layers_current_phase_readonly_overview"
    assert out["current_phase_closure_status"] == "complete_responsibility_handoff_current_phase"
    assert out["current_phase_closure_read"] == (
        "all_five_layers_responsibility_handoff_current_phase_complete_scoped_capital_behavior_released_rl_mainline_delete_training_frozen"
    )
    assert out["rl_responsibility_migration_current_phase"] == "complete_responsibility_handoff_current_phase"
    assert out["current_phase_archive_seal_status"] == (
        "sealed_current_phase_responsibility_handoff_complete"
    )
    assert out["current_phase_archive_single_read_entry"] == "responsibility_layers_completion_overview"
    assert out["current_phase_archive_stop_expanding_matrix"] is True
    assert out["formal_capital_behavior_release"] == "scoped_default_fail_safe_released_not_unbounded"
    assert out["rl_mainline_deletion_or_serving_change"] == "closed_no_additional_delete_or_stop_release"
    assert out["next_workstream"] == (
        "archive_current_phase_only_open_new_contract_for_unbounded_release_field_delete_or_training_change"
    )
    assert out["priority_1_to_3_closure"]["status"] == "complete_scoped_behavior_release_deletion_review_closed_training_contract_frozen"
    assert out["priority_1_to_3_closure"]["priority_1_money_behavior"]["status"] == "complete_scoped_fail_safe_released"
    assert out["priority_1_to_3_closure"]["priority_2_field_deletion"]["status"] == (
        "complete_legacy_learning_intent_runtime_stop_history_readout_unsupported"
    )
    assert out["priority_1_to_3_closure"]["priority_3_training_surface"]["status"] == "complete_review_closed_keep_frozen"
    reward_review = out["reward_duty_alignment_review"]
    assert reward_review["status"] == "completed_keep_current_reward_contract_frozen"
    assert reward_review["current_change_allowed"] is False
    assert reward_review["decision"] == "reward_matches_current_frozen_training_contract_no_downstream_feedback"
    assert "position_sizing_final_target_or_order_size" in (
        reward_review["migrated_responsibilities_must_not_be_rewarded_or_penalized_in_rl"]
    )
    assert "serving_default_inputs" in reward_review["protected_surfaces"]
    assert "validate_held_action_rl_feedback_request" in reward_review["existing_guardrail_contracts"]
    assert reward_review["future_reward_change_requires"] == "model_contract_first_workflow"
    assert "reward_can_be_changed_now" in reward_review["must_not_read_as"]
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["script_added"] is False
    assert out["new_latest_or_history_added"] is False
    assert out["completed_layer_count"] == 5
    assert out["incomplete_layer_count"] == 0
    assert out["all_layers_current_phase_completed"] is True
    assert out["h3_formal_override_frozen"] is True
    assert out["formal_behavior_change_allowed"] is False
    assert out["scoped_formal_behavior_release_allowed"] is True
    assert out["rl_overall_burden_reduction_claim_allowed"] is False
    burden_contract = out["handoff_first_burden_reduction_contract"]
    assert burden_contract["status"] == "current_phase_scoped_burden_reduction_complete_not_field_deletion"
    assert burden_contract["handoff_required_before_reduction"] is True
    assert burden_contract["sequence"] == [
        "non_rl_responsibility_handoff_first",
        "then_reduce_rl_input_output_or_default_responsibility",
        "scoped_money_behavior_uses_existing_fail_safe_evidence",
    ]
    assert burden_contract["minimum_landed_reduction"] == (
        "selection_scores_raw_zero_behavior_runtime_input_cleanup_plus_effective_scores_rank_based_strength_wiring"
    )
    assert burden_contract["current_allowed_claim"] == (
        "selection_scores_raw_runtime_input_removed_signal_trace_preserved;effective_scores_rank_based_strength_wiring_landed_not_deletion;learning_intent_successor_behavior_source_released;h3_guarded_all_held_signals_owner_handoff;team_gate_default_weight_apply_fail_safe;position_sizing_default_auto_fail_safe"
    )
    assert burden_contract["scoped_formal_behavior_release_allowed"] is True
    assert burden_contract["formal_behavior_change_allowed"] is False
    assert "rl_overall_burden_reduction_done" in burden_contract["must_not_read_as"]
    assert "money_weakness_blocks_readonly_handoff" in burden_contract["must_not_read_as"]
    io_policy = out["post_handoff_rl_io_review_policy"]
    assert io_policy["status"] == "required_for_each_layer_after_responsibility_handoff"
    assert "remove_from_rl_runtime_input" in io_policy["required_decisions"]
    assert io_policy["current_layer3_readout"]["status"] == (
        "field_level_review_required_after_responsibility_handoff"
    )
    assert "layer_4_team_gate_trader_weight_coordination" in io_policy["applies_to_layers"]
    assert "unchanged_field_means_responsibility_not_migrated" in io_policy["must_not_read_as"]
    progress = out["rl_responsibility_migration_progress_summary"]
    assert progress["layer_1_selector_handoff"]["field_closure_review"]["status"] == (
        "layer_1_no_additional_runtime_input_removal_now"
    )
    layer1_boundary = progress["layer_1_selector_handoff"]["effective_rl_io_boundary"]
    assert layer1_boundary["status"] == (
        "selector_handoff_applied_selection_scores_raw_removed_strength_fields_retained_no_behavior_delta"
    )
    assert layer1_boundary["runtime_inputs_removed"] == ["selection_scores_raw"]
    assert "effective_scores" in layer1_boundary["runtime_inputs_retained"]
    assert "confidence" in layer1_boundary["strength_fields_retained_for_compat"]
    assert layer1_boundary["formal_behavior_change_allowed"] is False
    assert progress["layer_4_team_gate_handoff"]["rl_io_audit_status"] == (
        "field_level_review_ready_team_gate_downstream_only"
    )
    layer4_boundary = progress["layer_4_team_gate_handoff"]["effective_rl_io_boundary"]
    assert layer4_boundary["status"] == (
        "team_gate_handoff_applied_downstream_coordination_only_no_rl_feedback"
    )
    assert "team_seat_budget_coordination" in layer4_boundary["transferred_responsibilities"]
    assert "team_seat_budget" in layer4_boundary["downstream_coordination_fields"]
    assert "formal_team_weight" in layer4_boundary["forbidden_feedback_to_rl"]
    ws4_layer4 = layer4_boundary["ws4_formal_weight_and_seat_behavior_boundary_review"]
    assert ws4_layer4["status"] == "released_default_market_env_weight_apply_with_fail_safe"
    assert ws4_layer4["formal_team_weight_change_allowed"] is True
    assert ws4_layer4["formal_seat_budget_behavior_change_allowed"] is False
    assert ws4_layer4["formal_risk_hard_limits_behavior_change_allowed"] is False
    assert "team_gate_loss_attribution" in ws4_layer4["downstream_coordination_only_fields"]
    assert "training_label" in ws4_layer4["protected_rl_surfaces"]
    assert "target_position" in ws4_layer4["protected_trading_surfaces"]
    assert ws4_layer4["long_window_compare_required_before_unbounded_behavior_release"] is True
    assert ws4_layer4["decision"] == (
        "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen"
    )
    assert progress["layer_2_style_held_handoff"]["held_mainline_io_boundary_status"] == (
        "h3_owner_handoff_applied_h2_assist_still_no_behavior_delta"
    )
    assert progress["layer_4_team_gate_handoff"]["formal_team_weight_change_allowed"] is True
    assert "rl_should_learn_final_team_weight" in progress["layer_4_team_gate_handoff"]["must_not_read_as"]
    assert progress["layer_5_rl_retention_boundary"]["remaining_gap_status"] == (
        "partial_reduction_landed_mainline_burden_reduction_not_complete"
    )
    assert progress["layer_5_rl_retention_boundary"]["strength_explanation_downgrade_status"] == (
        "default_strength_explanation_responsibility_downgraded_fields_retained"
    )
    serving_review = progress["layer_5_rl_retention_boundary"]["serving_default_inputs_review"]
    assert serving_review["candidate_inputs_for_removal"] == []
    assert serving_review["formal_serving_default_change_allowed"] is False
    assert serving_review["still_retained_or_frozen_inputs"][0]["field"] == "effective_scores"
    held_boundary = progress["layer_5_rl_retention_boundary"]["held_mainline_io_boundary_review"]
    assert held_boundary["status"] == "rl_retains_held_mainline_until_h3_or_successor_formal_handoff"
    assert held_boundary["consumer_audit"]["status"] == "completed_minimal_static_audit_keep_fields"
    assert held_boundary["current_output_stop_or_rename_allowed"] is False
    assert progress["remaining_rl_burden_gap_summary"]["rl_mainline_burden_reduction_complete"] is False
    assert progress["strength_explanation_downgrade_review"]["status"] == (
        "default_strength_explanation_responsibility_downgraded_fields_retained"
    )
    assert "ranked_symbols" in progress["remaining_rl_burden_gap_summary"]["frozen_or_not_degradable_now"]
    current_state = progress["current_rl_migration_state_by_category"]
    assert current_state["status"] == "current_phase_mainline_summary_not_formal_release"
    assert "layer_1_selector_candidate_quality_style_reference_repair_priority" in (
        current_state["transferred_responsibilities"]
    )
    assert "confidence" in current_state["downgraded_fields_retained"]
    assert "trader_intended_target_position" in current_state["retained_rl_responsibilities"]
    assert "held_exit" not in current_state["retained_rl_responsibilities"]
    assert "held_exit" in current_state["compat_fields_retained_after_h3_owner_handoff"]
    assert current_state["compat_retention_reason_after_h3_owner_handoff"] == (
        "h3_owns_held_main_decision_owner_but_current_no_behavior_delta_keeps_existing_rl_or_adapter_action_fields_for_consumers"
    )
    assert "ranked_symbols" in current_state["frozen_or_blocked"]
    assert current_state["serving_default_inputs_review_status"] == (
        "current_phase_input_slimming_audited_no_serving_default_change"
    )
    assert current_state["held_mainline_io_boundary_status"] == (
        "h3_owner_handoff_applied_fields_retained_for_compat_no_behavior_delta"
    )
    assert current_state["held_mainline_consumer_audit_status"] == (
        "completed_minimal_static_audit_keep_fields"
    )
    assert current_state["layer_1_field_closure_review_status"] == (
        "layer_1_no_additional_runtime_input_removal_now"
    )
    assert current_state["layer_3_posterior_feedback_guard_status"] == (
        "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    )
    assert current_state["layer_1_effective_io_boundary_status"] == (
        "selector_handoff_applied_selection_scores_raw_removed_strength_fields_retained_no_behavior_delta"
    )
    assert current_state["layer_3_effective_io_boundary_status"] == (
        "posterior_handoff_applied_downstream_only_no_rl_feedback_no_runtime_input_reduction"
    )
    assert current_state["layer_4_effective_io_boundary_status"] == (
        "team_gate_handoff_applied_downstream_coordination_only_no_rl_feedback"
    )
    layer3_boundary = progress["layer_3_posterior_handoff"]["effective_rl_io_boundary"]
    assert layer3_boundary["status"] == (
        "posterior_handoff_applied_downstream_only_no_rl_feedback_no_runtime_input_reduction"
    )
    assert "posterior_scale" in layer3_boundary["downstream_only_fields"]
    assert "posterior_scale" in layer3_boundary["forbidden_feedback_to_rl"]
    assert layer3_boundary["formal_behavior_change_allowed"] is False
    layer3_order_acceptance = progress["layer_3_posterior_handoff"][
        "small_scope_order_position_pre_release_acceptance"
    ]
    assert layer3_order_acceptance["status"] == (
        "passed_unit_level_nonfuture_order_position_acceptance_not_full_money_release"
    )
    assert layer3_order_acceptance["owner_module"] == "position_sizing"
    assert layer3_order_acceptance["consumer_module"] == "order_builder"
    assert layer3_order_acceptance["nonfuture_evidence_required"] is True
    assert layer3_order_acceptance["expected_mode_effective"] == "bayes_kelly"
    assert "target_position" in layer3_order_acceptance["accepted_deltas"]
    assert "buy_order_quantity" in layer3_order_acceptance["accepted_deltas"]
    manual_precheck = layer3_order_acceptance["manual_execution_precheck"]
    assert manual_precheck["status"] == "default_auto_position_sizing_release_ready_with_manual_backup"
    assert manual_precheck["max_symbols"] == 1
    assert manual_precheck["auto_submit_orders"] is True
    assert manual_precheck["user_confirmation_recorded"] is True
    assert manual_precheck["confirmation_scope"] == (
        "documented_single_symbol_layer3_position_sizing_delta_only"
    )
    assert manual_precheck["baseline_target_position"] == 0.20
    assert manual_precheck["bayes_kelly_target_position"] == 0.21
    assert manual_precheck["incremental_target_position_delta"] == 0.01
    assert manual_precheck["incremental_buy_quantity_delta"] == 100
    assert manual_precheck["incremental_buy_value_delta"] == 1000.0
    assert "confirm_incremental_buy_value_delta_is_acceptable" in (
        manual_precheck["required_human_confirmation_before_money_action"]
    )
    assert "reward" in layer3_order_acceptance["protected_rl_surfaces_unchanged"]
    assert "training_label" in layer3_order_acceptance["protected_rl_surfaces_unchanged"]
    assert layer3_order_acceptance["release_allowed_by_this_acceptance"] == (
        "default_auto_layer3_position_sizing_with_fail_safe"
    )
    assert layer3_order_acceptance["small_scope_manual_confirmation_status"] == (
        "default_auto_release_with_manual_backup_available"
    )
    assert "full_money_order_release" in layer3_order_acceptance["does_not_release"]
    assert "effective_scores_or_ranked_symbols_deletion" in (
        layer3_order_acceptance["does_not_release"]
    )
    assert current_state["h3_contract_card_status"] == "h3_formal_owner_handoff_applied_no_behavior_delta"
    assert current_state["h3_formal_owner_handoff_status"] == "applied_no_behavior_delta"
    assert current_state["held_main_decision_owner"] == "h3_independent_override"
    assert current_state["held_main_decision_owner_handoff_applied"] is True
    assert current_state["h3_formal_behavior_delta_allowed"] is False
    assert current_state["real_rl_mainline_burden_reduction_complete"] is False
    assert current_state["formal_behavior_change_allowed"] is False
    assert "h3_formal_apply_allowed" in current_state["must_not_read_as"]
    io_feasibility = progress["rl_mainline_io_deletion_feasibility"]
    assert io_feasibility["status"] == "review_complete_no_behavior_change"
    assert io_feasibility["scope"] == "already_handed_off_owner_fields_only"
    assert io_feasibility["reward_observation_action_space_reviewed"] is True
    assert io_feasibility["formal_mainline_change_allowed"] is False
    ws1_audit = io_feasibility["ws1_consumer_audit"]
    assert ws1_audit["status"] == "completed_keep_fields_no_behavior_change"
    assert ws1_audit["deletion_allowed_now"] is False
    assert ws1_audit["rename_allowed_now"] is False
    assert ws1_audit["readonly_trace_only_allowed_now"] is False
    assert ws1_audit["field_level_decision"]["effective_scores"] == (
        "keep_original_field_prepare_downgrade_only_after_consumer_signout"
    )
    assert ws1_audit["field_level_decision"]["ranked_symbols"] == (
        "keep_original_field_block_deletion_until_candidate_order_owner_handoff"
    )
    assert "trader_rl_serving_runtime_input" in ws1_audit["formal_consumers"]["effective_scores"]
    assert "team_default_behavior_confidence_strength_fallback" in (
        ws1_audit["formal_consumers"]["effective_scores"]
    )
    assert "effective_scores_rank_based_candidate_score_derivation" in (
        ws1_audit["formal_consumers"]["ranked_symbols"]
    )
    assert "ranked_symbols_formal_ordering_owner_handed_off" in ws1_audit["must_not_read_as"]
    ws1_fixture_diff = io_feasibility["ws1_strength_only_downgrade_fixture_diff"]
    assert ws1_fixture_diff["status"] == "passed_no_protected_behavior_delta"
    assert ws1_fixture_diff["files_checked"] == 25
    assert ws1_fixture_diff["allowed_signal_differences"] == 106
    assert ws1_fixture_diff["forbidden_signal_differences"] == 0
    assert ws1_fixture_diff["critical_forbidden_signal_differences"] == 0
    assert ws1_fixture_diff["order_differences"] == 0
    assert "confidence" in ws1_fixture_diff["allowed_difference_fields"]
    assert "effective_selection_score_source" in ws1_fixture_diff["allowed_difference_fields"]
    assert "orders" in ws1_fixture_diff["protected_unchanged_fields"]
    assert "target_position" in ws1_fixture_diff["protected_unchanged_fields"]
    assert ws1_fixture_diff["decision"] == (
        "effective_scores_strength_only_downgrade_can_continue_but_original_field_stays_compat"
    )
    assert ws1_fixture_diff["deletion_allowed_now"] is False
    assert ws1_fixture_diff["ranked_symbols_change_allowed_now"] is False
    assert ws1_fixture_diff["formal_behavior_delta"] is False
    ws2_layered_review = io_feasibility["ws2_rl_serving_io_mainline_layered_review"]
    assert ws2_layered_review["status"] == "completed_no_mainline_change"
    assert ws2_layered_review["formal_mainline_change_allowed"] is False
    assert ws2_layered_review["model_training_or_manifest_change"] is False
    assert ws2_layered_review["runtime_inputs_removed_now"] == []
    assert "selection_scores_raw" in ws2_layered_review["already_slimmed_runtime_inputs"]
    assert "effective_scores" in ws2_layered_review["compat_runtime_inputs_retained"]
    assert ws2_layered_review["observation_decision"] == "keep_current_schema_no_downstream_feedback"
    assert ws2_layered_review["training_label_decision"] == (
        "keep_current_contract_no_downstream_feedback"
    )
    assert ws2_layered_review["reward_decision"] == "frozen_not_in_ws2"
    assert ws2_layered_review["action_space_decision"] == "frozen_not_in_ws2"
    assert "reward" in ws2_layered_review["protected_unchanged_surfaces"]
    assert "serving_default_inputs" in ws2_layered_review["protected_unchanged_surfaces"]
    assert ws2_layered_review["decision"] == (
        "ws2_layered_review_complete_keep_rl_serving_mainline_unchanged"
    )
    ws3_h3_diff = io_feasibility["ws3_h3_held_behavior_delta_protected_field_diff"]
    assert ws3_h3_diff["status"] == "completed_no_behavior_delta_protected_fields_unchanged"
    assert ws3_h3_diff["held_owner"] == "h3_independent_override"
    assert ws3_h3_diff["behavior_delta_requested_now"] is False
    assert ws3_h3_diff["protected_field_differences"]["orders"] == 0
    assert ws3_h3_diff["protected_field_differences"]["target_position"] == 0
    assert ws3_h3_diff["protected_field_differences"]["action_hint"] == 0
    assert ws3_h3_diff["current_allowed_delta_scope"] == [
        "ssot_default_all_held_signals_guarded_all_formal_traders"
    ]
    assert ws3_h3_diff["formal_behavior_delta_allowed"] is True
    assert ws3_h3_diff["formal_behavior_delta_release_mode"] == (
        "ssot_default_guarded_all_held_signals"
    )
    assert ws3_h3_diff["default_runtime_behavior"] == "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing"
    h3_delta_candidate = ws3_h3_diff["h3_behavior_delta_release_candidate_review"]
    assert h3_delta_candidate["status"] == (
        "dry_run_contract_ready_formal_behavior_delta_still_frozen"
    )
    assert h3_delta_candidate["candidate_input_field"] == "h3_candidate_held_action"
    assert h3_delta_candidate["dry_run_output_field"] == "h3_held_behavior_delta_dry_run"
    assert h3_delta_candidate["formal_behavior_delta_allowed_now"] is False
    assert h3_delta_candidate["behavior_changed_now"] is False
    assert h3_delta_candidate["current_apply_decision"] == (
        "dry_run_only_do_not_apply_to_formal_actions"
    )
    assert "held_exit" in h3_delta_candidate["allowed_candidate_actions"]
    assert "target_position" in h3_delta_candidate["protected_fields_must_not_change_in_dry_run"]
    h3_delta_fixture = h3_delta_candidate["minimal_fixture_diff_review"]
    assert h3_delta_fixture["status"] == "passed_minimal_fixture_diff_no_protected_behavior_delta"
    assert h3_delta_fixture["fixture_case"] == "held_keep_to_held_reduce_candidate_dry_run"
    assert "h3_held_behavior_delta_dry_run" in h3_delta_fixture["allowed_signal_differences"]
    assert h3_delta_fixture["protected_plan_differences"] == 0
    assert h3_delta_fixture["protected_signal_differences"] == 0
    assert h3_delta_fixture["orders_positions_differences"] == 0
    assert h3_delta_fixture["formal_behavior_delta_allowed"] is False
    assert h3_delta_fixture["behavior_changed"] is False
    assert "h3_formal_apply_allowed" in h3_delta_fixture["must_not_read_as"]
    h3_small_apply = h3_delta_candidate["small_scope_formal_apply_contract_draft"]
    assert h3_small_apply["status"] == "released_controlled_ssot_default_all_held_signals_guarded"
    assert h3_small_apply["scope"] == "all_formal_trader_held_signal_family_delta_only"
    assert h3_small_apply["release_allowed_now"] is True
    assert h3_small_apply["formal_behavior_delta_allowed_after_draft"] is True
    assert h3_small_apply["release_mode"] == "ssot_default_guarded_all_held_signals"
    assert h3_small_apply["default_runtime_behavior"] == "ssot_all_held_signals_guarded_auto_candidate_noop_when_missing"
    assert h3_small_apply["ssot_default_config_value"] == "all_held_signals"
    assert h3_small_apply["full_h3_behavior_release_allowed"] is True
    assert h3_small_apply["candidate_owner"] == "h3_independent_override"
    assert "held_exit" in h3_small_apply["eligible_candidate_actions"]
    assert "target_position" in h3_small_apply["allowed_behavior_delta_fields_when_released"]
    assert "orders" in h3_small_apply["allowed_behavior_delta_fields_when_released"]
    assert "reward" in h3_small_apply["still_forbidden_surfaces"]
    assert "training_label" in h3_small_apply["still_forbidden_surfaces"]
    assert "order_builder_action_mapping" in h3_small_apply["required_consumer_signout_before_release"]
    assert "no_reward_observation_action_space_training_label_delta" in (
        h3_small_apply["required_evidence_before_release"]
    )
    h3_formal_fixture = h3_small_apply["single_signal_formal_apply_fixture_contract_review"]
    assert h3_formal_fixture["status"] == "passed_contract_and_runtime_manual_mode_release"
    assert h3_formal_fixture["fixture_case"] == "stable_held_keep_to_held_reduce_single_signal"
    assert h3_formal_fixture["contract_function"] == (
        "build_h3_small_scope_formal_apply_fixture_contract"
    )
    assert h3_formal_fixture["runtime_apply_enabled"] is True
    assert h3_formal_fixture["formal_apply_allowed"] is True
    assert h3_formal_fixture["formal_behavior_delta_allowed"] is True
    assert h3_formal_fixture["formal_apply_scope"] == "manual_single_stable_signal_only"
    assert h3_formal_fixture["changed_signal_count"] == 1
    assert "target_position" in h3_formal_fixture["explained_behavior_delta_fields"]
    assert "orders" in h3_formal_fixture["explained_behavior_delta_fields"]
    assert "training_label" in h3_formal_fixture["forbidden_delta_fields_checked"]
    assert h3_formal_fixture["unexplained_behavior_deltas"] == 0
    assert h3_formal_fixture["forbidden_deltas"] == 0
    assert h3_formal_fixture["profit_improvement_required"] is False
    assert "default_runtime_h3_formal_apply_enabled" in h3_formal_fixture["must_not_read_as"]
    h3_runtime_entry = h3_small_apply["runtime_small_scope_apply_entry_review"]
    assert h3_runtime_entry["status"] == "released_ssot_default_guarded_all_held_signals_mode"
    assert h3_runtime_entry["config_field"] == "TradingPlanGenerationConfig.h3_formal_apply_mode"
    assert h3_runtime_entry["class_default_value"] == "off"
    assert h3_runtime_entry["ssot_default_config_value"] == "all_held_signals"
    assert "all_held_signals" in h3_runtime_entry["non_off_modes"]
    assert h3_runtime_entry["manual_mode_scope"] == "all_formal_trader_held_signals_with_h3_candidate_target_position_or_auto_candidate"
    assert h3_runtime_entry["runtime_apply_allowed_by_ssot_default"] is True
    assert h3_runtime_entry["runtime_apply_noop_without_required_candidate"] is True
    assert h3_runtime_entry["manual_runtime_apply_allowed"] is True
    assert h3_runtime_entry["max_changed_signal_count"] == "all_eligible_held_signals"
    assert h3_runtime_entry["allowed_traders"] == ["stable", "trend", "opportunistic", "explorer"]
    assert "h3_candidate_target_position" in h3_runtime_entry["required_candidate_fields"]
    assert "h3_formal_apply_contract" in h3_runtime_entry["applied_signal_fields"]
    assert "training_label" in h3_runtime_entry["forbidden_fields_unchanged"]
    assert "unbounded_h3_formal_apply_enabled" in h3_runtime_entry["must_not_read_as"]
    assert h3_small_apply["first_apply_limit"]["max_changed_signal_count"] == "all_eligible_held_signals"
    assert h3_small_apply["first_apply_limit"]["allowed_traders"] == [
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    ]
    assert h3_small_apply["rollback_policy"] == "user_manual_project_backup_restore"
    assert "formal_h3_behavior_delta_contract_signed_out" in (
        h3_delta_candidate["required_before_any_formal_apply"]
    )
    assert "held_exit" in ws3_h3_diff["allowed_future_delta_scope_requires_new_signout"]
    assert ws3_h3_diff["decision"] == (
        "h3_ssot_default_all_held_signals_guarded_behavior_source_released"
    )
    assert "profit_improvement_required_for_owner_handoff" in ws3_h3_diff["must_not_read_as"]
    ws4_team_gate = io_feasibility["ws4_team_gate_formal_weight_and_seat_behavior_boundary_review"]
    assert ws4_team_gate["status"] == "completed_default_apply_release_with_fail_safe"
    assert ws4_team_gate["formal_team_weight_change_allowed"] is True
    assert ws4_team_gate["controlled_formal_team_weight_apply_allowed"] is True
    assert ws4_team_gate["controlled_apply_config_field"] == (
        "TradingPlanGenerationConfig.market_env_weight_policy_mode"
    )
    assert ws4_team_gate["controlled_apply_mode"] == "apply"
    assert ws4_team_gate["default_runtime_behavior"] == "ssot_apply_with_stale_or_missing_policy_noop"
    assert ws4_team_gate["ssot_default_config_value"] == "apply"
    assert ws4_team_gate["formal_seat_budget_behavior_change_allowed"] is False
    assert ws4_team_gate["formal_risk_hard_limits_behavior_change_allowed"] is False
    assert ws4_team_gate["team_gate_loss_feedback_to_rl_allowed"] is False
    assert ws4_team_gate["rl_training_label_feedback_allowed"] is False
    assert "weights_by_trader" in ws4_team_gate["allowed_behavior_delta_fields"]
    assert "orders_positions_only_when_explained_by_fresh_market_env_weight_policy_and_existing_order_guards" in (
        ws4_team_gate["allowed_behavior_delta_fields"]
    )
    assert ws4_team_gate["protected_field_differences"]["training_label"] == 0
    assert "team_seat_budget" in ws4_team_gate["downstream_only_fields"]
    assert ws4_team_gate["long_window_compare_required_before_behavior_release"] is False
    assert ws4_team_gate["long_window_compare_required_before_unbounded_or_seat_release"] is True
    team_gate_release = ws4_team_gate["formal_release_confirmation"]
    assert team_gate_release["status"] == "released_default_market_env_weight_apply_with_fail_safe"
    assert team_gate_release["pre_release_review_status"] == (
        "completed_default_apply_release"
    )
    assert team_gate_release["candidate_release_mode"] == (
        "ssot_default_apply_with_freshness_sample_clip_gates"
    )
    assert team_gate_release["release_preconditions_status"] == (
        "default_apply_available_stale_or_missing_policy_noop"
    )
    existing_evidence = team_gate_release["existing_long_window_evidence_review"]
    assert existing_evidence["status"] == "not_sufficient_for_formal_release"
    assert existing_evidence["current_formal_final_summary_attached"] is False
    assert existing_evidence["temp_research_artifacts_found"] is True
    assert existing_evidence["decision"] == "allow_default_apply_only_under_existing_freshness_sample_clip_fail_safe"
    assert team_gate_release["release_decision"] == (
        "allow_default_market_env_weight_apply_with_fail_safe"
    )
    assert team_gate_release["release_scope"] == (
        "market_env_weight_policy_mode_apply_from_ssot_default_only"
    )
    assert team_gate_release["user_confirmation_recorded"] is True
    assert "ssot_market_env_weight_policy_mode_apply_configured" in team_gate_release["minimum_before_release"]
    assert "reward_observation_action_space_training_label_unchanged" in (
        team_gate_release["minimum_before_release"]
    )
    assert "seat_budget_behavior_change" in team_gate_release["does_not_release"]
    assert "seat_budget_behavior_change" in team_gate_release["still_not_allowed"]
    assert (
        "use_market_env_weight_policy_mode_apply_from_ssot_default"
        in team_gate_release["allowed_pre_release_work"]
    )
    assert "team_gate_loss_feedback_to_rl" in team_gate_release["does_not_release"]
    assert ws4_team_gate["decision"] == (
        "team_gate_default_weight_apply_released_with_fail_safe_keep_seat_and_risk_behavior_frozen"
    )
    assert "profit_improvement_required_for_layer_4_handoff" in ws4_team_gate["must_not_read_as"]
    ws5_release = io_feasibility["ws5_orders_positions_target_position_wider_release_scope_review"]
    assert ws5_release["status"] == "completed_scope_review_released_with_fail_safe"
    assert ws5_release["current_release_allowed"] is True
    assert ws5_release["module_owner_scope_required"] is True
    assert ws5_release["module_owner_scope_declared_now"] is True
    assert ws5_release["manual_backup_restore_policy"] == "user_manual_project_backup_restore"
    module_signout = ws5_release["module_specific_signout_review"]
    assert module_signout["status"] == "released_for_position_sizing_to_order_builder_with_fail_safe"
    assert module_signout["owner"] == "position_sizing_to_order_builder"
    assert module_signout["used_for_rl_feedback"] is False
    assert "target_position" in module_signout["allowed_delta_fields"]
    assert "buy_order_quantity" in module_signout["allowed_delta_fields"]
    assert "buy_order_value" in module_signout["allowed_delta_fields"]
    assert "planned_position_shares" in module_signout["allowed_delta_fields"]
    assert "reward" in module_signout["forbidden_delta_fields"]
    assert "observation" in module_signout["forbidden_delta_fields"]
    assert "action_space" in module_signout["forbidden_delta_fields"]
    assert "training_label" in module_signout["forbidden_delta_fields"]
    assert "h3_team_gate_or_learning_intent_can_take_over_orders_positions_in_this_scope" in (
        module_signout["must_not_read_as"]
    )
    assert ws5_release["current_protected_field_differences"]["reward"] == 0
    assert ws5_release["current_protected_field_differences"]["observation"] == 0
    assert ws5_release["current_protected_field_differences"]["action_space"] == 0
    assert ws5_release["current_protected_field_differences"]["training_label"] == 0
    assert ws5_release["allowed_explained_behavior_delta_fields"] == [
        "target_position",
        "buy_order_quantity",
        "buy_order_value",
        "planned_position_shares",
    ]
    assert ws5_release["stable_contract_fields"]["target_position"] == (
        "compat_signal_field_pre_sizing_not_final_capital_decision"
    )
    assert ws5_release["stable_contract_fields"]["local_intended_target_position_before_position_sizing"] == (
        "primary_learning_intent_successor_field_for_position_sizing"
    )
    assert ws5_release["released_owner_modules"] == ["position_sizing_to_order_builder"]
    assert "team_gate_order_position_takeover_in_this_scope" in (
        ws5_release["still_not_allowed"]
    )
    assert ws5_release["decision"] == (
        "wider_orders_positions_target_position_release_scope_review_complete_released_with_fail_safe"
    )
    assert "unbounded_orders_positions_target_position_change_without_module_specific_signout" in (
        ws5_release["must_not_read_as"]
    )
    ws6_contract = io_feasibility["ws6_reward_observation_action_space_contract_review"]
    assert io_feasibility["reward_observation_action_space_reviewed"] is True
    assert ws6_contract["status"] == "completed_contract_review_keep_frozen"
    assert ws6_contract["current_change_allowed"] is False
    assert ws6_contract["model_training_or_manifest_change"] is False
    assert ws6_contract["new_model_artifact_produced"] is False
    assert ws6_contract["latest_history_manifest_overwritten"] is False
    assert ws6_contract["reward_decision"] == "keep_current_contract_no_downstream_feedback"
    assert ws6_contract["observation_decision"] == "keep_current_schema_no_downstream_feedback"
    assert ws6_contract["action_space_decision"] == "keep_current_identity_no_projection_change"
    assert ws6_contract["training_label_decision"] == (
        "keep_current_contract_no_downstream_feedback"
    )
    assert "team_gate_final_decision" in ws6_contract["forbidden_feedback_sources"]
    assert "h3_held_owner_decision" in ws6_contract["forbidden_feedback_sources"]
    assert "model_learning_objective_declared" in (
        ws6_contract["future_model_contract_first_release_requires"]
    )
    assert "training_serving_consistency_tests" in (
        ws6_contract["future_model_contract_first_release_requires"]
    )
    assert ws6_contract["decision"] == (
        "reward_observation_action_space_contract_review_complete_keep_rl_training_contract_frozen"
    )
    assert ws6_contract["next_allowed_action"] == "full_formal_release_boundary_summary_or_archive"
    assert "action_space_can_change_now" in ws6_contract["must_not_read_as"]
    io_fields = io_feasibility["field_decisions"]
    assert io_fields["selection_scores_raw"]["decision"] == "downgrade_to_readonly_trace"
    assert io_fields["selection_scores_raw"]["runtime_input_action"] == (
        "already_removed_from_rl_runtime_input"
    )
    assert io_fields["effective_scores"]["decision"] == "shared_contract_keep"
    assert io_fields["ranked_symbols"]["decision"] == "shared_contract_keep"
    assert io_fields["held_exit"]["owner_after_handoff"] == "h3_independent_override"
    assert io_fields["held_exit"]["decision"] == "compat_keep_no_behavior_delta"
    assert io_fields["local_intended_target_position_before_position_sizing"]["decision"] == (
        "primary_local_field_keep"
    )
    assert io_fields["local_intended_target_position_before_position_sizing"]["owner_after_handoff"] == (
        "learning_intent_successor_v1_primary_local_field"
    )
    assert io_fields["target_position"]["decision"] == "compat_keep_not_in_current_deletion_scope"
    assert io_feasibility["decision_counts"]["compat_keep_no_behavior_delta"] == 4
    assert io_feasibility["decision_counts"]["primary_local_field_keep"] == 1
    assert "reward_observation_action_space_can_change" in io_feasibility["must_not_read_as"]
    assert "local_* 是当前 learning-intent 主读口" in io_feasibility["human_read"]
    assert "RL 保留意图字段" not in io_feasibility["human_read"]
    release_roadmap = progress["full_formal_release_roadmap"]
    assert release_roadmap["status"] == "completed_all_workstream_boundary_reviews_no_full_release"
    assert release_roadmap["next_minimal_action"] == (
        "full_formal_release_boundary_summary_or_archive"
    )
    assert release_roadmap["ordered_workstreams"][0]["current_status"] == (
        "strength_only_fixture_diff_passed_keep_fields_compat"
    )
    assert release_roadmap["ordered_workstreams"][0]["next_allowed_action"] == (
        "keep_effective_scores_and_ranked_symbols_as_shared_contract_fields"
    )
    assert release_roadmap["ordered_workstreams"][1]["current_status"] == (
        "layered_review_complete_no_mainline_change"
    )
    assert release_roadmap["ordered_workstreams"][1]["next_allowed_action"] == (
        "keep_rl_serving_mainline_unchanged_until_formal_mainline_change_allowed"
    )
    assert release_roadmap["ordered_workstreams"][2]["current_status"] == (
        "protected_field_diff_complete_behavior_delta_not_released"
    )
    assert release_roadmap["ordered_workstreams"][2]["next_allowed_action"] == (
        "keep_h3_owner_handoff_no_behavior_delta_until_new_behavior_contract"
    )
    assert release_roadmap["ordered_workstreams"][3]["current_status"] == (
        "boundary_review_complete_formal_behavior_not_released"
    )
    assert release_roadmap["ordered_workstreams"][3]["next_allowed_action"] == (
        "keep_team_gate_formal_weight_and_seat_behavior_frozen_until_long_window_compare"
    )
    assert release_roadmap["ordered_workstreams"][4]["current_status"] == (
        "released_for_position_sizing_to_order_builder_with_fail_safe"
    )
    assert release_roadmap["ordered_workstreams"][4]["next_allowed_action"] == (
        "keep_scope_limited_to_position_sizing_to_order_builder_fail_safe_noop_or_baseline"
    )
    assert release_roadmap["ordered_workstreams"][5]["current_status"] == (
        "contract_review_complete_change_not_released"
    )
    assert release_roadmap["ordered_workstreams"][5]["next_allowed_action"] == (
        "keep_reward_observation_action_space_frozen_until_model_contract_first_workflow"
    )
    assert [row["id"] for row in release_roadmap["ordered_workstreams"]] == [
        "ws1_effective_scores_ranked_symbols_downgrade",
        "ws2_rl_serving_io_mainline_change",
        "ws3_h3_held_behavior_delta",
        "ws4_team_gate_formal_weight_and_seat_behavior",
        "ws5_orders_positions_target_position_wider_release",
        "ws6_reward_observation_action_space_change",
    ]
    assert "profit_must_improve_for_every_responsibility_handoff" in release_roadmap["must_not_read_as"]
    boundary_summary = progress["full_formal_release_boundary_summary"]
    assert boundary_summary["status"] == "archive_ready_boundary_summary_complete"
    assert boundary_summary["roadmap_status"] == (
        "completed_all_workstream_boundary_reviews_no_full_release"
    )
    assert boundary_summary["all_six_workstream_boundary_reviews_complete"] is True
    assert boundary_summary["full_formal_release_allowed"] is False
    assert boundary_summary["current_phase_archive_allowed"] is True
    assert "effective_scores_rank_based_strength_wiring_landed_keep_original_effective_scores" in (
        boundary_summary["current_phase_completed_work"]
    )
    assert "ranked_symbols_candidate_order_owner_handoff_applied_keep_field_for_trace" in (
        boundary_summary["current_phase_completed_work"]
    )
    assert (
        "orders_positions_target_position_wider_release_released_for_position_sizing_to_order_builder_with_fail_safe"
        in boundary_summary["current_phase_completed_work"]
    )
    assert "reward_observation_action_space_training_contract_review_complete_keep_frozen" in (
        boundary_summary["current_phase_completed_work"]
    )
    assert "h3_held_behavior_delta" in boundary_summary["not_released_surfaces"]
    assert "unbounded_orders_positions_target_position_action_hint_wider_delta" in (
        boundary_summary["not_released_surfaces"]
    )
    table_reuse = boundary_summary["table_reuse_and_cleanup_review"]
    assert table_reuse["status"] == "reuse_existing_tables_no_new_table"
    assert table_reuse["new_table_needed"] is False
    assert table_reuse["decision"] == (
        "extend_full_formal_release_boundary_summary_and_reuse_current_rl_io_decision_matrix"
    )
    assert "current_rl_io_decision_matrix" in table_reuse["reused_tables"]
    assert "successor_owned_output_stop_candidate_review" in table_reuse["reused_tables"]
    assert table_reuse["delete_allowed_now"] == []
    assert table_reuse["merge_allowed_now"] == []
    cleanup_rows = {row["table"]: row for row in table_reuse["old_table_cleanup_candidates"]}
    assert cleanup_rows["current_rl_io_decision_matrix"]["decision"] == (
        "keep_as_field_owner_and_deletion_ssot"
    )
    assert cleanup_rows["successor_owned_output_stop_candidate_review"]["decision"] == (
        "keep_now_future_merge_candidate"
    )
    assert cleanup_rows["successor_owned_output_stop_candidate_review"]["future_merge_target"] == (
        "current_rl_io_decision_matrix"
    )
    assert cleanup_rows["full_formal_release_boundary_summary"]["decision"] == (
        "keep_as_single_archive_readout"
    )
    assert table_reuse["future_cleanup_rule"] == (
        "only_merge_or_delete_after_consumers_are_migrated_tests_and_docs_are_updated_in_same_change"
    )
    assert boundary_summary["future_workstream_policy"]["responsibility_handoff"] == (
        "archive_current_phase_without_new_checklist"
    )
    assert boundary_summary["future_workstream_policy"]["model_contract_change"] == (
        "model_contract_first_workflow_required_before_reward_observation_action_space_change"
    )
    assert boundary_summary["next_allowed_action"] == "archive_current_phase_reuse_existing_overview"
    assert "do_not_expand_current_five_layer_matrix" in boundary_summary["stop_conditions"]
    assert "full_formal_money_release_done" in boundary_summary["must_not_read_as"]
    io_workflow = progress["rl_mainline_io_deletion_independent_workflow"]
    assert io_workflow["status"] == (
        "first_round_review_complete_only_selection_scores_raw_runtime_input_removed"
    )
    assert io_workflow["scope"] == "rl_inputs_outputs_only_no_capital_behavior_no_training_contract_change"
    first_round = io_workflow["first_round_deletion_review"]
    assert first_round["status"] == "complete_no_additional_output_stop_released"
    assert first_round["reviewed_after_archive_seal"] is True
    assert first_round["completed_runtime_input_removals"] == ["selection_scores_raw"]
    assert first_round["completed_output_stops_or_deletions"] == []
    assert first_round["approved_next_delete_or_stop_candidates"] == []
    assert first_round["current_result"] == (
        "selection_scores_raw_runtime_input_is_already_removed_but_signal_trace_stays;other_successor_owned_fields_have_no_delete_or_stop_release"
    )
    assert "effective_scores_still_required_for_runtime_candidate_context_fallback_team_default_and_review" in (
        first_round["why_no_more_deletion_now"]
    )
    assert "held_action_family_fields_still_required_by_signals_order_mapping_counts_training_and_review" in (
        first_round["why_no_more_deletion_now"]
    )
    assert first_round["next_smallest_action_if_user_wants_more_deletion"] == (
        "pick_one_field_group_and_create_replacement_consumer_contract_before_any_stop_or_rename"
    )
    assert io_workflow["consumer_gap_risk"]["risk_exists"] is True
    assert io_workflow["consumer_gap_risk"]["guardrail"] == (
        "no_field_stop_rename_or_deletion_without_successor_producer_formal_consumers_and_tests_updated_in_same_change"
    )
    assert "formal_plan_generation_missing_required_signal_fields" in (
        io_workflow["consumer_gap_risk"]["consequence"]
    )
    assert io_workflow["no_compatibility_window_policy"]["status"] == "accepted_project_not_live"
    assert io_workflow["no_compatibility_window_policy"]["rule"] == (
        "do_not_design_long_compatibility_period_or_dual_running_flow"
    )
    assert io_workflow["no_compatibility_window_policy"]["replacement_rule"] == (
        "same_change_updates_successor_producer_all_consumers_tests_and_docs_before_deletion_or_rename"
    )
    assert "no_missing_required_signal_fields" in (
        io_workflow["no_compatibility_window_policy"]["must_still_verify"]
    )
    assert io_workflow["field_admission_decisions"]["selection_scores_raw"]["current_state"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert io_workflow["field_admission_decisions"]["effective_scores"][
        "delete_or_stop_output_allowed_now"
    ] is False
    assert io_workflow["field_admission_decisions"]["ranked_symbols"]["reason"] == (
        "candidate_order_owner_handoff_applied_but_trace_fallback_empty_pool_guard_and_review_consumers_still_need_field"
    )
    assert io_workflow["field_admission_decisions"]["held_keep_reduce_exit_add"][
        "delete_or_stop_output_allowed_now"
    ] is False
    assert io_workflow["field_admission_decisions"]["held_keep_reduce_exit_add"]["next_action"] == (
        "same_change_consumer_migration_required_before_stop_or_rename"
    )
    assert io_workflow["field_admission_decisions"]["target_position_action_hint"]["next_action"] == (
        "exclude_from_rl_io_deletion_until_order_position_behavior_contract_changes"
    )
    terms = io_workflow["rl_io_output_decision_terms"]
    assert terms["status"] == "active_terms_replace_ambiguous_downgrade_wording"
    assert terms["allowed_decisions"] == [
        "rl_retains_output",
        "successor_takes_output",
        "shared_contract_keep",
        "readonly_trace_keep",
        "delete_or_stop_output",
    ]
    assert "do_not_use_downgrade_as_final_decision" in terms["rule"]
    io_matrix = io_workflow["current_rl_io_decision_matrix"]
    assert io_matrix["status"] == "complete_current_state_no_ambiguous_downgrade_wording"
    assert io_matrix["scope"] == (
        "current_rl_io_fields_only_no_capital_behavior_or_training_contract_change"
    )
    deletion_requirement = io_matrix["field_deletion_requirement_review"]
    assert deletion_requirement["status"] == (
        "legacy_learning_intent_runtime_output_stop_completed_shared_fields_still_kept"
    )
    assert deletion_requirement["release_decision"] == (
        "legacy_learning_intent_fields_stopped_keep_effective_scores_ranked_symbols_shared_contract_fields"
    )
    assert deletion_requirement["required_to_complete_fix_jiaqiang_1_current_phase"] is False
    assert deletion_requirement["safe_current_decision"] == (
        "keep_effective_scores_and_ranked_symbols_as_shared_contract_fields"
    )
    assert "effective_scores" in deletion_requirement["reviewed_fields"]
    assert "ranked_symbols" in deletion_requirement["reviewed_fields"]
    assert "selection_scores_raw_runtime_input_removed_signal_trace_preserved" in (
        deletion_requirement["released_deletion_scope"]
    )
    assert "effective_scores" in deletion_requirement["rejected_deletion_scope"]
    assert "replacement_candidate_context_contract_for_effective_scores" in (
        deletion_requirement["future_delete_requires"]
    )
    assert "field_deletion_block_means_responsibility_migration_failed" in (
        deletion_requirement["must_not_read_as"]
    )
    assert io_matrix["delete_or_stop_output_rows"] == []
    delete_audit = io_matrix["field_deletion_requirement_review"]["legacy_learning_intent_delete_audit"]
    assert delete_audit["status"] == "runtime_output_stop_completed_history_readout_support_stopped"
    assert delete_audit["delete_or_stop_allowed_now"] is True
    assert delete_audit["rename_allowed_now"] is True
    assert delete_audit["runtime_output_stop_allowed_now"] is True
    assert delete_audit["physical_delete_or_rename_allowed_now"] is False
    assert delete_audit["fields"] == [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    assert "delete_or_rename_allowed_after_card_true" in (
        delete_audit["why_keep"]
    )
    assert "explicit_delete_or_rename_workflow" in (
        delete_audit["future_delete_requires"]
    )
    assert "historical_plan_files_without_local_learning_intent_fields" in (
        delete_audit["legacy_field_usage_inventory"]["legacy_readout_unsupported"]
    )
    assert "external_or_manual_readers_must_migrate_to_local_fields" in (
        delete_audit["legacy_field_usage_inventory"]["legacy_readout_unsupported"]
    )
    retirement_precheck = delete_audit["retirement_precheck"]
    assert retirement_precheck["status"] == "runtime_output_stop_completed_after_contract_checkpoint"
    assert retirement_precheck["replacement_contract_owner"] == (
        "learning_intent_independent_producer_shadow_v1"
    )
    assert retirement_precheck["replacement_contract_status"] == (
        "behavior_consumers_apply_local_fields_legacy_runtime_outputs_stopped"
    )
    assert retirement_precheck["replacement_fields"] == [
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ]
    assert retirement_precheck["legacy_readout_status"] == (
        "legacy_history_only_unsupported_for_formal_readout"
    )
    assert "profit_path_diagnostics" in retirement_precheck["consumer_migration_inventory"]
    assert "TradingPlanArtifact_minimal_contract" in retirement_precheck["consumer_migration_inventory"]
    assert "position_sizing_reads_local_intended_target_position_before_position_sizing" in (
        retirement_precheck["completed_migration_scope"]
    )
    assert "rebalance_scheduler_reads_local_urgency_before_rebalance_scheduler" in (
        retirement_precheck["completed_migration_scope"]
    )
    assert "profit_path_diagnostics_reads_successor_source_marks_without_rl_truth" in (
        retirement_precheck["completed_migration_scope"]
    )
    assert "brief_and_review_read_source_marks_without_rl_truth" in (
        retirement_precheck["completed_migration_scope"]
    )
    assert "TradingPlanArtifact_minimal_contract_accepts_replacement_fields" in (
        retirement_precheck["completed_migration_scope"]
    )
    assert "formal_signal_contract_tests_accept_replacement_fields_without_legacy_runtime_outputs" in (
        retirement_precheck["completed_migration_scope"]
    )
    migration_plan = {row["consumer"]: row for row in retirement_precheck["consumer_migration_plan"]}
    assert migration_plan["position_sizing"]["current_read"] == (
        "local_intended_target_position_before_position_sizing"
    )
    assert migration_plan["position_sizing"]["target_read"] == (
        "local_intended_target_position_before_position_sizing"
    )
    assert migration_plan["position_sizing"]["migration_status"] == (
        "completed_default_learning_intent_successor_v1_behavior_source"
    )
    assert migration_plan["rebalance_scheduler"]["current_read"] == (
        "local_urgency_before_rebalance_scheduler"
    )
    assert migration_plan["rebalance_scheduler"]["target_read"] == (
        "local_urgency_before_rebalance_scheduler"
    )
    assert migration_plan["rebalance_scheduler"]["migration_status"] == (
        "completed_default_learning_intent_successor_v1_behavior_source"
    )
    assert migration_plan["profit_path_diagnostics"]["current_read"] == (
        "learning_intent_successor_source_marks_with_legacy_names_retained"
    )
    assert migration_plan["profit_path_diagnostics"]["target_read"] == (
        "learning_intent_successor_local_fields_no_legacy_fallback"
    )
    assert migration_plan["profit_path_diagnostics"]["migration_status"] == (
        "completed_source_marks_without_rl_truth_read"
    )
    assert migration_plan["profit_path_diagnostics"]["blocker"] == ""
    assert migration_plan["trading_plan_brief_and_review_case_pack"]["current_read"] == (
        "learning_intent_source_or_compat_order_target_snapshot_marks"
    )
    assert migration_plan["trading_plan_brief_and_review_case_pack"]["target_read"] == (
        "learning_intent_successor_local_fields_no_legacy_fallback"
    )
    assert migration_plan["trading_plan_brief_and_review_case_pack"]["migration_status"] == (
        "completed_source_marks_without_rl_truth_read"
    )
    assert migration_plan["TradingPlanArtifact_minimal_contract"]["target_read"] == (
        "replacement_learning_intent_contract_with_new_field_names"
    )
    assert migration_plan["TradingPlanArtifact_minimal_contract"]["current_read"] == (
        "replacement_learning_intent_contract_with_local_fields_primary"
    )
    assert migration_plan["TradingPlanArtifact_minimal_contract"]["migration_status"] == (
        "completed_accepts_replacement_fields_legacy_runtime_outputs_stopped"
    )
    assert migration_plan["formal_signal_contract_tests"]["current_read"] == (
        "replacement_field_presence_assertions_with_legacy_compat"
    )
    assert migration_plan["formal_signal_contract_tests"]["migration_status"] == (
        "completed_accepts_replacement_fields_legacy_runtime_outputs_stopped"
    )
    switch_order = retirement_precheck["switch_order"]
    assert [row["phase"] for row in switch_order] == [
        "behavior_consumers_first",
        "diagnostics_and_human_readouts_second",
        "contract_and_tests_last",
    ]
    assert switch_order[0]["consumers"] == ["position_sizing", "rebalance_scheduler"]
    assert switch_order[1]["consumers"] == [
        "profit_path_diagnostics",
        "trading_plan_brief_and_review_case_pack",
    ]
    assert switch_order[2]["consumers"] == [
        "TradingPlanArtifact_minimal_contract",
        "formal_signal_contract_tests",
    ]
    milestone_checkpoints = retirement_precheck["milestone_checkpoints"]
    assert [row["checkpoint"] for row in milestone_checkpoints] == [
        "behavior_checkpoint",
        "readout_checkpoint",
        "contract_checkpoint",
    ]
    assert milestone_checkpoints[0]["covers"] == ["position_sizing", "rebalance_scheduler"]
    assert milestone_checkpoints[0]["status"] == "completed"
    assert "unit_tests_cover_successor_target_urgency_and_legacy_field_stop" in (
        milestone_checkpoints[0]["evidence"]
    )
    assert milestone_checkpoints[1]["status"] == "completed"
    assert "profit_path_diagnostics_prefers_learning_intent_successor_candidate_outputs" in (
        milestone_checkpoints[1]["evidence"]
    )
    assert "brief_top_picks_uses_local_intent_fields_and_compat_order_target_snapshot_source" in (
        milestone_checkpoints[1]["evidence"]
    )
    assert milestone_checkpoints[1]["pass_when"] == (
        "diagnostics_and_brief_read_replacement_source_marks_without_treating_legacy_fields_as_rl_truth"
    )
    assert "formal_signal_contract_tests" in milestone_checkpoints[2]["covers"]
    assert milestone_checkpoints[2]["status"] == "completed"
    assert "TradingPlanArtifact_minimal_contract_accepts_local_intended_target_position_before_position_sizing" in (
        milestone_checkpoints[2]["evidence"]
    )
    assert "TradingPlanArtifact_minimal_contract_accepts_local_urgency_before_rebalance_scheduler" in (
        milestone_checkpoints[2]["evidence"]
    )
    acceptance_card = retirement_precheck["milestone_acceptance_card"]
    assert acceptance_card["status"] == "runtime_output_stop_passed_history_readout_support_stopped"
    assert acceptance_card["behavior_checkpoint_pass"] == (
        "position_sizing_and_rebalance_scheduler_read_replacement_fields_without_orders_positions_or_training_surface_delta"
    )
    assert acceptance_card["behavior_checkpoint_status"] == "passed"
    assert acceptance_card["readout_checkpoint_pass"] == (
        "profit_path_and_brief_review_read_replacement_source_marks_without_treating_legacy_fields_as_rl_truth"
    )
    assert acceptance_card["readout_checkpoint_status"] == "passed"
    assert acceptance_card["contract_checkpoint_pass"] == (
        "artifact_contract_and_signal_tests_accept_replacement_fields_after_legacy_runtime_outputs_stopped"
    )
    assert acceptance_card["contract_checkpoint_status"] == "passed"
    assert acceptance_card["delete_or_rename_allowed_after_card"] is True
    assert retirement_precheck["current_safe_action"] == (
        "use_local_learning_intent_fields_mark_legacy_readout_unsupported"
    )
    io_matrix_rows = {row["field_group"]: row for row in io_matrix["rows"]}
    assert io_matrix_rows["selection_scores_raw"]["decision"] == "readonly_trace_keep"
    assert io_matrix_rows["selection_scores_raw"]["field_retention"] == (
        "signal_trace_retained_runtime_input_removed"
    )
    assert io_matrix_rows["confidence_raw_strength_effective_selection_score"]["decision"] == (
        "successor_takes_output"
    )
    assert io_matrix_rows["confidence_raw_strength_effective_selection_score"]["owner_now"] == (
        "effective_scores_rank_based_strength_supplier"
    )
    assert io_matrix_rows["effective_scores"]["decision"] == "shared_contract_keep"
    assert io_matrix_rows["effective_scores"]["owner_now"] == (
        "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier"
    )
    assert io_matrix_rows["effective_scores"]["field_retention"] == (
        "formal_runtime_candidate_context_and_fallback_retained_strength_owner_handoff_applied"
    )
    assert io_matrix_rows["effective_scores"]["field_deletion_required_for_current_phase"] is False
    assert io_matrix_rows["effective_scores"]["delete_or_stop_output_allowed"] is False
    assert io_matrix_rows["ranked_symbols"]["owner_now"] == "deterministic_candidate_order_successor"
    assert io_matrix_rows["ranked_symbols"]["field_retention"] == (
        "formal_candidate_order_context_retained_zero_behavior_owner_handoff"
    )
    assert io_matrix_rows["ranked_symbols"]["field_deletion_required_for_current_phase"] is False
    assert io_matrix_rows["trader_intended_target_position_urgency_trader_local_action_intent"][
        "decision"
    ] == "successor_takes_output"
    assert io_matrix_rows["trader_intended_target_position_urgency_trader_local_action_intent"][
        "field_retention"
    ] == "local_learning_intent_fields_primary_legacy_runtime_outputs_stopped"
    assert io_matrix_rows["trader_intended_target_position_urgency_trader_local_action_intent"][
        "deletion_audit_status"
    ] == "runtime_output_stop_completed_history_readout_support_stopped"
    assert "profit_path_diagnostics" in io_matrix_rows[
        "trader_intended_target_position_urgency_trader_local_action_intent"
    ]["formal_consumers_primary_read"]
    assert io_matrix_rows["target_position_action_hint_signal_action"]["decision"] == (
        "shared_contract_keep"
    )
    assert io_matrix_rows["target_position_action_hint_signal_action"]["field_retention"] == (
        "stable_signal_contract_retained_for_position_sizing_order_builder_training_and_review"
    )
    assert io_matrix_rows["held_keep_reduce_exit_add"]["decision"] == "successor_takes_output"
    assert io_matrix_rows["held_keep_reduce_exit_add"]["field_retention"] == (
        "shared_contract_keep_no_behavior_delta"
    )
    assert io_matrix_rows["orders_positions_reward_observation_action_space_training_label"][
        "behavior_change_allowed"
    ] is False
    io_closure = io_workflow["mainline_io_reduction_closure"]
    assert io_closure["status"] == (
        "closed_current_round_one_runtime_input_slimmed_no_output_stop_released"
    )
    assert "selection_scores_raw_removed_from_rl_runtime_input_signal_trace_preserved" in (
        io_closure["already_landed_reductions"]
    )
    assert "portfolio_context_guard_blocks_downstream_terminal_like_feedback" in (
        io_closure["already_landed_reductions"]
    )
    assert io_closure["current_delete_or_stop_release"]["completed_output_stops_or_deletions"] == []
    assert io_closure["current_delete_or_stop_release"]["approved_next_delete_or_stop_candidates"] == []
    assert "effective_scores" in io_closure["stop_rechecking_field_groups_until_new_contract_is_requested"]
    assert "ranked_symbols" in io_closure["stop_rechecking_field_groups_until_new_contract_is_requested"]
    assert "orders" in io_closure["must_not_feed_back_to_rl"]
    assert "reward" in io_closure["must_not_feed_back_to_rl"]
    assert "new_replacement_candidate_context_contract_for_effective_scores" in (
        io_closure["next_valid_work"]
    )
    assert "rl_outputs_can_stop_now" in io_closure["must_not_read_as"]
    core_retained = io_workflow["core_rl_retained_output_review"]
    assert core_retained["status"] == "successor_takes_behavior_source_local_fields_primary_legacy_readout_unsupported"
    assert core_retained["decision"] == "successor_takes_behavior_source_use_local_fields_stop_legacy_fallback"
    assert core_retained["fields"] == [
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ]
    assert core_retained["legacy_fields"] == [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    assert core_retained["successor_owner_available_now"] is True
    assert core_retained["successor_owner"] == "learning_intent_independent_producer_shadow_v1"
    assert core_retained["owner_now"] == "learning_intent_successor_for_behavior_source_local_fields_primary"
    assert core_retained["legacy_field_policy"] == "history_fixture_external_reader_readout_unsupported_not_rl_behavior_owner"
    learning_intent_review = core_retained["learning_intent_successor_contract_review"]
    assert learning_intent_review["status"] == "released_behavior_source_successor_local_fields_primary_legacy_readout_unsupported"
    assert learning_intent_review["field_group"] == (
        "trader_intended_target_position_urgency_trader_local_action_intent"
    )
    assert learning_intent_review["current_owner"] == "learning_intent_independent_producer_shadow_v1"
    assert learning_intent_review["primary_fields"] == [
        "local_intended_target_position_before_position_sizing",
        "local_urgency_before_rebalance_scheduler",
        "local_action_intent_before_h3_team_gate_orders",
    ]
    assert learning_intent_review["successor_contract_available_now"] is True
    assert "position_sizing_final_target_position" in (
        learning_intent_review["candidate_successors_rejected_as_replacements"]
    )
    assert "held_action_shadow_training_samples" in (
        learning_intent_review["formal_consumers_requiring_local_fields"]
    )
    assert "historical_plan_files_without_local_learning_intent_fields" in (
        learning_intent_review["legacy_field_consumers_readout_unsupported"]
    )
    assert learning_intent_review["delete_or_stop_allowed_now"] is False
    assert learning_intent_review["rename_allowed_now"] is False
    assert learning_intent_review["new_field_added"] is True
    feasibility_pre_review = learning_intent_review["feasibility_pre_review"]
    assert feasibility_pre_review["status"] == "successor_contract_released_for_behavior_source"
    assert feasibility_pre_review["decision"] == (
        "use_learning_intent_successor_for_position_sizing_and_rebalance_scheduler_behavior_source"
    )
    assert feasibility_pre_review["candidate_contract_id"] == "rebalance_scheduler_intent_adapter_candidate_v1"
    assert feasibility_pre_review["candidate_contract_status"] == "candidate_contract_not_released"
    assert feasibility_pre_review["recommended_minimal_candidate_owner"] == (
        "rebalance_scheduler_intent_adapter_candidate_only"
    )
    assert "position_sizing_final_target_position" in feasibility_pre_review["not_valid_successors_now"]
    assert "reward_observation_action_space_training_label_unchanged" in (
        feasibility_pre_review["minimum_contract_before_release"]
    )
    consumer_plan = feasibility_pre_review["consumer_migration_plan"]
    assert consumer_plan["position_sizing"]["release_required_read"] == (
        "local_intended_target_position_before_position_sizing"
    )
    assert "position_sizing_final_target_position" in consumer_plan["position_sizing"]["must_not_read_from"]
    assert consumer_plan["rebalance_scheduler"]["release_required_read"] == (
        "local_intended_target_position_and_local_urgency_before_scheduler"
    )
    assert "desired_delta_position" in consumer_plan["rebalance_scheduler"]["must_not_read_from"]
    assert "policy_entry_score" in consumer_plan["policy_entry_context"]["must_not_read_from"]
    assert "h3_final_held_decision" in consumer_plan["held_action_evidence"]["must_not_read_from"]
    assert "formal_team_weight" in consumer_plan["learned_fields_team_summary"]["must_not_read_from"]
    assert consumer_plan["held_action_shadow_training_samples"]["migration_action_before_release"] == (
        "replace_context_source_only_reward_observation_action_space_training_label_unchanged"
    )
    assert "orders_or_positions" in consumer_plan["trading_plan_brief_and_review_case_pack"]["must_not_read_from"]
    sample_precheck = feasibility_pre_review["readonly_candidate_sample_precheck"]
    assert sample_precheck["status"] == "formal_signal_and_diagnostics_readonly_trace_attached_not_released"
    assert sample_precheck["builder"] == (
        "build_rebalance_scheduler_intent_adapter_candidate_readonly_sample"
    )
    assert sample_precheck["formal_signal_trace_field"] == (
        "learning_intent_successor_candidate_readonly_sample"
    )
    assert sample_precheck["diagnostics_trace_field"] == (
        "learning_intent_successor_candidate_readonly_trace"
    )
    assert sample_precheck["readonly_consumers_attached"] == [
        "position_sizing",
        "rebalance_scheduler",
        "held_action_shadow_training_samples",
        "trading_plan_brief_and_review_case_pack",
    ]
    closure = sample_precheck["readonly_consumer_attachment_closure"]
    assert closure["status"] == "current_scope_readonly_consumers_attached_not_released"
    assert closure["attached_consumer_count"] == 4
    assert closure["current_scope_complete"] is True
    assert closure["successor_released"] is False
    assert closure["old_rl_intent_fields_still_required"] is False
    assert closure["behavior_change_allowed"] is False
    assert closure["reward_observation_action_space_training_label_changed"] is False
    assert "local_intended_target_position_before_position_sizing" in (
        sample_precheck["candidate_outputs"]
    )
    assert "local_intended_target_position_before_position_sizing" in sample_precheck["allowed_source_fields"]
    assert "policy_entry_score" in sample_precheck["forbidden_sources"]
    assert "orders_or_positions" in sample_precheck["forbidden_sources"]
    assert sample_precheck["release_allowed_now"] is False
    assert sample_precheck["safe_action_now"] == "use_local_learning_intent_fields_mark_legacy_readout_unsupported"
    named_release_review = feasibility_pre_review["named_successor_release_review"]
    assert named_release_review["status"] == "released_behavior_source_successor_local_fields_primary_legacy_fields_unsupported"
    assert named_release_review["named_candidate_owner"] == (
        "learning_intent_independent_producer_shadow_v1"
    )
    independent_gap = named_release_review["independent_producer_gap_review"]
    assert independent_gap["status"] == "independent_producer_available_behavior_source_released"
    assert independent_gap["candidate_is_independent_producer"] is True
    assert independent_gap["current_candidate_source"] == "pre_rl_prediction_context_without_current_rl_intent_fields"
    assert independent_gap["release_decision"] == (
        "release_behavior_source_for_position_sizing_and_rebalance_scheduler_use_local_fields_stop_legacy_fallback"
    )
    assert "position_sizing.learning_intent_successor_v1" in (
        independent_gap["released_consumers"]
    )
    source_plan = named_release_review["minimal_independent_producer_source_plan"]
    assert source_plan["status"] == "behavior_source_successor_released_for_position_sizing_and_rebalance_scheduler"
    assert source_plan["recommended_source"] == (
        "canonical_prediction_adapter_learning_fields_hook_v2_shadow_only"
    )
    assert source_plan["shadow_sample_builder"] == "build_learning_intent_independent_producer_shadow_sample"
    assert "training_manifest_path" in source_plan["allowed_inputs"]
    assert "trader_intended_target_position" in source_plan["forbidden_inputs"]
    assert "position_sizing_final_target_position" in source_plan["forbidden_inputs"]
    assert source_plan["first_consumer_scope"] == (
        "diagnostics_only_position_sizing_rebalance_scheduler_training_policy_and_review_before_any_behavior_use"
    )
    assert source_plan["readonly_consumers_attached"] == [
        "position_sizing",
        "rebalance_scheduler",
        "held_action_shadow_training_samples",
        "policy_entry_context_summary_only",
        "learned_fields_team_summary_summary_only",
        "trading_plan_brief_and_review_case_pack",
    ]
    independent_closure = source_plan["readonly_consumer_attachment_closure"]
    assert independent_closure["status"] == (
        "shadow_diagnostics_successor_released_current_scope_behavior_not_released"
    )
    assert independent_closure["attached_consumer_count"] == 6
    assert independent_closure["current_scope_complete"] is True
    assert independent_closure["used_for_behavior"] is True
    assert independent_closure["successor_released"] is True
    assert independent_closure["release_scope"] == (
        "behavior_source_for_position_sizing_and_rebalance_scheduler_old_field_names_retained"
    )
    assert independent_closure["old_rl_intent_fields_still_required"] is False
    shadow_eval = named_release_review["shadow_zero_behavior_evaluation"]
    assert shadow_eval["status"] == "superseded_by_explicit_behavior_source_release_unit_scope"
    assert shadow_eval["successor_release_decision_after_shadow"] == (
        "release_behavior_source_for_position_sizing_and_rebalance_scheduler"
    )
    assert "position_sizing" in shadow_eval["consumers_checked"]
    assert "rebalance_scheduler" in shadow_eval["consumers_checked"]
    assert "held_action_shadow_training_samples" in shadow_eval["consumers_checked"]
    assert "policy_entry_context_summary_only" in shadow_eval["consumers_checked"]
    assert "trading_plan_brief_and_review_case_pack" in shadow_eval["consumers_checked"]
    assert "target_position" in shadow_eval["protected_behavior_fields"]
    assert shadow_eval["why_not_released"] == []
    behavior_precheck = named_release_review["behavior_release_admission_review"]
    assert behavior_precheck["status"] == "behavior_source_release_allowed_and_unit_signed_out"
    assert behavior_precheck["producer_requirement_status"] == (
        "met_by_learning_intent_independent_producer_shadow_v1"
    )
    assert behavior_precheck["behavior_source_can_switch_now"] is True
    assert behavior_precheck["old_rl_intent_fields_still_formal_behavior_source"] is False
    assert behavior_precheck["fixture_diff_status"] == (
        "explicit_unit_diff_signed_out_position_sizing_and_rebalance_scheduler"
    )
    assert behavior_precheck["remaining_blockers"] == []
    assert "reward" in behavior_precheck["must_stay_unchanged"]
    assert "training_label" in behavior_precheck["must_stay_unchanged"]
    assert "position_sizing_final_target_position" in behavior_precheck["must_not_read_from"]
    assert "orders" in behavior_precheck["must_not_read_from"]
    assert behavior_precheck["release_decision"] == (
        "switch_behavior_source_for_position_sizing_and_rebalance_scheduler_keep_legacy_field_names"
    )
    assert named_release_review["release_decision"] == (
        "release_behavior_source_successor_keep_legacy_field_names"
    )
    assert named_release_review["successor_released"] is True
    assert named_release_review["successor_release_scope"] == (
        "behavior_source_for_position_sizing_and_rebalance_scheduler_old_field_names_retained"
    )
    assert named_release_review["old_rl_intent_fields_still_required"] is False
    assert named_release_review["behavior_change_allowed"] is True
    assert named_release_review["reward_observation_action_space_training_label_changed"] is False
    assert named_release_review["specific_blockers"] == []
    assert "candidate_does_not_yet_produce_pre_downstream_local_intent_without_rl_old_fields" not in (
        named_release_review["specific_blockers"]
    )
    assert "independent_or_upstream_non_rl_producer_for_local_intent_fields" in (
        named_release_review["minimum_release_requirements"]
    )
    assert feasibility_pre_review["safe_action_now"] == "do_not_delete_or_rename;record_stop_condition_only"
    assert "learning_intent_successor_owner_named" in (
        learning_intent_review["required_before_any_output_stop_or_rename"]
    )
    assert learning_intent_review["next_action"] == (
        "keep_legacy_field_names_no_delete_or_rename_after_behavior_source_release"
    )
    assert core_retained["field_retention_decision"] == "successor_takes_behavior_source_legacy_runtime_outputs_stopped"
    assert core_retained["delete_or_stop_output_allowed_now"] is False
    assert "rebalance_scheduler" in core_retained["consumers_still_need"]
    assert "held_action_shadow_training_samples" in core_retained["consumers_still_need"]
    assert "position_sizing_loses_legacy_field_name_compatibility_before_all_consumers_migrate" in (
        core_retained["specific_consequence_if_stopped_now"]
    )
    assert "policy_entry_score" in core_retained["forbid_replacement_by"]
    assert "position_sizing_final_target_can_replace_trader_intended_target_position" in (
        core_retained["must_not_read_as"]
    )
    assert core_retained["only_future_release_path"] == (
        "consumer_migration_contract_then_delete_or_rename_legacy_learning_intent_fields_in_same_change"
    )
    held_output = io_workflow["held_action_family_output_decision_review"]
    assert held_output["status"] == "successor_takes_output_fields_retained_no_behavior_delta"
    assert held_output["decision"] == "successor_takes_output"
    assert held_output["owner_after"] == "h3_independent_override"
    assert held_output["field_retention_decision"] == "shared_contract_keep"
    assert held_output["behavior_change_allowed"] is False
    assert held_output["delete_or_stop_output_allowed_now"] is False
    assert "order_builder_action_mapping" in held_output["formal_consumers_still_read"]
    assert "held_action_shadow_training_samples" in held_output["formal_consumers_still_read"]
    assert "signals_lose_explicit_held_keep_reduce_exit_add_action_family" in (
        held_output["specific_consequence_if_stopped_now"]
    )
    assert "training_and_review_cases_cannot_separate_h3_owner_handoff_from_behavior_delta" in (
        held_output["specific_consequence_if_stopped_now"]
    )
    assert "held_action_family_consumer_action" in held_output["retained_signal_fields"]
    assert "held_action_family_can_stop_now" in held_output["must_not_read_as"]
    assert held_output["only_future_release_path"] == (
        "release_h3_behavior_delta_or_new_held_contract_then_update_all_formal_consumers_tests_and_docs_in_same_change"
    )
    shared_signal_contract = io_workflow["target_position_action_hint_shared_signal_contract_review"]
    assert shared_signal_contract["status"] == "shared_signal_contract_signed_out_not_rl_only_output"
    assert shared_signal_contract["decision"] == "shared_contract_keep_not_delete_or_stop"
    assert shared_signal_contract["field_retention_decision"] == "shared_contract_keep"
    assert shared_signal_contract["delete_or_stop_output_allowed_now"] is False
    assert shared_signal_contract["target_position_current_role"] == (
        "compat_signal_field_pre_sizing_not_final_capital_decision"
    )
    assert shared_signal_contract["action_hint_current_role"] == (
        "runtime_row_hint_for_signal_action_mapping_not_final_order_decision"
    )
    assert shared_signal_contract["delete_or_rename_allowed_now"] is False
    assert shared_signal_contract["behavior_change_allowed"] is False
    assert "order_builder" in shared_signal_contract["formal_consumers_still_read"]
    assert "held_action_shadow_training_samples" in shared_signal_contract["formal_consumers_still_read"]
    assert "order_builder_loses_target_position_for_order_delta" in (
        shared_signal_contract["specific_consequence_if_stopped_now"]
    )
    assert shared_signal_contract["rl_retained_responsibility"] == []
    assert "local_intended_target_position_before_position_sizing" in shared_signal_contract["successor_supplied_local_fields"]
    assert shared_signal_contract["local_intended_target_position_role"] == (
        "primary_learning_intent_successor_field_for_position_sizing"
    )
    assert "orders" in shared_signal_contract["not_rl_responsibility"]
    assert "position_sizing_final_target_position" in shared_signal_contract["forbid_feedback_to_rl"]
    assert "target_position_is_rl_final_money_decision" in shared_signal_contract["must_not_read_as"]
    assert shared_signal_contract["only_future_release_path"] == (
        "module_specific_order_position_behavior_contract_then_update_all_formal_consumers_in_same_change"
    )
    strength_owner = io_workflow["strength_explanation_field_owner_review"]
    assert strength_owner["status"] == "successor_takes_output_fields_retained"
    assert strength_owner["fields"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert strength_owner["owner_after"] == "effective_scores_rank_based_strength_supplier"
    assert strength_owner["old_field_names_retained"] is True
    assert strength_owner["rename_or_stop_output_allowed_now"] is False
    assert strength_owner["decision"] == "successor_takes_output"
    strength_contract = strength_owner["replacement_consumer_contract"]
    assert strength_contract["status"] == "released_owner_source_contract_old_fields_retained"
    assert strength_contract["contract_scope"] == (
        "confidence_raw_strength_effective_selection_score_strength_explanation_only"
    )
    assert strength_contract["successor_owner"] == "effective_scores_rank_based_strength_supplier"
    assert strength_contract["consumer_read_order"] == [
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert strength_contract["behavior_backing_fields"] == [
        "team_behavior_confidence",
        "team_behavior_strength",
    ]
    assert "held_action_shadow_training_samples" in strength_contract["old_fields_still_required_by"]
    assert "position_sizing_confidence_fallback" in strength_contract["old_fields_still_required_by"]
    assert "rebalance_scheduler_policy_entry_fallback" in strength_contract["old_fields_still_required_by"]
    assert strength_contract["rename_or_stop_release_allowed_now"] is False
    assert strength_contract["delete_or_stop_output_allowed_now"] is False
    assert strength_contract["next_release_requirement"] == (
        "define_replacement_strength_value_contract_before_renaming_or_stopping_old_fields"
    )
    consumer_readiness = strength_owner["consumer_readiness_review"]
    assert consumer_readiness["status"] == "owner_source_contract_ready_old_strength_values_still_required"
    assert consumer_readiness["review_scope"] == "formal_strength_explanation_consumers_only"
    assert "trader_rl_serving_signal_rows" in consumer_readiness["owner_source_contract_read_ready"]
    assert "signal_generation_export" in consumer_readiness["owner_source_contract_read_ready"]
    assert "formal_signal_contract" in consumer_readiness["owner_source_contract_read_ready"]
    assert "formal_evidence_summary" in consumer_readiness["owner_source_contract_read_ready"]
    assert "held_action_shadow_training_samples" in consumer_readiness["owner_source_contract_read_ready"]
    assert "position_sizing_confidence_fallback" in consumer_readiness["owner_source_contract_read_ready"]
    assert "rebalance_scheduler_policy_entry_fallback" in consumer_readiness["owner_source_contract_read_ready"]
    training_trace = consumer_readiness["training_trace_contract_readiness"]
    assert training_trace["status"] == "owner_source_contract_read_ready_old_strength_values_required"
    assert training_trace["consumer"] == "held_action_shadow_training_samples"
    assert training_trace["old_strength_values_still_required"] is True
    assert training_trace["feature_cols_or_labels_changed"] is False
    assert consumer_readiness["governance_readout_contract_ready"] == [
        "trading_plan_brief",
        "review_case_pack",
    ]
    assert "team_signals_rank_based_behavior_guard" in (
        consumer_readiness["behavior_backing_read_ready"]
    )
    assert "position_sizing_confidence_fallback" not in (
        consumer_readiness["still_reads_old_strength_fields"]
    )
    assert "formal_signal_contract" not in consumer_readiness["still_reads_old_strength_fields"]
    assert "held_action_shadow_training_samples" not in (
        consumer_readiness["still_reads_old_strength_fields"]
    )
    assert "position_sizing_confidence_fallback" in (
        consumer_readiness["old_strength_value_consumers_requiring_retention"]
    )
    assert "rebalance_scheduler_policy_entry_fallback" in (
        consumer_readiness["old_strength_value_consumers_requiring_retention"]
    )
    value_review = consumer_readiness["old_strength_value_replacement_contract_review"]
    assert value_review["status"] == (
        "review_complete_no_replacement_value_contract_ready_keep_old_fields"
    )
    assert value_review["reviewed_old_value_fields"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "strength_explanation_owner" in value_review["available_metadata_not_numeric_replacement"]
    assert value_review["old_fields_retention_decision"] == "shared_stable_signal_value_keep"
    assert value_review["delete_or_rename_allowed_now"] is False
    assert value_review["behavior_change_allowed"] is False
    assert "replacement_numeric_strength_value_contract_exists" in (
        value_review["required_before_any_stop_or_rename"]
    )
    assert value_review["next_action"] == (
        "stop_strength_value_deletion_attempt_until_replacement_numeric_contract_is_requested"
    )
    formal_contract_readiness = consumer_readiness["formal_signal_contract_readiness"]
    assert formal_contract_readiness["status"] == (
        "owner_source_contract_accepted_old_strength_fields_required"
    )
    assert formal_contract_readiness["rename_or_stop_allowed_now"] is False
    assert formal_contract_readiness["old_field_requirement"] == (
        "confidence_raw_strength_effective_selection_score_remain_stable_signal_values"
    )
    assert consumer_readiness["consumer_migration_completion"] == (
        "owner_source_contract_ready_old_strength_values_still_required"
    )
    assert consumer_readiness["next_smallest_action"] == (
        "define_replacement_strength_value_contract_before_any_old_field_stop_or_rename"
    )
    assert "strength_explanation_owner" in strength_owner["signal_owner_fields"]
    assert "target_position" in strength_owner["protected_fields_unchanged"]
    assert "effective_scores_can_be_deleted" in strength_owner["must_not_read_as"]
    assert "confidence_raw_strength_effective_selection_score_can_stop_now" in (
        strength_owner["must_not_read_as"]
    )
    assert strength_owner["next_action"] == (
        "keep_old_field_names_and_require_all_strength_consumers_to_read_owner_source_contract_before_any_stop_or_rename"
    )
    consumer_signout = io_workflow["consumer_signout_review"]
    assert consumer_signout["status"] == "effective_scores_and_ranked_symbols_shared_contract_keep_no_deletion"
    assert consumer_signout["effective_scores"]["decision"] == "shared_contract_keep_not_delete_or_stop"
    effective_context_review = consumer_signout["effective_scores"]["replacement_candidate_context_review"]
    assert effective_context_review["status"] == (
        "review_complete_no_replacement_candidate_context_ready_keep_shared_contract"
    )
    assert effective_context_review["scope"] == (
        "runtime_candidate_context_and_fallback_not_strength_explanation"
    )
    assert "strength_explanation_supply_for_confidence_raw_strength_effective_selection_score" in (
        effective_context_review["already_replaced_scope"]
    )
    assert "rl_runtime_candidate_context" in effective_context_review["not_replaced_scope"]
    assert effective_context_review["candidate_replacement_available_now"] is False
    assert effective_context_review["delete_or_stop_allowed_now"] is False
    assert effective_context_review["new_field_added"] is False
    assert "replacement_candidate_context_contract_named" in (
        effective_context_review["required_before_any_runtime_input_deletion"]
    )
    effective_context_plan = effective_context_review["consumer_migration_plan"]
    assert effective_context_plan["trader_rl_serving_runtime_input"]["required_replacement_read"] == (
        "replacement_candidate_context_scores"
    )
    assert "effective_scores_rank_based_strength_fields_only" in (
        effective_context_plan["trader_rl_serving_runtime_input"]["must_not_read_from"]
    )
    assert effective_context_plan["runtime_candidate_score_fallback"]["required_replacement_read"] == (
        "replacement_candidate_context_scores_with_same_symbol_coverage"
    )
    assert "confidence" in effective_context_plan["runtime_candidate_score_fallback"]["must_not_read_from"]
    assert "formal_team_weight" in effective_context_plan["team_default_behavior_backing"]["must_not_read_from"]
    assert "strength_explanation_owner_metadata_only" in (
        effective_context_plan["step_c_system_review"]["must_not_read_from"]
    )
    assert "orders" in effective_context_plan["trading_plan_brief_and_review_case_pack"]["must_not_read_from"]
    assert effective_context_review["next_action"] == (
        "keep_effective_scores_shared_contract_no_more_deletion_review_until_replacement_candidate_context_is_requested"
    )
    assert consumer_signout["effective_scores"]["deletion_allowed_now"] is False
    assert "team_default_behavior_confidence_strength_fallback" in (
        consumer_signout["effective_scores"]["migrated_consumers"]
    )
    assert "trader_rl_serving_runtime_input" in (
        consumer_signout["effective_scores"]["formal_consumers_requiring_field_retention"]
    )
    assert "none_for_strength_explanation_current_phase" in (
        consumer_signout["effective_scores"]["formal_consumers_still_to_migrate"]
    )
    assert consumer_signout["held_action_family"]["stop_or_rename_allowed_now"] is False
    assert "trading_plan_generation_signals" in (
        consumer_signout["held_action_family"]["formal_consumers_still_to_migrate"]
    )
    assert consumer_signout["ranked_symbols"]["successor_owner"] == (
        "deterministic_candidate_order_successor"
    )
    assert consumer_signout["ranked_symbols"]["decision"] == "shared_contract_keep_not_delete_or_stop"
    ranked_trace_review = consumer_signout["ranked_symbols"][
        "replacement_trace_fallback_contract_review"
    ]
    assert ranked_trace_review["status"] == (
        "review_complete_no_replacement_trace_fallback_contract_ready_keep_shared_contract"
    )
    assert ranked_trace_review["current_owner"] == "deterministic_candidate_order_successor"
    assert ranked_trace_review["current_field_role"] == (
        "shared_candidate_order_trace_fallback_empty_pool_guard_step_c_brief_review"
    )
    assert "candidate_order_owner_for_explicit_ranked_symbols_entry" in (
        ranked_trace_review["already_replaced_scope"]
    )
    assert "candidate_order_fallback_and_empty_pool_guard" in (
        ranked_trace_review["not_replaced_scope"]
    )
    assert ranked_trace_review["replacement_trace_fallback_contract_available_now"] is False
    assert ranked_trace_review["delete_or_stop_allowed_now"] is False
    assert ranked_trace_review["new_field_added"] is False
    assert "replacement_trace_fallback_contract_named" in (
        ranked_trace_review["required_before_any_field_deletion"]
    )
    ranked_trace_plan = ranked_trace_review["consumer_migration_plan"]
    assert ranked_trace_plan["trader_rl_serving_runtime_input"]["required_replacement_read"] == (
        "replacement_ranked_symbols_trace_context"
    )
    assert "deterministic_candidate_order_successor_only" in (
        ranked_trace_plan["trader_rl_serving_runtime_input"]["must_not_read_from"]
    )
    assert ranked_trace_plan["candidate_order_fallback_and_empty_pool_guard"][
        "required_replacement_read"
    ] == "replacement_ranked_symbols_fallback_context_with_empty_pool_guard"
    assert "shadow_ranked_symbols_sample" in (
        ranked_trace_plan["candidate_order_fallback_and_empty_pool_guard"]["must_not_read_from"]
    )
    assert ranked_trace_plan["trace_and_original_runtime_input_count"][
        "required_replacement_read"
    ] == "replacement_ranked_symbols_trace_count_and_original_input_audit"
    assert "candidate_order_owner_metadata_only" in (
        ranked_trace_plan["step_c_system_review"]["must_not_read_from"]
    )
    assert "orders" in ranked_trace_plan["trading_plan_brief_and_review_case_pack"]["must_not_read_from"]
    assert ranked_trace_review["next_action"] == (
        "keep_ranked_symbols_shared_contract_no_more_deletion_review_until_replacement_trace_fallback_contract_is_requested"
    )
    assert "none_for_owner_handoff_current_phase" in (
        consumer_signout["ranked_symbols"]["formal_consumers_still_to_migrate"]
    )
    assert "candidate_order_fallback_and_empty_pool_guard" in (
        consumer_signout["ranked_symbols"]["formal_consumers_requiring_field_retention"]
    )
    ranked_owner_review = io_workflow["ranked_symbols_candidate_order_owner_review"]
    assert ranked_owner_review["status"] == "formal_owner_handoff_applied_zero_behavior_guarded"
    assert ranked_owner_review["current_owner"] == "deterministic_candidate_order_successor"
    assert ranked_owner_review["owner_before"] == "rl_serving_formal_runtime_input"
    assert ranked_owner_review["owner_handoff_allowed_now"] is True
    assert ranked_owner_review["owner_handoff_applied"] is True
    assert ranked_owner_review["runtime_input_deletion_allowed_now"] is False
    assert ranked_owner_review["blocks_effective_scores_runtime_input_deletion"] is False
    assert "delete_or_empty_ranked_symbols_runtime_input" in ranked_owner_review["forbidden_now"]
    assert "use_deterministic_candidate_order_as_formal_rl_runtime_candidate_order_under_explicit_ranked_symbols_entry" in ranked_owner_review["allowed_now"]
    ranked_successor_contract = io_workflow[
        "ranked_symbols_candidate_order_successor_contract_review"
    ]
    assert ranked_successor_contract["status"] == (
        "formal_successor_contract_released_zero_behavior_guarded"
    )
    assert ranked_successor_contract["field"] == "ranked_symbols"
    assert ranked_successor_contract["current_owner"] == "deterministic_candidate_order_successor"
    assert ranked_successor_contract["owner_before"] == "rl_serving_formal_runtime_input"
    assert ranked_successor_contract["candidate_successor_contract_status"] == (
        "released_for_explicit_ranked_symbols_entry"
    )
    assert ranked_successor_contract["formal_owner_handoff_allowed_now"] is True
    assert ranked_successor_contract["formal_owner_handoff_applied_now"] is True
    assert ranked_successor_contract["runtime_input_deletion_allowed_now"] is False
    assert ranked_successor_contract["blocks_effective_scores_runtime_input_deletion"] is False
    assert ranked_successor_contract["why_not_profit_gate"] == (
        "candidate_order_handoff_is_released_by_contract_and_zero_behavior_guard_not_by_profit_requirement"
    )
    assert "successor_owner_named_as_formal_candidate_order_owner" in (
        ranked_successor_contract["released_contract_items"]
    )
    assert "replacement_trace_and_fallback_contract_must_exist_before_field_deletion" in (
        ranked_successor_contract["remaining_before_field_deletion"]
    )
    assert "candidate_order_fallback_and_empty_pool_guard" in (
        ranked_successor_contract["formal_consumers_requiring_field_retention_before_deletion"]
    )
    assert "use_successor_candidate_order_for_rl_runtime_under_explicit_ranked_symbols_entry" in (
        ranked_successor_contract["allowed_now"]
    )
    assert "delete_or_empty_ranked_symbols_runtime_input" in (
        ranked_successor_contract["forbidden_now"]
    )
    assert ranked_successor_contract["next_smallest_actual_handoff_step"] == (
        "keep_shared_contract_field_no_more_owner_handoff_work"
    )
    migration_plan = io_workflow["same_change_consumer_migration_plan"]
    assert migration_plan["status"] == (
        "effective_scores_strength_consumer_read_applied_held_action_family_consumer_read_applied_no_delete_or_rename"
    )
    assert migration_plan["scope"] == "effective_scores_and_held_action_family_only"
    assert migration_plan["effective_scores"]["migration_decision"] == (
        "strength_consumer_read_migrated_no_runtime_input_deletion"
    )
    assert migration_plan["effective_scores"]["successor_read_source"] == (
        "effective_scores_rank_based_strength_fields_only"
    )
    assert migration_plan["effective_scores"]["replacement_consumer_contract_status"] == (
        "released_owner_source_contract_old_fields_retained"
    )
    assert migration_plan["effective_scores"]["replacement_consumer_contract_ref"] == (
        "rl_mainline_io_deletion_independent_workflow.strength_explanation_field_owner_review.replacement_consumer_contract"
    )
    assert migration_plan["effective_scores"]["applied_consumer_fields"] == [
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
        "effective_selection_score_source",
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
        "team_behavior_confidence",
        "team_behavior_strength",
    ]
    effective_consumers = {
        row["consumer"]: row
        for row in migration_plan["effective_scores"]["consumers_to_update_in_same_change"]
    }
    assert effective_consumers["trader_rl_serving_runtime_input"]["target_read"] == (
        "keep_original_effective_scores_as_shared_candidate_context_until_replacement_context_contract_exists"
    )
    assert effective_consumers["trader_rl_serving_runtime_input"]["delete_after_update"] is False
    assert effective_consumers["formal_evidence_summary_and_brief_review_case_pack"][
        "target_read"
    ] == "strength_supplier_status_and_original_field_retirement_status"
    assert migration_plan["effective_scores"]["current_blockers"] == [
        "ranked_symbols_field_still_required_for_trace_and_remaining_consumers",
        "step_c_system_review_still_explains_original_field_decision",
    ]
    assert migration_plan["held_action_family"]["migration_decision"] == (
        "successor_takes_output_fields_retained_no_stop_or_rename"
    )
    assert migration_plan["held_action_family"]["successor_read_source"] == (
        "held_main_decision_owner_h3_independent_override_and_h3_held_main_decision"
    )
    assert migration_plan["held_action_family"]["applied_consumer_fields"] == [
        "held_action_family_output_decision",
        "held_action_family_field_retention",
        "held_action_family_consumer_source",
        "held_action_family_consumer_action",
    ]
    held_consumers = {
        row["consumer"]: row
        for row in migration_plan["held_action_family"]["consumers_to_update_in_same_change"]
    }
    assert held_consumers["trading_plan_generation_signals"]["target_read"] == (
        "held_action_family_consumer_action_from_h3_held_main_decision_with_existing_seat_action_mode_unchanged"
    )
    assert held_consumers["trading_plan_generation_signals"]["stop_after_update"] is False
    assert held_consumers["trading_plan_generation_evidence_tests"]["target_read"] == (
        "h3_owner_handoff_fields_plus_unchanged_seat_action_mode_counts"
    )
    assert "h3_behavior_delta_not_released" in (
        migration_plan["held_action_family"]["current_blockers"]
    )
    assert "stop_or_rename_not_requested_after_consumer_read_migration" in (
        migration_plan["held_action_family"]["current_blockers"]
    )
    assert "update_all_consumers_in_same_patch" in (
        migration_plan["same_change_execution_requirements"]
    )
    assert migration_plan["deletion_or_rename_allowed_after_this_plan"] is False
    assert migration_plan["next_action"] == (
        "keep_effective_scores_and_ranked_symbols_until_replacement_candidate_context_trace_and_fallback_contract_exists"
    )
    assert "held_action_family_can_stop_now" in migration_plan["must_not_read_as"]
    stop_candidate = io_workflow["successor_owned_output_stop_candidate_review"]
    assert stop_candidate["status"] == "review_complete_no_stop_candidate_released"
    assert stop_candidate["scope"] == "successor_owned_outputs_only"
    assert stop_candidate["result"] == "no_current_delete_or_stop_output_candidate"
    assert stop_candidate["reviewed_field_groups"] == [
        "effective_scores",
        "confidence_raw_strength_effective_selection_score",
        "ranked_symbols",
        "held_keep_reduce_exit_add",
    ]
    strength_stop = stop_candidate["strength_explanation_fields"]
    assert strength_stop["decision"] == "successor_takes_output_but_keep_existing_fields"
    assert strength_stop["owner_now"] == "effective_scores_rank_based_strength_supplier"
    assert strength_stop["stop_or_delete_allowed_now"] is False
    assert "formal_signal_contract" in strength_stop["formal_consumers_still_read"]
    assert "signals_lose_strength_explanation_fields" in (
        strength_stop["specific_consequence_if_stopped_now"]
    )
    effective_scores_stop = stop_candidate["effective_scores_field"]
    assert effective_scores_stop["decision"] == (
        "strength_owner_handoff_applied_but_keep_existing_shared_contract_field"
    )
    assert effective_scores_stop["owner_now"] == (
        "shared_contract_original_field_with_effective_scores_rank_based_strength_supplier"
    )
    assert effective_scores_stop["stop_or_delete_allowed_now"] is False
    assert "runtime_candidate_context_and_fallback" in (
        effective_scores_stop["formal_consumers_still_read"]
    )
    assert "rl_runtime_loses_original_candidate_score_context" in (
        effective_scores_stop["specific_consequence_if_stopped_now"]
    )
    ranked_stop = stop_candidate["ranked_symbols_field"]
    assert ranked_stop["decision"] == (
        "successor_takes_candidate_order_owner_but_keep_existing_field"
    )
    assert ranked_stop["owner_now"] == "deterministic_candidate_order_successor"
    assert ranked_stop["stop_or_delete_allowed_now"] is False
    assert "candidate_order_fallback_and_empty_pool_guard" in (
        ranked_stop["formal_consumers_still_read"]
    )
    assert "step_c_and_review_readouts_lose_field_retention_evidence" in (
        ranked_stop["specific_consequence_if_stopped_now"]
    )
    held_stop = stop_candidate["held_action_family_fields"]
    assert held_stop["decision"] == "successor_takes_output_but_keep_existing_held_contract"
    assert held_stop["owner_now"] == "h3_independent_override"
    assert held_stop["stop_or_delete_allowed_now"] is False
    assert "order_builder_action_mapping" in held_stop["formal_consumers_still_read"]
    assert "held_action_counts_and_reasoning_snapshots_break" in (
        held_stop["specific_consequence_if_stopped_now"]
    )
    assert stop_candidate["next_action"] == (
        "do_not_recheck_these_stop_candidates_until_replacement_consumer_contract_or_h3_behavior_delta_is_requested"
    )
    assert "profit_gate_blocked_responsibility_transfer" in stop_candidate["must_not_read_as"]
    assert "all_formal_consumers_signed_out_or_migrated" in (
        io_workflow["required_before_any_actual_deletion"]
    )
    assert "same_change_tests_and_docs_updated" in (
        io_workflow["required_before_any_actual_deletion"]
    )
    assert "compatibility_period_or_trace_field_declared" not in (
        io_workflow["required_before_any_actual_deletion"]
    )
    assert "orders_positions_target_position_action_hint_unchanged" in (
        io_workflow["required_before_any_actual_deletion"]
    )
    assert io_workflow["current_safe_action"] == (
        "no_additional_field_deletion_pick_one_replacement_contract_if_continuing"
    )
    assert io_workflow["next_recommended_workstream"] == (
        "choose_one_field_group_for_replacement_consumer_contract_before_any_stop_or_rename"
    )
    assert "rl_outputs_can_stop_now" in io_workflow["must_not_read_as"]
    assert progress["layer_2_style_held_handoff"]["h3_formal_owner_handoff"]["status"] == (
        "applied_no_behavior_delta"
    )
    assert progress["layer_2_style_held_handoff"]["held_mainline_io_boundary_status"] == (
        "h3_owner_handoff_applied_h2_assist_still_no_behavior_delta"
    )
    assert progress["layer_2_style_held_handoff"]["claim"] == (
        "style_fit_h2_same_direction_assist_plus_h3_held_main_decision_owner_handoff_no_behavior_delta"
    )
    h3_effective_boundary = progress["layer_5_rl_retention_boundary"]["h3_owner_handoff_effective_boundary"]
    assert h3_effective_boundary["status"] == (
        "h3_owner_handoff_applied_fields_retained_for_compat_no_behavior_delta"
    )
    assert h3_effective_boundary["held_main_decision_owner"] == "h3_independent_override"
    assert "held_exit" in h3_effective_boundary["compat_fields_retained"]
    assert h3_effective_boundary["formal_behavior_delta_allowed"] is False
    h3_ws3 = h3_effective_boundary["ws3_protected_field_diff"]
    assert h3_ws3["status"] == "completed_no_behavior_delta_protected_fields_unchanged"
    assert h3_ws3["behavior_delta_requested_now"] is False
    assert "target_position" in h3_ws3["protected_unchanged_fields"]
    assert "held_add" in h3_ws3["allowed_future_delta_scope_requires_new_signout"]
    assert h3_ws3["current_field_stop_or_rename_allowed"] is False
    assert h3_ws3["formal_behavior_delta_allowed"] is False
    target_contract = out["target_position_semantic_contract"]
    assert target_contract["status"] == "stable_signal_field_not_rl_final_decision"
    assert target_contract["rl_intent_field"] == "local_intended_target_position_before_position_sizing"
    assert target_contract["signal_role_field"] == "target_position_role"
    assert target_contract["expected_signal_role"] == "compat_signal_field_pre_sizing_not_final_capital_decision"
    assert target_contract["rl_intent_role_field"] == "local_intended_target_position_role"
    assert target_contract["expected_rl_intent_role"] == "primary_learning_intent_successor_field_for_position_sizing"
    assert "posterior_shrink" in target_contract["position_sizing_adjustment_fields"]
    assert "rl_final_capital_decision" in target_contract["must_not_read_as"]
    output_contract = out["rl_output_default_responsibility_contract"]
    assert output_contract["status"] == "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion"
    assert output_contract["current_allowed_reduction"] == "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
    assert output_contract["output_reduction_allowed"] is False
    assert output_contract["default_responsibility_expansion_allowed"] is False
    assert "target_position_or_action_hint_can_change" in output_contract["must_not_read_as"]
    step_c_matrix = out["step_c_field_matrix"]
    assert step_c_matrix["status"] == "embedded_in_existing_five_layer_overview"
    assert step_c_matrix["new_readboard_added"] is False
    assert step_c_matrix["field_reuse_policy"]["rule"] == (
        "responsibility_handoff_does_not_imply_field_deletion"
    )
    assert step_c_matrix["field_reuse_policy"]["deletion_requires"] == [
        "ready_for_formal_deletion_true",
        "formal_behavior_apply_allowed_scope_explicit",
        "no_formal_consumer_still_needs_trace_or_fallback",
        "orders_positions_reward_observation_action_space_training_label_unchanged_or_separately_signed_out",
    ]
    assert step_c_matrix["by_field"]["selection_scores_raw"]["field_status"] == "zero_behavior_cleanup_applied"
    assert step_c_matrix["by_field"]["selection_scores_raw"]["action_allowed"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert step_c_matrix["by_field"]["selection_scores_raw"]["responsibility_layers"] == [
        "layer_1_selector_candidate_quality_style_fit_repair_priority",
        "layer_5_rl_runtime_input_boundary",
    ]
    assert "audit_and_rollback_trace" in step_c_matrix["by_field"]["selection_scores_raw"][
        "served_capabilities"
    ]
    assert step_c_matrix["by_field"]["selection_scores_raw"]["runtime_cleanup_contract"] == (
        "trader_rl_serving_adapter_drops_runtime_selection_scores_raw_preserves_signal_selection_score_raw"
    )
    assert step_c_matrix["by_field"]["effective_scores"]["field_status"] == "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    assert step_c_matrix["by_field"]["effective_scores"]["deletion_policy"] == (
        "not_deletable_after_strength_wiring_ready_for_bounded_transfer_review_only"
    )
    assert "fallback_to_original_effective_scores" in step_c_matrix["by_field"]["effective_scores"][
        "served_capabilities"
    ]
    assert step_c_matrix["by_field"]["ranked_symbols"]["field_status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert step_c_matrix["by_field"]["ranked_symbols"]["action_allowed"] == (
        "formal_owner_handoff_applied_no_deletion"
    )
    assert step_c_matrix["by_field"]["ranked_symbols"]["deletion_policy"] == (
        "formal_owner_handoff_applied_but_field_not_deletable_until_remaining_consumers_cleanup"
    )
    assert step_c_matrix["final_status_summary"]["selection_scores_raw"]["final_read"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert step_c_matrix["final_status_summary"]["effective_scores"]["final_read"] == (
        "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    )
    assert step_c_matrix["final_status_summary"]["ranked_symbols"]["final_read"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    freeze = step_c_matrix["current_phase_freeze_confirmation"]
    assert freeze["status"] == "closed_current_phase_keep_effective_scores_and_ranked_symbols_frozen"
    assert freeze["effective_scores"]["deletion_allowed"] is False
    assert freeze["effective_scores"]["formal_behavior_apply_allowed"] is False
    assert freeze["ranked_symbols"]["deletion_allowed"] is False
    assert freeze["ranked_symbols"]["bounded_transfer_allowed"] is True
    assert freeze["ranked_symbols"]["formal_behavior_apply_allowed"] is False
    assert freeze["current_phase_closure_decision"] == (
        "stop_expanding_step_c_field_work_keep_existing_overview_only"
    )
    assert "ranked_symbols_field_can_be_deleted" in freeze["must_not_read_as"]
    next_plan = step_c_matrix["next_readonly_review_plan"]
    assert next_plan["status"] == "ranked_symbols_owner_handoff_applied_continue_remaining_consumer_cleanup"
    assert next_plan["current_landed_reduction"] == (
        "selection_scores_raw_runtime_input_removed_output_trace_preserved;effective_scores_rank_based_strength_wiring_landed"
    )
    assert next_plan["ordered_next_fields"] == ["ranked_symbols"]
    assert "清理剩余消费者旧读法" in next_plan["headline"]
    assert next_plan["by_field"]["effective_scores"]["next_allowed_action"] == (
        "keep_formal_deletion_blocked_validate_plan_level_delta_only"
    )
    assert next_plan["by_field"]["effective_scores"]["current_read"] == (
        "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    )
    assert "delete_effective_scores_runtime_input" in next_plan["by_field"]["effective_scores"][
        "still_forbidden"
    ]
    assert next_plan["by_field"]["ranked_symbols"]["next_allowed_action"] == (
        "remaining_consumer_cleanup_before_field_deletion"
    )
    assert next_plan["by_field"]["ranked_symbols"]["current_read"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert "empty_candidate_pool" in next_plan["by_field"]["ranked_symbols"]["still_forbidden"]
    assert next_plan["formal_behavior_change_allowed"] is False
    assert next_plan["ready_for_formal_deletion_allowed_now"] is False
    assert "rl_mainline_released" in next_plan["must_not_read_as"]
    acceptance_sources = step_c_matrix["readonly_acceptance_sources"]
    assert acceptance_sources["effective_scores_manual_review_closure_readout"]["status"] == "closed_not_deletion"
    assert (
        acceptance_sources["effective_scores_manual_review_closure_readout"]["manual_review_acknowledged"]
        is True
    )
    assert acceptance_sources["ranked_symbols_owner_handoff_precondition_recheck"][
        "precondition_recheck_result"
    ] == "closed_not_deletion_owner_handoff_applied_keep_field"
    assert "effective_scores_review_is_not_formal_deletion" in step_c_matrix["misread_guardrails"]
    progress = out["rl_responsibility_migration_progress_summary"]
    assert progress["status"] == "ready_for_next_readonly_review"
    assert progress["layer_1_selector_handoff"]["formal_money_or_registry_change_allowed"] is False
    assert progress["layer_1_selector_handoff"]["rl_io_audit_status"] == (
        "field_level_review_ready_no_additional_deletion"
    )
    assert progress["layer_2_style_held_handoff"]["h3_independent_override_allowed"] is False
    assert progress["layer_3_posterior_handoff"]["status"] == (
        "readonly_posterior_handoff_complete_enforce_split"
    )
    assert progress["layer_3_posterior_handoff"]["posterior_step_c_review_ready"] is True
    assert progress["layer_3_posterior_handoff"]["formal_position_sizing_enforce_allowed"] is False
    assert progress["layer_3_posterior_handoff"]["ready_for_governed_enforce"] is False
    assert progress["layer_3_posterior_handoff"]["posterior_feedback_guard_review"]["status"] == (
        "posterior_outputs_downstream_only_no_rl_runtime_input_reduction"
    )
    assert "unbounded_position_sizing_release" in progress["layer_3_posterior_handoff"]["must_not_read_as"]
    assert (
        "formal_position_sizing_enforce_allowed"
        not in progress["layer_3_posterior_handoff"]["must_not_read_as"]
    )
    assert progress["step_c_reduction_state"]["landed_reduction"] == (
        "selection_scores_raw_runtime_input_removed_output_trace_preserved;effective_scores_rank_based_strength_wiring_landed"
    )
    assert "effective_scores_formal_deletion" in progress["step_c_reduction_state"]["not_landed_reduction"]
    final_readout = progress["final_acceptance_readout"]
    assert final_readout["status"] == "reuse_existing_overview_no_new_checklist"
    assert final_readout["single_read_entry"] == "responsibility_layers_completion_overview"
    assert final_readout["closure_decision_locked"] is True
    assert final_readout["current_phase_acceptance"] == "responsibility_handoff_current_phase_complete"
    assert final_readout["archive_decision"] == "archive_current_phase_responsibility_handoff_complete"
    archive_seal = final_readout["archive_seal"]
    assert archive_seal["status"] == "sealed_current_phase_responsibility_handoff_complete"
    assert archive_seal["scope"] == "five_layer_responsibility_handoff_current_phase_only"
    assert archive_seal["single_read_entry"] == "responsibility_layers_completion_overview"
    assert archive_seal["stop_current_matrix_expansion"] is True
    assert archive_seal["new_table_added"] is False
    assert archive_seal["formal_capital_behavior_release"] == "not_released"
    assert archive_seal["rl_mainline_io_deletion_release"] == "not_released"
    assert archive_seal["next_workstream_rule"] == (
        "only_open_separate_workstream_for_formal_capital_behavior_or_rl_mainline_io_deletion_when_requested"
    )
    assert "repeat_five_layer_matrix_expansion" in archive_seal["must_not_reopen_for"]
    assert final_readout["stop_expanding_current_matrix"] is True
    assert final_readout["formal_capital_behavior_release"] == "not_released"
    assert final_readout["rl_mainline_deletion_or_serving_change"] == "not_released"
    assert final_readout["next_workstream"] == "formal_capital_behavior_enhancement_separate_project"
    assert final_readout["step_c_freeze_confirmation_status"] == (
        "closed_current_phase_keep_effective_scores_and_ranked_symbols_frozen"
    )
    assert final_readout["real_rl_mainline_burden_reduction"] == (
        "complete_current_phase_scoped_successor_release_legacy_runtime_outputs_stopped"
    )
    assert (
        final_readout["landed_reduction"]
        == "selection_scores_raw_runtime_input_removed_output_trace_preserved;effective_scores_rank_based_strength_wiring_landed"
    )
    assert "effective_scores_runtime_input_deletion" in final_readout["still_frozen"]
    assert "team_gate_unbounded_weight_or_seat_risk_change" in final_readout["still_frozen"]
    assert final_readout["next_allowed_work"] == [
        "archive_current_phase_without_new_checklist",
        "separate_formal_capital_behavior_enhancement_if_requested",
        "separate_rl_mainline_io_deletion_review_only_if_formal_mainline_change_allowed",
        "rl_mainline_io_deletion_feasibility_layering_without_reward_or_action_space_change",
    ]
    evidence_status = final_readout["acceptance_evidence_status"]
    assert evidence_status["effective_scores_manual_review_closure_readout"] == "closed_not_deletion_visible"
    assert evidence_status["ranked_symbols_owner_handoff_precondition_recheck"] == (
        "closed_not_deletion_owner_handoff_applied_keep_field_visible"
    )
    assert evidence_status["all_recommended_readonly_work_visible"] is True
    assert evidence_status["formal_behavior_change_allowed_after_visibility"] is False
    assert evidence_status["deletion_allowed_after_visibility"] is False
    final_matrix = final_readout["final_closure_matrix"]
    assert final_matrix["status"] == "complete_current_phase_archive_no_new_readboard"
    assert final_matrix["scope"] == "fix_jiaqiang_1_rl_responsibility_migration_current_phase"
    assert final_matrix["five_layer_matrix"]["layer_1_selector"] == (
        "complete_owner_handoff_keep_effective_scores_and_ranked_symbols_shared_contract"
    )
    assert final_matrix["five_layer_matrix"]["layer_3_position_sizing_bayes_kelly"] == (
        "complete_default_auto_position_sizing_released_with_fail_safe"
    )
    assert final_matrix["five_layer_matrix"]["layer_4_team_gate"] == (
        "complete_default_weight_apply_released_with_fail_safe_seat_and_risk_frozen"
    )
    assert final_matrix["five_layer_matrix"]["layer_5_rl_retained_boundary"] == (
        "complete_learning_intent_successor_behavior_source_released_legacy_runtime_outputs_stopped"
    )
    assert final_matrix["h1_h3_matrix"]["h2_same_direction_assist"] == (
        "complete_auxiliary_same_direction_only_not_held_main_decision"
    )
    assert final_matrix["h1_h3_matrix"]["h3_independent_override"] == (
        "controlled_ssot_default_all_held_signals_guarded_all_formal_traders"
    )
    assert final_matrix["step_a_to_3_matrix"]["step_c_rl_io_review"] == (
        "complete_selection_scores_raw_runtime_input_removed_other_shared_fields_kept"
    )
    assert final_matrix["stage_1_to_7_matrix"]["stage_7_archive"] == (
        "complete_reuse_existing_overview_stop_expanding_current_matrix"
    )
    assert "effective_scores_field_deletion" in final_matrix["not_required_for_current_completion"]
    assert "legacy_learning_intent_field_deletion_after_behavior_source_release" in (
        final_matrix["must_complete_later_only_if_requested"]
    )
    assert "h3_full_behavior_delta_release" in final_matrix["must_complete_later_only_if_requested"]
    assert "no_auto_order_submit" in final_matrix["default_safe_behavior"]
    archive_confirmation = final_matrix["current_phase_archive_confirmation"]
    assert archive_confirmation["status"] == (
        "archived_after_team_gate_and_learning_intent_reviews"
    )
    assert archive_confirmation["team_gate_release_review"] == (
        "default_market_env_weight_apply_released_with_fail_safe"
    )
    assert archive_confirmation["learning_intent_successor_review"] == (
        "behavior_source_successor_released_local_fields_primary"
    )
    assert archive_confirmation["learning_intent_behavior_release_blocker"] is None
    assert archive_confirmation["behavior_release"] == (
        "default_governed_behavior_source_for_position_sizing_and_rebalance_scheduler"
    )
    assert archive_confirmation["new_readboard_added"] is False
    assert archive_confirmation["next_change_requires_separate_request"] is True
    assert final_matrix["next_action"] == "stop_current_mainline_expansion_archive_current_phase"
    backread_audit = final_readout["post_handoff_backread_audit"]
    assert backread_audit["status"] == "checked_no_downstream_final_result_backread_into_rl_intent"
    assert backread_audit["position_sizing"]["behavior_source"] == (
        "learning_intent_successor_v1_candidate_outputs"
    )
    assert "position_sizing_final_target_position" in backread_audit["position_sizing"]["does_not_read_from"]
    assert backread_audit["rebalance_scheduler"]["reads_from"] == (
        "learning_intent_independent_producer_shadow_sample.candidate_outputs.local_urgency_before_rebalance_scheduler"
    )
    assert backread_audit["h3"]["compat_target_fallback"] == (
        "target_position_only_when_successor_action_exists_but_successor_target_missing"
    )
    assert "trader_intended_target_position_as_raw_rl_truth" in backread_audit["h3"]["does_not_read_from"]
    assert "trader_intended_target_position_as_weight_signal" in backread_audit["team_gate"]["does_not_read_from"]
    assert "orders_positions_can_feedback_to_rl_reward_observation_action_space_training_label" in (
        backread_audit["must_not_read_as"]
    )
    assert "do_not_add_new_checklist" in final_readout["current_mainline_stop_conditions"]
    assert (
        "do_not_pull_team_gate_money_efficiency_back_into_current_rl_migration_closure"
        in final_readout["current_mainline_stop_conditions"]
    )
    assert final_readout["new_checklist_added"] is False
    assert final_readout["new_readboard_added"] is False
    assert final_readout["formal_behavior_change_allowed"] is False
    focus_completion = final_readout["post_archive_focus_completion"]
    assert focus_completion["status"] == "complete_three_focus_items_current_phase_no_new_readboard"
    assert focus_completion["consistency_light_cleanup"]["status"] == (
        "complete_existing_doc_summary_test_readout_aligned"
    )
    assert focus_completion["h3_guarded_behavior_expansion"]["allowed_action_family"] == [
        "held_keep",
        "held_reduce",
        "held_exit",
        "held_add",
    ]
    assert focus_completion["h3_guarded_behavior_expansion"]["formal_behavior_change_allowed"] is False
    assert focus_completion["team_gate_seat_risk_boundary_evaluation"]["status"] == (
        "complete_evaluated_keep_seat_and_risk_hard_limits_frozen"
    )
    assert (
        focus_completion["team_gate_seat_risk_boundary_evaluation"][
            "formal_seat_budget_behavior_change_allowed"
        ]
        is False
    )
    assert (
        focus_completion["team_gate_seat_risk_boundary_evaluation"][
            "formal_risk_hard_limits_behavior_change_allowed"
        ]
        is False
    )
    assert "unbounded_money_behavior_released" in focus_completion["must_not_read_as"]
    process_review = final_readout["process_simplification_review"]
    assert process_review["decision"] == "reuse_existing_overview_no_new_flow"
    assert process_review["current_flow_entry"] == "responsibility_layers_completion_overview"
    assert process_review["allowed_next_action"] == "archive_current_phase_reuse_existing_overview"
    assert process_review["next_minimal_action"] == (
        "stop_current_matrix_expansion_and_only_open_separate_workstream_if_user_requests_behavior_change"
    )
    assert process_review["next_minimal_action_source"] == (
        "responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary.final_acceptance_readout"
    )
    assert process_review["new_evidence_pack_allowed"] is False
    assert process_review["new_readboard_allowed"] is False
    assert process_review["new_checklist_allowed"] is False
    assert process_review["new_long_replay_required"] is False
    assert "repeat_posterior_mainline_review" in process_review["cut_now"]
    assert "repeat_five_layer_matrix_readout_expansion" in process_review["cut_now"]
    assert final_readout["full_formal_release_boundary_summary_status"] == (
        "archive_ready_boundary_summary_complete"
    )
    assert final_readout["rl_mainline_io_deletion_independent_workflow_status"] == (
        "first_round_review_complete_only_selection_scores_raw_runtime_input_removed"
    )
    assert "new_final_checklist_required" in final_readout["must_not_read_as"]
    assert "当前阶段完成并可归档" in final_readout["human_read"]
    assert progress["recommended_next_focus"] == (
        "archive_current_phase_reuse_existing_overview_only_open_separate_workstream_if_behavior_or_rl_mainline_change_requested"
    )
    assert "当前矩阵可归档" in progress["headline"]
    assert progress["formal_behavior_change_allowed"] is False
    assert progress["scoped_formal_behavior_release_allowed"] is True
    assert progress["rl_overall_burden_reduction_done"] is True
    assert "posterior_enforce_allowed" in progress["must_not_read_as"]
    assert (
        "responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary"
        in out["read_first_order"]
    )
    assert "no_new_script" in out["risk_bounds"]
    assert "no_new_latest_or_history" in out["risk_bounds"]
    assert out["blockers"] == []


def test_build_formal_evidence_summary_reads_h3_independent_override_readiness(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime_data"
    _write_json(
        runtime / "tmp" / "style_fit_shadow_report_last.json",
        {
            "evidence_mode": "supervised",
            "summary": {"available_trader_count": 4},
        },
    )
    _write_json(
        runtime / "tmp" / "held_action_score_report_last.json",
        {
            "evidence_mode": "supervised_shadow",
            "formal_use_allowed": False,
            "summary": {"available_trader_count": 4, "held_action_count": 2},
        },
    )
    _write_json(
        runtime / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "same_direction_assist_stage": "h1_formal_candidate",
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
    _write_json(
        runtime / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        {
            "system_review_status": "passed",
            "formal_apply_candidate_allowed": True,
        },
    )
    _write_json(runtime / "trading_plan_offline_eval_last.json", {"results": {}, "by_trader": {"stable": {}}})
    _write_json(runtime / "promotion_evidence_last.json", {"recommendation": {"decision": "no_action"}})
    _write_json(runtime / "profit_path_diagnostics_last.json", {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}})
    _write_json(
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
    _write_json(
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
            "by_trader": {"stable": {"held_action_count": 2, "same_direction_count": 1, "conflict_count": 1}},
        },
    )

    summary, sources = build_formal_evidence_summary(input_root=runtime)

    h3 = summary["held_action_h3_independent_override_readiness"]
    assert h3["status"] == "blocked_h3_frozen"
    assert h3["apply_path"] == "capital_behavior_change"
    assert h3["global_h3_enable_allowed"] is False
    assert h3["shared_feature_count"] == 2
    h3_gap_audit = h3["minimal_responsibility_handoff_card_gap_audit"]
    assert h3_gap_audit["status"] == "ready_minimal_card_complete"
    assert h3_gap_audit["formal_apply_allowed_after_audit"] is False
    assert h3_gap_audit["money_gate_hard_block"] is False
    assert h3_gap_audit["static_contract_applied"] is True
    admission = h3["responsibility_handoff_admission_review"]
    assert admission["status"] == "ready_for_responsibility_handoff_contract_review_not_formal_apply"
    assert admission["review_scope"] == "held_keep_reduce_exit_add_responsibility_handoff_admission_only"
    assert admission["responsibility_handoff_admission_allowed"] is True
    assert admission["formal_apply_allowed"] is False
    assert admission["money_gate_role"] == (
        "advisory_only_clear_new_damage_check_not_profit_improvement_requirement"
    )
    assert "each_migration_more_profitable" in admission["does_not_require"]
    assert "manual_capital_behavior_signout" not in admission["still_required_before_formal_apply"]
    assert admission["manual_capital_behavior_signout_review"]["status"] == (
        "closed_by_project_owner_ack_scope_limited_not_formal_apply"
    )
    assert admission["manual_capital_behavior_signout_review"]["formal_apply_allowed_after_review"] is False
    precheck = admission["formal_apply_precheck_minimal_checklist"]
    assert precheck["status"] == "blocked_before_formal_apply_minimal_items_open"
    assert precheck["checklist_scope"] == "formal_h3_held_main_decision_apply_only"
    assert [row["item"] for row in precheck["required_items"]] == [
        "h3_isolation_compare_for_declared_behavior_delta_scope",
        "manual_capital_behavior_signout",
        "orders_positions_target_position_action_hint_scope_signed_out",
        "disable_or_manual_backup_restore_path_confirmed",
        "no_h3_attributable_clear_new_damage",
    ]
    assert precheck["required_items"][1]["current_status"] == (
        "closed_by_project_owner_ack_scope_limited_not_formal_apply"
    )
    assert precheck["required_items"][2]["current_status"] == (
        "closed_as_no_change_scope_signed_out_not_formal_apply"
    )
    assert precheck["required_items"][3]["current_status"] == (
        "closed_by_user_manual_backup_responsibility_not_formal_apply"
    )
    assert precheck["required_items"][4]["current_status"] == (
        "closed_no_behavior_delta_no_protected_field_delta_not_profit_gate"
    )
    assert "manual_capital_behavior_signout" in precheck["closed_items"]
    assert "orders_positions_target_position_action_hint_scope_signed_out" in precheck["closed_items"]
    assert "disable_or_manual_backup_restore_path_confirmed" in precheck["closed_items"]
    assert "no_h3_attributable_clear_new_damage" in precheck["closed_items"]
    assert "manual_capital_behavior_signout" not in precheck["open_items"]
    assert "orders_positions_target_position_action_hint_scope_signed_out" not in precheck["open_items"]
    assert precheck["open_item_count"] == 1
    assert {row["profit_improvement_required"] for row in precheck["required_items"]} == {False}
    assert precheck["all_required_items_closed"] is False
    assert precheck["formal_apply_allowed_after_checklist"] is False
    assert precheck["closure_source_plan"]["status"] == "source_paths_declared_no_new_readboard_or_long_compare"
    assert precheck["closure_source_plan"]["added_process_cost"] == (
        "none_new_fields_only_inside_existing_h3_readiness_card"
    )
    assert "reuse_existing_h3_readiness" in precheck["closure_source_plan"]["replacement_for_new_process"]
    assert (
        precheck["closure_source_plan"]["items"]["no_h3_attributable_clear_new_damage"]["must_not_require"]
        == "each_migration_more_profitable"
    )
    assert precheck["required_items"][0]["closure_source"]["source_type"] == "existing_or_cached_compare"
    isolation_review = admission["h3_isolation_compare_scope_review"]
    assert isolation_review["status"] == "isolation_compare_scope_declared_pending_cached_or_fixture_evidence"
    assert isolation_review["compare_required_before_formal_apply"] is True
    assert isolation_review["long_compare_required_now"] is False
    assert isolation_review["new_readboard_required"] is False
    assert "existing_plan_level_fixture" in isolation_review["preferred_evidence_sources"]
    assert "future_held_keep_reduce_exit_add_owner_when_manually_signed_out" in (
        isolation_review["allowed_delta_scope"]
    )
    assert "orders_without_manual_scope_signout" in isolation_review["forbidden_delta_scope"]
    assert "rl_feedback_policy_remains_forbid_direct_feedback" in isolation_review["acceptance_checks"]
    assert isolation_review["profit_improvement_required_to_close"] is False
    assert isolation_review["all_windows_improve_required_to_close"] is False
    assert isolation_review["formal_apply_allowed_after_review"] is False
    assert "long_compare_authorized" in isolation_review["must_not_read_as"]
    isolation_item = precheck["required_items"][0]
    assert isolation_item["h3_isolation_compare_scope_review"]["status"] == (
        "isolation_compare_scope_declared_pending_cached_or_fixture_evidence"
    )
    assert isolation_item["closure_source"]["isolation_compare_scope_review_status"] == (
        "isolation_compare_scope_declared_pending_cached_or_fixture_evidence"
    )
    manual_signout_review = admission["manual_capital_behavior_signout_review"]
    assert manual_signout_review["status"] == (
        "closed_by_project_owner_ack_scope_limited_not_formal_apply"
    )
    assert manual_signout_review["signout_record_required_before_close"] is False
    assert manual_signout_review["signout_record_field"] == "manual_capital_behavior_signout_record"
    assert manual_signout_review["manual_capital_behavior_signout_record"]["formal_apply_allowed_by_this_ack"] is False
    assert "h3_handoff_scope_is_held_keep_reduce_exit_add_only" in manual_signout_review["must_confirm"]
    assert "team_gate_formal_weight_change" in manual_signout_review["must_confirm_not"]
    assert "backup_restore_signout_review" in manual_signout_review["acceptable_evidence_sources"]
    assert manual_signout_review["profit_improvement_required_to_close"] is False
    assert manual_signout_review["all_windows_improve_required_to_close"] is False
    assert manual_signout_review["formal_apply_allowed_after_review"] is False
    assert "h3_formal_apply_allowed" in manual_signout_review["must_not_read_as"]
    manual_item = precheck["required_items"][1]
    assert manual_item["manual_capital_behavior_signout_review"]["status"] == (
        "closed_by_project_owner_ack_scope_limited_not_formal_apply"
    )
    assert manual_item["closure_source"]["manual_signout_review_status"] == (
        "closed_by_project_owner_ack_scope_limited_not_formal_apply"
    )
    scope_review = admission["order_position_scope_signout_review"]
    assert scope_review["status"] == "closed_as_no_change_scope_signed_out_not_formal_apply"
    assert scope_review["h3_current_phase"]["orders_change_allowed"] is False
    assert scope_review["h3_current_phase"]["positions_change_allowed"] is False
    assert scope_review["h3_current_phase"]["target_position_change_allowed"] is False
    assert scope_review["h3_current_phase"]["action_hint_change_allowed"] is False
    assert scope_review["manual_signout_required_to_close"] is False
    assert scope_review["profit_improvement_required_to_close"] is False
    assert scope_review["scope_signout_record"]["orders_change_allowed_by_this_signout"] is False
    assert scope_review["scope_signout_record"]["future_field_change_requires_new_contract"] is True
    assert "orders" in scope_review["future_h3_apply_delta_policy"]["requires_new_contract_if_future_change_requested"]
    assert "rl_reward" in scope_review["future_h3_apply_delta_policy"]["must_remain_forbidden_without_new_contract"]
    assert scope_review["field_scope"]["target_position"]["h3_current_decision"] == "no_change"
    scope_item = precheck["required_items"][2]
    assert scope_item["order_position_scope_signout_review"]["status"] == (
        "closed_as_no_change_scope_signed_out_not_formal_apply"
    )
    assert scope_item["closure_source"]["scope_review_status"] == (
        "closed_as_no_change_scope_signed_out_not_formal_apply"
    )
    backup_review = admission["backup_restore_signout_review"]
    assert backup_review["status"] == "closed_by_user_manual_backup_responsibility_not_formal_apply"
    assert backup_review["backup_path_required_before_close"] is False
    assert backup_review["backup_path_field"] == "manual_backup_path"
    assert backup_review["manual_backup_responsibility_record"]["codex_should_not_block_h3_on_backup_generation"] is True
    assert backup_review["required_command_before_formal_apply"] == "user_manual_project_backup_restore"
    assert "manual_capital_behavior_signout" in backup_review["acceptable_when"]
    assert "unattended_auto_switch_requested" in backup_review["rollback_drill_needed_only_if"]
    assert "complex_rollback_drill" in backup_review["does_not_require"]
    assert backup_review["formal_apply_allowed_after_review"] is False
    assert "h3_formal_apply_allowed" in backup_review["must_not_read_as"]
    backup_item = precheck["required_items"][3]
    assert backup_item["backup_restore_signout_review"]["status"] == (
        "closed_by_user_manual_backup_responsibility_not_formal_apply"
    )
    assert backup_item["closure_source"]["backup_restore_review_status"] == (
        "closed_by_user_manual_backup_responsibility_not_formal_apply"
    )
    assert precheck["required_items"][3]["closure_source"]["preferred_source"] == "user_manual_project_backup_restore"
    damage_review = admission["no_h3_attributable_clear_new_damage_review"]
    assert damage_review["status"] == "closed_no_behavior_delta_no_protected_field_delta_not_profit_gate"
    assert damage_review["profit_improvement_required_to_close"] is False
    assert damage_review["formal_apply_allowed"] is False
    assert "profit_improvement_hard_gate" in precheck["must_not_read_as"]
    assert "h3_formal_apply_allowed" in admission["must_not_read_as"]
    static_contract = h3["minimal_responsibility_handoff_static_contract"]
    assert static_contract["owner_module"].endswith("held_action_h3_independent_override_readiness_service.py")
    assert static_contract["handoff_scope"] == "future_h3_held_main_action_responsibility_handoff"
    assert static_contract["decision_owner_before"] == "rl_or_existing_adapter_held_mainline"
    assert "held_exit" in static_contract["covered_actions"]
    assert "order_generation" in static_contract["not_covered_actions"]
    assert "h3_candidate_by_trader" in static_contract["allowed_behavior_delta_fields"]
    assert "do_not_override_rl_or_existing_adapter_held_mainline" in static_contract["conflict_case_policy"]
    assert static_contract["rl_inputs_removed_or_retained"]["removed_now"] == [
        "trader_intended_target_position",
        "urgency",
        "trader_local_action_intent",
    ]
    assert "local_intended_target_position_before_position_sizing" in (
        static_contract["rl_inputs_removed_or_retained"]["retained_now"]
    )
    assert "held_reduce" in static_contract["rl_outputs_removed_or_retained"]["retained_now"]
    assert static_contract["backup_restore_reference"] == "user_manual_project_backup_restore"
    assert static_contract["manual_signout_required_for_capital_behavior"] is True
    assert static_contract["money_gate_readout"]["advisory_status"] == "advisory_only_for_responsibility_handoff"
    assert "apply_path" in h3_gap_audit["present_fields"]["identity"]
    assert "owner_module" in h3_gap_audit["present_fields"]["identity"]
    assert "handoff_scope" in h3_gap_audit["present_fields"]["identity"]
    assert "covered_actions" in h3_gap_audit["present_fields"]["responsibility_scope"]
    assert "decision_owner_before" in h3_gap_audit["present_fields"]["responsibility_scope"]
    assert "decision_owner_after_candidate" in h3_gap_audit["present_fields"]["responsibility_scope"]
    assert "not_covered_actions" in h3_gap_audit["present_fields"]["responsibility_scope"]
    assert "allowed_behavior_delta_fields" in h3_gap_audit["present_fields"]["behavior_delta_boundary"]
    assert "conflict_case_policy" in h3_gap_audit["present_fields"]["behavior_delta_boundary"]
    assert "rl_inputs_removed_or_retained" in h3_gap_audit["present_fields"]["rl_io_boundary"]
    assert "rl_outputs_removed_or_retained" in h3_gap_audit["present_fields"]["rl_io_boundary"]
    assert "backup_restore_reference" in h3_gap_audit["present_fields"]["safety_and_recovery"]
    assert "manual_signout_required_for_capital_behavior" in h3_gap_audit["present_fields"]["safety_and_recovery"]
    assert "advisory_status" in h3_gap_audit["present_fields"]["money_gate_readout"]
    assert "clear_new_damage_check" in h3_gap_audit["present_fields"]["money_gate_readout"]
    assert "must_not_block_responsibility_handoff_without_attributable_damage" in (
        h3_gap_audit["present_fields"]["money_gate_readout"]
    )
    assert h3_gap_audit["missing_field_count"] == 0
    assert h3_gap_audit["status"] == "ready_minimal_card_complete"
    assert sources["held_action_h3_independent_override_readiness"].endswith(
        "runtime_data/tmp/held_action_h3_independent_override_readiness_last.json"
    )
    held_quality = summary["held_quality_for_team_gate_shadow"]
    assert held_quality["status"] == "shadow_ready"
    assert held_quality["team_gate_formal_weight_allowed"] is False
    assert held_quality["by_trader"]["stable"]["held_action_count"] == 2
    h3_completion = summary["held_action_h3_stage_completion"]
    assert h3_completion["status"] == "complete_readonly_h3_research_scaffold_formal_override_frozen"
    assert h3_completion["h3_responsibility_handoff_checklist_closed"] is False
    assert h3_completion["formal_apply_allowed"] is False
    assert h3_completion["rl_mainline_feedback_allowed"] is False
    assert h3_completion["responsibility_handoff_admission_review"]["status"] == (
        "ready_for_responsibility_handoff_contract_review_not_formal_apply"
    )
    assert sources["held_quality_for_team_gate_shadow"].endswith(
        "runtime_data/tmp/held_quality_for_team_gate_shadow_last.json"
    )

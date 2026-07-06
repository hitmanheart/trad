"""
文件路径：tests/unit/test_formal_evidence_summary_service_layer_tests.py
文件名：test_formal_evidence_summary_service_layer_tests.py
文件职责：承接 formal_evidence_summary 的 layer1 selector repair 与 layer4 team gate 长测试簇，降低主测试文件体积。
"""

from __future__ import annotations

from typing import get_type_hints

from tests.unit.test_formal_evidence_summary_service_helpers import (
    assert_formal_preset_trainable,
    assert_selector_pair_review,
    build_layer1_selector_pair_handoff,
    effective_scores_bounded_transfer_review,
    layer4_team_gate_context_base,
    negative_priority_row,
    selector_repair_matrix_explorer_negative,
    selector_repair_matrix_opportunistic_current_production,
    selector_repair_matrix_opportunistic_negative_label_o,
    selector_repair_matrix_opportunistic_noise_band,
    selector_repair_matrix_opportunistic_positive_research,
    selector_repair_matrix_stable_negative,
)
from zservices.preflight import formal_evidence_summary_team_gate
from zservices.preflight.formal_evidence_summary_service import (
    build_responsibility_layer_4_completion_summary,
    build_team_gate_context_summary,
)


def test_team_gate_compact_builders_keep_typed_readout_boundaries() -> None:
    posterior_hints = get_type_hints(formal_evidence_summary_team_gate._build_position_sizing_posterior_compact)
    context_hints = get_type_hints(formal_evidence_summary_team_gate.build_team_gate_context_summary)
    assert posterior_hints["return"] == formal_evidence_summary_team_gate.PositionSizingPosteriorCompact | None
    assert context_hints["return"] == formal_evidence_summary_team_gate.TeamGateContextCompact | None


def test_build_responsibility_layer_1_capability_handoff_reuses_existing_evidence_without_script() -> None:
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={
            "explorer": {"style_fit_bucket": "mismatch"},
            "opportunistic": {"style_fit_bucket": "mismatch"},
        },
        summary_line="先修=explorer/opportunistic",
        priority_rows=[
            negative_priority_row(
                trader_type="explorer",
                tail_negative_weeks=7,
                weighted_top10_avg_return=-0.0626,
                weighted_rank_ic_mean=0.0635,
                reason="selector_money_first_v2 加权真钱层为负",
                next_focus="优先做该 trader 的 feature_scope 修订配对实验",
            ),
            negative_priority_row(
                trader_type="opportunistic",
                tail_negative_weeks=6,
                weighted_top10_avg_return=-0.0241,
            ),
        ],
        rl_step_c_effective_scores_system_review=effective_scores_bounded_transfer_review(
            include_owner_metadata=True
        ),
    )

    assert out["status"] == "ready_for_selector_repair_plan_readonly"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["script_added"] is False
    assert out["new_latest_or_history_added"] is False
    assert out["existing_evidence_sufficient_for_next_step"] is True
    assert out["selected_repair_traders"] == "explorer opportunistic".split()
    scope = out["responsibility_scope_validation"]
    assert scope["scope"] == "layer_1_selector_candidate_quality_style_fit_repair_priority"
    assert scope["status"] == "passed"
    assert scope["selected_repair_traders_covered"] is True
    assert scope["selected_repair_traders"] == "explorer opportunistic".split()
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
    assert scope["responsibilities_in_scope"] == (
        "candidate_quality_review trader_style_matching_review next_trader_repair_priority_order"
    ).split()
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
    assert out["style_fit_mismatch_traders"] == "explorer opportunistic".split()
    assert out["formal_selector_model_change_allowed"] is False
    assert out["formal_selector_registry_change_allowed"] is False
    assert out["formal_selector_money_claim_allowed"] is False
    assert "no_rl_reward_observation_serving_feedback" in out["risk_bounds"]
    assert out["blockers"] == []


def test_build_responsibility_layer_1_capability_handoff_marks_effective_scores_ack_closed_not_deletion() -> None:
    out = build_layer1_selector_pair_handoff(
        stock_selection_quality={"by_trader": {"explorer": {"20d": -0.03}}},
        style_fit_per_trader={"explorer": {"style_fit_bucket": "mismatch"}},
        priority_rows=[],
        rl_step_c_effective_scores_system_review=effective_scores_bounded_transfer_review(
            generated_at="2026-04-26T09:00:00+00:00",
            forbidden_changes=["orders", "positions", "reward", "observation", "action_space"],
        ),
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
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={"opportunistic": {"style_fit_bucket": "mismatch"}},
        summary_line="先修=opportunistic",
        priority_rows=[
            negative_priority_row(
                trader_type="opportunistic",
                weighted_top10_avg_return=-0.0241,
            ),
        ],
        stock_selector_factor_matrix=selector_repair_matrix_opportunistic_negative_label_o(),
    )

    review = assert_selector_pair_review(
        out,
        pair_review_status="latest_selected_pairs_negative",
        recommended_next_action="design_next_selector_repair_hypothesis_for_negative_pairs",
        review_status="negative",
        adoption_recommendation="do_not_adopt",
    )
    assert review["pair_review_materiality_policy"] == "selector_repair_pair_materiality_v1"
    assert review["top10_delta_materiality"] == "material_negative"
    assert review["materiality_thresholds"] == {
        "weighted_top10_avg_return": 0.002,
        "weighted_total_score": 0.001,
    }
    assert abs(review["delta_weighted_top10_avg_return"] + 0.0142) < 1e-12
    assert out["rejected_selector_repair_hypotheses"][0]["trader_label_domain_experiment"] == "label_o_tail_guard_007"
    hypothesis = out["selector_repair_next_hypotheses"][0]
    assert hypothesis["hypothesis_id"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert hypothesis["implementation_status"] == "formal_preset_ready"
    assert hypothesis["proposed_label_contract"]["contract_status"] == "formal_preset_trainable"
    assert hypothesis["proposed_label_contract"]["return_horizon_weights"] == {
        "5d": 0.30,
        "10d": 0.35,
        "20d": 0.25,
        "60d": 0.10,
    }
    assert "multi_horizon_label_builder_exists" in hypothesis["implementation_prerequisites"]
    assert_formal_preset_trainable(hypothesis, evidence_strength="formal_preset")
    assert hypothesis["formal_preset_precheck"]["dataset_precheck"] == {
        "status": "allowed_by_default",
        "required_allow_flag": "",
        "default_block_error": "",
        "dataset_semantics": "shared_scan 与 iter_groups 两条入口可构建该正式多周期 label；未列入 formal family 的其他多周期标签仍需研究开关。",
    }
    assert hypothesis["formal_preset_precheck"]["training_precheck"] == {
        "status": "allowed_by_default",
        "required_allow_flag": "",
        "default_block_error": "",
        "training_semantics": "正式训练入口不再因该 label family 返回 research_only 阻断；仍会在 manifest / factor matrix 中留痕 label family 与 paired control 来源。",
    }
    assert hypothesis["formal_selector_registry_change_allowed"] is False
    assert hypothesis["paired_control_training_allowed"] is True
    assert hypothesis["research_execution_entry_ready"] is True
    assert "label_o_tail_guard_007" in hypothesis["forbidden_repeats"]
    assert "selector_opportunistic_executable_quality_breakout_v1" in hypothesis["forbidden_repeats"]
    assert "selector_opportunistic_front_row_drawdown_guard_v1" in hypothesis["forbidden_repeats"]


def test_build_responsibility_layer_1_capability_handoff_keeps_noise_band_pair_out_of_do_not_adopt() -> None:
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={"opportunistic": {"style_fit_bucket": "mismatch"}},
        summary_line="先修=opportunistic",
        priority_rows=[
            negative_priority_row(
                trader_type="opportunistic",
                weighted_top10_avg_return=-0.0241,
            )
        ],
        stock_selector_factor_matrix=selector_repair_matrix_opportunistic_noise_band(),
    )

    review = assert_selector_pair_review(
        out,
        pair_review_status="pair_evidence_present_pending_review",
        recommended_next_action="review_selector_repair_pair_evidence_before_any_adopt",
        review_status="neutral_or_noise",
        adoption_recommendation="design_next_hypothesis_or_keep_observing",
    )
    assert review["top10_delta_materiality"] == "noise_band"
    assert review["total_score_delta_materiality"] == "noise_band"
    assert abs(review["delta_weighted_top10_avg_return"] + 0.0009) < 1e-12
    assert out["rejected_selector_repair_hypotheses"] == out["selector_repair_next_hypotheses"] == []


def test_build_responsibility_layer_1_capability_handoff_surfaces_stable_next_hypothesis_after_negative_pair() -> None:
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={"stable": {"style_fit_bucket": "neutral"}},
        summary_line="先修=stable",
        priority_rows=[
            negative_priority_row(
                trader_type="stable",
                weighted_top10_avg_return=-0.03,
            )
        ],
        stock_selector_factor_matrix=selector_repair_matrix_stable_negative(),
    )

    assert_selector_pair_review(
        out,
        pair_review_status="latest_selected_pairs_negative",
        recommended_next_action="design_next_selector_repair_hypothesis_for_negative_pairs",
        review_status="negative",
        adoption_recommendation="do_not_adopt",
    )
    hypothesis = out["selector_repair_next_hypotheses"][0]
    assert hypothesis["trader_type"] == "stable"
    assert hypothesis["hypothesis_id"] == "selector_stable_return_first_compounding_v1"
    assert hypothesis["proposed_change_kind"] == "implemented_manual_batch_after_s5_s6_negative_paired_control"
    assert hypothesis["implementation_status"] == "implemented_manual_preset_pending_paired_control"
    assert_formal_preset_trainable(
        hypothesis,
        evidence_strength="s5_s6_negative_formal_paired_control",
    )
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
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={"explorer": {"style_fit_bucket": "mismatch"}},
        summary_line="先修=explorer",
        priority_rows=[
            negative_priority_row(
                trader_type="explorer",
                weighted_top10_avg_return=-0.0626,
            )
        ],
        stock_selector_factor_matrix=selector_repair_matrix_explorer_negative(),
    )

    assert_selector_pair_review(
        out,
        pair_review_status="latest_selected_pairs_negative",
        recommended_next_action="design_next_selector_repair_hypothesis_for_negative_pairs",
        review_status="negative",
        adoption_recommendation="do_not_adopt",
    )
    hypothesis = out["selector_repair_next_hypotheses"][0]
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
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={"opportunistic": {"style_fit_bucket": "mismatch"}},
        summary_line="先修=opportunistic",
        priority_rows=[
            negative_priority_row(
                trader_type="opportunistic",
                weighted_top10_avg_return=-0.0241,
            )
        ],
        stock_selector_factor_matrix=selector_repair_matrix_opportunistic_positive_research(),
    )

    assert_selector_pair_review(
        out,
        pair_review_status="positive_ready_for_production_candidate",
        recommended_next_action="manual_adopt_positive_manifest_to_production",
        review_status="positive_ready_for_production_candidate",
        adoption_recommendation="manual_adopt_positive_manifest_to_production",
    )
    assert out["selector_repair_next_hypotheses"] == []
    assert out["selector_repair_production_candidates"][0]["trader_type"] == "opportunistic"
    assert out["selector_repair_production_candidates"][0]["hypothesis_id"] == "selector_opportunistic_style_horizon_weighting_v1"


def test_build_responsibility_layer_1_capability_handoff_does_not_re_adopt_current_production() -> None:
    out = build_layer1_selector_pair_handoff(
        style_fit_per_trader={"opportunistic": {"style_fit_bucket": "mismatch"}},
        priority_rows=[
            negative_priority_row(
                trader_type="opportunistic",
                weighted_top10_avg_return=-0.0241,
            )
        ],
        stock_selector_factor_matrix=selector_repair_matrix_opportunistic_current_production(),
    )

    assert_selector_pair_review(
        out,
        pair_review_status="selected_pairs_already_in_current_production",
        recommended_next_action="monitor_current_selector_production_effect",
        review_status="adopted_in_current_production",
        adoption_recommendation="already_adopted_in_current_production",
    )
    assert out["selector_repair_production_candidates"] == out["selector_repair_next_hypotheses"] == []


def test_build_responsibility_layer_4_completion_keeps_team_gate_apply_strict() -> None:
    out = build_responsibility_layer_4_completion_summary(
        team_gate_context=layer4_team_gate_context_base()
        | {
            "active_seat_count": 3,
            "limited_seat_count": 1,
            "frozen_seat_count": 0,
            "risk_hard_limits_status": "ok",
        },
    )

    assert out["responsibility_layer"] == "layer_4_team_gate_trader_weight_coordination"
    assert out["status"] == "complete_readonly_team_coordination_strict_apply_split"
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["team_gate_coordination_review_ready"] is True
    assert out["formal_team_weight_change_allowed"] is True
    assert out["formal_seat_budget_behavior_change_allowed"] is False
    assert out["formal_team_gate_behavior_release_status"] == "default_market_env_weight_guarded_apply"
    assert out["formal_team_gate_behavior_release_decision"] == "market_env_weight_guarded_apply_default_released"
    io_audit = out["rl_io_migration_audit"]
    assert io_audit["status"] == "field_level_review_ready_team_gate_downstream_only"
    assert "market_env_trader_weight_policy" in io_audit["transferred_responsibilities"]
    assert "team_gate_loss_attribution" in io_audit["transferred_responsibilities"]
    assert {"team_seat_budget", "risk_hard_limits"}.issubset(
        {row["field"] for row in io_audit["team_gate_downstream_coordination_fields"]}
    )
    assert "local_intended_target_position_before_position_sizing" in {
        row["field"] for row in io_audit["rl_outputs_to_keep_for_local_trader_intent"]
    }
    assert "formal_team_weight" in io_audit["currently_forbidden_feedback_to_rl"]
    assert "reward" in io_audit["currently_forbidden_feedback_to_rl"]
    assert "make_rl_responsible_for_team_gate_money_loss" in io_audit["currently_forbidden_changes"]
    assert "team_gate_loss_blocks_current_rl_handoff" in io_audit["must_not_read_as"]
    ws4_review = io_audit["ws4_formal_weight_and_seat_behavior_boundary_review"]
    release_confirmation = ws4_review["formal_release_confirmation"]
    assert release_confirmation["status"] == "guarded_apply_default_released"
    assert release_confirmation["pre_release_review_status"] == "default_guarded_apply_active"
    assert release_confirmation["candidate_release_mode"] == "formal_single_path_guarded_apply"
    assert release_confirmation["release_preconditions_status"] == "default_guarded_apply_no_mode_switch"
    existing_evidence = release_confirmation["existing_long_window_evidence_review"]
    assert existing_evidence["status"] == "not_sufficient_for_formal_release"
    assert existing_evidence["current_formal_final_summary_attached"] is False
    assert existing_evidence["temp_research_artifacts_release_basis"] is False
    assert existing_evidence["decision"] == "guarded_apply_default_active_keep_unbounded_scope_frozen"
    assert release_confirmation["release_decision"] == "market_env_weight_guarded_apply_default_released"
    assert release_confirmation["user_confirmation_recorded"] is True
    assert "long_window_compare_reviewed_for_unbounded_weight_or_seat_behavior" in release_confirmation["minimum_before_unbounded_release"]
    assert "monitor_guarded_apply_policy_quality_and_freshness" in release_confirmation["allowed_default_release_work"]
    assert "unbounded_formal_team_weight_change_without_freshness_sample_clip_gates" in release_confirmation["still_not_allowed"]
    assert "unexplained_orders_or_positions_change" in release_confirmation["does_not_release"]
    assert out["blockers"] == []
    assert "team_gate_long_window_compare_required_before_unbounded_apply" in out["risk_bounds"]
    assert "market_env_weight_policy_guarded_apply_no_mode_switch" in out["risk_bounds"]


def test_build_responsibility_layer_4_completion_accepts_risk_capped_for_readonly_stage() -> None:
    out = build_responsibility_layer_4_completion_summary(
        team_gate_context=layer4_team_gate_context_base()
        | {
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
        team_gate_context=layer4_team_gate_context_base()
        | {
            "policy_environment_count": 4,
            "environment": "low_volatility",
            "limited_seat_count": 4,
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

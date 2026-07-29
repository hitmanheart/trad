"""
文件路径：tests/unit/test_cloud_review_payload_service.py
文件名：test_cloud_review_payload_service.py
文件职责：保护云端 AI 只读输入打包器的最小契约，避免后续重新拼第二套输入链。
"""

from __future__ import annotations

import json
from collections.abc import Iterator, KeysView
from pathlib import Path
from typing import get_type_hints

import pytest

from tests.unit.cloud_review_payload_test_fixtures import (
    seed_default_cloud_review_inputs,
    seed_training_post_eval_cloud_review_inputs,
    write_cloud_review_prompt,
    write_json,
)
from zservices.preflight.cloud_review_payload_service import (
    _build_analysis_request_with_evidence,
    _build_scene_metadata,
    describe_cloud_review_scene,
    generate_cloud_review_payload,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)


class _CheckedJson:
    """测试侧动态 JSON 的运行时类型边界。"""

    def __init__(self, value: object) -> None:
        self.value = value

    def __getitem__(self, key: str | int | slice) -> _CheckedJson:
        if isinstance(key, str):
            assert isinstance(self.value, dict)
            assert key in self.value
            return _CheckedJson(self.value[key])
        assert isinstance(self.value, list)
        return _CheckedJson(self.value[key])

    def __contains__(self, item: object) -> bool:
        assert isinstance(self.value, (dict, list, str))
        if isinstance(self.value, str):
            assert isinstance(item, str)
        return item in self.value

    def __eq__(self, other: object) -> bool:
        return self.value == (other.value if isinstance(other, _CheckedJson) else other)

    def __bool__(self) -> bool:
        return bool(self.value)

    def __str__(self) -> str:
        return str(self.value)

    def __repr__(self) -> str:
        return repr(self.value)

    def keys(self) -> KeysView[str]:
        assert isinstance(self.value, dict)
        assert all(isinstance(key, str) for key in self.value)
        return self.value.keys()

    def __iter__(self) -> Iterator[_CheckedJson]:
        assert isinstance(self.value, list)
        return iter(_CheckedJson(item) for item in self.value)

    def endswith(self, suffix: str) -> bool:
        assert isinstance(self.value, str)
        return self.value.endswith(suffix)

    def is_bool(self, expected: bool) -> bool:
        assert isinstance(self.value, bool)
        return self.value is expected


def test_cloud_review_request_and_scene_metadata_contracts_are_typed() -> None:
    request_hints = get_type_hints(_build_analysis_request_with_evidence)
    metadata_hints = get_type_hints(_build_scene_metadata)

    review_request = _build_analysis_request_with_evidence(
        as_of_date="2026-03-28",
        review_scene="training_post_eval",
        formal_evidence_summary={"offline_eval": {"status": "ok"}},
    )
    scene_metadata = _build_scene_metadata(
        review_scene="training_post_eval",
        producer_task_type="rl_high_budget_training",
        as_of_date="2026-03-28",
        review_case_pack={"case_meta": {"source_lane": "real", "case_id": "case-1"}},
        scene_artifacts={
            "rl_training_batch_last": {
                "status": "ok",
                "started_at_utc": "2026-03-27T01:00:00+00:00",
                "finished_at_utc": "2026-03-28T02:00:00+00:00",
            },
            "training_history_latest": {
                "latest_by_trader": [{"trader_type": "stable"}],
            },
            "_paths": {"rl_training_batch_last": "runtime_data/tmp/rl_training_batch_last.json"},
        },
    )

    assert request_hints["return"].__name__ == "CloudReviewAnalysisRequest"
    assert metadata_hints["return"].__name__ == "CloudReviewSceneMetadata"
    assert review_request["evidence_priority"] == ["real", "paper", "backfill", "replay"]
    assert "只读分析，不得自动改正式交易计划、晋级结果或训练参数。" in review_request["guardrails"]
    assert scene_metadata["review_scene"] == "training_post_eval"
    assert scene_metadata["evidence_level"] == "offline_eval"
    assert scene_metadata["window_type"] == "post_training_eval"
    assert _CheckedJson(scene_metadata)["scene_context"]["training_review_target"]["source_boundary"] == "formal_training_batch_latest"
    assert _CheckedJson(scene_metadata)["model_context"]["latest_training_by_trader"] == [{"trader_type": "stable"}]


def test_generate_cloud_review_payload_reads_required_artifacts_and_writes_test_root(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_default_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["read_only"].is_bool(True)
    assert payload["as_of_date"] == "2026-03-28"
    assert payload["review_request"]["evidence_priority"] == ["real", "paper", "backfill", "replay"]
    assert payload["review_request"]["rootcause_order"] == ["formal_evaluation", "cognitive_review"]
    assert payload["prompt_contract"]["name"] == "cloud_review_reasoning_v1"
    assert "payload=" in payload["prompt_bundle"]["user_prompt"]
    assert set(payload["artifacts"].keys()) == {
        "review_case_pack",
        "review_memory",
        "strategy_quality",
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
        "stock_selection_quality_weekly_rollup",
        "stock_selection_quality_regime_slice",
        "stock_selection_factor_governance",
        "trading_plan_brief",
        "market_env_regime_similarity",
    }
    assert payload["artifacts"]["stock_selection_quality"]["source"] == "candidate_history_live_scores"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["promotion_status"] == "promoted_warning"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["evidence_strength"] == "real_supported"
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_fail_closed_on_missing_required_inputs(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"
    write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}},
    )
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            write=True,
        )
    )

    assert payload["status"] == "missing_required_inputs"
    assert payload["missing_required_inputs"] == ["review_memory", "strategy_quality"]
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_bounds_provider_prompt_but_preserves_local_artifacts(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_default_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)
    huge_case = {
        "case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"},
        "large_repeated_detail": "x" * 300_000,
    }
    write_json(input_root / "review" / "review_case_pack_last.json", huge_case)

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        write=True,
    )

    prompt_bundle = payload.get("prompt_bundle")
    artifacts = payload.get("artifacts")
    assert isinstance(prompt_bundle, dict)
    assert isinstance(artifacts, dict)
    assert prompt_bundle["cloud_prompt_compacted"] is True
    assert isinstance(prompt_bundle["cloud_prompt_payload_chars"], int)
    assert isinstance(prompt_bundle["cloud_prompt_payload_char_limit"], int)
    assert prompt_bundle["cloud_prompt_payload_chars"] <= prompt_bundle["cloud_prompt_payload_char_limit"]
    assert len(str(artifacts["review_case_pack"]["large_repeated_detail"])) == 300_000
    assert "cloud_prompt_truncated" in str(prompt_bundle["user_prompt"])
    persisted = json.loads((output_root / "review" / "cloud_review_payload_last.json").read_text(encoding="utf-8"))
    assert persisted["artifacts"]["review_case_pack"]["large_repeated_detail"] == "x" * 300_000


@pytest.mark.skip(reason="retired five-layer and H2/H3 stage-card contract")
def test_generate_cloud_review_payload_supports_training_post_eval_scene(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_training_post_eval_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            review_scene="training_post_eval",
            producer_task_type="rl_high_budget_training",
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "training_post_eval"
    assert payload["evidence_level"] == "offline_eval"
    assert payload["window_type"] == "post_training_eval"
    assert payload["window_start"] == "2026-03-27T01:00:00+00:00"
    assert payload["window_end"] == "2026-03-28T02:00:00+00:00"
    assert payload["producer_task_type"] == "rl_high_budget_training"
    assert payload["scene_context"]["training_status"] == "ok"
    assert payload["scene_context"]["training_review_target"]["source_boundary"] == "formal_training_batch_latest"
    assert "正式 RL batch latest" in payload["scene_context"]["training_review_target"]["summary_line"]
    assert payload["artifacts"]["stock_selection_quality"]["source"] == "training_manifest_full_features"
    assert payload["scene_artifacts"]["rl_high_budget_training_last"]["tool"] == "run_rl_training"
    assert "latest_research_training_hint" not in payload["scene_context"]
    assert "distribution_r_track_isolated_training_result_readout_last" not in payload["scene_artifacts"]
    assert payload["model_context"]["latest_training_by_trader"][0]["trader_type"] == "stable"
    assert payload["scene_input_sources"]["training_history"].endswith("runtime_data/training_history.json")
    assert payload["formal_input_sources"]["trading_plan_offline_eval"].endswith("runtime_data/trading_plan_offline_eval_last.json")
    assert payload["formal_input_sources"]["promotion_evidence"].endswith("runtime_data/promotion_evidence_last.json")
    assert payload["formal_input_sources"]["fix_jiaqiang_stage1_rootcause"].endswith("runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json")
    assert payload["formal_evidence_summary"]["offline_eval"]["by_trader"]["stable"]["candidate"]["total_return"] == 0.11
    assert payload["formal_evidence_summary"]["promotion_evidence"]["recommendation"]["decision"] == "continue_observe"
    assert payload["formal_evidence_summary"]["stock_selection_quality"]["by_trader"]["stable"]["20d"] == 0.02
    assert payload["formal_evidence_summary"]["style_fit_shadow_report"]["by_trader"]["stable"]["style_fit_bucket"] == "fit"
    assert payload["formal_evidence_summary"]["held_action_score_report"]["by_trader"]["stable"]["action_hint_counts"]["add_candidate"] == 1
    assert payload["formal_evidence_summary"]["held_action_score_report"]["formal_use_allowed"].is_bool(False)
    assert payload["formal_input_sources"]["held_action_formal_candidate_evidence"].endswith("runtime_data/tmp/held_action_formal_candidate_evidence_last.json")
    assert payload["formal_input_sources"]["held_action_same_direction_assist_apply_candidate_compare"].endswith("runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json")
    assert payload["formal_input_sources"]["rl_step_c_selection_scores_raw_system_review"].endswith("runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json")
    assert payload["formal_input_sources"]["rl_step_c_effective_scores_system_review"].endswith("runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json")
    assert payload["formal_input_sources"]["rl_step_c_ranked_symbols_system_review"].endswith("runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json")
    held_candidate = payload["formal_evidence_summary"]["held_action_formal_candidate_evidence"]
    assert held_candidate["formal_use_allowed"].is_bool(False)
    assert held_candidate["same_direction_assist_stage"] == ""
    assert held_candidate["totals"]["held_action_count"] == 5
    assert held_candidate["by_trader"]["stable"]["formal_candidate_allowed_count"] == 1
    assert held_candidate["same_direction_assist_stage_by_trader"] == {}
    assert held_candidate["h2_candidate_by_trader"] == {}
    assert held_candidate["examples"][0]["same_direction_with_formal_plan"].is_bool(True)
    assert held_candidate["examples"][0]["score_source_semantics"] == "supervised_shadow_model"
    assert "shadow 模型读板" in str(held_candidate["examples"][0]["score_source_human_read"] or "")
    held_gate = payload["formal_evidence_summary"]["held_action_same_direction_assist_gate"]
    assert held_gate["formal_apply_candidate_allowed"].is_bool(False)
    assert held_gate["status"] == "blocked_by_structure"
    assert "same_direction_assist_compare_not_passed" in held_gate["system_blockers"]
    assert "profit_path_has_dominant_loss_layers" in held_gate["system_warnings"]
    held_compare = payload["formal_evidence_summary"]["held_action_same_direction_assist_apply_candidate_compare"]
    assert held_compare["system_review_status"] == "pending"
    assert held_compare["blocking_reason"] == "same_direction_assist_apply_candidate_compare_not_run"
    held_apply_request = payload["formal_evidence_summary"]["held_action_same_direction_assist_apply_request"]
    assert held_apply_request["request_status"] == "blocked"
    assert held_apply_request["formal_apply_candidate_allowed"].is_bool(False)
    assert held_apply_request["manual_decision_required"].is_bool(False)
    assert held_apply_request["gate_status"] == "blocked_by_structure"
    assert held_apply_request["next_action"] == "keep_formal_candidate_readonly_disable_apply_candidate"
    formal_position_sizing = payload["formal_evidence_summary"]["formal_position_sizing"]
    assert formal_position_sizing["mode_effective"] == "market_regime_position_overlay_v1"
    assert formal_position_sizing["source"] == "formal_trading_plan_diagnostics"
    formal_exit_policy = payload["formal_evidence_summary"]["formal_exit_policy"]
    assert formal_exit_policy["mode_effective"] == "off"
    assert formal_exit_policy["source"] == "formal_trading_plan_diagnostics"
    layer3 = payload["formal_evidence_summary"]["responsibility_layer_3_completion"]
    assert layer3["status"] == "complete_formal_position_sizing_runtime_diagnostics"
    assert layer3["legacy_global_calibration_posterior_policy_retired"].is_bool(True)
    assert payload["formal_evidence_summary"]["rl_closure_readiness"]["status"] == "not_ready"
    assert payload["formal_evidence_summary"]["rl_closure_readiness"]["formal_mainline_change_allowed"].is_bool(False)
    assert payload["formal_evidence_summary"]["rl_closure_readiness"]["current_evidence"]["profitability_gate_reason"] == "candidate_beats_equal_weight"
    assert payload["formal_evidence_summary"]["rl_closure_readiness"]["current_evidence"]["profitability_gate_core_horizons"] == ["20", "60"]
    assert payload["formal_evidence_summary"]["rl_closure_readiness"]["current_evidence"]["posterior_reason"] == "too_few_windows_per_trader"
    overview = payload["formal_evidence_summary"]["responsibility_layers_completion_overview"]
    assert overview["current_phase_closure_status"] == "in_progress"
    assert overview["current_phase_closure_read"] == "not_all_layers_current_phase_complete"
    assert overview["formal_behavior_change_allowed"].is_bool(False)
    assert overview["rl_overall_burden_reduction_claim_allowed"].is_bool(False)
    assert overview["step_c_field_matrix"]["new_readboard_added"].is_bool(False)
    assert overview["step_c_field_matrix"]["field_reuse_policy"]["rule"] == ("responsibility_handoff_does_not_imply_field_deletion")
    assert overview["step_c_field_matrix"]["by_field"]["selection_scores_raw"]["field_status"] == ("zero_behavior_cleanup_applied")
    assert overview["step_c_field_matrix"]["by_field"]["selection_scores_raw"]["action_allowed"] == ("runtime_input_removed_output_trace_preserved")
    assert overview["step_c_field_matrix"]["by_field"]["effective_scores"]["field_status"] == ("bounded_strength_supplier_formal_wiring_landed_not_deletion")
    assert "degraded_trace_to_original_effective_scores" in overview["step_c_field_matrix"]["by_field"]["effective_scores"]["served_capabilities"]
    assert overview["step_c_field_matrix"]["by_field"]["ranked_symbols"]["field_status"] == ("blocked_readonly_shadow_only")
    assert overview["step_c_field_matrix"]["by_field"]["ranked_symbols"]["deletion_policy"] == ("formal_owner_handoff_applied_but_field_not_deletable_until_remaining_consumers_cleanup")
    assert overview["step_c_field_matrix"]["final_status_summary"]["selection_scores_raw"]["final_read"] == ("runtime_input_removed_output_trace_preserved")
    assert overview["step_c_field_matrix"]["final_status_summary"]["effective_scores"]["final_read"] == ("bounded_strength_supplier_formal_wiring_landed_not_deletion")
    assert overview["step_c_field_matrix"]["final_status_summary"]["ranked_symbols"]["final_read"] == ("explicit_candidate_order_owner_handoff_guarded_not_deletion")
    assert "effective_scores_review_is_not_formal_deletion" in overview["step_c_field_matrix"]["misread_guardrails"]
    layer1_handoff = payload["formal_evidence_summary"]["responsibility_layer_1_capability_handoff"]
    strength_review = layer1_handoff["strength_explanation_supplier_review"]
    assert strength_review["status"] == "ready_for_manual_review_not_deletion"
    assert strength_review["replacement_source"] == "effective_scores_rank_based"
    assert strength_review["replacement_policy"] == "rank_based_effective_score_v1"
    assert strength_review["ready_for_formal_deletion"].is_bool(False)
    assert strength_review["formal_behavior_apply_allowed"].is_bool(False)
    assert "rl_mainline_released" in strength_review["does_not_claim"]
    closure_readout = strength_review["manual_review_closure_readout"]
    assert closure_readout["status"] == "pending_manual_review"
    assert closure_readout["ack_state_source"] == "runtime_data/manual_review_ack.json"
    assert closure_readout["formal_deletion_allowed_after_ack"].is_bool(False)
    assert "delete_effective_scores_runtime_input" in closure_readout["does_not_unlock"]
    assert "responsibility_layer_1_capability_handoff" in payload["formal_evidence_summary"]
    prompt_bundle = payload["prompt_bundle"]
    assert isinstance(prompt_bundle.value, dict)
    cloud_prompt_payload_chars = prompt_bundle["cloud_prompt_payload_chars"].value
    cloud_prompt_payload_char_limit = prompt_bundle["cloud_prompt_payload_char_limit"].value
    assert isinstance(cloud_prompt_payload_chars, int)
    assert isinstance(cloud_prompt_payload_char_limit, int)
    assert cloud_prompt_payload_chars <= cloud_prompt_payload_char_limit
    assert payload["prompt_bundle"]["cloud_prompt_compacted"].is_bool(True)
    step_c_review = payload["formal_evidence_summary"]["rl_step_c_selection_scores_raw_system_review"]
    assert step_c_review["apply_path"] == "readonly_or_zero_behavior"
    assert step_c_review["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert step_c_review["path_blockers"] == []
    assert step_c_review["system_review_status"] == "blocked"
    assert step_c_review["zero_behavior_cleanup_allowed"].is_bool(True)
    assert step_c_review["zero_behavior_cleanup_blockers"] == []
    assert step_c_review["formal_behavior_apply_allowed"].is_bool(False)
    assert step_c_review["formal_behavior_blockers"] == ["rl_closure_readiness_not_ready"]
    assert step_c_review["blocking_scope"] == "formal_behavior_only"
    assert step_c_review["local_shadow"]["local_shadow_passed_count"] == 4
    for retired_key in (
        "capability_migration_ready",
        "zero_behavior_apply_allowed",
        "money_gate_status",
    ):
        assert retired_key not in step_c_review
    step_c_next = payload["formal_evidence_summary"]["rl_step_c_next_apply_candidate"]
    assert step_c_next["field"] == "selection_scores_raw"
    assert step_c_next["apply_path"] == "readonly_or_zero_behavior"
    assert step_c_next["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert step_c_next["path_read"] == "zero_behavior_cleanup_runtime_input_removed_trace_preserved"
    assert "rl_mainline_released" in step_c_next["must_not_read_as"]
    assert step_c_next["request_status"] == "zero_behavior_ready_for_apply"
    assert step_c_next["path_blockers"] == []
    for retired_key in (
        "capability_migration_ready",
        "zero_behavior_apply_allowed",
        "formal_behavior_apply_allowed",
        "money_gate_status",
    ):
        assert retired_key not in step_c_next
    assert step_c_next["why_this_next"] == "lightest_candidate_first"
    assert step_c_next["next_action"] == "apply_zero_behavior_serving_cleanup"
    assert step_c_next["same_window_evidence_preparation"]["status"] == "not_needed_for_zero_behavior_apply"
    assert step_c_next["same_window_evidence_preparation"]["system_gate_snapshot"]["profitability_gate_reason"] == "candidate_beats_equal_weight"
    assert step_c_next["same_window_evidence_preparation"]["system_gate_snapshot"]["posterior_reason"] == "too_few_windows_per_trader"
    assert step_c_next["same_window_evidence_preparation"]["system_gate_snapshot"]["posterior_windows_used"] == 4
    assert "fix_jiaqiang_stage1_rootcause_last" in step_c_next["same_window_evidence_preparation"]["required_sources"]
    effective_review = payload["formal_evidence_summary"]["rl_step_c_effective_scores_system_review"]
    assert effective_review["field"] == "effective_scores"
    assert effective_review["apply_path"] == "bounded_responsibility_transfer"
    assert effective_review["apply_path_status"] == "ready_for_bounded_transfer_review"
    assert effective_review["bounded_transfer_review"]["replacement_policy"] == "rank_based_effective_score_v1"
    assert effective_review["bounded_transfer_review"]["formal_deletion_allowed"].is_bool(False)
    assert effective_review["bounded_transfer_review"]["behavior_delta_scope"]["allowed_changes"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "orders" in effective_review["bounded_transfer_review"]["behavior_delta_scope"]["forbidden_changes"]
    nested_effective_review = payload["formal_evidence_summary"]["rl_step_c_system_reviews"]["effective_scores"]
    assert nested_effective_review["system_review_status"] == "blocked"
    assert nested_effective_review["blocking_reason"] == "formal_behavior_blocked_but_bounded_transfer_review_allowed"
    assert nested_effective_review["bounded_transfer_review"]["rollback_plan"] == ("restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only")
    ranked_review = payload["formal_evidence_summary"]["rl_step_c_ranked_symbols_system_review"]
    assert ranked_review["field"] == "ranked_symbols"
    assert ranked_review["soft_warnings"] == ["ranked_symbols_is_heavier_than_selection_scores_raw"]
    assert ranked_review["ranked_symbols_blocking_review"]["status"] == "blocked_readonly_shadow_only"
    assert ranked_review["ranked_symbols_blocking_review"]["deletion_allowed"].is_bool(False)
    assert "effective_scores_bounded_transfer_review_closed_not_deletion" in ranked_review["ranked_symbols_blocking_review"]["required_preconditions_before_next_review"]
    assert ranked_review["ranked_symbols_blocking_review"]["precondition_contracts"]["effective_scores_review_closure"]["deletion_allowed_after_closure"].is_bool(False)
    assert ranked_review["ranked_symbols_blocking_review"]["readonly_evidence_completeness_review"]["no_active_symbols_for_rl_serving_status"] == "not_observed_worse"
    assert ranked_review["ranked_symbols_blocking_review"]["readonly_evidence_completeness_review"]["bounded_transfer_review_allowed_after_evidence_complete"].is_bool(False)
    assert ranked_review["ranked_symbols_blocking_review"]["final_safety_contract"]["bounded_transfer_review_allowed"].is_bool(False)
    assert "projection_unstable_under_deterministic_shadow_order" in ranked_review["ranked_symbols_blocking_review"]["final_safety_contract"]["stop_conditions"]
    assert "empty_candidate_pool" in ranked_review["ranked_symbols_blocking_review"]["forbidden_actions"]
    nested_ranked_review = payload["formal_evidence_summary"]["rl_step_c_system_reviews"]["ranked_symbols"]
    assert nested_ranked_review["system_review_status"] == "blocked"
    assert nested_ranked_review["ranked_symbols_blocking_review"]["bounded_transfer_review_allowed"].is_bool(False)
    assert payload["formal_evidence_summary"]["profit_path"]["dominant_loss_layers"] == [
        "upstream_selection_loss",
        "team_gate_loss",
    ]
    assert payload["formal_evidence_summary"]["team_gate_context"]["policy_retired"].is_bool(True)
    assert payload["formal_evidence_summary"]["team_gate_context"]["environment"] == ""
    assert payload["review_request"]["rootcause_order"][:3] == [
        "formal_evaluation",
        "upstream_selection_loss",
        "team_gate_loss",
    ]
    assert any("只作为决策过程和模块分工背景" in item for item in payload["review_request"]["scene_specific_checks"])
    assert any("云端反馈只帮助改进分析" in item for item in payload["review_request"]["guardrails"])
    assert any("当前决策过程由哪些模块或方法承接" in item for item in payload["review_request"]["focus_questions"])
    assert payload["review_request"]["responsibility_split_hint"]["upstream_selection"] == [
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
        "held_action_formal_candidate_evidence",
        "held_action_same_direction_assist_apply_candidate_compare",
        "held_action_h3_independent_override_readiness",
        "profit_path.aggregate.upstream_selection_loss",
    ]
    assert payload["review_request"]["responsibility_split_hint"]["team_gate"] == [
        "team_gate_context",
        "held_quality_for_team_gate_shadow",
        "profit_path.aggregate.team_gate_loss",
    ]
    assert payload["artifacts"]["style_fit_shadow_report"]["summary"]["fit_trader_count"] == 2
    assert payload["artifacts"]["held_action_score_report"]["summary"]["held_action_count"] == 2
    assert "formal_evidence_summary" in payload["prompt_bundle"]["user_prompt"]
    assert "scene_specific_checks" in payload["prompt_bundle"]["user_prompt"]


def test_generate_cloud_review_payload_supports_paper_trading_window_scene(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "paper", "case_id": "case-paper"}},
    )
    write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-03-28"})
    write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-03-28"})
    write_json(
        input_root / "paper_trading_last.json",
        {
            "status": "ok",
            "window_start": "2026-03-01",
            "window_end": "2026-03-28",
        },
    )
    write_json(
        input_root / "paper_active" / "paper_auto_evolution_last.json",
        {"status": "ok"},
    )
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            producer_task_type="paper_trading_window",
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "paper_trading_window"
    assert payload["evidence_level"] == "paper"
    assert payload["window_type"] == "rolling_window"
    assert payload["window_start"] == "2026-03-01"
    assert payload["window_end"] == "2026-03-28"
    assert payload["scene_context"]["paper_status"] == "ok"
    assert payload["scene_context"]["paper_auto_evolution_status"] == "ok"
    assert payload["scene_artifacts"]["paper_trading_last"]["status"] == "ok"


def test_generate_cloud_review_payload_accepts_manual_compat_producer_as_training_post_eval(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_training_post_eval_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            producer_task_type="rl_manual_compat_training",
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "training_post_eval"
    assert payload["producer_task_type"] == "rl_manual_compat_training"


def test_cloud_review_scene_catalog_helpers_are_human_readable() -> None:
    catalog = get_cloud_review_scene_catalog()
    by_scene = {str(item.get("scene") or ""): item for item in catalog}

    assert len(catalog) == 5
    assert humanize_cloud_review_scene("training_post_eval") == "训练后复盘"
    assert "RL 训练" in describe_cloud_review_scene("training_post_eval")
    assert resolve_cloud_review_producer_task_type("governance_case") == "review_case_pack"
    assert resolve_cloud_review_producer_task_type("paper_trading_window") == "paper_trading_window"
    assert str((by_scene.get("training_post_eval") or {}).get("trigger_mode") or "") == "auto_and_manual"
    assert str((by_scene.get("paper_trading_window") or {}).get("trigger_mode") or "") == "auto_and_manual"


def test_generate_cloud_review_payload_training_post_eval_prefers_mainline_batch_over_evidence_latest(
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_training_post_eval_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)
    write_json(
        input_root / "tmp" / "rl_training_batch_last.json",
        {
            "status": "finished",
            "batch_id": "evidence-batch",
            "mode": "formal",
            "trader_types": ["explorer"],
            "results_by_trader_type": {
                "explorer": {
                    "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}},
                    "result": {},
                }
            },
        },
    )
    write_json(
        input_root / "tmp" / "rl_training_batch" / "mainline-batch.json",
        {
            "status": "finished",
            "batch_id": "mainline-batch",
            "mode": "formal",
            "trader_types": ["stable"],
            "results_by_trader_type": {
                "stable": {
                    "status": "done",
                    "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}},
                    "result": {},
                }
            },
        },
    )

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            review_scene="training_post_eval",
            producer_task_type="training_post_eval",
            write=False,
        )
    )

    target = payload["scene_context"]["training_review_target"]
    assert target["source_boundary"] == "formal_training_batch_latest"
    assert target["source_path"].endswith("runtime_data/tmp/rl_training_batch/mainline-batch.json")

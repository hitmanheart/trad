"""
文件路径：tests/unit/test_rl_step_c_system_review_service.py
文件名：test_rl_step_c_system_review_service.py
文件职责：保护 Step C 系统级复核卡的最小契约与阻断逻辑。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard, get_type_hints

from tools.diagnostics.build_rl_step_d_candidate_lane_evidence import (
    build_rl_step_d_candidate_lane_evidence,
)
from zservices.governance.manual_review_item_ids import rl_step_c_bounded_transfer_item_id
from zservices.preflight.formal_evidence_summary_service import (
    build_rl_step_c_next_apply_candidate_summary,
)
from zservices.preflight.rl_step_c_system_review_service import (
    _build_path_read_guardrails,
    generate_rl_step_c_system_review,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def test_path_read_guardrails_contract_is_typed() -> None:
    hints = get_type_hints(_build_path_read_guardrails)

    out = _build_path_read_guardrails(
        "effective_scores",
        {"apply_path_status": "ready_for_bounded_transfer_review"},
    )

    assert hints["return"].__name__ == "PathReadGuardrails"
    assert out["path_read"] == "bounded_transfer_manual_review_not_deletion"
    assert "formal_deletion_allowed" in out["must_not_read_as"]
    assert "reward_or_observation_change_allowed" in out["must_not_read_as"]


def _write_step_c_smoke_plan(runtime_root: Path, field: str) -> None:
    _write_step_c_smoke_plan_for_lane(runtime_root, field=field, smoke_lane=field)


def _write_step_c_smoke_plan_final_only(runtime_root: Path, field: str) -> None:
    _write_step_c_smoke_plan_for_lane(runtime_root, field=field, smoke_lane=field, file_name="trading_plan_final.json")


def _write_step_c_smoke_plan_for_lane(
    runtime_root: Path,
    *,
    field: str,
    smoke_lane: str,
    replacement_policy: str = "",
    file_name: str = "trading_plan_final.json",
) -> None:
    extra = (
        {"effective_scores_replacement_policy": str(replacement_policy)}
        if str(replacement_policy).strip()
        else {}
    )
    if str(field) == "ranked_symbols":
        extra = {
            **extra,
            "shadow_ranked_symbols_source": "effective_scores_then_selection_scores_raw_then_symbol",
            "attribution_hint": "ranked_symbols_replaced_by_deterministic_shadow_order",
        }
    _write_json(
        runtime_root / "test" / "step_c_readout_smoke" / smoke_lane / "2026-04-17" / file_name,
        {
            "diagnostics": {
                "per_trader": {
                    "stable": {
                        "rl_step_c_shadow_summary": {
                            "status": "ready",
                            "field_under_test": field,
                            "local_shadow_passed": True,
                            "row_contract_stable": True,
                            "projection_stable": True,
                            "action_counts_stable": True,
                            "seat_action_mode_counts_stable": True,
                            "difference_symbol_count": 0,
                            "allowed_difference_symbol_count": 0,
                            "unexpected_difference_symbol_count": 0,
                            "attribution_hint": "selection_scores_raw_only_affects_diagnostics",
                            **extra,
                        }
                    },
                    "trend": {
                        "rl_step_c_shadow_summary": {
                            "status": "ready",
                            "field_under_test": field,
                            "local_shadow_passed": True,
                            "row_contract_stable": True,
                            "projection_stable": True,
                            "action_counts_stable": True,
                            "seat_action_mode_counts_stable": True,
                            "difference_symbol_count": 0,
                            "allowed_difference_symbol_count": 0,
                            "unexpected_difference_symbol_count": 0,
                            "attribution_hint": "selection_scores_raw_only_affects_diagnostics",
                            **extra,
                        }
                    },
                }
            }
        },
    )


def _write_rank_based_replay_report(runtime_root: Path) -> None:
    days = ["2026-04-17", "2026-04-23"]
    traders = ["stable", "trend"]
    plan_root = runtime_root / "production_aligned_replay_generated_plans" / "rank_based_demo"
    for day in days:
        for trader in traders:
            _write_json(
                plan_root / day / f"trading_plan_{trader}.json",
                {
                    "diagnostics": {
                        "trader": {
                            "rl_step_c_shadow_summary": {
                                "status": "ready",
                                "field_under_test": "effective_scores",
                                "effective_scores_replacement_policy": "rank_based_effective_score_v1",
                                "shadow_effective_scores_source": "rank_based_effective_score_v1",
                                "local_shadow_passed": True,
                                "row_contract_stable": True,
                                "projection_stable": True,
                                "action_counts_stable": True,
                                "seat_action_mode_counts_stable": True,
                                "unexpected_difference_symbol_count": 0,
                            }
                        }
                    }
                },
            )
    _write_json(
        runtime_root / "production_aligned_replay_last__research_step_c_effective_scores_rank_based_week_demo.json",
        {
            "status": "prepare_only",
            "runtime_channel": "research_step_c_effective_scores_rank_based_week_demo",
            "readonly_candidate_shadow_field": "effective_scores_rank_based",
            "request": {
                "replay_mode": "rebuild_all_with_current_incumbents",
                "runtime_channel": "research_step_c_effective_scores_rank_based_week_demo",
                "readonly_candidate_shadow_field": "effective_scores_rank_based",
                "trader_types": traders,
                "snapshot_root": "runtime_data/research_step_c_snapshot_sandbox_demo",
                "write_last": False,
            },
            "results": {
                "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/rank_based_demo",
                "trading_days": {
                    "count": len(days),
                    "sample": days,
                },
                "selected_window_ends": days,
                "backfill": {
                    "generated_days": len(days),
                    "files_written": len(days) * len(traders),
                    "days_with_missing_account_snapshot": 1,
                    "errors": 0,
                },
            },
        },
    )


def test_generate_rl_step_c_system_review_allows_selection_scores_raw_zero_behavior_deletion_when_rl_closure_not_ready(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan(runtime_root, "selection_scores_raw")
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "not_ready",
                "formal_mainline_change_allowed": False,
                "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "rl_feedback_policy": "readonly_shadow_only",
                "step_c_review_ready": False,
                "current_evidence": {
                    "profitability_gate_status": "insufficient_data",
                    "profitability_gate_reason": "missing_required_weeks_or_data: horizons=[20, 60]",
                    "profitability_gate_core_horizons": ["20", "60"],
                    "homogeneity_research_gate_status": "pass",
                    "posterior_ready_for_governed_enforce": False,
                    "posterior_step_c_review_ready": False,
                    "posterior_step_c_review_reason": "project_windows_below_minimum,trader_ready_count_below_minimum",
                    "posterior_reason": "too_few_windows_per_trader",
                    "posterior_windows_used": 0,
                    "posterior_traders_ready_count": 0,
                    "behavior_blockers": [],
                },
            }
        },
    )
    _write_json(runtime_root / "trading_plan_offline_eval_last.json", {"results": {"stable__20": {"ok": True}}})
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {
            "recommendation": {"decision": "continue_observe", "reason": "shadow_only"},
            "profitability_gate": {
                "status": "insufficient_data",
                "reason": "missing_required_weeks_or_data: horizons=[20, 60]",
                "by_horizon": {"20": {}, "60": {}},
            },
        },
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )
    _write_json(
        runtime_root / "position_sizing_posterior_last.json",
        {
            "diagnostics": {
                "status": "insufficient_posterior_data",
                "reason": "too_few_windows_per_trader",
                "ready_for_governed_enforce": False,
                "windows_used": 0,
                "traders_ready_count": 0,
            }
        },
    )

    out = generate_rl_step_c_system_review(
        field="selection_scores_raw",
        input_root=runtime_root,
        output_root=runtime_root,
        write=True,
    )

    assert out["field"] == "selection_scores_raw"
    assert out["apply_path"] == "readonly_or_zero_behavior"
    assert out["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert out["path_blockers"] == []
    assert out["capability_gate_status"] == "passed"
    assert out["capability_migration_ready"] is True
    assert out["capability_blockers"] == []
    assert out["formal_behavior_gate_status"] == "blocked"
    assert out["formal_behavior_apply_allowed"] is False
    assert out["formal_behavior_blockers"] == ["rl_closure_readiness_not_ready"]
    assert out["zero_behavior_gate_status"] == "passed"
    assert out["zero_behavior_apply_allowed"] is True
    assert out["zero_behavior_blockers"] == []
    assert out["zero_behavior_cleanup_allowed"] is True
    assert out["zero_behavior_cleanup_blockers"] == []
    assert out["money_gate_status"] == "passed"
    assert out["money_gate_blockers"] == []
    assert out["system_review_status"] == "passed_zero_behavior"
    assert out["ready_for_deletion_discussion"] is True
    assert out["ready_for_formal_deletion"] is True
    assert out["blocking_reason"] == "formal_behavior_blocked_but_zero_behavior_cleanup_allowed"
    assert out["blocking_scope"] == "formal_behavior_only"
    assert "rl_closure_readiness_not_ready" in _json_string_list(out, "hard_blockers")
    local_shadow = _json_object(out, "local_shadow")
    assert local_shadow["status"] == "ready"
    assert local_shadow["local_shadow_passed_count"] == 2
    system_review_gate = _json_object(out, "system_review_gate")
    assert system_review_gate["profitability_gate_reason"] == "missing_required_weeks_or_data: horizons=[20, 60]"
    assert system_review_gate["profitability_gate_core_horizons"] == ["20", "60"]
    assert system_review_gate["posterior_reason"] == "too_few_windows_per_trader"
    assert system_review_gate["posterior_step_c_review_ready"] is False
    assert system_review_gate["posterior_windows_used"] == 0
    assert system_review_gate["posterior_traders_ready_count"] == 0
    assert (runtime_root / "tmp" / "rl_step_c_selection_scores_raw_system_review_last.json").exists()

    _write_step_c_smoke_plan(runtime_root, "effective_scores")
    effective_out = generate_rl_step_c_system_review(
        field="effective_scores",
        input_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )
    assert effective_out["system_review_status"] == "blocked"
    assert effective_out["apply_path_status"] == "blocked_by_contract_sequence"
    assert effective_out["path_blockers"] == [
        "effective_scores_requires_explicit_contract_after_selection_scores_raw"
    ]


def test_generate_rl_step_c_system_review_accepts_final_only_smoke_plan(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan_final_only(runtime_root, "selection_scores_raw")
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "not_ready",
                "formal_mainline_change_allowed": False,
                "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "rl_feedback_policy": "readonly_shadow_only",
                "step_c_review_ready": False,
                "current_evidence": {
                    "profitability_gate_status": "insufficient_data",
                    "posterior_ready_for_governed_enforce": False,
                    "posterior_step_c_review_ready": False,
                    "posterior_windows_used": 0,
                    "posterior_traders_ready_count": 0,
                    "behavior_blockers": [],
                },
            }
        },
    )
    _write_json(runtime_root / "trading_plan_offline_eval_last.json", {"results": {"stable__20": {"ok": True}}})
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {"recommendation": {"decision": "continue_observe", "reason": "shadow_only"}},
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )
    _write_json(
        runtime_root / "position_sizing_posterior_last.json",
        {
            "diagnostics": {
                "status": "insufficient_posterior_data",
                "ready_for_governed_enforce": False,
                "windows_used": 0,
                "traders_ready_count": 0,
            }
        },
    )

    out = generate_rl_step_c_system_review(
        field="selection_scores_raw",
        input_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )

    local_shadow = _json_object(out, "local_shadow")
    assert local_shadow["status"] == "ready"
    assert local_shadow["local_shadow_passed_count"] == 2


def test_generate_rl_step_c_system_review_attaches_effective_scores_replacement_source_shadow(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan(runtime_root, "effective_scores")
    _write_step_c_smoke_plan_for_lane(
        runtime_root,
        field="effective_scores",
        smoke_lane="effective_scores_rank_based",
        replacement_policy="rank_based_effective_score_v1",
    )
    _write_rank_based_replay_report(runtime_root)
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "not_ready",
                "formal_mainline_change_allowed": False,
                "step_c_review_ready": False,
            }
        },
    )
    _write_json(runtime_root / "trading_plan_offline_eval_last.json", {"results": {"stable__20": {"ok": True}}})
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {"recommendation": {"decision": "continue_observe", "reason": "shadow_only"}},
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )

    out = generate_rl_step_c_system_review(
        field="effective_scores",
        input_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )

    assert out["field"] == "effective_scores"
    replacement_source_shadow = _json_object(out, "replacement_source_shadow")
    assert replacement_source_shadow["status"] == "ready"
    assert replacement_source_shadow["field_under_test"] == "effective_scores"
    assert replacement_source_shadow["shadow_lane"] == "effective_scores_rank_based"
    assert replacement_source_shadow["replacement_source_ready"] is True
    assert replacement_source_shadow["effective_scores_replacement_policy"] == "rank_based_effective_score_v1"
    evidence_refs = _json_object(out, "evidence_refs")
    replacement_source_shadow_plan_path = evidence_refs["replacement_source_shadow_plan_path"]
    assert isinstance(replacement_source_shadow_plan_path, str)
    assert replacement_source_shadow_plan_path.endswith(
        "runtime_data/test/step_c_readout_smoke/effective_scores_rank_based/2026-04-17/trading_plan_final.json"
    )
    assert out["apply_path"] == "bounded_responsibility_transfer"
    assert out["apply_path_status"] == "ready_for_bounded_transfer_review"
    assert out["path_read"] == "bounded_transfer_manual_review_not_deletion"
    path_human_read = out["path_human_read"]
    assert isinstance(path_human_read, str) and "强弱解释供货方" in path_human_read
    assert "formal_deletion_allowed" in _json_string_list(out, "must_not_read_as")
    assert "rl_mainline_released" in _json_string_list(out, "must_not_read_as")
    assert out["path_blockers"] == []
    assert out["system_review_status"] == "blocked"
    assert out["blocking_reason"] == "formal_behavior_blocked_but_bounded_transfer_review_allowed"
    assert out["formal_behavior_apply_allowed"] is False
    assert out["ready_for_deletion_discussion"] is True
    bounded_review = _json_object(out, "bounded_transfer_review")
    assert bounded_review["owner_module"] == "StockSelector effective scoring + RL post-processing diagnostics"
    assert bounded_review["source_of_truth"] == "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
    assert bounded_review["replacement_source"] == "effective_scores_rank_based"
    assert bounded_review["replacement_policy"] == "rank_based_effective_score_v1"
    behavior_delta_scope = _json_object(bounded_review, "behavior_delta_scope")
    assert behavior_delta_scope["allowed_changes"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "target_position" in _json_string_list(behavior_delta_scope, "forbidden_changes")
    assert "no_order_or_position_change" in _json_string_list(bounded_review, "risk_bounds")
    assert bounded_review["system_evidence_status"] == "review_ready_but_formal_behavior_blocked"
    assert bounded_review["formal_deletion_allowed"] is False
    supplier_stability = _json_object(bounded_review, "supplier_stability_review")
    assert supplier_stability["status"] == "stable_for_manual_review_not_deletion"
    assert supplier_stability["scope"] == "strength_explanation_supplier_only"
    main_lane = _json_object(supplier_stability, "main_lane")
    replacement_lane = _json_object(supplier_stability, "replacement_lane")
    assert main_lane["stable_for_supplier_review"] is True
    assert replacement_lane["shadow_lane"] == "effective_scores_rank_based"
    assert replacement_lane["replacement_policy"] == "rank_based_effective_score_v1"
    assert replacement_lane["replacement_policy_matched"] is True
    assert replacement_lane["stable_for_supplier_review"] is True
    assert supplier_stability["allowed_difference_scope"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "change_orders_or_positions" in _json_string_list(supplier_stability, "forbidden_unlocks")
    assert supplier_stability["manual_review_allowed"] is True
    assert supplier_stability["deletion_allowed"] is False
    assert supplier_stability["formal_behavior_apply_allowed"] is False
    assert supplier_stability["next_required_action"] == "manual_review_strength_explanation_supplier_only"
    candidate_admission = _json_object(bounded_review, "candidate_lane_replay_admission")
    assert candidate_admission["status"] == "ready_for_candidate_lane_replay_design_not_deletion"
    assert candidate_admission["ready_for_replay_admission"] is True
    assert candidate_admission["scope"] == "effective_scores_rank_based_candidate_lane_isolated_replay_only"
    baseline_lane = _json_object(candidate_admission, "baseline_lane")
    candidate_lane = _json_object(candidate_admission, "candidate_lane")
    assert baseline_lane["shadow_lane"] == "effective_scores"
    assert candidate_lane["shadow_lane"] == "effective_scores_rank_based"
    assert candidate_lane["replacement_policy"] == "rank_based_effective_score_v1"
    assert candidate_admission["source_of_truth"] == "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
    assert "row_contract_stable" in _json_string_list(candidate_admission, "required_stability_checks")
    assert "no_active_symbols_for_rl_serving_not_worse" in _json_string_list(candidate_admission, "required_stability_checks")
    assert candidate_admission["allowed_output_delta_fields"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "target_position" in _json_string_list(candidate_admission, "forbidden_output_delta_fields")
    assert "orders" in _json_string_list(candidate_admission, "forbidden_output_delta_fields")
    assert "overwrite_formal_latest" in _json_string_list(candidate_admission, "forbidden_actions")
    assert "delete_effective_scores_runtime_input" in _json_string_list(candidate_admission, "forbidden_actions")
    assert "keep_formal_effective_scores_runtime_input" in _json_string_list(candidate_admission, "rollback_plan")
    assert "formal_deletion" in _json_string_list(candidate_admission, "does_not_allow")
    candidate_evidence = _json_object(bounded_review, "candidate_lane_replay_evidence")
    assert candidate_evidence["status"] == "complete_isolated_candidate_lane_evidence_not_deletion"
    assert candidate_evidence["evidence_ready"] is True
    assert candidate_evidence["source_of_truth"] == "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
    baseline_evidence_lane = _json_object(candidate_evidence, "baseline_lane")
    candidate_evidence_lane = _json_object(candidate_evidence, "candidate_lane")
    assert baseline_evidence_lane["shadow_lane"] == "effective_scores"
    assert baseline_evidence_lane["stable_for_replay_evidence"] is True
    assert candidate_evidence_lane["shadow_lane"] == "effective_scores_rank_based"
    assert candidate_evidence_lane["replacement_policy"] == "rank_based_effective_score_v1"
    assert candidate_evidence_lane["stable_for_replay_evidence"] is True
    assert candidate_evidence_lane["unexpected_difference_symbol_count_total"] == 0
    historical_replay = _json_object(candidate_evidence, "historical_production_aligned_replay")
    assert historical_replay["status"] == "complete_historical_isolated_replay_not_deletion"
    assert historical_replay["evidence_ready"] is True
    assert historical_replay["trading_days_count"] == 2
    assert historical_replay["rows_total"] == 4
    assert historical_replay["rows_with_summary"] == 4
    assert historical_replay["policy_matched_count"] == 4
    assert historical_replay["local_shadow_passed_count"] == 4
    assert historical_replay["row_contract_stable_count"] == 4
    assert historical_replay["projection_stable_count"] == 4
    assert historical_replay["action_counts_stable_count"] == 4
    assert historical_replay["seat_action_mode_counts_stable_count"] == 4
    assert historical_replay["unexpected_difference_symbol_count_total"] == 0
    assert historical_replay["generated_days"] == 2
    assert historical_replay["files_written"] == 4
    assert historical_replay["days_with_missing_account_snapshot"] == 1
    assert historical_replay["formal_latest_not_overwritten"] is True
    assert historical_replay["orders_positions_reward_observation_action_space_label_unchanged"] is True
    assert "formal_deletion" in _json_string_list(historical_replay, "does_not_allow")
    assert "formal_latest_not_overwritten" in _json_string_list(candidate_evidence, "acceptance_checks")
    assert "orders_positions_reward_observation_action_space_label_unchanged" in _json_string_list(candidate_evidence, "acceptance_checks")
    assert "overwrite_formal_latest" in _json_string_list(candidate_evidence, "does_not_allow")
    closure_contract = _json_object(bounded_review, "manual_review_closure_contract")
    assert closure_contract["ack_meaning"] == "effective_scores_bounded_transfer_review_closed_not_deletion"
    assert closure_contract["ack_closes_pending_item_only"] is True
    assert "delete_effective_scores_runtime_input" in _json_string_list(closure_contract, "ack_does_not_allow")
    assert "change_orders_or_positions" in _json_string_list(closure_contract, "ack_does_not_allow")
    assert closure_contract["next_allowed_work_after_ack"] == "ranked_symbols_readonly_precondition_recheck_only"
    assert "effective_scores_replacement_source_shadow_ready" in _json_string_list(out, "soft_warnings")
    assert "effective_scores_explicit_bounded_transfer_contract_ready" in _json_string_list(out, "soft_warnings")
    artifacts = _json_object(out, "artifacts")
    last_path = artifacts["last_path"]
    assert isinstance(last_path, str) and "effective_scores_rank_based" not in last_path
    assert out["ready_for_formal_deletion"] is False

    next_candidate = build_rl_step_c_next_apply_candidate_summary({"effective_scores": out})
    assert next_candidate["field"] == "effective_scores"
    assert next_candidate["apply_path"] == "bounded_responsibility_transfer"
    assert next_candidate["apply_path_status"] == "ready_for_bounded_transfer_review"
    assert next_candidate["request_status"] == "bounded_transfer_ready_for_review"
    assert next_candidate["path_blockers"] == []
    assert next_candidate["bounded_transfer_review"]["replacement_policy"] == "rank_based_effective_score_v1"


def test_build_rl_step_d_candidate_lane_evidence_is_readonly_not_formal_release(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan(runtime_root, "effective_scores")
    _write_step_c_smoke_plan_for_lane(
        runtime_root,
        field="effective_scores",
        smoke_lane="effective_scores_rank_based",
        replacement_policy="rank_based_effective_score_v1",
    )
    _write_rank_based_replay_report(runtime_root)
    _write_step_c_smoke_plan(runtime_root, "ranked_symbols")
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "not_ready",
                "formal_mainline_change_allowed": False,
                "step_c_review_ready": False,
            }
        },
    )
    _write_json(
        runtime_root / "trading_plan_offline_eval_last.json",
        {"window_end": "2026-04-27", "results": {"stable__20": {"ok": True}}},
    )
    _write_json(
        runtime_root / "trading_plan_offline_eval_history" / "2026-03-20_demo_trading_plan_offline_eval.json",
        {
            "window_end": "2026-03-20",
            "inputs": {"plan_root": "reports/trader_plans"},
            "results": {"stable__20": {"ok": True}},
        },
    )
    _write_json(
        runtime_root / "trading_plan_offline_eval_history" / "2026-04-10_reset_trading_plan_offline_eval.json",
        {
            "window_end": "2026-04-10",
            "inputs": {
                "plan_root": "runtime_data/reset_archives/trading_reset_demo/reports__trader_plans",
            },
            "results": {"stable__20": {"ok": True}},
        },
    )
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {
            "recommendation": {
                "decision": "propose_pause_and_investigate",
                "reason": "paper_trading_feedback_insufficient_days",
                "blockers": ["paper_trading_feedback_insufficient_days"],
            },
            "profitability_gate": {
                "status": "fail",
                "decision_level": "advisory",
                "blocks_formal_capital_action": False,
            },
            "formal_capital_action_allowed": False,
        },
    )
    _write_json(
        runtime_root / "paper_trading_feedback_last.json",
        {
            "status": "ok",
            "summary": {
                "window_end": "2026-04-23",
                "portfolio_days": 4,
                "min_portfolio_days": 20,
                "portfolio_days_remaining": 16,
                "portfolio_days_ready": False,
                "blocker_source": "account_epoch_reset_at:2026-04-17",
            },
        },
    )
    _write_json(
        runtime_root / "tmp" / "paper_feedback_research_backfill" / "research_backfill_reset_archive_summary_last.json",
        {
            "source_lane": "research_only_reset_archive_backfill",
            "formal_publish_allowed": False,
            "formal_latest_not_overwritten": True,
            "does_not_clear_formal_blocker": "paper_trading_feedback_insufficient_days",
            "portfolio_history_len": 30,
            "trade_history_len": 72,
            "order_history_len": 73,
            "metrics_basic": {"total_return": 0.009, "max_drawdown": -0.002},
            "feedback_summary": {"portfolio_days": 29},
        },
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {
            "window_end": "2026-04-27",
            "scene_type": "official_offline_eval_latest",
            "summary": {"headline": "team 近窗收益=-0.0059，相对最强单 Trader 差值=-0.0334"},
            "aggregate": {
                "upstream_selection_loss": {
                    "status": "ready",
                    "loss_signal": "selection_weaker_than_equal_weight",
                    "metric_key": "team_minus_equal_weight_total_return",
                    "metric_value": -0.034989,
                    "headline": "team 相对等权 total_return 差值=-0.034989；说明当前票池整体仍在吃利润。",
                },
                "team_gate_loss": {
                    "status": "ready",
                    "loss_signal": "team_gate_weaker_than_baseline",
                    "metric_key": "team_minus_best_single_total_return",
                    "metric_value": -0.033396,
                    "headline": "Team Gate / 团队调权差值=-0.033396；当前窗口里更像在吃利润。",
                },
                "execution_constraint_loss": {
                    "status": "ready",
                    "loss_signal": "constraints_active",
                    "metric_key": "total_dropped_ranked_symbol_count",
                    "metric_value": 53,
                    "headline": "seat / 执行约束当前冻结席位=0，被挤掉的 ranked symbol=53。",
                },
                "posterior_sizing_loss": {
                    "status": "needs_execution_followup",
                    "loss_signal": "sizing_dilution_pending_execution_evidence",
                    "metric_key": "sizing_gap_abs_sum",
                    "metric_value": 0.159146,
                    "headline": "posterior / sizing 需要执行事实跟进。",
                },
            },
            "results": {"loss_layer_summary": {"dominant_loss_layers": []}},
        },
    )
    effective_review = generate_rl_step_c_system_review(
        field="effective_scores",
        input_root=runtime_root,
        output_root=runtime_root,
        write=True,
    )
    generate_rl_step_c_system_review(
        field="ranked_symbols",
        input_root=runtime_root,
        output_root=runtime_root,
        write=True,
    )
    _write_json(
        runtime_root / "manual_review_ack.json",
        {
            "version": 1,
            "ack": {
                rl_step_c_bounded_transfer_item_id(effective_review): {
                    "ack_at": "2026-04-27T12:00:00+00:00",
                    "note": "closed_not_deletion",
                }
            },
        },
    )

    payload = build_rl_step_d_candidate_lane_evidence(
        input_root=runtime_root,
        output_root=runtime_root,
        write=True,
    )

    assert payload["status"] == "complete_readonly_candidate_lane_evidence_not_deletion"
    assert payload["readonly_evidence_pack_ready"] is True
    assert payload["readonly_evidence_blockers"] == []
    assert payload["implementation_admission"]["status"] == "blocked_formal_implementation"
    assert payload["implementation_admission"]["formal_behavior_apply_allowed"] is False
    assert payload["implementation_admission"]["ready_for_formal_deletion"] is False
    assert payload["implementation_admission"]["rl_mainline_burden_reduction_claim_allowed"] is False
    assert payload["manual_ack"]["effective_scores_manual_ack_visible"] is True
    assert payload["ranked_symbols_precondition"]["readonly_block_visible"] is True
    assert payload["candidate_lane_replay_admission"]["ready_for_replay_admission"] is True
    assert payload["candidate_lane_replay_evidence"]["evidence_ready"] is True
    assert payload["historical_production_aligned_replay"]["evidence_ready"] is True
    paper_context = payload["paper_feedback_research_context"]
    assert paper_context["research_only_backfill"]["source_lane"] == "research_only_reset_archive_backfill"
    assert paper_context["research_only_backfill"]["formal_publish_allowed"] is False
    assert paper_context["formal_paper_gate"]["portfolio_days_remaining"] == 16
    assert paper_context["formal_promotion_gate"]["reason"] == "paper_trading_feedback_insufficient_days"
    assert paper_context["readout"]["supports_development_without_waiting_real_time"] is True
    assert paper_context["readout"]["clears_formal_paper_gate"] is False
    assert paper_context["readout"]["formal_blocker_still_visible"] is True
    checklist = payload["implementation_review_checklist"]
    assert checklist["new_table_required"] is False
    assert checklist["recommended_container"] == "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json"
    assert checklist["formal_release_ready"] is False
    release_prep = checklist["release_review_preparation"]
    assert release_prep["status"] == "ready_for_release_review_preparation_not_formal_apply"
    assert release_prep["ready"] is True
    assert release_prep["historical_sample_gap_clear_for_evaluation"] is True
    assert release_prep["same_window_non_objection_visible"] is True
    assert release_prep["formal_behavior_apply_allowed"] is False
    assert release_prep["ready_for_formal_deletion"] is False
    checks = {row["id"]: row for row in checklist["checks"]}
    assert checks["formal_paper_gate_clear"]["status"] == "superseded_for_step_d_evaluation"
    assert checks["historical_engine_supplement_valid"]["status"] == "pass"
    assert checks["same_window_non_objection_visible"]["status"] == "pass"
    assert "formal_paper_gate_clear" not in checklist["missing_for_formal_implementation"]
    assert "promotion_evidence_allows_release" in checklist["missing_for_formal_implementation"]
    assert "formal_behavior_apply_signed_out" in checklist["missing_for_formal_implementation"]
    assert "ready_for_formal_deletion_signed_out" in checklist["missing_for_formal_implementation"]
    assert checklist["missing_for_release_review_preparation"] == []
    gap_plan = {row["id"]: row for row in checklist["gap_resolution_plan"]}
    assert gap_plan["formal_paper_gate_clear"]["can_use_historical_engine_supplement"] is True
    assert gap_plan["formal_paper_gate_clear"]["can_continue_development"] is True
    assert (
        gap_plan["formal_paper_gate_clear"]["recommended_next_action"]
        == "use_historical_real_data_for_step_d_evaluation_no_calendar_wait"
    )
    assert gap_plan["promotion_evidence_allows_release"]["recommended_next_action"] == "keep_readonly_development_until_promotion_recommendation_stops_pausing"
    assert gap_plan["formal_behavior_apply_signed_out"]["recommended_next_action"] == "do_not_sign_out_until_formal_money_evidence_allows_release"
    assert gap_plan["ready_for_formal_deletion_signed_out"]["recommended_next_action"] == "keep_effective_scores_formal_input_and_prepare_rollback_contract_only"
    continue_items = {row["id"]: row for row in checklist["readonly_development_continue_items"]}
    assert continue_items["keep_step_d_evidence_pack_fresh"]["status"] == "allowed"
    assert continue_items["maintain_research_backfill_context"]["requires_real_time_wait"] is False
    assert continue_items["prepare_rollback_contract"]["writes_formal_latest"] is False
    assert continue_items["document_consumer_boundaries"]["status"] == "allowed"
    assert continue_items["readonly_profit_blocker_attribution"]["status"] == "allowed"
    assert continue_items["prepare_release_review_package"]["status"] == "allowed"
    assert continue_items["prepare_release_review_package"]["writes_formal_latest"] is False
    assert "tries_to_delete_effective_scores" in checklist["readonly_development_stop_conditions"]
    assert "tries_to_create_second_step_d_table" in checklist["readonly_development_stop_conditions"]
    assert "create_second_step_d_table" in checklist["does_not_allow"]
    rollback = payload["rollback_contract"]
    assert rollback["status"] == "ready_readonly_contract"
    assert rollback["failure_default"] == "continue_reading_formal_effective_scores"
    assert rollback["formal_latest_policy"]["clear_latest_allowed"] is False
    assert rollback["formal_latest_policy"]["clear_history_allowed"] is False
    assert rollback["formal_latest_policy"]["clear_manifest_allowed"] is False
    assert "replace_rl_incumbent" in rollback["does_not_allow"]
    assert "overwrite_selector_registry" in rollback["does_not_allow"]
    consumers = payload["consumer_boundary_review"]
    assert consumers["status"] == "documented_readonly_boundaries"
    assert consumers["boundary_rule"] == "effective_scores_rank_based_must_remain_shadow_until_release_review"
    formal_consumers = {row["consumer"]: row for row in consumers["formal_consumers"]}
    assert formal_consumers["rl_serving_runtime"]["current_input"] == "effective_scores"
    assert formal_consumers["rl_serving_runtime"]["candidate_lane_mode"] == "shadow_research_only"
    assert formal_consumers["rl_serving_runtime"]["formal_behavior_changed"] is False
    assert "orders" in consumers["confirmed_not_affected_now"]
    assert "reward" in consumers["confirmed_not_affected_now"]
    profit_blocker = payload["readonly_profit_blocker_attribution"]
    assert profit_blocker["status"] == "ready_readonly_attribution"
    assert profit_blocker["read_only"] is True
    assert profit_blocker["promotion_snapshot"]["decision"] == "propose_pause_and_investigate"
    assert profit_blocker["promotion_snapshot"]["formal_capital_action_allowed"] is False
    assert profit_blocker["attribution_readout"]["candidate_lane_blame_supported"] is False
    assert profit_blocker["attribution_readout"]["clears_formal_release"] is False
    assert "upstream_selection_loss" in profit_blocker["attribution_readout"]["likely_current_blockers"]
    assert "team_gate_loss" in profit_blocker["attribution_readout"]["likely_current_blockers"]
    assert "execution_constraint_loss" in profit_blocker["attribution_readout"]["likely_current_blockers"]
    assert "posterior_sizing_loss_needs_execution_followup" in profit_blocker["attribution_readout"]["likely_current_blockers"]
    assert "change_orders_or_positions" in profit_blocker["does_not_allow"]
    assert "change_reward_observation_action_space_or_training_label" in profit_blocker["does_not_allow"]
    same_window = payload["same_window_release_evidence_review"]
    assert same_window["status"] == "candidate_lane_not_blamed_but_formal_release_still_blocked"
    assert same_window["read_only"] is True
    assert same_window["window_alignment"]["offline_eval_window_end"] == "2026-04-27"
    assert same_window["window_alignment"]["profit_path_window_end"] == "2026-04-27"
    assert same_window["candidate_lane_non_objection"]["candidate_lane"] == "effective_scores_rank_based"
    assert same_window["candidate_lane_non_objection"]["non_objection_visible"] is True
    assert same_window["formal_release_status"]["promotion_decision"] == "propose_pause_and_investigate"
    assert same_window["formal_release_status"]["formal_release_clear"] is False
    assert same_window["formal_release_status"]["profitability_gate_soft_advisory_only"] is True
    assert same_window["formal_release_status"]["profitability_gate_blocks_formal_capital_action"] is False
    assert same_window["formal_release_status"]["formal_capital_action_block_reason"] == "promotion_recommendation_blocked_or_missing_signout"
    assert same_window["formal_release_status"]["does_not_block_bounded_responsibility_transfer_review"] is True
    assert same_window["readout"]["supports_step_d_review_preparation"] is True
    assert same_window["readout"]["supports_bounded_responsibility_transfer_review"] is True
    assert same_window["readout"]["clears_formal_release"] is False
    assert "clear_promotion_or_paper_blocker" in same_window["does_not_allow"]
    historical_supplement = payload["historical_engine_supplement_review"]
    assert historical_supplement["status"] == "historical_evidence_valid_for_step_d_capability_review"
    assert historical_supplement["read_only"] is True
    assert historical_supplement["selected_fast_path"]["long_run_required_now"] is False
    assert historical_supplement["production_aligned_replay"]["available_reports"] == 1
    assert historical_supplement["production_aligned_replay"]["errors_total"] == 0
    assert historical_supplement["offline_eval_history"]["official_like_reports_total"] == 2
    assert historical_supplement["reset_archive_paper_backfill"]["available"] is True
    assert historical_supplement["sample_gap_readout"]["historical_real_data_counts_as_valid_evidence"] is True
    assert historical_supplement["sample_gap_readout"]["resolves_waiting_for_calendar_time_for_step_d_evaluation"] is True
    assert historical_supplement["sample_gap_readout"]["does_not_mutate_promotion_evidence_or_paper_latest"] is True
    assert "production_aligned_replay" in historical_supplement["sample_gap_readout"]["valid_sources"]
    assert "change_orders_or_positions" in historical_supplement["does_not_allow"]
    review_package = payload["release_review_package"]
    assert review_package["status"] == "ready"
    assert review_package["review_decision"] == "ready_for_human_release_review_preparation_not_formal_apply"
    assert review_package["new_table_required"] is False
    assert review_package["container"] == "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json"
    assert review_package["missing_materials"] == []
    package_materials = {row["id"]: row for row in review_package["required_materials"]}
    assert package_materials["candidate_lane_evidence"]["status"] == "pass"
    assert package_materials["historical_engine_supplement"]["status"] == "pass"
    assert package_materials["same_window_non_objection"]["status"] == "pass"
    assert package_materials["rollback_contract"]["status"] == "pass"
    assert package_materials["consumer_boundary"]["status"] == "pass"
    assert "formal_behavior_apply" in review_package["does_not_allow"]
    assert "treat_review_decision_as_release_signout" in review_package["does_not_allow"]
    assert "formal_behavior_apply_signed_out" in review_package["formal_apply_missing_signouts"]
    gate_design = payload["formal_behavior_change_gate_design"]
    assert gate_design["status"] == "designed_not_applied"
    assert gate_design["gate_version_id"] == "effective_scores_rank_based_formal_candidate_gate_v0_preview"
    assert gate_design["gate_stage"] == "preview_not_enforce"
    assert gate_design["apply_path"] == "bounded_responsibility_transfer"
    assert gate_design["upgrade_apply_path"] == "capital_behavior_change"
    assert gate_design["review_decision"] == "ready_to_design_formal_candidate_gate_not_apply"
    assert gate_design["new_table_required"] is False
    assert gate_design["container"] == "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json"
    assert gate_design["readiness_snapshot"]["readonly_evidence_pack_ready"] is True
    assert gate_design["readiness_snapshot"]["release_review_package_ready"] is True
    assert gate_design["readiness_snapshot"]["formal_behavior_apply_allowed"] is False
    assert gate_design["readiness_snapshot"]["ready_for_formal_deletion"] is False
    gate_preconditions = {row["id"]: row for row in gate_design["required_preconditions"]}
    assert gate_preconditions["step_d_readonly_evidence_pack_ready"]["status"] == "pass"
    assert gate_preconditions["release_review_package_ready"]["status"] == "pass"
    assert "promotion_evidence_allows_release" in gate_design["manual_signouts_required"]
    assert "consumer_wiring_review_signed_out" in gate_design["manual_signouts_required"]
    assert "backup_restore_strategy_visible" in gate_design["manual_signouts_required"]
    assert "rollback_drill_signed_out" not in gate_design["manual_signouts_required"]
    assert "docker_regression_signed_out" not in gate_design["manual_signouts_required"]
    assert "prepare_formal_candidate_gate_review_materials" in gate_design["allowed_changes"]
    assert "wire_effective_scores_rank_based_into_formal_rl_serving" in gate_design["forbidden_changes"]
    assert "change_target_position_action_hint_projection_or_seat_action_mode" in gate_design["forbidden_changes"]
    assert gate_design["rollback_plan"]["default_runtime_input"] == "effective_scores"
    assert gate_design["rollback_plan"]["candidate_lane"] == "effective_scores_rank_based"
    assert "manifest" in gate_design["rollback_plan"]["must_not_clear"]
    assert any("pytest -q --no-cov" in command for command in gate_design["docker_verification_required"])
    assert "manual_signout_missing_but_apply_requested" in gate_design["stop_conditions"]
    assert "formal_behavior_apply" in gate_design["does_not_allow"]
    assert "treat_gate_design_as_release_signout" in gate_design["does_not_allow"]
    signout_checklist = payload["formal_signout_gap_checklist"]
    assert signout_checklist["status"] == "materials_preparation_open_not_formal_apply"
    assert signout_checklist["new_table_required"] is False
    assert signout_checklist["container"] == "runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json"
    assert signout_checklist["anti_sprawl_policy"]["max_primary_signouts"] == 2
    assert signout_checklist["anti_sprawl_policy"]["primary_signouts"] == [
        "promotion_evidence_allows_release",
        "consumer_wiring_review",
    ]
    signout_rows = {row["id"]: row for row in signout_checklist["required_signouts"]}
    assert signout_rows["promotion_evidence_allows_release"]["necessity"] == "required"
    assert signout_rows["promotion_evidence_allows_release"]["status"] == "blocked_now"
    assert signout_rows["promotion_evidence_allows_release"]["current_evidence"]["profitability_gate_status"] == "fail"
    assert signout_rows["promotion_evidence_allows_release"]["current_evidence"]["profitability_gate_soft_advisory_only"] is True
    assert signout_rows["promotion_evidence_allows_release"]["current_evidence"]["profitability_gate_blocks_formal_capital_action"] is False
    assert signout_rows["promotion_evidence_allows_release"]["current_evidence"]["formal_capital_action_allowed"] is False
    assert (
        signout_rows["promotion_evidence_allows_release"]["current_evidence"]["formal_capital_action_block_reason"]
        == "promotion_recommendation_blocked_or_missing_signout"
    )
    assert signout_rows["promotion_evidence_allows_release"]["current_evidence"]["blocks_bounded_responsibility_transfer_review"] is False
    assert signout_rows["consumer_wiring_review"]["status"] == "material_ready_for_review"
    derived_rows = {row["id"]: row for row in signout_checklist["derived_or_deferred_items"]}
    assert "docker_regression" not in derived_rows
    assert derived_rows["rollback_drill"]["necessity"] == "replaced_by_manual_backup_restore_strategy"
    assert derived_rows["rollback_drill"]["status"] == "replaced_by_code_backup_and_readonly_contract"
    assert derived_rows["rollback_drill"]["counts_as_separate_material"] is False
    assert derived_rows["formal_behavior_apply_signed_out"]["counts_as_separate_material"] is False
    assert derived_rows["ready_for_formal_deletion_signed_out"]["necessity"] == "not_required_until_deletion_requested"
    assert "rollback_drill" in signout_checklist["anti_sprawl_policy"]["derived_items_do_not_expand_checklist"]
    assert "docker_regression" not in signout_checklist["anti_sprawl_policy"]["derived_items_do_not_expand_checklist"]
    assert "formal_behavior_apply_signed_out" in signout_checklist["anti_sprawl_policy"]["derived_items_do_not_expand_checklist"]
    assert "promotion_evidence_allows_release" in signout_checklist["missing_or_not_signed"]
    assert "consumer_wiring_review" not in signout_checklist["missing_or_not_signed"]
    assert signout_checklist["current_readout"]["same_window_supports_review_preparation"] is True
    assert signout_checklist["current_readout"]["supports_bounded_responsibility_transfer_review"] is True
    assert signout_checklist["current_readout"]["same_window_clears_formal_release"] is False
    assert signout_checklist["current_readout"]["profitability_gate_soft_advisory_only"] is True
    assert signout_checklist["current_readout"]["formal_capital_action_block_reason"] == "promotion_recommendation_blocked_or_missing_signout"
    assert "expand_checklist_without_direct_money_safety_reason" in signout_checklist["does_not_allow"]
    money_gate_review = payload["formal_money_gate_simplification_review"]
    assert money_gate_review["status"] == "reviewed_keep_both_simplify_readout"
    assert money_gate_review["overlap_assessment"]["has_surface_overlap"] is True
    assert money_gate_review["overlap_assessment"]["has_role_overlap_after_split"] is False
    assert money_gate_review["field_roles"]["profitability_gate_status"]["role"] == "diagnostic_advisory"
    assert money_gate_review["field_roles"]["profitability_gate_status"]["current_value"] == "fail"
    assert money_gate_review["field_roles"]["profitability_gate_status"]["blocks_formal_capital_action"] is False
    assert money_gate_review["field_roles"]["profitability_gate_status"]["can_be_deleted"] is False
    assert money_gate_review["field_roles"]["formal_capital_action_allowed"]["role"] == "derived_release_switch"
    assert money_gate_review["field_roles"]["formal_capital_action_allowed"]["current_value"] is False
    assert (
        money_gate_review["field_roles"]["formal_capital_action_allowed"]["block_reason"]
        == "promotion_recommendation_blocked_or_missing_signout"
    )
    assert money_gate_review["field_roles"]["formal_capital_action_allowed"]["can_be_deleted"] is False
    assert money_gate_review["simplification_decision"]["delete_profitability_gate_status"] is False
    assert money_gate_review["simplification_decision"]["delete_formal_capital_action_allowed"] is False
    assert money_gate_review["simplification_decision"]["do_not_count_as_two_hard_gates"] is True
    assert money_gate_review["alternative_profitability_deep_dive"]["needed_now"] is False
    assert "profit_given_up_vs_drawdown_reduction" in money_gate_review["alternative_profitability_deep_dive"]["future_questions"]
    assert money_gate_review["current_readout"]["supports_bounded_responsibility_transfer_review"] is True
    assert "count_profitability_advisory_as_hard_release_blocker" in money_gate_review["does_not_allow"]
    promotion_readout = payload["promotion_release_readout_material"]
    assert promotion_readout["status"] == "ready_for_human_reading_not_formal_release"
    assert promotion_readout["answer"]["promotion_evidence_allows_release"] is False
    assert promotion_readout["answer"]["blocks_formal_capital_action"] is True
    assert promotion_readout["answer"]["blocks_bounded_responsibility_transfer_review"] is False
    assert promotion_readout["answer"]["blocks_step_d_capability_evaluation"] is False
    assert promotion_readout["current_blockers"]["promotion_decision"] == "propose_pause_and_investigate"
    assert promotion_readout["current_blockers"]["promotion_reason"] == "paper_trading_feedback_insufficient_days"
    assert "paper_trading_feedback_insufficient_days" in promotion_readout["current_blockers"]["promotion_blockers"]
    assert promotion_readout["current_blockers"]["paper_trading_feedback"]["portfolio_days"] == 4
    assert promotion_readout["current_blockers"]["paper_trading_feedback"]["portfolio_days_remaining"] == 16
    assert promotion_readout["current_blockers"]["formal_capital_action_allowed"] is False
    assert (
        promotion_readout["current_blockers"]["formal_capital_action_block_reason"]
        == "promotion_recommendation_blocked_or_missing_signout"
    )
    assert "does_not_mean_candidate_lane_failed_responsibility_transfer" in promotion_readout["what_this_does_not_mean"]
    assert promotion_readout["candidate_lane_context"]["candidate_lane_blame_supported"] is False
    assert promotion_readout["candidate_lane_context"]["non_objection_visible"] is True
    assert promotion_readout["candidate_lane_context"]["supports_bounded_responsibility_transfer_review"] is True
    assert promotion_readout["profitability_gate_context"]["profitability_gate_soft_advisory_only"] is True
    assert promotion_readout["profitability_gate_context"]["recommended_read"] == "advisory_followup_not_rl_transfer_blocker"
    assert "continue_bounded_responsibility_transfer_review" in promotion_readout["allowed_next_work"]
    assert "treat_promotion_gap_as_rl_responsibility_transfer_failure" in promotion_readout["does_not_allow"]
    consumer_wiring = payload["consumer_wiring_readout_material"]
    assert consumer_wiring["status"] == "ready_for_human_reading_not_wiring"
    assert consumer_wiring["answer"]["consumer_wiring_review_material_ready"] is True
    assert consumer_wiring["answer"]["formal_wiring_allowed_now"] is False
    assert consumer_wiring["answer"]["formal_behavior_changed_now"] is False
    assert consumer_wiring["answer"]["blocks_bounded_responsibility_transfer_review"] is False
    current_consumers = {row["consumer"]: row for row in consumer_wiring["current_formal_consumers"]}
    assert current_consumers["rl_serving_runtime"]["current_input"] == "effective_scores"
    assert current_consumers["rl_serving_runtime"]["candidate_lane_input"] == "effective_scores_rank_based"
    assert current_consumers["rl_serving_runtime"]["formal_behavior_changed"] is False
    assert current_consumers["trading_plan_generation"]["candidate_lane_mode"] == "diagnostics_only"
    assert "rl_serving_adapter" in consumer_wiring["future_review_touchpoints"]
    assert "trading_plan_generation_service_trader_rl_serving" in consumer_wiring["future_review_touchpoints"]
    assert consumer_wiring["wiring_scope"]["current_boundary_rule"] == "effective_scores_rank_based_must_remain_shadow_until_release_review"
    assert consumer_wiring["wiring_scope"]["gate_stage"] == "preview_not_enforce"
    assert "rl_serving_adapter_boundary" in consumer_wiring["wiring_scope"]["allowed_to_design"]
    assert "set_formal_rl_serving_input_to_effective_scores_rank_based" in consumer_wiring["wiring_scope"]["not_allowed_to_apply"]
    assert "orders" in consumer_wiring["must_remain_unchanged"]
    assert "target_position" in consumer_wiring["must_remain_unchanged"]
    assert "reward" in consumer_wiring["must_remain_unchanged"]
    assert "selector_registry" in consumer_wiring["confirmed_not_affected_now"]
    assert consumer_wiring["signout_dependency"]["consumer_wiring_review_status"] == "material_ready_for_review"
    assert consumer_wiring["signout_dependency"]["formal_behavior_apply_still_false"] is True
    assert "promotion_evidence_allows_release" in consumer_wiring["signout_dependency"]["requires_before_apply"]
    assert "backup_restore_strategy_visible" in consumer_wiring["signout_dependency"]["requires_before_apply"]
    assert "rollback_drill" not in consumer_wiring["signout_dependency"]["requires_before_apply"]
    assert "docker_regression" not in consumer_wiring["signout_dependency"]["requires_before_apply"]
    assert "wire_effective_scores_rank_based_into_formal_rl_serving" in consumer_wiring["does_not_allow"]
    rollback_simplification = payload["rollback_drill_simplification_review"]
    assert rollback_simplification["status"] == "rollback_drill_replaced_by_manual_backup_restore_strategy"
    assert rollback_simplification["backup"]["backup_available"] is True
    assert rollback_simplification["backup"]["latest_backup_path"].startswith("backups/trad_code_")
    assert rollback_simplification["rollback_contract_snapshot"]["failure_default"] == "continue_reading_formal_effective_scores"
    assert rollback_simplification["signout_readout"]["rollback_drill_status"] == "replaced_by_code_backup_and_readonly_contract"
    assert rollback_simplification["signout_readout"]["counts_as_current_primary_signout"] is False
    assert rollback_simplification["signout_readout"]["current_primary_signouts"] == [
        "promotion_evidence_allows_release",
        "consumer_wiring_review",
    ]
    assert rollback_simplification["manual_backup_restore_policy"]["can_replace_rollback_drill_for_manual_apply"] is True
    assert "manual_release_review" in rollback_simplification["manual_backup_restore_policy"]["acceptable_when"]
    assert "unattended_auto_switch_requested" in rollback_simplification["rollback_drill_needed_only_if"]
    assert "code_backup_path" in rollback_simplification["kept_now"]
    assert rollback_simplification["complexity_reduction"]["primary_signout_count_after_simplification"] == 2
    assert "treat_backup_as_unattended_auto_rollback" in rollback_simplification["does_not_allow"]
    assert "docker_regression_readout_material" not in payload
    ai_prep = payload["ai_development_preparation"]
    assert ai_prep["status"] == "ready_for_ai_development_preparation_not_formal_wiring"
    assert ai_prep["new_table_required"] is False
    assert ai_prep["counts_as_human_signout"] is False
    assert ai_prep["counts_as_release_material"] is False
    assert ai_prep["current_structure"]["formal_runtime_input"] == "effective_scores"
    assert ai_prep["current_structure"]["candidate_lane"] == "effective_scores_rank_based"
    assert ai_prep["target_structure"]["near_term_goal"] == "prepare_contract_guarded_code_slice_without_wiring"
    assert ai_prep["next_minimal_slice"]["can_edit_formal_wiring_now"] is False
    assert ai_prep["next_minimal_slice"]["can_delete_effective_scores_now"] is False
    assert ai_prep["next_minimal_slice"]["can_change_money_behavior_now"] is False
    assert ai_prep["implemented_minimal_slice"]["status"] == "ready_direct_candidate_score_conversion_not_wired"
    assert (
        ai_prep["implemented_minimal_slice"]["function"]
        == "zservices.training.rl_serving_runtime.derive_effective_scores_rank_based_candidate_scores"
    )
    assert ai_prep["implemented_minimal_slice"]["responsibility_layer"] == "layer_1_strength_explanation_supplier"
    assert ai_prep["implemented_minimal_slice"]["keeps_formal_runtime_input"] == "effective_scores"
    assert ai_prep["implemented_minimal_slice"]["candidate_output"] == "candidate_effective_scores"
    assert ai_prep["implemented_minimal_slice"]["input_output_review_required"] is True
    assert ai_prep["readonly_consumer_demo"]["status"] == "ready_diagnostics_only_not_formal_signal"
    assert ai_prep["readonly_consumer_demo"]["consumer"] == "trading_plan_generation_service_trader_rl_serving"
    assert ai_prep["readonly_consumer_demo"]["formal_signal_unchanged"] is True
    assert ai_prep["readonly_consumer_demo"]["candidate_payload_can_be_seen_but_not_used_for_formal_decision"] is True
    assert ai_prep["internal_boundary_guard"]["status"] == "ready_signal_pollution_check_added"
    assert ai_prep["internal_boundary_guard"]["guard"] == "candidate_payload_signal_pollution_check"
    assert ai_prep["internal_boundary_guard"]["formal_signal_must_not_include_candidate_payload"] is True
    assert "candidate_effective_scores" in ai_prep["internal_boundary_guard"]["forbidden_signal_keys"]
    assert "rl_rank_based_effective_scores_preview" in ai_prep["internal_boundary_guard"]["forbidden_signal_keys"]
    assert "formal_wiring_switch_policy" not in ai_prep
    assert "docker_regression_readout_material" not in payload
    assert "formal_wiring_switch_policy" not in payload
    ai_prep_keys = set(ai_prep.keys())
    assert not any(key.endswith("_readout_material") for key in ai_prep_keys)
    assert not any(key.endswith("_switch_policy") for key in ai_prep_keys)
    assert "formal_signout_gap_checklist" not in ai_prep
    assert "extra_human_signout_checklist" not in ai_prep
    assert ai_prep["development_stage_readout"]["immediate_mis_trade_risk"] is False
    assert (
        ai_prep["development_stage_readout"]["primary_reason_to_keep_contracts_now"]
        == "reduce_future_wiring_rework_and_boundary_drift"
    )
    assert ai_prep["readiness_inputs"]["primary_human_signouts"] == [
        "promotion_evidence_allows_release",
        "consumer_wiring_review",
    ]
    assert ai_prep["readiness_inputs"]["formal_behavior_apply_allowed"] is False
    assert ai_prep["readiness_inputs"]["ready_for_formal_deletion"] is False
    assert "docker_regression_readout_material" in ai_prep["not_human_materials"]
    assert "tries_to_create_human_docker_regression_material" in ai_prep["stop_conditions"]
    assert "wire_effective_scores_rank_based_into_formal_rl_serving" not in ai_prep["allowed_ai_work"]
    assert "formal_deletion" in payload["does_not_allow"]
    assert "change_orders_or_positions" in payload["does_not_allow"]
    assert (runtime_root / "tmp" / "rl_step_d_candidate_lane_evidence_last.json").exists()


def test_generate_rl_step_c_system_review_keeps_ranked_symbols_blocked_readonly_shadow(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan(runtime_root, "ranked_symbols")
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "not_ready",
                "formal_mainline_change_allowed": False,
                "step_c_review_ready": False,
                "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
            }
        },
    )
    _write_json(runtime_root / "trading_plan_offline_eval_last.json", {"results": {"stable__20": {"ok": True}}})
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {"recommendation": {"decision": "continue_observe", "reason": "shadow_only"}},
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )

    out = generate_rl_step_c_system_review(
        field="ranked_symbols",
        input_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )

    assert out["field"] == "ranked_symbols"
    assert out["system_review_status"] == "blocked"
    assert out["apply_path"] == "readonly_or_zero_behavior"
    assert out["apply_path_status"] == "blocked_by_contract_sequence"
    assert out["path_read"] == "readonly_shadow_blocked_no_deletion_no_transfer"
    path_human_read = out["path_human_read"]
    assert isinstance(path_human_read, str) and "不允许删除" in path_human_read
    assert "bounded_transfer_review_allowed" in _json_string_list(out, "must_not_read_as")
    assert "rl_mainline_released" in _json_string_list(out, "must_not_read_as")
    assert out["path_blockers"] == ["ranked_symbols_requires_explicit_contract_after_selection_scores_raw"]
    assert out["ready_for_formal_deletion"] is False
    assert "ranked_symbols_is_heavier_than_selection_scores_raw" in _json_string_list(out, "soft_warnings")
    blocking_review = _json_object(out, "ranked_symbols_blocking_review")
    assert blocking_review["status"] == "formal_owner_handoff_applied_keep_field_for_trace"
    assert blocking_review["deletion_allowed"] is False
    assert blocking_review["bounded_transfer_review_allowed"] is True
    assert blocking_review["formal_behavior_apply_allowed"] is False
    required_preconditions = _json_string_list(blocking_review, "required_preconditions_before_next_review")
    assert "selection_scores_raw_zero_behavior_cleanup_completed" in required_preconditions
    assert "effective_scores_bounded_transfer_review_closed_not_deletion" in required_preconditions
    precondition_contracts = _json_object(blocking_review, "precondition_contracts")
    closure_precondition = _json_object(precondition_contracts, "effective_scores_review_closure")
    assert closure_precondition["required_ack_meaning"] == (
        "effective_scores_bounded_transfer_review_closed_not_deletion"
    )
    assert closure_precondition["ack_state_integration_required_now"] is True
    assert closure_precondition["manual_review_acknowledged"] is False
    assert closure_precondition["precondition_status"] == "missing_effective_scores_bounded_transfer_review"
    assert closure_precondition["deletion_allowed_after_closure"] is False
    recheck = _json_object(blocking_review, "readonly_precondition_recheck")
    assert recheck["status"] == "checked"
    assert recheck["effective_scores_closure_visible"] is False
    assert recheck["precondition_recheck_result"] == "pending_or_missing_keep_field"
    assert recheck["ranked_symbols_status_after_recheck"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    effective_scores_review_closure = _json_object(recheck, "effective_scores_review_closure")
    assert effective_scores_review_closure["manual_review_acknowledged"] is False
    assert recheck["deletion_allowed_after_precondition_recheck"] is False
    assert recheck["next_required_action"] == "cleanup_remaining_ranked_symbols_consumers_before_field_deletion"
    closure_readout = _json_object(blocking_review, "readonly_closure_readout")
    assert closure_readout["status"] == "pending_readonly_closure_keep_blocked"
    assert closure_readout["effective_scores_closure_visible"] is False
    assert closure_readout["candidate_order_integrity_complete"] is True
    assert closure_readout["readonly_evidence_complete"] is True
    assert closure_readout["ranked_symbols_final_status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert closure_readout["deletion_allowed_after_readonly_closure"] is False
    assert closure_readout["bounded_transfer_review_allowed_after_readonly_closure"] is True
    assert closure_readout["formal_behavior_apply_allowed_after_readonly_closure"] is False
    assert closure_readout["rl_mainline_burden_reduction_done"] is False
    assert closure_readout["next_allowed_work"] == "keep_ranked_symbols_field_retained_until_consumer_cleanup"
    assert "ranked_symbols_deletion_allowed" in _json_string_list(closure_readout, "must_not_read_as")
    integrity = _json_object(blocking_review, "candidate_order_integrity_review")
    assert integrity["status"] == "complete_owner_handoff_integrity_not_deletion"
    assert integrity["scope"] == "ranked_symbols_candidate_order_only"
    assert integrity["expected_replacement_order"] == "effective_scores_then_selection_scores_raw_then_symbol"
    assert integrity["replacement_order_matched_count"] == integrity["traders_with_summary"]
    assert integrity["local_shadow_passed_count"] == integrity["traders_with_summary"]
    assert integrity["row_contract_stable_count"] == integrity["traders_with_summary"]
    assert integrity["projection_stable_count"] == integrity["traders_with_summary"]
    assert integrity["action_counts_stable_count"] == integrity["traders_with_summary"]
    assert integrity["seat_action_mode_counts_stable_count"] == integrity["traders_with_summary"]
    assert integrity["unexpected_difference_symbol_count_total"] == 0
    assert integrity["candidate_pool_empty_guard_present"] is True
    assert integrity["no_active_symbols_for_rl_serving_status"] == "not_observed_worse"
    assert integrity["deletion_allowed_after_integrity_complete"] is False
    assert integrity["bounded_transfer_review_allowed_after_integrity_complete"] is True
    assert integrity["formal_behavior_apply_allowed_after_integrity_complete"] is False
    assert integrity["next_required_action"] == "cleanup_remaining_ranked_symbols_consumers_before_field_deletion"
    completeness = _json_object(blocking_review, "readonly_evidence_completeness_review")
    assert completeness["status"] == "complete_readonly_blocking_evidence"
    assert completeness["effective_scores_review_closure_status"] == (
        "missing_effective_scores_bounded_transfer_review"
    )
    assert completeness["projection_stability_status"] == "passed"
    assert completeness["no_active_symbols_for_rl_serving_status"] == "not_observed_worse"
    assert completeness["forbidden_actions_complete"] is True
    assert completeness["deletion_allowed_after_evidence_complete"] is False
    safety = _json_object(blocking_review, "final_safety_contract")
    assert safety["status"] == "closed_owner_handoff_keep_field_contract"
    assert safety["evidence_complete_does_not_unlock_deletion"] is True
    assert safety["deletion_allowed"] is False
    assert "projection_unstable_under_deterministic_shadow_order" in _json_string_list(safety, "stop_conditions")
    assert "attempt_to_delete_ranked_symbols_runtime_input" in _json_string_list(safety, "stop_conditions")
    assert "delete_ranked_symbols_runtime_input" in _json_string_list(blocking_review, "forbidden_actions")
    assert "empty_candidate_pool" in _json_string_list(blocking_review, "forbidden_actions")
    assert "change_reward" in _json_string_list(blocking_review, "forbidden_actions")
    shadow_contract = _json_object(blocking_review, "shadow_contract")
    assert shadow_contract["replacement_order"] == (
        "effective_scores_then_selection_scores_raw_then_symbol"
    )

    next_candidate = build_rl_step_c_next_apply_candidate_summary({"ranked_symbols": out})
    assert next_candidate["field"] == "ranked_symbols"
    assert next_candidate["request_status"] == "blocked_by_contract_sequence"
    assert next_candidate["next_action"] == "keep_heavy_field_shadow_only_until_contract_updates"
    assert next_candidate["ready_for_formal_deletion"] is False


def test_generate_rl_step_c_system_review_reads_effective_scores_ack_for_ranked_symbols_precondition(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan(runtime_root, "ranked_symbols")
    generated_at = "2026-04-26T09:00:00+00:00"
    _write_json(
        runtime_root / "tmp" / "rl_step_c_effective_scores_system_review_last.json",
        {
            "field": "effective_scores",
            "generated_at": generated_at,
            "apply_path": "bounded_responsibility_transfer",
            "apply_path_status": "ready_for_bounded_transfer_review",
            "ready_for_formal_deletion": False,
            "formal_behavior_apply_allowed": False,
            "bounded_transfer_review": {
                "manual_review_required": True,
                "manual_review_closure_contract": {
                    "ack_meaning": "effective_scores_bounded_transfer_review_closed_not_deletion",
                    "next_allowed_work_after_ack": "ranked_symbols_readonly_precondition_recheck_only",
                },
            },
        },
    )
    _write_json(
        runtime_root / "manual_review_ack.json",
        {
            "version": 1,
            "ack": {
                f"rl_step_c_bounded_transfer:effective_scores:{generated_at}": {
                    "ack_at": "2026-04-26T10:00:00+00:00",
                    "note": "reviewed strength supplier only",
                }
            },
        },
    )
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "not_ready",
                "formal_mainline_change_allowed": False,
                "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
            }
        },
    )
    _write_json(runtime_root / "trading_plan_offline_eval_last.json", {"results": {"stable__20": {"ok": True}}})
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {"recommendation": {"decision": "continue_observe", "reason": "shadow_only"}},
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )

    out = generate_rl_step_c_system_review(
        field="ranked_symbols",
        input_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )

    blocking_review = _json_object(out, "ranked_symbols_blocking_review")
    precondition_contracts = _json_object(blocking_review, "precondition_contracts")
    closure_precondition = _json_object(precondition_contracts, "effective_scores_review_closure")
    assert closure_precondition["manual_review_item_id"] == (
        f"rl_step_c_bounded_transfer:effective_scores:{generated_at}"
    )
    assert closure_precondition["manual_review_acknowledged"] is True
    assert closure_precondition["precondition_status"] == "closed_not_deletion"
    assert closure_precondition["deletion_allowed_after_closure"] is False
    recheck = _json_object(blocking_review, "readonly_precondition_recheck")
    assert recheck["effective_scores_closure_visible"] is True
    assert recheck["precondition_recheck_result"] == "closed_not_deletion_owner_handoff_applied_keep_field"
    assert recheck["ranked_symbols_status_after_recheck"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    effective_scores_review_closure = _json_object(recheck, "effective_scores_review_closure")
    assert effective_scores_review_closure["status"] == "closed_not_deletion"
    assert effective_scores_review_closure["manual_review_acknowledged"] is True
    assert recheck["deletion_allowed_after_precondition_recheck"] is False
    assert recheck["bounded_transfer_review_allowed_after_precondition_recheck"] is True
    assert recheck["formal_behavior_apply_allowed_after_precondition_recheck"] is False
    assert recheck["next_required_action"] == "cleanup_remaining_ranked_symbols_consumers_before_field_deletion"
    headline = recheck["headline"]
    assert isinstance(headline, str) and "字段仍不可删除" in headline
    closure_readout = _json_object(blocking_review, "readonly_closure_readout")
    assert closure_readout["status"] == "complete_readonly_closure_keep_blocked"
    assert closure_readout["effective_scores_closure_visible"] is True
    assert closure_readout["candidate_order_integrity_complete"] is True
    assert closure_readout["readonly_evidence_complete"] is True
    assert closure_readout["ranked_symbols_final_status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert closure_readout["deletion_allowed_after_readonly_closure"] is False
    assert closure_readout["bounded_transfer_review_allowed_after_readonly_closure"] is True
    assert closure_readout["formal_behavior_apply_allowed_after_readonly_closure"] is False
    assert closure_readout["rl_mainline_burden_reduction_done"] is False
    assert closure_readout["next_allowed_work"] == "remaining_consumer_cleanup_before_ranked_symbols_field_deletion"
    assert "rl_mainline_released" in _json_string_list(closure_readout, "must_not_read_as")
    completeness = _json_object(blocking_review, "readonly_evidence_completeness_review")
    assert completeness["effective_scores_review_closure_status"] == "closed_not_deletion"
    assert blocking_review["deletion_allowed"] is False
    assert blocking_review["bounded_transfer_review_allowed"] is True
    assert blocking_review["formal_behavior_apply_allowed"] is False
    assert out["ready_for_formal_deletion"] is False
    assert out["formal_behavior_apply_allowed"] is False


def test_generate_rl_step_c_system_review_can_pass_when_all_gates_ready(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_step_c_smoke_plan(runtime_root, "selection_scores_raw")
    _write_json(
        runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "rl_closure_readiness": {
                "status": "ready_for_shadow_replay",
                "formal_mainline_change_allowed": True,
                "reason": "prerequisites_ready_for_shadow_only",
                "rl_feedback_policy": "readonly_shadow_only",
            }
        },
    )
    _write_json(runtime_root / "trading_plan_offline_eval_last.json", {"results": {"stable__20": {"ok": True}}})
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {"recommendation": {"decision": "continue_observe", "reason": "ok"}},
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {"results": {"loss_layer_summary": {"dominant_loss_layers": []}}},
    )

    out = generate_rl_step_c_system_review(
        field="selection_scores_raw",
        input_root=runtime_root,
        output_root=runtime_root,
        write=False,
    )

    assert out["system_review_status"] == "passed"
    assert out["apply_path"] == "readonly_or_zero_behavior"
    assert out["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert out["path_blockers"] == []
    assert out["capability_gate_status"] == "passed"
    assert out["capability_migration_ready"] is True
    assert out["formal_behavior_gate_status"] == "passed"
    assert out["formal_behavior_apply_allowed"] is True
    assert out["zero_behavior_gate_status"] == "passed"
    assert out["zero_behavior_apply_allowed"] is True
    assert out["zero_behavior_cleanup_allowed"] is True
    assert out["zero_behavior_cleanup_blockers"] == []
    assert out["money_gate_status"] == "passed"
    assert out["ready_for_deletion_discussion"] is True
    assert out["ready_for_formal_deletion"] is True
    assert out["blocking_reason"] == ""
    assert out["blocking_scope"] == ""
    assert out["hard_blockers"] == []
    assert out["compare_failures"] == []

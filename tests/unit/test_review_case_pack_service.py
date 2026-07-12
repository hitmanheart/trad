"""
文件路径：tests/unit/test_review_case_pack_service.py
文件名：test_review_case_pack_service.py
文件职责：验证统一复盘案卷只读聚合多份 SSOT，并把结论收口到固定 7 大区块。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard

import pytest

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.review_case_pack_service import generate_review_case_pack_report
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _json_object(parent: Mapping[str, object], key: str) -> dict[str, object]:
    value = parent[key]
    assert _is_json_dict(value)
    return value


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(_is_json_dict(row) for row in value)


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert _is_json_rows(value)
    return value


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def _effective_scores_bounded_transfer_review_payload() -> dict[str, Any]:
    return {
        "status": "ok",
        "field": "effective_scores",
        "apply_path": "bounded_responsibility_transfer",
        "apply_path_status": "ready_for_bounded_transfer_review",
        "system_review_status": "blocked",
        "ready_for_deletion_discussion": True,
        "ready_for_formal_deletion": False,
        "formal_behavior_apply_allowed": False,
        "blocking_reason": "formal_behavior_blocked_but_bounded_transfer_review_allowed",
        "headline": "Step C 系统级复核：effective_scores 当前为 blocked，ready_for_deletion_discussion=yes，ready_for_formal_deletion=no",
        "hard_blockers": ["rl_closure_readiness_not_ready"],
        "path_blockers": [],
        "soft_warnings": [
            "effective_scores_replacement_source_shadow_ready",
            "effective_scores_explicit_bounded_transfer_contract_ready",
        ],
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
            "risk_bounds": [
                "no_order_or_position_change",
                "formal_rl_mainline_change_allowed_must_remain_false",
                "ready_for_formal_deletion_must_remain_false",
            ],
            "rollback_plan": "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only",
            "system_evidence_status": "review_ready_but_formal_behavior_blocked",
            "manual_review_required": True,
            "formal_deletion_allowed": False,
            "formal_behavior_apply_allowed": False,
            "ready_for_formal_deletion": False,
        },
    }


def test_review_case_pack_report_aggregates_existing_ssot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {"orders": [], "status": "ok", "reason": "no_signal"},
            "trade_gate": {"trade_enabled": False, "reason": "risk_blocked"},
            "diagnostics": {
                "market_env": {
                    "probability_market_top1": "trend_down",
                    "probability_market_top1_probability": 0.65,
                },
                "executable_orders": {"status": "skipped"},
                "team_account_exposure": {"status": "warn"},
                "contract_validation": {"status": "ok"},
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_brief_last.json", {"team_weights": {"stable": {"nav_target_ratio": 0.4}}, "orders_summary": {"order_count": 0}})
    _write_json(
        tmp_path / "runtime_data" / "market_env_regime_similarity_last.json",
        {
            "similar_days": [
                {
                    "trade_date": "2026-02-01",
                    "probability_market_top1": "trend_down",
                    "probability_market_top1_probability": 0.65,
                }
            ]
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json",
        {
            "window_end": as_of,
            "summary": "offline_eval_ready",
            "results": {
                "stable__20": {
                    "trader_type": "stable",
                    "plan_coverage_ratio": 0.9,
                    "candidate": {"total_return": -0.01, "max_drawdown": -0.05},
                    "candidate_governed": {"total_return": -0.02, "max_drawdown": -0.03},
                }
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold", "status": "warn"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "warn", "reason": "coverage_low", "summary": {"portfolio_days": 10}})
    _write_json(
        tmp_path / "runtime_data" / "weekly_governance_review_last.json",
        {
            "results": {
                "action_items": ["keep_guard"],
                "trader_style_snapshot": {"stable": "defensive"},
                "market_env_validation": {
                    "summary": {
                        "as_of_date_max": as_of,
                        "semantic_agreement_rate_mean": 0.31,
                        "turn_capture_rate_mean": 0.22,
                        "low_confidence_rate_mean": 0.61,
                        "low_confidence_harmful_rate_mean": 0.28,
                        "calibrated_low_confidence_rate_mean": 0.19,
                        "confidence_ece_proxy_mean": 0.07,
                        "confidence_overconfidence_rate_mean": 0.02,
                        "confidence_underconfidence_rate_mean": 0.11,
                        "multi_index_divergence_rate_mean": 0.13,
                    }
                },
                "market_breadth_crosscheck": {
                    "status": "ready",
                    "crosscheck_signal": "YELLOW",
                    "risk_note": "two_sources_agree_one_source_diverges",
                    "index_direction": "up",
                    "sector_direction": "up",
                    "stock_direction": "flat",
                    "breadth": 0.527,
                    "facts_only": True,
                    "no_behavior_change": True,
                },
                "stable_env_shadow_summary": {
                    "schema_version": "stable_env_shadow_summary_v1",
                    "status": "ready",
                    "stable_env_shadow_hint": "mixed_or_divergent",
                    "facts_only": True,
                    "no_behavior_change": True,
                    "formal_consumers_changed": False,
                },
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "market_env_validation_last.json",
        {
            "generated_at_utc": "2026-03-03T10:00:00+00:00",
            "inputs": {
                "daily_facts_pointer_path": "runtime_data/market_env_daily_facts_last.json",
                "daily_facts_model_version_id": "market_env_demo_v5",
                "feature_contract": {
                    "feature_profile": "index_core_v5",
                    "model_feature_count": 16,
                    "model_version_id": "market_env_demo_v5",
                },
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "paper_trading_last.json", {"window_end": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json", {"batch_as_of_date": as_of, "status": "ok"})
    _write_json(tmp_path / "runtime_data" / "tmp" / "rl_learning_fields_shadow_report_last.json", {"as_of_date": as_of, "status": "ok"})
    _write_json(
        tmp_path / "runtime_data" / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {
            "as_of_date": as_of,
            "status": "ok",
            "style_fit_source_mode": "supervised",
            "formal_use_allowed": False,
            "style_fit_shadow_loaded_trader_count": 4,
            "summary": {
                "available_trader_count": 4,
                "fit_trader_count": 1,
                "mismatch_trader_count": 2,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selection_quality_last.json",
        {
            "quality_run_id": "selector_quality_demo",
            "generated_at": "2026-03-03T01:03:00+00:00",
            "as_of_date": as_of,
            "feature_set_version": "stock_selection_features_v6_sector_top3",
            "label_family_version": "label_v7",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "execution_mode": "training_runtime",
            "source": "ssot_cross_section_ranker_groups",
            "by_trader": {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "summary": {
                "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
                "decision_hint": "ready_for_track_specific_manual_review_only",
                "positive_tracks": ["t_track", "r_track", "d_track"],
                "insufficient_tracks": [],
                "blocker_tracks": [],
                "caution_tracks": [],
                "ready_for_manual_review_tracks": ["t_track", "r_track"],
                "optional_retired_candidate_tracks": ["s_track"],
                "formal_promotion_allowed": False,
            },
            "track_reviews": {
                "t_track": {
                    "promotion_view": "long_window_positive_but_still_research_only",
                    "summary_line": "T轨已具备进入 formal_candidate 前的人工研究复核条件。",
                },
                "r_track": {
                    "promotion_view": "isolated_no_write_ablation_positive_readout",
                    "summary_line": "R轨可进入隔离设计前的人工研究复核。",
                },
                "d_track": {
                    "promotion_view": "positive_research_signal_with_long_window_support",
                    "summary_line": "D轨长窗证据已转正，但仍只允许研究复核。",
                },
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only",
            "claim_boundary": "pre_review_only_manual_signoff_required",
            "review_summary": {
                "review_status": "ready_for_manual_formal_candidate_review",
                "recommended_usage_boundary": "formal_candidate",
                "formal_candidate_ready": True,
                "formal_active_ready": False,
                "manual_signoff_required": True,
                "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件。",
                "blocking_reasons": [],
            },
            "readiness_checks": {
                "formal_candidate_preview": {
                    "status": "ready",
                    "adjustment_status": "final_generated_research_only",
                },
                "formal_active_preview": {
                    "status": "blocked",
                    "adjustment_status": "baseline_only",
                },
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "research" / "distribution_d_track" / "distribution_d_track_formal_pre_review_last.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only/pre_review",
            "claim_boundary": "formal_pre_review_only",
            "review_summary": {
                "review_status": "ready_for_manual_formal_explanation_review",
                "ready_for_manual_formal_review": True,
                "ready_for_formal_execution": False,
                "manual_signoff_required": True,
                "recommended_usage_boundary": "manual_formal_review_only",
                "summary_line": "D轨已具备进入人工正式复核的只读条件。",
                "blocking_reasons": [],
            },
            "readiness_checks": {
                "phase5_d_track": {
                    "promotion_view": "positive_research_signal_with_long_window_support",
                },
                "long_window_thresholds": {
                    "replayed_window_count": 120,
                    "actionable_window_count": 59,
                    "delta_future_return_5d_mean": -0.0264,
                },
                "medium_hint_read": {
                    "reduce_hint_dominant": True,
                },
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {
            "as_of_date": as_of,
            "status": "ok",
            "evidence_mode": "supervised_shadow",
            "formal_use_allowed": False,
            "summary": {"held_action_count": 3},
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "held_action_count": 3,
                    "action_hint_counts": {"reduce": 1, "exit": 1, "keep": 0, "add_candidate": 0},
                }
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "as_of_date": as_of,
            "status": "ok",
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "same_direction_assist_stage": "h1_formal_candidate",
            "summary": {"headline": "扫描 10 个交易日，held 动作 3 条，同向候选 1 条"},
            "h2_readiness_summary": {
                "current_stage": "h1_formal_candidate",
                "next_stage": "h2_same_direction_assist",
                "uniform_contract_required": True,
                "apply_mode": "auto_when_compare_passed",
                "eligible_trader_count": 1,
                "eligible_traders": ["stable"],
                "blocked_traders": ["trend", "opportunistic", "explorer"],
            },
            "same_direction_assist_readiness_by_trader": {
                "stable": {
                    "same_direction_assist_stage": "h2_candidate",
                    "h2_candidate": True,
                    "formal_disabled_with_reason": "system_level_apply_not_requested",
                    "model_readiness": "trained",
                    "held_action_count": 3,
                    "same_direction_count": 2,
                    "formal_candidate_allowed_count": 1,
                    "same_direction_rate": 0.666667,
                    "formal_candidate_allowed_rate": 0.333333,
                },
                "trend": {
                    "same_direction_assist_stage": "h1_formal_candidate",
                    "h2_candidate": False,
                    "formal_disabled_with_reason": "insufficient_samples",
                    "model_readiness": "insufficient_samples",
                    "held_action_count": 0,
                    "same_direction_count": 0,
                    "formal_candidate_allowed_count": 0,
                    "same_direction_rate": None,
                    "formal_candidate_allowed_rate": None,
                },
            },
            "examples": [
                {
                    "source_kind": "official",
                    "as_of_date": as_of,
                    "trader_type": "trend",
                    "symbol": "600000.SH",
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
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        {
            "generated_at": "2026-03-03T02:00:00+00:00",
            "status": "ok",
            "field": "same_direction_assist_apply_candidate",
            "system_review_status": "pending",
            "formal_apply_candidate_allowed": False,
            "blocking_reason": "compare_attribution_not_explained",
            "headline": "same_direction_assist apply_candidate compare 当前负责收口自动接线事实；满足门槛后自动进入正式同方向辅助，不需要人工拍板。",
            "rollback_plan": "keep_formal_candidate_readonly_disable_apply_candidate",
            "hard_blockers": [],
            "compare_failures": [],
            "pending_reasons": ["compare_attribution_not_explained"],
            "soft_warnings": [],
            "soft_gate_readout": {
                "scope": "h2_apply_candidate_profitability_advisory_only",
                "promotion_pause_is_profitability_advisory": True,
                "profitability_gate_decision_level": "advisory",
                "profitability_gate_advisory_level": "watch",
                "profitability_gate_release_mode_guidance": "observe_or_shadow_until_exposure_is_attributable",
                "blocks_h2_apply_candidate_by_itself": False,
                "blocks_layer_2_current_phase_readonly_completion": False,
                "must_not_read_as": ["promotion_recommendation_blocked"],
            },
            "candidate_compare": {
                "status": "ok",
                "compare_scope": "same_direction_assist_apply_candidate",
                "structural_contract_ok": True,
                "mainline_semantics_ok": True,
                "attribution_explained": False,
            },
            "evidence_refs": {
                "compare_evidence": "runtime_data/tmp/demo_compare.json",
            },
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
                "history_dir": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history",
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_h3_independent_override_readiness_last.json",
        {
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
            "shared_feature_cols": ["confidence_0_1", "return_5d"],
            "feature_scope_mode": "shared_held_factors_plus_trader_specific_features",
            "by_trader": {
                "stable": {
                    "h3_candidate": False,
                    "readiness_status": "blocked",
                    "sample_count": 3,
                    "feature_count": 2,
                    "readiness_block_reasons": ["h3_compare_not_ready"],
                }
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_quality_for_team_gate_shadow_last.json",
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
            "by_trader": {"stable": {"held_action_count": 3, "same_direction_count": 2, "conflict_count": 1}},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_selection_scores_raw_system_review_last.json",
        {
            "status": "ok",
            "field": "selection_scores_raw",
            "system_review_status": "blocked",
            "capability_migration_ready": True,
            "formal_behavior_apply_allowed": False,
            "zero_behavior_gate_status": "passed",
            "zero_behavior_apply_allowed": True,
            "zero_behavior_blockers": [],
            "zero_behavior_cleanup_allowed": True,
            "zero_behavior_cleanup_blockers": [],
            "zero_behavior_scope": "formal_signals_orders_positions_unchanged",
            "formal_behavior_blockers": ["rl_closure_readiness_not_ready"],
            "ready_for_deletion_discussion": True,
            "ready_for_formal_deletion": False,
            "blocking_reason": "rl_closure_readiness_not_ready",
            "blocking_scope": "formal_behavior_only",
            "headline": "Step C 系统级复核：selection_scores_raw 当前为 blocked，ready_for_deletion_discussion=yes，ready_for_formal_deletion=no",
            "hard_blockers": ["rl_closure_readiness_not_ready"],
            "soft_warnings": [],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_effective_scores_system_review_last.json",
        _effective_scores_bounded_transfer_review_payload(),
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_ranked_symbols_system_review_last.json",
        {
            "status": "ok",
            "field": "ranked_symbols",
            "system_review_status": "blocked",
            "ready_for_deletion_discussion": False,
            "ready_for_formal_deletion": False,
            "blocking_reason": "rl_closure_readiness_not_ready",
            "headline": "Step C 系统级复核：ranked_symbols 当前为 blocked，ready_for_deletion_discussion=no，ready_for_formal_deletion=no",
            "hard_blockers": ["rl_closure_readiness_not_ready"],
            "soft_warnings": ["ranked_symbols_is_heavier_than_selection_scores_raw"],
            "ranked_symbols_blocking_review": {
                "status": "formal_owner_handoff_applied_keep_field_for_trace",
                "deletion_allowed": False,
                "bounded_transfer_review_allowed": True,
                "formal_behavior_apply_allowed": False,
                "required_preconditions_before_next_review": [
                    "selection_scores_raw_zero_behavior_cleanup_completed",
                    "effective_scores_bounded_transfer_review_closed_not_deletion",
                    "projection_stable_under_deterministic_shadow_order",
                    "no_active_symbols_for_rl_serving_not_worse",
                ],
                "precondition_contracts": {
                    "effective_scores_review_closure": {
                        "required_ack_meaning": "effective_scores_bounded_transfer_review_closed_not_deletion",
                        "ack_state_integration_required_now": False,
                        "deletion_allowed_after_closure": False,
                    }
                },
                "readonly_evidence_completeness_review": {
                    "status": "complete_readonly_blocking_evidence",
                    "projection_stability_status": "passed",
                    "no_active_symbols_for_rl_serving_status": "not_observed_worse",
                    "forbidden_actions_complete": True,
                    "deletion_allowed_after_evidence_complete": False,
                    "bounded_transfer_review_allowed_after_evidence_complete": True,
                },
                "final_safety_contract": {
                    "status": "closed_owner_handoff_keep_field_contract",
                    "scope": "ranked_symbols_candidate_order_projection_only",
                    "stop_conditions": [
                        "projection_unstable_under_deterministic_shadow_order",
                        "no_active_symbols_for_rl_serving_worse",
                        "attempt_to_delete_ranked_symbols_runtime_input",
                    ],
                    "deletion_allowed": False,
                    "bounded_transfer_review_allowed": True,
                    "formal_behavior_apply_allowed": False,
                    "evidence_complete_does_not_unlock_deletion": True,
                },
                "forbidden_actions": [
                    "delete_ranked_symbols_runtime_input",
                    "empty_candidate_pool",
                    "change_orders",
                    "change_positions",
                    "change_reward",
                    "change_observation",
                    "change_action_space",
                    "change_rl_training_label",
                ],
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "score_return_calibration_last.json", {"window_end": as_of, "status": "ok"})
    _write_json(
        tmp_path / "runtime_data" / "position_sizing_posterior_last.json",
        {
            "generated_at": "2026-03-03T01:00:00+00:00",
            "governed": {
                "window_end_latest": as_of,
                "trader_credibility_summary": {
                    "status": "ready",
                    "min_windows_per_trader": 12,
                    "by_trader": {"stable": {"ready_horizons": 1}},
                },
                "regime_conditional_credibility": {
                    "status": "missing_regime_labels",
                    "policy": "readonly_reference_only",
                    "by_regime": {},
                },
                "rebalance_evidence_thresholds": {
                    "status": "readonly_diagnostic",
                    "threshold_source": "edge_lcb_positive_v0",
                    "policy": "只读诊断，不直接触发换仓",
                },
            },
            "diagnostics": {
                "status": "insufficient_posterior_data",
                "reason": "too_few_windows_per_trader",
                "ready_for_governed_enforce": False,
                "windows_used": 14,
                "traders_ready_count": 4,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "team_seat_budget_last.json",
        {
            "generated_at": "2026-03-03T01:06:00+00:00",
            "status": "success",
            "reason": "ok",
            "apply_mode_effective": "preview",
            "performance_evidence": {"status": "ok"},
            "evidence_source_summary": {"risk_hard_limits": {"status": "ok"}},
            "change_reason_summary": {
                "active_seat_count": 3,
                "limited_seat_count": 1,
                "frozen_seat_count": 0,
            },
            "seats": {
                "stable": {"status": "active"},
                "trend": {"status": "limited"},
                "opportunistic": {"status": "active"},
                "explorer": {"status": "active"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "profit_path_diagnostics_last.json",
        {
            "scene_type": "official_offline_eval_latest",
            "window_end": as_of,
            "results": {"loss_layer_summary": {"dominant_loss_layers": []}},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "summary_line": "先修=trend/explorer；观察=stable/opportunistic",
                    "priority_rule": "demo_rule",
                    "priority_rows": [
                        {
                            "trader_type": "trend",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.05,
                            "reason": "同时出现在 20d/60d promotion tail",
                            "next_focus": "优先做 trend 个性化修复",
                        },
                        {
                            "trader_type": "explorer",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.04,
                            "reason": "同时出现在 20d/60d promotion tail",
                            "next_focus": "优先做 explorer 个性化修复",
                        },
                    ],
                }
            },
            "rl_closure_readiness": {
                "status": "not_ready",
                "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "formal_mainline_change_allowed": False,
                "step_c_review_ready": True,
                "rl_feedback_policy": "readonly_shadow_only",
            },
        },
    )

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="paper", write=True)

    assert out["status"] == "ok"
    input_sources = _json_object(out, "input_sources")
    assert str(input_sources["formal_team_plan"]).endswith(
        "reports/trader_plans/2026-03-03/trading_plan_final.json"
    )
    assert _json_object(out, "case_meta")["source_lane"] == "paper"
    assert "market_plan_summary" in out
    assert "selected_targets_summary" in out
    focus_targets = _json_rows(_json_object(out, "selected_targets_summary"), "focus_targets")
    assert focus_targets == []

    assert any(item["code"] == "held_positions_reduce_exit_pressure" for item in _json_rows(out, "local_hypothesis_candidates"))
    governance_summary = _json_object(out, "governance_summary")
    appendix = _json_rows(governance_summary, "analysis_appendix_references")
    appendix_keys = {str(item["key"]) for item in appendix}
    assert appendix_keys == {
        "paper_trading_last",
        "rl_training_homogeneity",
        "rl_learning_fields_shadow_report",
        "style_fit_shadow_report",
        "held_action_score_report",
        "held_action_formal_candidate_evidence",
        "held_action_h3_independent_override_readiness",
        "held_quality_for_team_gate_shadow",
        "distribution_phase5_gate_review",
        "distribution_t_track_formal_pre_review",
        "score_return_calibration",
        "position_sizing_posterior",
    }
    assert _json_string_list(governance_summary, "cloud_review_focus_order") == [
        "formal_evaluation",
        "upstream_selection",
        "posterior_sizing",
        "team_gate",
        "execution_constraints",
        "cognitive_review",
    ]
    assert _json_rows(governance_summary, "responsibility_split_summary")[0]["responsibility_layer"] == "formal_evaluation"
    appendix_meta = {str(item["key"]): item for item in appendix}
    assert appendix_meta["position_sizing_posterior"]["owner_layer"] == "posterior_sizing"
    assert appendix_meta["position_sizing_posterior"]["owner_module"] == "zservices/trading/position_sizing_posterior_service.py"
    assert appendix_meta["position_sizing_posterior"]["rl_feedback_policy"] == "readonly_reference_only"
    assert appendix_meta["style_fit_shadow_report"]["owner_layer"] == "upstream_selection"
    assert appendix_meta["style_fit_shadow_report"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["held_action_score_report"]["owner_module"] == "zservices/preflight/held_action_score_report_service.py"
    assert appendix_meta["held_action_score_report"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["held_action_formal_candidate_evidence"]["owner_module"] == "zservices/preflight/held_action_formal_candidate_evidence_service.py"
    assert appendix_meta["held_action_formal_candidate_evidence"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["held_action_h3_independent_override_readiness"]["owner_module"] == (
        "zservices/preflight/held_action_h3_independent_override_readiness_service.py"
    )

    assert appendix_meta["held_action_h3_independent_override_readiness"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["held_quality_for_team_gate_shadow"]["owner_layer"] == "team_gate"
    assert appendix_meta["held_quality_for_team_gate_shadow"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["distribution_phase5_gate_review"]["owner_layer"] == "formal_evaluation"
    assert appendix_meta["distribution_phase5_gate_review"]["owner_module"] == (
        "zservices/preflight/distribution_phase5_gate_review_service.py"
    )
    assert appendix_meta["distribution_phase5_gate_review"]["rl_feedback_policy"] == "forbid_direct_feedback"
    assert appendix_meta["distribution_t_track_formal_pre_review"]["owner_layer"] == "formal_evaluation"
    assert appendix_meta["distribution_t_track_formal_pre_review"]["owner_module"] == (
        "zservices/preflight/distribution_t_track_formal_pre_review_service.py"
    )
    assert appendix_meta["distribution_t_track_formal_pre_review"]["rl_feedback_policy"] == "forbid_direct_feedback"
    current_market_env_governance = _json_object(governance_summary, "current_market_env_governance_summary")
    assert current_market_env_governance["scope"] == "current_governance_fact"
    assert current_market_env_governance["feature_profile"] == "index_core_v5"
    assert current_market_env_governance["model_feature_count"] == 16
    assert current_market_env_governance["model_version_id"] == "market_env_demo_v5"
    assert _json_object(current_market_env_governance, "metrics")["semantic_agreement_rate_mean"] == 0.31
    market_breadth = _json_object(current_market_env_governance, "market_breadth_crosscheck")
    assert market_breadth["crosscheck_signal"] == "YELLOW"
    assert market_breadth["stock_direction"] == "flat"
    assert market_breadth["no_behavior_change"] is True
    stable_shadow = _json_object(current_market_env_governance, "stable_env_shadow_summary")
    assert stable_shadow["schema_version"] == "stable_env_shadow_summary_v1"
    assert stable_shadow["stable_env_shadow_hint"] == "mixed_or_divergent"
    held_assist = _json_object(governance_summary, "held_action_same_direction_assist")
    assert held_assist["current_stage"] == "h1_formal_candidate"
    assert held_assist["eligible_traders"] == ["stable"]
    held_assist_by_trader = _json_object(held_assist, "by_trader")
    assert _json_object(held_assist_by_trader, "stable")["h2_candidate"] is True
    assert _json_object(held_assist_by_trader, "trend")["formal_disabled_with_reason"] == "insufficient_samples"
    held_assist_example = _json_rows(held_assist, "examples")[0]
    assert held_assist_example["score_source_semantics"] == "supervised_shadow_pending_readback_only"
    assert "不表示正式业务降级" in str(held_assist_example["score_source_human_read"] or "")
    repair_priority = _json_object(governance_summary, "upstream_selection_repair_priority_summary")
    assert repair_priority["status"] == "ready"
    assert _json_rows(repair_priority, "priority_rows")[0]["trader_type"] == "trend"
    assert _json_rows(repair_priority, "priority_rows")[1]["trader_type"] == "explorer"
    phase5_summary = _json_object(governance_summary, "distribution_phase5_gate_review")
    assert phase5_summary["status"] == "ready"
    assert phase5_summary["decision_hint"] == "ready_for_track_specific_manual_review_only"
    assert phase5_summary["ready_for_manual_review_tracks"] == ["t_track"]
    assert _json_rows(phase5_summary, "track_review_summaries")[0]["track_id"] == "t_track"
    t_track_pre_review = _json_object(governance_summary, "distribution_t_track_formal_pre_review")
    assert t_track_pre_review["review_status"] == "ready_for_manual_formal_candidate_review"
    assert t_track_pre_review["recommended_usage_boundary"] == "formal_candidate"
    assert t_track_pre_review["formal_candidate_ready"] is True
    assert t_track_pre_review["formal_active_ready"] is False
    assert t_track_pre_review["manual_signoff_required"] is True
    assert t_track_pre_review["candidate_preview_status"] == "ready"
    assert t_track_pre_review["active_preview_adjustment_status"] == "baseline_only"
    assert "distribution_d_track_formal_pre_review" not in governance_summary
    layer1 = _json_object(governance_summary, "responsibility_layer_1_completion")
    assert layer1["responsibility_layer"] == "layer_1_selector_upstream_candidate_quality"
    assert layer1["status"] == "complete_readonly_selector_responsibility_strict_money_split"
    assert layer1["selector_responsibility_review_ready"] is True
    assert layer1["formal_selector_model_change_allowed"] is False
    assert layer1["formal_selector_registry_change_allowed"] is False
    assert layer1["formal_selector_money_improvement_confirmed"] is False
    assert layer1["blockers"] == []
    layer1_handoff = _json_object(governance_summary, "responsibility_layer_1_capability_handoff")
    assert layer1_handoff["status"] == "ready_for_selector_repair_plan_readonly"
    assert layer1_handoff["apply_path"] == "bounded_responsibility_transfer"
    assert layer1_handoff["script_added"] is False
    assert layer1_handoff["new_latest_or_history_added"] is False
    assert layer1_handoff["selected_repair_traders"] == ["trend", "explorer"]
    responsibility_scope_validation = _json_object(layer1_handoff, "responsibility_scope_validation")
    assert responsibility_scope_validation["scope"] == (
        "layer_1_selector_candidate_quality_style_fit_repair_priority"
    )
    assert responsibility_scope_validation["selected_repair_traders"] == ["trend", "explorer"]
    assert responsibility_scope_validation["priority_handoff_claim"] == (
        "selected_repair_priority_is_covered"
    )
    assert responsibility_scope_validation["paired_control_evidence_status"] == (
        "selected_pairs_need_review_or_run"
    )
    assert "team_gate_formal_weight" in _json_string_list(responsibility_scope_validation, "out_of_scope_hard_gates")
    assert layer1_handoff["formal_selector_model_change_allowed"] is False
    assert layer1_handoff["formal_selector_registry_change_allowed"] is False
    assert layer1_handoff["formal_selector_money_claim_allowed"] is False
    strength_review = _json_object(layer1_handoff, "strength_explanation_supplier_review")
    assert strength_review["status"] == "ready_for_manual_review_not_deletion"
    assert strength_review["replacement_source"] == "effective_scores_rank_based"
    assert strength_review["replacement_policy"] == "rank_based_effective_score_v1"
    assert strength_review["ready_for_formal_deletion"] is False
    assert strength_review["formal_behavior_apply_allowed"] is False
    assert "orders" in _json_string_list(strength_review, "forbidden_changes")
    assert "effective_scores_formal_deletion_allowed" in _json_string_list(strength_review, "does_not_claim")
    closure_readout = _json_object(strength_review, "manual_review_closure_readout")
    assert closure_readout["status"] == "pending_manual_review"
    assert closure_readout["ack_state_source"] == "runtime_data/manual_review_ack.json"
    assert closure_readout["acknowledged"] is False
    assert closure_readout["formal_deletion_allowed_after_ack"] is False
    assert closure_readout["formal_behavior_apply_allowed_after_ack"] is False
    assert "delete_effective_scores_runtime_input" in _json_string_list(closure_readout, "does_not_unlock")
    held_gate = _json_object(governance_summary, "held_action_same_direction_assist_gate")
    assert held_gate["formal_apply_candidate_allowed"] is False
    assert held_gate["status"] == "await_apply_candidate_compare"
    assert held_gate["reason"] == "same_direction_assist_compare_not_passed"
    assert "same_direction_assist_compare_not_run" not in _json_string_list(held_gate, "system_blockers")
    assert "same_direction_assist_compare_not_passed" in _json_string_list(held_gate, "system_blockers")
    blocking_attribution = _json_object(held_gate, "blocking_attribution")
    assert blocking_attribution["scope"] == "readonly_h2_apply_candidate_diagnostics_only"
    assert blocking_attribution["does_not_block"] == [
        "layer_2_current_phase_readonly_completion",
        "research_positive_record",
        "five_layer_current_phase_readonly_overview",
    ]
    system_review_gate = _json_object(held_gate, "system_review_gate")
    assert system_review_gate["promotion_evidence_status"] == "ready"
    assert system_review_gate["profit_path_status"] == "ready"
    compare_summary = _json_object(governance_summary, "held_action_same_direction_assist_apply_candidate_compare")
    assert compare_summary["system_review_status"] == "pending"
    assert compare_summary["blocking_reason"] == "compare_attribution_not_explained"
    assert _json_object(compare_summary, "candidate_compare")["compare_scope"] == "same_direction_assist_apply_candidate"
    soft_gate_readout = _json_object(compare_summary, "soft_gate_readout")
    assert soft_gate_readout["scope"] == "h2_apply_candidate_profitability_advisory_only"
    assert soft_gate_readout["blocks_h2_apply_candidate_by_itself"] is False
    assert soft_gate_readout["blocks_layer_2_current_phase_readonly_completion"] is False
    assert "promotion_recommendation_blocked" in _json_string_list(soft_gate_readout, "must_not_read_as")
    h3_readiness = _json_object(governance_summary, "held_action_h3_independent_override_readiness")
    assert h3_readiness["status"] == "blocked_h3_frozen"
    assert h3_readiness["global_h3_enable_allowed"] is False
    assert h3_readiness["all_trader_enable_policy"] == "all_or_none"
    held_quality = _json_object(governance_summary, "held_quality_for_team_gate_shadow")
    assert held_quality["status"] == "shadow_ready"
    assert held_quality["team_gate_formal_weight_allowed"] is False
    assert _json_object(_json_object(held_quality, "by_trader"), "stable")["held_action_count"] == 3
    held_apply_request = _json_object(governance_summary, "held_action_same_direction_assist_apply_request")
    assert held_apply_request["request_status"] == "pending"
    assert held_apply_request["formal_apply_candidate_allowed"] is False
    assert held_apply_request["manual_decision_required"] is False
    assert held_apply_request["next_action"] == "wait_for_compare_or_missing_evidence"
    layer2 = _json_object(governance_summary, "responsibility_layer_2_completion")
    assert layer2["responsibility_layer"] == "layer_2_style_fit_held_action_score"
    assert layer2["status"] == "complete_h0_to_h2_readonly_assist_h3_frozen"
    assert layer2["apply_path"] == "bounded_responsibility_transfer"
    assert layer2["h3_independent_override_allowed"] is False
    assert layer2["blockers"] == []
    h3_completion = _json_object(governance_summary, "held_action_h3_stage_completion")
    assert h3_completion["status"] == "complete_readonly_h3_research_scaffold_formal_override_frozen"
    assert h3_completion["apply_path"] == "capital_behavior_change"
    assert h3_completion["global_h3_enable_allowed"] is False
    assert h3_completion["formal_apply_allowed"] is False
    assert h3_completion["team_gate_formal_weight_allowed"] is False
    assert h3_completion["rl_mainline_feedback_allowed"] is False
    assert h3_completion["blockers"] == []
    layer3 = _json_object(governance_summary, "responsibility_layer_3_completion")
    assert layer3["responsibility_layer"] == "layer_3_posterior_position_confidence"
    assert layer3["status"] == "complete_readonly_posterior_confidence_strict_enforce_split"
    assert layer3["posterior_step_c_review_ready"] is True
    assert layer3["formal_position_sizing_enforce_allowed"] is False
    assert layer3["ready_for_governed_enforce"] is False
    assert layer3["blockers"] == []
    team_gate_context = _json_object(governance_summary, "team_gate_context")
    assert team_gate_context["policy_status"] == "retired"
    assert team_gate_context["policy_retired"] is True
    assert team_gate_context["seat_budget_status"] == "success"
    layer4 = _json_object(governance_summary, "responsibility_layer_4_completion")
    assert layer4["responsibility_layer"] == "layer_4_team_gate_trader_weight_coordination"
    assert layer4["status"] == "complete_readonly_team_coordination_strict_apply_split"
    assert layer4["team_gate_coordination_review_ready"] is True
    assert layer4["formal_team_weight_change_allowed"] is True
    assert layer4["formal_seat_budget_behavior_change_allowed"] is False
    assert layer4["blockers"] == []
    layer5 = _json_object(governance_summary, "responsibility_layer_5_completion")
    assert layer5["responsibility_layer"] == "layer_5_rl_retained_local_action_and_held_adjustment"
    assert layer5["status"] == "complete_rl_retention_boundary_readonly"
    assert layer5["formal_rl_mainline_change_allowed"] is False
    assert "local_intended_target_position_before_position_sizing" in _json_string_list(layer5, "retained_responsibilities")
    assert "final_team_gate_decision" in _json_string_list(layer5, "forbidden_feedback_to_rl")
    output_contract = _json_object(layer5, "rl_output_default_responsibility_contract")
    assert output_contract["status"] == "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion"
    assert "target_position" in _json_string_list(output_contract, "stable_signal_outputs_keep_for_now")
    assert "orders" in _json_string_list(output_contract, "downstream_owned_outputs_not_rl_default")
    assert output_contract["output_reduction_allowed"] is False
    assert output_contract["default_responsibility_expansion_allowed"] is False
    assert layer5["blockers"] == []
    overview = _json_object(governance_summary, "responsibility_layers_completion_overview")
    assert overview["status"] == "complete_all_five_layers_current_phase_readonly_overview"
    assert overview["current_phase_closure_status"] == "complete_responsibility_handoff_current_phase"
    assert overview["current_phase_closure_read"] == (
        "all_five_layers_responsibility_handoff_current_phase_complete_scoped_capital_behavior_released_rl_mainline_delete_training_frozen"
    )
    assert overview["script_added"] is False
    assert overview["new_latest_or_history_added"] is False
    assert overview["completed_layer_count"] == 5
    assert overview["all_layers_current_phase_completed"] is True
    assert overview["h3_formal_override_frozen"] is True
    assert overview["formal_behavior_change_allowed"] is False
    assert overview["rl_overall_burden_reduction_claim_allowed"] is False
    rl_responsibility_migration_progress_summary = _json_object(overview, "rl_responsibility_migration_progress_summary")
    rl_mainline_io_deletion_independent_workflow = _json_object(
        rl_responsibility_migration_progress_summary,
        "rl_mainline_io_deletion_independent_workflow",
    )
    core_rl_retained_output_review = _json_object(
        rl_mainline_io_deletion_independent_workflow,
        "core_rl_retained_output_review",
    )
    learning_intent_behavior_source_contract_review = _json_object(
        core_rl_retained_output_review,
        "learning_intent_behavior_source_contract_review",
    )
    feasibility_pre_review = _json_object(
        learning_intent_behavior_source_contract_review,
        "feasibility_pre_review",
    )
    readonly_precheck = _json_object(feasibility_pre_review, "readonly_candidate_sample_precheck")
    assert "trading_plan_brief_and_review_case_pack" in _json_string_list(readonly_precheck, "readonly_consumers_attached")
    assert readonly_precheck["release_allowed_now"] is False
    readonly_closure = _json_object(readonly_precheck, "readonly_consumer_attachment_closure")
    assert readonly_closure["current_scope_complete"] is True
    assert readonly_closure["successor_released"] is False
    assert readonly_closure["behavior_change_allowed"] is False
    burden_contract = _json_object(overview, "handoff_first_burden_reduction_contract")
    assert burden_contract["sequence"] == [
        "non_rl_responsibility_handoff_first",
        "then_reduce_rl_input_output_or_default_responsibility",
        "scoped_money_behavior_uses_existing_fail_safe_evidence",
    ]
    assert burden_contract["minimum_landed_reduction"] == (
        "selection_scores_raw_zero_behavior_runtime_input_cleanup_plus_effective_scores_rank_based_strength_wiring"
    )
    assert burden_contract["current_allowed_claim"] == (
        "selection_scores_raw_runtime_input_removed_signal_trace_preserved;effective_scores_rank_based_strength_wiring_landed_not_deletion;learning_intent_successor_behavior_source_released;h3_guarded_all_held_signals_owner_handoff;team_gate_fair25d_weight_only_market_env_policy_noop;position_sizing_default_auto_fail_safe"
    )
    assert "money_weakness_blocks_readonly_handoff" in _json_string_list(burden_contract, "must_not_read_as")
    overview_output_contract = _json_object(overview, "rl_output_default_responsibility_contract")
    assert overview_output_contract["current_allowed_reduction"] == (
        "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
    )
    assert overview_output_contract["output_reduction_allowed"] is False
    assert "final_decisions_can_feedback_to_rl" in _json_string_list(overview_output_contract, "must_not_read_as")
    step_c_matrix = _json_object(overview, "step_c_field_matrix")
    assert step_c_matrix["new_readboard_added"] is False
    by_field = _json_object(step_c_matrix, "by_field")
    selection_scores_raw = _json_object(by_field, "selection_scores_raw")
    assert selection_scores_raw["field_status"] == "zero_behavior_cleanup_applied"
    assert selection_scores_raw["action_allowed"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert _json_object(by_field, "effective_scores")["field_status"] == "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    assert _json_object(by_field, "ranked_symbols")["field_status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    final_status_summary = _json_object(step_c_matrix, "final_status_summary")
    assert _json_object(final_status_summary, "selection_scores_raw")["final_read"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert _json_object(final_status_summary, "effective_scores")["final_read"] == (
        "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    )
    assert _json_object(final_status_summary, "ranked_symbols")["final_read"] == (
        "explicit_candidate_order_owner_handoff_guarded_not_deletion"
    )
    assert "selection_scores_raw_cleanup_is_not_rl_mainline_release" in _json_string_list(step_c_matrix, "misread_guardrails")
    assert str(input_sources["held_action_formal_candidate_evidence_last"]).endswith(
        "runtime_data/tmp/held_action_formal_candidate_evidence_last.json"
    )
    assert "market_env_trader_weight_policy_last" not in input_sources
    assert str(input_sources["team_seat_budget_last"]).endswith(
        "runtime_data/team_seat_budget_last.json"
    )
    assert str(input_sources["fix_jiaqiang_stage1_rootcause_last"]).endswith(
        "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json"
    )
    assert str(input_sources["distribution_t_track_formal_pre_review_last"]).endswith(
        "runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json"
    )
    assert str(input_sources["distribution_phase5_gate_review_last"]).endswith(
        "runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json"
    )
    assert "distribution_d_track_formal_pre_review_last" not in input_sources
    assert str(input_sources["stock_selection_quality_last"]).endswith(
        "runtime_data/stock_selection_quality_last.json"
    )
    assert str(input_sources["held_action_same_direction_assist_apply_candidate_compare_last"]).endswith(
        "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json"
    )
    assert str(input_sources["held_action_h3_independent_override_readiness_last"]).endswith(
        "runtime_data/tmp/held_action_h3_independent_override_readiness_last.json"
    )
    assert str(input_sources["held_quality_for_team_gate_shadow_last"]).endswith(
        "runtime_data/tmp/held_quality_for_team_gate_shadow_last.json"
    )
    step_c_review = _json_object(governance_summary, "rl_step_c_selection_scores_raw_system_review")
    assert step_c_review["apply_path"] == "readonly_or_zero_behavior"
    assert step_c_review["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert step_c_review["path_blockers"] == []
    assert step_c_review["system_review_status"] == "blocked"
    assert step_c_review["zero_behavior_cleanup_allowed"] is True
    assert step_c_review["zero_behavior_cleanup_blockers"] == []
    assert step_c_review["formal_behavior_apply_allowed"] is False
    assert step_c_review["formal_behavior_blockers"] == ["rl_closure_readiness_not_ready"]
    assert step_c_review["blocking_reason"] == "rl_closure_readiness_not_ready"
    assert step_c_review["blocking_scope"] == "formal_behavior_only"
    for retired_key in (
        "capability_migration_ready",
        "zero_behavior_apply_allowed",
        "money_gate_status",
    ):
        assert retired_key not in step_c_review
    step_c_next = _json_object(governance_summary, "rl_step_c_next_apply_candidate")
    assert step_c_next["field"] == "selection_scores_raw"
    assert step_c_next["apply_path"] == "readonly_or_zero_behavior"
    assert step_c_next["apply_path_status"] == "ready_for_zero_behavior_cleanup"
    assert step_c_next["path_read"] == "zero_behavior_cleanup_runtime_input_removed_trace_preserved"
    assert "rl_mainline_released" in _json_string_list(step_c_next, "must_not_read_as")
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
    same_window_evidence_preparation = _json_object(step_c_next, "same_window_evidence_preparation")
    assert same_window_evidence_preparation["status"] == "not_needed_for_zero_behavior_apply"
    assert same_window_evidence_preparation["open_blockers"] == []
    assert _json_object(same_window_evidence_preparation, "system_gate_snapshot")["formal_mainline_change_allowed"] is False
    assert str(input_sources["rl_step_c_selection_scores_raw_system_review_last"]).endswith(
        "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json"
    )
    effective_review = _json_object(governance_summary, "rl_step_c_effective_scores_system_review")
    assert effective_review["field"] == "effective_scores"
    assert effective_review["system_review_status"] == "blocked"
    assert effective_review["apply_path"] == "bounded_responsibility_transfer"
    assert effective_review["apply_path_status"] == "ready_for_bounded_transfer_review"
    bounded_transfer_review = _json_object(effective_review, "bounded_transfer_review")
    assert bounded_transfer_review["replacement_policy"] == "rank_based_effective_score_v1"
    assert bounded_transfer_review["formal_deletion_allowed"] is False
    behavior_delta_scope = _json_object(bounded_transfer_review, "behavior_delta_scope")
    assert behavior_delta_scope["allowed_changes"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "orders" in _json_string_list(behavior_delta_scope, "forbidden_changes")
    rl_step_c_system_reviews = _json_object(governance_summary, "rl_step_c_system_reviews")
    nested_effective_review = _json_object(rl_step_c_system_reviews, "effective_scores")
    assert nested_effective_review["blocking_reason"] == "formal_behavior_blocked_but_bounded_transfer_review_allowed"
    assert _json_object(nested_effective_review, "bounded_transfer_review")["rollback_plan"] == (
        "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only"
    )
    assert str(input_sources["rl_step_c_effective_scores_system_review_last"]).endswith(
        "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
    )
    ranked_review = _json_object(rl_step_c_system_reviews, "ranked_symbols")
    assert ranked_review["field"] == "ranked_symbols"
    assert ranked_review["system_review_status"] == "blocked"
    assert ranked_review["soft_warnings"] == ["ranked_symbols_is_heavier_than_selection_scores_raw"]
    ranked_symbols_blocking_review = _json_object(ranked_review, "ranked_symbols_blocking_review")
    assert ranked_symbols_blocking_review["status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert ranked_symbols_blocking_review["deletion_allowed"] is False
    assert "effective_scores_bounded_transfer_review_closed_not_deletion" in _json_string_list(
        ranked_symbols_blocking_review,
        "required_preconditions_before_next_review",
    )
    assert _json_object(
        _json_object(ranked_symbols_blocking_review, "precondition_contracts"),
        "effective_scores_review_closure",
    )["ack_state_integration_required_now"] is False
    readonly_evidence_completeness_review = _json_object(
        ranked_symbols_blocking_review,
        "readonly_evidence_completeness_review",
    )
    assert readonly_evidence_completeness_review["projection_stability_status"] == "passed"
    assert readonly_evidence_completeness_review["deletion_allowed_after_evidence_complete"] is False
    final_safety_contract = _json_object(ranked_symbols_blocking_review, "final_safety_contract")
    assert final_safety_contract["deletion_allowed"] is False
    assert "no_active_symbols_for_rl_serving_worse" in _json_string_list(final_safety_contract, "stop_conditions")
    assert "change_reward" in _json_string_list(ranked_symbols_blocking_review, "forbidden_actions")
    ranked_top_level_review = _json_object(governance_summary, "rl_step_c_ranked_symbols_system_review")
    assert ranked_top_level_review["field"] == "ranked_symbols"
    assert ranked_top_level_review["system_review_status"] == "blocked"
    assert _json_object(ranked_top_level_review, "ranked_symbols_blocking_review")["bounded_transfer_review_allowed"] is True
    assert str(input_sources["rl_step_c_ranked_symbols_system_review_last"]).endswith(
        "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json"
    )
    assert governance_summary["analysis_appendix_missing"] == []
    assert (tmp_path / "runtime_data" / "test" / "review" / "review_case_pack_last.json").exists()


def test_review_case_pack_report_marks_missing_analysis_appendix_assets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-04"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {"orders": [], "status": "ok", "reason": "no_signal"},
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {
                "market_env": {"environment": "bull"},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
                "contract_validation": {"status": "ok"},
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    governance_summary = _json_object(out, "governance_summary")
    assert governance_summary["current_market_env_governance_summary"] == {}
    assert _json_string_list(governance_summary, "cloud_review_focus_order")[-1] == "cognitive_review"
    assert governance_summary["analysis_appendix_references"] == []
    assert _json_object(governance_summary, "held_action_same_direction_assist")["status"] == "missing"
    assert _json_object(governance_summary, "held_action_same_direction_assist_gate")["status"] == "blocked_by_structure"
    assert _json_object(governance_summary, "held_action_same_direction_assist_apply_candidate_compare")["status"] == "missing"
    assert governance_summary["analysis_appendix_missing"] == [
        "paper_trading_last",
        "rl_training_homogeneity",
        "rl_learning_fields_shadow_report",
        "style_fit_shadow_report",
        "held_action_score_report",
        "held_action_formal_candidate_evidence",
        "held_action_h3_independent_override_readiness",
        "held_quality_for_team_gate_shadow",
        "distribution_phase5_gate_review",
        "distribution_t_track_formal_pre_review",
        "score_return_calibration",
        "position_sizing_posterior",
    ]


def test_review_case_pack_report_distinguishes_risk_blocked_no_order_from_low_conviction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-04-10"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {"orders": [], "status": "no_signals", "reason": "no_trader_signals"},
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {
                "risk_hard_limits": {"status": "risk_blocked"},
            },
            "trader_evidence": {
                "seat_state_snapshot_summary_by_trader": {
                    "stable": {
                        "constraints_applied": ["global_risk_blocked", "no_owned_signals_today"],
                        "evidence_source_summary": {"risk_hard_limits_status": "risk_blocked"},
                    }
                }
            },
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    codes = [str(item.get("code") or "") for item in _json_rows(out, "local_hypothesis_candidates")]
    assert "risk_hard_limits_blocked_no_order" in codes
    assert "low_conviction_or_no_valid_order" not in codes


def test_review_case_pack_report_builds_focus_targets_from_formal_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-26"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "signals": [
                {"symbol": "300054.SZ", "target_position": 0.15, "team_score": 0.9, "confidence": 0.8, "owner_trader": "trend"},
                {"symbol": "300274.SZ", "target_position": 0.15, "team_score": 0.8, "confidence": 0.7, "owner_trader": "explorer"},
                {"symbol": "603019.SH", "target_position": 0.22, "team_score": 0.6, "confidence": 0.9, "owner_trader": "stable"},
                {"symbol": "600549.SH", "target_position": 0.0, "signal_action": "sell", "owner_trader": "stable"},
            ],
            "trading_plan": {
                "orders": [
                    {"symbol": "300054.SZ", "action": "buy", "owner_trader": "trend"},
                    {"symbol": "300274.SZ", "action": "buy", "owner_trader": "explorer"},
                    {"symbol": "603019.SH", "action": "buy", "owner_trader": "stable"},
                    {"symbol": "600549.SH", "action": "sell", "owner_trader": "stable"},
                ],
                "status": "ok",
            },
            "trade_gate": {"trade_enabled": True, "reason": ""},
            "diagnostics": {},
        },
    )
    _write_json(tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json", {"window_end": as_of, "results": {}})
    _write_json(tmp_path / "runtime_data" / "promotion_evidence_last.json", {"recommendation": {"decision": "hold"}})
    _write_json(tmp_path / "runtime_data" / "paper_trading_feedback_last.json", {"status": "ok", "summary": {"portfolio_days": 3}})
    _write_json(tmp_path / "runtime_data" / "weekly_governance_review_last.json", {"results": {}})

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    focus_targets = _json_rows(_json_object(out, "selected_targets_summary"), "focus_targets")
    assert [str(item["symbol"]) for item in focus_targets] == ["603019.SH", "300054.SZ", "300274.SZ"]
    assert all(str(item.get("symbol") or "") != "600549.SH" for item in focus_targets)


def test_review_case_pack_report_reads_final_only_historical_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-18"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {"orders": [], "status": "ok"},
            "trade_gate": {"trade_enabled": True},
            "diagnostics": {},
            "signals": [],
        },
    )

    out = generate_review_case_pack_report(as_of_date=as_of, source_lane="real", write=False)

    assert out["status"] == "ok"
    assert str(_json_object(out, "input_sources")["formal_team_plan"]).endswith(
        "reports/trader_plans/2026-06-18/trading_plan_final.json"
    )

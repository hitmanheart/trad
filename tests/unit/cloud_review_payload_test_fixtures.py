"""
文件路径：tests/unit/cloud_review_payload_test_fixtures.py
文件名：cloud_review_payload_test_fixtures.py
文件职责：沉淀 cloud review payload 测试所需的稳定样例输入，避免单个测试文件堆积大段夹具写入逻辑。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.held_action_score_report_service import (
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_cloud_review_prompt(prompt_path: Path) -> None:
    write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )


def effective_scores_bounded_transfer_review_payload() -> dict[str, Any]:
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
        "local_shadow": {
            "status": "ready",
            "field_under_test": "effective_scores",
            "traders_total": 4,
            "traders_with_summary": 4,
            "local_shadow_passed_count": 4,
            "unexpected_difference_symbol_count_total": 0,
            "summary_line": "已核对 4/4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=effective_scores",
        },
        "system_review_gate": {
            "rl_closure_readiness_status": "not_ready",
            "formal_mainline_change_allowed": False,
            "rl_closure_reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
            "rl_feedback_policy": "readonly_shadow_only",
            "offline_eval_status": "ready",
            "promotion_evidence_status": "ready",
            "profit_path_status": "ready",
            "promotion_decision": "continue_observe",
            "dominant_loss_layers": ["upstream_selection_loss", "team_gate_loss"],
            "profitability_gate_reason": "candidate_beats_equal_weight",
            "profitability_gate_core_horizons": ["20", "60"],
            "posterior_reason": "too_few_windows_per_trader",
            "posterior_windows_used": 4,
            "posterior_traders_ready_count": 0,
        },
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
        "artifacts": {
            "last_path": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
            "history_dir": "runtime_data/tmp/rl_step_c_effective_scores_system_review_history",
        },
    }


def seed_default_cloud_review_inputs(input_root: Path) -> None:
    write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}, "local_hypothesis_candidates": []},
    )
    write_json(
        input_root / "review" / "review_memory_last.json",
        {
            "as_of_date": "2026-03-28",
            "active_experience_warnings": [{"code": "x"}],
            "pattern_memory": [
                {
                    "code": "x",
                    "first_hit_date": "2026-03-20",
                    "real_hit_count": 1,
                    "paper_hit_count": 1,
                    "research_hit_count": 0,
                    "evidence_strength": "real_supported",
                    "promotion_status": "promoted_warning",
                }
            ],
        },
    )
    write_json(
        input_root / "review" / "strategy_quality_last.json",
        {"as_of_date": "2026-03-28", "top_issue_codes": [{"code": "y"}]},
    )
    write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-03-28",
            "source": "candidate_history_live_scores",
            "by_trader": {"stable": {"status": "ready"}},
        },
    )
    write_json(
        input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {
            "as_of_date": "2026-03-28",
            "summary": {"fit_trader_count": 1, "mismatch_trader_count": 0},
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "style_fit_score_0_1": 0.71,
                    "style_fit_bucket": "fit",
                }
            },
        },
    )
    write_json(
        input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {
            "generated_at": "2026-03-28T02:55:00+00:00",
            "as_of_date": "2026-03-28",
            "evidence_mode": "shadow",
            "formal_use_allowed": False,
            "rl_visibility": "readonly_candidate",
            "summary": {
                "headline": "held_action_count=2",
                "available_trader_count": 2,
                "held_action_count": 2,
            },
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "held_action_count": 1,
                    "score_0_1_mean": 0.66,
                    "action_hint_counts": {"add_candidate": 1},
                }
            },
        },
    )
    write_json(
        input_root / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "generated_at": "2026-03-28T02:56:00+00:00",
            "status": "ok",
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "summary": {
                "headline": "扫描 12 个交易日，held 动作 5 条，同向候选 2 条",
                "formal_candidate_allowed_rate": 0.4,
                "same_direction_rate": 0.4,
                "supervised_action_rate": 0.8,
            },
            "totals": {
                "dates_scanned": 12,
                "dates_with_held_actions": 4,
                "held_action_count": 5,
                "supervised_action_count": 4,
                "same_direction_count": 2,
                "formal_candidate_allowed_count": 2,
                "rule_fallback_count": 1,
            },
            "by_trader": {
                "stable": {
                    "held_action_count": 2,
                    "supervised_action_count": 2,
                    "same_direction_count": 1,
                    "formal_candidate_allowed_count": 1,
                    "rule_fallback_count": 0,
                }
            },
            "examples": [
                {
                    "source_kind": "reset_archive",
                    "as_of_date": "2026-03-06",
                    "trader_type": "stable",
                    "symbol": "300164.SZ",
                    "formal_plan_action_hint": "exit",
                    "model_action_hint": "exit",
                    "same_direction_with_formal_plan": True,
                    "formal_candidate_allowed": True,
                    "score_source": "supervised_shadow_model",
                    "score_source_semantics": "supervised_shadow_model",
                    "score_source_human_read": "监督 shadow 模型已命中，当前分数来自 shadow 模型读板。",
                    "model_readiness": "trained",
                }
            ],
        },
    )
    write_json(
        input_root / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        {
            "generated_at": "2026-03-28T03:05:00+00:00",
            "status": "ok",
            "field": "same_direction_assist_apply_candidate",
            "system_review_status": "pending",
            "formal_apply_candidate_allowed": False,
            "blocking_reason": "same_direction_assist_apply_candidate_compare_not_run",
            "headline": "same_direction_assist apply_candidate compare 当前负责收口自动接线事实；满足门槛后自动进入正式同方向辅助，不需要人工拍板。",
            "rollback_plan": "keep_formal_candidate_readonly_disable_apply_candidate",
            "hard_blockers": [],
            "compare_failures": [],
            "pending_reasons": ["same_direction_assist_apply_candidate_compare_not_run"],
            "soft_warnings": [],
            "candidate_compare": {
                "status": "",
                "compare_scope": "",
                "structural_contract_ok": False,
                "mainline_semantics_ok": False,
                "attribution_explained": False,
            },
            "evidence_refs": {},
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
                "history_dir": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history",
            },
        },
    )
    write_json(
        input_root / "tmp" / "rl_step_c_selection_scores_raw_system_review_last.json",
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
            "local_shadow": {
                "status": "ready",
                "field_under_test": "selection_scores_raw",
                "traders_total": 4,
                "traders_with_summary": 4,
                "local_shadow_passed_count": 4,
                "unexpected_difference_symbol_count_total": 0,
                "summary_line": "已核对 4/4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=selection_scores_raw",
            },
            "system_review_gate": {
                "rl_closure_readiness_status": "not_ready",
                "formal_mainline_change_allowed": False,
                "rl_closure_reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "rl_feedback_policy": "readonly_shadow_only",
                "offline_eval_status": "ready",
                "promotion_evidence_status": "ready",
                "profit_path_status": "ready",
                "promotion_decision": "continue_observe",
                "dominant_loss_layers": [],
            },
            "artifacts": {
                "last_path": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json",
                "history_dir": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_history",
            },
        },
    )
    write_json(input_root / "stock_selection_quality_weekly_rollup_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    write_json(input_root / "stock_selection_quality_regime_slice_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    write_json(input_root / "stock_selection_factor_governance_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    write_json(input_root / "trading_plan_brief_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    write_json(input_root / "market_env_regime_similarity_last.json", {"as_of_date": "2026-03-28", "status": "ok"})


def seed_training_post_eval_cloud_review_inputs(input_root: Path) -> None:
    write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real", "case_id": "case-training"}},
    )
    write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-03-28"})
    write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-03-28"})
    write_json(
        input_root / "tmp" / "rl_high_budget_training_last.json",
        {
            "status": "ok",
            "tool": "run_rl_training",
            "started_at_utc": "2026-03-27T01:00:00+00:00",
            "finished_at_utc": "2026-03-28T02:00:00+00:00",
            "trader_types": ["stable", "trend"],
        },
    )
    write_json(
        input_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json",
        {
            "status": "ready_for_manual_multi_trader_review",
            "generated_at": "2026-03-28T10:00:00+00:00",
            "as_of_date": "2026-03-28",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only/result_readout",
            "first_pass_result_summary": {
                "requested_traders": ["stable", "trend", "opportunistic", "explorer"],
                "completed_traders": ["stable", "trend", "opportunistic", "explorer"],
                "completed_trader_count": 4,
                "failed_trader_count": 0,
            },
        },
    )
    (input_root / "training_history.json").write_text(
        json.dumps(
            [
                {
                    "trainer": "trader_rl_runtime",
                    "trader_type": "stable",
                    "timestamp": "2026-03-28T02:00:00+00:00",
                    "status": "ok",
                    "run_id": "run-stable",
                    "manifest_path": "runtime_data/models/rl/stable/manifest.json",
                    "metadata": {
                        "design_version": "d1",
                        "reward_mode": "log_return_net_fee",
                        "observation_schema_version": "d1_observation_v5",
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    write_json(
        input_root / "stock_selection_quality_last.json",
        {
            "as_of_date": "2026-03-28",
            "source": "training_manifest_full_features",
            "feature_group_ic": [{"group_name": "stock_daily_state", "ic_mean": 0.03}],
            "by_trader": {"stable": {"rank_ic_by_horizon": {"20d": {"rank_ic_mean": 0.02}}}},
        },
    )
    write_json(
        input_root / STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        {
            "generated_at": "2026-03-28T02:50:00+00:00",
            "as_of_date": "2026-03-28",
            "evidence_mode": "shadow",
            "summary": {
                "headline": "fit=2 mismatch=2",
                "available_trader_count": 4,
                "fit_trader_count": 2,
                "mismatch_trader_count": 2,
                "selector_version_id": "selector_demo_v1",
            },
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "style_fit_score_0_1": 0.81,
                    "style_fit_bucket": "fit",
                    "feature_scope_by_trader_ref": "shared_scope_all_traders",
                    "role_contract_version": "stable_incumbent_v1",
                }
            },
        },
    )
    write_json(
        input_root / HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        {
            "generated_at": "2026-03-28T02:55:00+00:00",
            "as_of_date": "2026-03-28",
            "evidence_mode": "shadow",
            "formal_use_allowed": False,
            "rl_visibility": "readonly_candidate",
            "summary": {
                "headline": "held_action_count=2",
                "available_trader_count": 2,
                "held_action_count": 2,
            },
            "per_trader": {
                "stable": {
                    "status": "ok",
                    "held_action_count": 1,
                    "score_0_1_mean": 0.66,
                    "action_hint_counts": {"add_candidate": 1},
                }
            },
        },
    )
    write_json(
        input_root / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "generated_at": "2026-03-28T02:56:00+00:00",
            "status": "ok",
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "summary": {
                "headline": "扫描 12 个交易日，held 动作 5 条，同向候选 2 条",
                "formal_candidate_allowed_rate": 0.4,
                "same_direction_rate": 0.4,
                "supervised_action_rate": 0.8,
            },
            "totals": {
                "dates_scanned": 12,
                "dates_with_held_actions": 4,
                "held_action_count": 5,
                "supervised_action_count": 4,
                "same_direction_count": 2,
                "formal_candidate_allowed_count": 2,
                "rule_fallback_count": 1,
            },
            "by_trader": {
                "stable": {
                    "held_action_count": 2,
                    "supervised_action_count": 2,
                    "same_direction_count": 1,
                    "formal_candidate_allowed_count": 1,
                    "rule_fallback_count": 0,
                }
            },
            "examples": [
                {
                    "source_kind": "reset_archive",
                    "as_of_date": "2026-03-06",
                    "trader_type": "stable",
                    "symbol": "300164.SZ",
                    "formal_plan_action_hint": "exit",
                    "model_action_hint": "exit",
                    "same_direction_with_formal_plan": True,
                    "formal_candidate_allowed": True,
                    "score_source": "supervised_shadow_model",
                    "score_source_semantics": "supervised_shadow_model",
                    "score_source_human_read": "监督 shadow 模型已命中，当前分数来自 shadow 模型读板。",
                    "model_readiness": "trained",
                }
            ],
        },
    )
    write_json(input_root / "stock_selection_quality_weekly_rollup_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    write_json(input_root / "stock_selection_quality_regime_slice_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    write_json(
        input_root / "trading_plan_offline_eval_last.json",
        {
            "generated_at": "2026-03-28T03:00:00+00:00",
            "window_end": "2026-03-28",
            "summary": "training_post_eval offline summary",
            "results": {
                "stable__60": {
                    "trader_type": "stable",
                    "horizon": 60,
                    "window_start": "2026-01-01",
                    "window_end": "2026-03-28",
                    "plan_coverage_ratio": 0.92,
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.11,
                            "sharpe_ratio": 1.2,
                            "max_drawdown": -0.08,
                            "win_rate": 0.58,
                            "profit_factor": 1.4,
                            "trade_count": 9,
                        }
                    },
                    "candidate_governed": {"metrics": {"success": False, "reason": "governed_missing"}},
                    "baselines": {
                        "equal_weight": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.05,
                                "sharpe_ratio": 0.7,
                                "max_drawdown": -0.10,
                                "win_rate": 0.52,
                                "profit_factor": 1.1,
                                "trade_count": 9,
                            }
                        }
                    },
                }
            },
        },
    )
    write_json(
        input_root / "promotion_evidence_last.json",
        {
            "generated_at": "2026-03-28T03:05:00+00:00",
            "summary": {"traders_total": 4, "traders_with_governed": 1, "avg_gov_minus_cand_ret": 0.01},
            "recommendation": {
                "status": "pending_review",
                "decision": "continue_observe",
                "reason": "needs_more_real_windows",
                "blockers": ["real_windows_not_enough"],
            },
            "profitability_gate": {"status": "pass", "reason": "candidate_beats_equal_weight"},
            "execution_sanity": {
                "status": "warn",
                "summary": {
                    "orders_total": 10,
                    "orders_rejected": 1,
                    "cash_constrained_partial_fill": 0,
                    "top_rejection_reason_categories": [{"key": "cash", "count": 1}],
                },
            },
            "rows": [
                {
                    "trader_type": "stable",
                    "horizon_used": 60,
                    "cand_ret": 0.11,
                    "eq_ret": 0.05,
                    "cand_minus_eq_ret": 0.06,
                    "reason": "candidate_beats_equal_weight",
                }
            ],
        },
    )
    write_json(
        input_root / "position_sizing_posterior_last.json",
        {
            "generated_at": "2026-03-28T03:06:00+00:00",
            "governed": {"window_end_latest": "2026-03-28"},
            "diagnostics": {
                "ready_for_governed_enforce": False,
                "reason": "too_few_windows_per_trader",
                "windows_used": 4,
                "traders_ready_count": 0,
            },
        },
    )
    write_json(
        input_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "status": "ok",
            "rl_closure_readiness": {
                "status": "not_ready",
                "reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "formal_mainline_change_allowed": False,
                "rl_feedback_policy": "readonly_shadow_only",
                "must_hold_before_reward_project": [
                    "上游股票池不再持续弱于等权基线",
                    "trader 风格差异与 selector 个性化输入已有稳定证据",
                ],
                "current_evidence": {
                    "profitability_gate_status": "pass",
                    "profitability_gate_reason": "candidate_beats_equal_weight",
                    "profitability_gate_core_horizons": ["20", "60"],
                    "homogeneity_research_gate_status": "fail",
                    "posterior_ready_for_governed_enforce": False,
                    "posterior_reason": "too_few_windows_per_trader",
                    "posterior_windows_used": 4,
                    "posterior_traders_ready_count": 0,
                    "behavior_blockers": ["team_gate_loss_unexplained"],
                },
            },
        },
    )
    write_json(
        input_root / "profit_path_diagnostics_last.json",
        {
            "generated_at": "2026-03-28T03:07:00+00:00",
            "scene_type": "official_offline_eval_latest",
            "window_end": "2026-03-28",
            "summary": {"headline": "team 近窗收益一般", "loss_layer_status": "ready"},
            "aggregate": {
                "upstream_selection_loss": {"status": "ready", "loss_signal": "selection_weaker_than_equal_weight"},
                "team_gate_loss": {"status": "ready", "loss_signal": "team_gate_weaker_than_baseline"},
            },
            "results": {
                "loss_layer_summary": {
                    "dominant_loss_layers": ["upstream_selection_loss", "team_gate_loss"]
                }
            },
        },
    )
    write_json(
        input_root / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        {
            "generated_at": "2026-03-28T03:05:00+00:00",
            "status": "ok",
            "field": "same_direction_assist_apply_candidate",
            "system_review_status": "pending",
            "formal_apply_candidate_allowed": False,
            "blocking_reason": "same_direction_assist_apply_candidate_compare_not_run",
            "headline": "same_direction_assist apply_candidate compare 当前负责收口自动接线事实；满足门槛后自动进入正式同方向辅助，不需要人工拍板。",
            "rollback_plan": "keep_formal_candidate_readonly_disable_apply_candidate",
            "hard_blockers": [],
            "compare_failures": [],
            "pending_reasons": ["same_direction_assist_apply_candidate_compare_not_run"],
            "soft_warnings": [],
            "candidate_compare": {
                "status": "",
                "compare_scope": "",
                "structural_contract_ok": False,
                "mainline_semantics_ok": False,
                "attribution_explained": False,
            },
            "evidence_refs": {},
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
                "history_dir": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_history",
            },
        },
    )
    write_json(
        input_root / "tmp" / "rl_step_c_selection_scores_raw_system_review_last.json",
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
            "local_shadow": {
                "status": "ready",
                "field_under_test": "selection_scores_raw",
                "traders_total": 4,
                "traders_with_summary": 4,
                "local_shadow_passed_count": 4,
                "unexpected_difference_symbol_count_total": 0,
                "summary_line": "已核对 4/4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=selection_scores_raw",
            },
            "system_review_gate": {
                "rl_closure_readiness_status": "not_ready",
                "formal_mainline_change_allowed": False,
                "rl_closure_reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "rl_feedback_policy": "readonly_shadow_only",
                "offline_eval_status": "ready",
                "promotion_evidence_status": "ready",
                "profit_path_status": "ready",
                "promotion_decision": "continue_observe",
                "dominant_loss_layers": ["upstream_selection_loss", "team_gate_loss"],
                "profitability_gate_reason": "candidate_beats_equal_weight",
                "profitability_gate_core_horizons": ["20", "60"],
                "posterior_reason": "too_few_windows_per_trader",
                "posterior_windows_used": 4,
                "posterior_traders_ready_count": 0,
                "rl_closure_current_evidence": {
                    "profitability_gate_status": "pass",
                    "profitability_gate_reason": "candidate_beats_equal_weight",
                    "profitability_gate_core_horizons": ["20", "60"],
                    "homogeneity_research_gate_status": "fail",
                    "posterior_ready_for_governed_enforce": False,
                    "posterior_reason": "too_few_windows_per_trader",
                    "posterior_windows_used": 4,
                    "posterior_traders_ready_count": 0,
                    "behavior_blockers": ["team_gate_loss_unexplained"],
                },
                "rl_closure_must_hold_before_reward_project": [
                    "上游股票池不再持续弱于等权基线",
                    "trader 风格差异与 selector 个性化输入已有稳定证据",
                ],
            },
            "artifacts": {
                "last_path": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json",
                "history_dir": "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_history",
            },
        },
    )
    write_json(
        input_root / "tmp" / "rl_step_c_effective_scores_system_review_last.json",
        effective_scores_bounded_transfer_review_payload(),
    )
    write_json(
        input_root / "tmp" / "rl_step_c_ranked_symbols_system_review_last.json",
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
                "status": "blocked_readonly_shadow_only",
                "deletion_allowed": False,
                "bounded_transfer_review_allowed": False,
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
                    "bounded_transfer_review_allowed_after_evidence_complete": False,
                },
                "final_safety_contract": {
                    "status": "closed_readonly_blocking_contract",
                    "scope": "ranked_symbols_candidate_order_projection_only",
                    "stop_conditions": [
                        "projection_unstable_under_deterministic_shadow_order",
                        "no_active_symbols_for_rl_serving_worse",
                        "attempt_to_delete_ranked_symbols_runtime_input",
                    ],
                    "deletion_allowed": False,
                    "bounded_transfer_review_allowed": False,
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
            "local_shadow": {
                "status": "ready",
                "field_under_test": "ranked_symbols",
                "traders_total": 4,
                "traders_with_summary": 4,
                "local_shadow_passed_count": 4,
                "unexpected_difference_symbol_count_total": 0,
                "summary_line": "已核对 4/4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=ranked_symbols",
            },
            "system_review_gate": {
                "rl_closure_readiness_status": "not_ready",
                "formal_mainline_change_allowed": False,
                "rl_closure_reason": "upstream_or_posterior_or_behavior_evidence_not_ready",
                "rl_feedback_policy": "readonly_shadow_only",
                "offline_eval_status": "ready",
                "promotion_evidence_status": "ready",
                "profit_path_status": "ready",
                "promotion_decision": "continue_observe",
                "dominant_loss_layers": ["upstream_selection_loss", "team_gate_loss"],
                "profitability_gate_reason": "candidate_beats_equal_weight",
                "profitability_gate_core_horizons": ["20", "60"],
                "posterior_reason": "too_few_windows_per_trader",
                "posterior_windows_used": 4,
                "posterior_traders_ready_count": 0,
            },
            "artifacts": {
                "last_path": "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json",
                "history_dir": "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_history",
            },
        },
    )
    write_json(
        input_root / "market_env_trader_weight_policy_last.json",
        {
            "generated_at": "2026-03-28T03:08:00+00:00",
            "status": "ok",
            "window_end_latest": "2026-03-28",
            "market_env_latest": {
                "environment": "trend_down",
                "risk_level": "medium",
                "model_version": "market_env_demo_v5",
            },
        },
    )
    write_json(
        input_root / "team_seat_budget_last.json",
        {
            "generated_at": "2026-03-28T03:09:00+00:00",
            "apply_mode_effective": "preview",
            "reason": "ok",
            "change_reason_summary": {"frozen_seat_count": 2},
        },
    )

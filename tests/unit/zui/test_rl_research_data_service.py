from __future__ import annotations

import json
from pathlib import Path

from zui.services.rl_research_data_service import build_rl_research_view_model


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_rl_research_view_model_reads_only_whitelisted_sources(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "review" / "review_case_pack_last.json",
        {
            "generated_at": "2026-05-30T10:00:00+08:00",
            "case_meta": {
                "case_id": "2026-05-30__real",
                "as_of_date": "2026-05-30",
                "source_lane": "real",
                "facts_only": True,
            },
            "governance_summary": {
                "current_market_env_governance_summary": {
                    "stable_env_shadow_summary": {
                        "status": "ready",
                        "stable_env_shadow_hint": "neutral_or_transition",
                        "facts_only": True,
                        "no_behavior_change": True,
                        "formal_consumers_changed": False,
                        "usage_boundary": "stable_env_shadow_readonly_summary_only",
                    }
                },
                "rl_step_c_next_apply_candidate": {
                    "field": "effective_scores",
                    "status": "ready",
                    "apply_path": "bounded_responsibility_transfer",
                    "apply_path_status": "ready_for_bounded_transfer_review",
                    "path_human_read": "effective_scores 只允许人工评审强弱解释供货方",
                    "headline": "effective_scores 进入 bounded review 前的人读摘要",
                    "source_of_truth": "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json",
                },
                "held_action_h3_independent_override_readiness": {
                    "minimal_responsibility_handoff_static_contract": {
                        "rl_inputs_removed_or_retained": {
                            "removed_now": ["trader_intended_target_position"],
                            "retained_now": ["held_keep", "held_reduce"],
                        }
                    }
                },
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_selection_scores_raw_system_review_last.json",
        {
            "status": "ok",
            "system_review_status": "passed_zero_behavior",
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "ready_for_zero_behavior_cleanup",
            "ready_for_formal_deletion": True,
            "path_human_read": "selection_scores_raw 只表示零行为 runtime 入参瘦身",
            "local_shadow": {"summary_line": "已核对 4/4 个 RL 席位的 Step C 局部 shadow｜通过=4｜字段=selection_scores_raw"},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_effective_scores_system_review_last.json",
        {
            "status": "ok",
            "system_review_status": "blocked",
            "apply_path": "bounded_responsibility_transfer",
            "apply_path_status": "ready_for_bounded_transfer_review",
            "ready_for_formal_deletion": False,
            "path_human_read": "effective_scores 只允许人工评审强弱解释供货方",
            "local_shadow": {"summary_line": "effective_scores replacement shadow 已跑完"},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_step_c_ranked_symbols_system_review_last.json",
        {
            "status": "ok",
            "system_review_status": "blocked",
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "blocked_by_contract_sequence",
            "ready_for_formal_deletion": False,
            "path_human_read": "ranked_symbols 当前只读 shadow 阻断",
            "local_shadow": {"summary_line": "ranked_symbols 继续只读 shadow"},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
        {
            "status": "ok",
            "system_review_status": "passed",
            "headline": "same_direction_assist apply_candidate compare 只做研究页对照展示",
            "formal_apply_candidate_allowed": True,
            "gate_snapshot": {
                "current_stage": "h1_formal_candidate",
                "next_stage": "h2_same_direction_assist",
            },
            "candidate_compare": {
                "compare_scope": "same_direction_assist_apply_candidate",
                "structural_contract_ok": True,
                "mainline_semantics_ok": True,
                "attribution_explained": True,
                "new_execution_failures": False,
                "new_drawdown_regression": False,
                "new_turnover_cost_regression": False,
                "warning_flags": ["not_all_traders_h2_candidate"],
                "new_dominant_loss_layers": ["team_gate_loss"],
            },
            "consumer_boundaries": {
                "allowed": ["review_case_pack", "cloud_review"],
                "forbidden": ["formal_holding_decision_override", "rl_training_label"],
            },
            "artifacts": {
                "last_path": "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json",
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "research" / "distribution_phase5" / "distribution_phase5_gate_review_last.json",
        {
            "status": "ready",
            "summary": {
                "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板。",
                "positive_tracks": ["s_track", "r_track"],
                "insufficient_tracks": ["t_track", "d_track"],
                "blocker_tracks": ["d_track"],
                "caution_tracks": ["t_track", "s_track"],
                "ready_for_manual_review_tracks": ["r_track"],
                "formal_promotion_allowed": False,
                "decision_hint": "still_research_only_blockers_present",
            },
            "track_reviews": {
                "t_track": {
                    "status": "ready",
                    "promotion_view": "needs_long_window_replay",
                    "summary_line": "T轨缺长窗 replay。",
                    "key_metrics": {"adjusted_count": 2},
                },
                "s_track": {
                    "status": "ready",
                    "promotion_view": "positive_research_signal_but_sample_thin",
                    "summary_line": "S轨方向为正。",
                    "key_metrics": {"delta_future_return_5d_mean": 0.03},
                },
                "r_track": {
                    "status": "ready",
                    "promotion_view": "candidate_ready_for_isolated_ablation",
                    "summary_line": "R轨可进隔离 ablation。",
                    "key_metrics": {"row_count_total": 5},
                },
                "d_track": {
                    "status": "ready",
                    "promotion_view": "insufficient_evidence",
                    "summary_line": "D轨样本不足。",
                    "key_metrics": {"held_exit_candidate_count": 1},
                },
            },
            "next_actions": ["先补 T轨 replay", "再扩 D轨 样本"],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
        {
            "status": "ready",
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
                    "status": "baseline_only",
                    "adjustment_status": "baseline_only",
                    "default_kept_on_baseline": True,
                    "distribution_risk_fact_path": "runtime_data/distribution_risk_fact_history/2026-05-29__demo.json",
                    "distribution_risk_fact_snapshot_path": "runtime_data/distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__demo.json",
                },
                "formal_active_preview": {
                    "status": "baseline_only",
                    "adjustment_status": "baseline_only",
                    "distribution_risk_fact_path": "runtime_data/distribution_risk_fact_history/2026-05-29__demo.json",
                    "distribution_risk_fact_snapshot_path": "",
                },
                "formal_active_scheduler_path": {
                    "status": "wired_scheduler_only_formal_active",
                    "human_read": "当前 09:00 自动任务已固定走 scheduler-only formal_active 入口；若 pre-review 或边界护栏不满足，执行端仍会自动降级。",
                },
                "long_window_thresholds": {
                    "replayed_window_count": 120,
                    "actionable_window_count": 15,
                    "delta_plan_return_5d_proxy_mean": 0.01,
                },
            },
            "next_actions": ["先人工受控跑 formal_candidate"],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "research" / "distribution_r_track" / "distribution_r_track_isolated_ablation_pre_review_last.json",
        {
            "status": "ready",
            "review_summary": {
                "review_status": "ready_for_isolated_ablation_design",
                "ready_for_isolated_ablation_design": True,
                "summary_line": "R轨已具备进入隔离 ablation 设计的只读条件。",
                "blocking_reasons": [],
            },
            "recommended_feature_pack": {
                "feature_names": ["distribution_risk_score", "confidence_score"],
                "deferred_features": ["dragon_tiger_sell_pressure_score"],
            },
            "readiness_checks": {
                "long_window_thresholds": {
                    "replayed_window_count": 120,
                    "candidate_ready_count": 115,
                },
                "feature_pack_preview": {
                    "feature_rows": [
                        {"feature_name": "distribution_risk_score", "status": "recommended"},
                        {"feature_name": "dragon_tiger_sell_pressure_score", "status": "blocked_low_coverage"},
                    ]
                },
            },
            "next_actions": ["先做 isolated/no-write ablation"],
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_no_write_ablation_readout_last.json",
        {
            "status": "ready",
            "verdict": {
                "status": "worth_isolated_training_experiment",
                "worth_isolated_training_experiment": True,
                "readout_is_formal_ablation_result": False,
                "summary_line": "R轨推荐特征包已通过 no-write 代理读板。",
                "blocking_reasons": [],
            },
            "candidate_contract": {
                "recommended_feature_names": ["distribution_risk_score", "confidence_score"],
                "deferred_feature_names": ["dragon_tiger_sell_pressure_score"],
            },
            "observation_proxy_metrics": {
                "candidate_ready_count": 115,
                "candidate_pack_coverage_mean": 1.0,
            },
            "safety_floor": {
                "training_started": False,
                "runtime_profile_registered": False,
                "formal_observation_changed": False,
            },
            "must_not_read_as": ["formal_ablation_result", "formal_rl_cutover"],
            "next_actions": ["只能进入隔离训练实验设计"],
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_spec_review_last.json",
        {
            "status": "isolated_training_spec_ready",
            "candidate_contract": {
                "contract_name": "distribution_risk_low_dim_v1_candidate",
                "candidate_observation_schema_version_draft": (
                    "d1_observation_v10_3_raw_env_sector_facts_distribution_risk_candidate_draft"
                ),
                "added_feature_names": ["distribution_risk_score", "confidence_score"],
            },
            "isolated_training_spec": {
                "compare_scope": {
                    "first_pass_traders": ["stable", "trend"],
                    "expand_only_if_first_pass_not_clearly_negative": ["opportunistic", "explorer"],
                },
                "training_budget_draft": {
                    "stage1_timesteps": 1000000,
                    "stage2_timesteps": 400000,
                },
            },
            "shadow_run_preflight_readiness": {
                "status": "design_ready_pending_candidate_runtime",
                "blocking_reasons": [
                    "candidate_observation_runtime_not_implemented",
                    "isolated_candidate_manifest_writer_not_implemented",
                ],
                "candidate_implementation_readiness": {
                    "candidate_implementation_ready": False,
                    "blocking_reason": "explicit_candidate_observation_runtime_not_implemented",
                },
            },
            "readiness": {
                "ready_for_isolated_training_spec": True,
                "ready_for_training_run": False,
            },
            "recommended_next_step": "下一步才是显式实现 candidate observation runtime 与 isolated writer。",
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json",
        {
            "status": "ready_for_manual_result_review",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": "research_only/result_readout",
            "claim_boundary": "isolated_training_result_readout_only",
            "review_summary": {
                "review_status": "ready_for_manual_result_review",
                "ready_for_manual_result_review": True,
                "ready_for_expansion_discussion": False,
                "ready_for_formal_promotion": False,
                "summary_line": "R轨首轮 stable+trend 隔离训练已完成且保持隔离边界；当前可进入人工结果复核，但暂不建议直接扩圈。",
                "blocking_reasons": [],
            },
            "first_pass_result_summary": {
                "requested_traders": ["stable", "trend"],
                "completed_traders": ["stable", "trend"],
                "failed_traders": [],
                "minimum_pass_traders": ["stable"],
                "isolation_breach_traders": [],
                "completed_trader_count": 2,
                "failed_trader_count": 0,
                "minimum_pass_trader_count": 1,
            },
            "by_trader": {
                "stable": {
                    "success": True,
                    "manifest_status": "completed",
                    "isolation_boundary_preserved": True,
                    "minimum_pass_conditions_met": True,
                    "quality_gate_passed": True,
                    "compare_quality_gate_passed": True,
                    "promotion_decision": {"decision": "keep_incumbent"},
                    "registry_write_skip_reason": "registry_write_disabled",
                    "serving_model_snapshots": {"status": "skipped"},
                    "metrics": {
                        "profitability_after_fee": 0.018,
                        "risk_adjusted_return_mean": 0.72,
                        "max_drawdown_mean": -0.10,
                        "turnover_cost_ratio": 0.0042,
                    },
                },
                "trend": {
                    "success": True,
                    "manifest_status": "completed",
                    "isolation_boundary_preserved": True,
                    "minimum_pass_conditions_met": False,
                    "quality_gate_passed": True,
                    "compare_quality_gate_passed": False,
                    "promotion_decision": {"decision": "keep_incumbent"},
                    "registry_write_skip_reason": "registry_write_disabled",
                    "serving_model_snapshots": {"status": "skipped"},
                    "metrics": {
                        "profitability_after_fee": 0.005,
                        "risk_adjusted_return_mean": 0.41,
                        "max_drawdown_mean": -0.14,
                        "turnover_cost_ratio": 0.0061,
                    },
                },
            },
            "must_not_read_as": ["formal_rl_promotion_decision", "formal_rl_cutover"],
            "next_actions": [
                "当前只允许人工复核 stable+trend 隔离结果；不得把本读板直接解释成正式 RL 放行。",
                "若人工复核确认 stable+trend 没有明显负向方向，再讨论 opportunistic/explorer 扩圈；否则继续停留在 stable+trend 首轮研究。",
            ],
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_baseline_compare_readout_last.json",
        {
            "status": "ready_for_manual_baseline_compare_review",
            "review_summary": {
                "review_status": "ready_for_manual_baseline_compare_review",
                "ready_for_manual_review": True,
                "summary_line": "R轨 baseline vs candidate 同窗对比已就绪，可人工复核开/不开 R 的同窗差异。",
                "blocking_reasons": [],
            },
            "compare_scope": {
                "candidate_readout_path": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json",
                "baseline_registry_path": "runtime_data/trader_rl_incumbent_registry.json",
                "bootstrap_registry_path": "runtime_data/trader_rl_bootstrap_incumbent_registry.json",
                "traders_compared": ["stable", "trend"],
            },
            "summary": {
                "candidate_trader_count": 2,
                "baseline_available_trader_count": 2,
                "baseline_missing_trader_count": 0,
                "candidate_better_count": 1,
                "candidate_worse_count": 0,
                "candidate_mixed_count": 1,
                "all_baseline_available": True,
            },
            "compare_rows": [
                {
                    "trader_type": "stable",
                    "baseline_available": True,
                    "baseline_source": "runtime_data/trader_rl_incumbent_registry.json",
                    "candidate_metrics": {
                        "profitability_after_fee": 0.018,
                        "risk_adjusted_return_mean": 0.72,
                        "max_drawdown_mean": -0.10,
                        "win_rate_mean": 0.60,
                        "turnover_cost_ratio": 0.0042,
                    },
                    "baseline_metrics": {
                        "profitability_after_fee": 0.010,
                        "risk_adjusted_return_mean": 0.68,
                        "max_drawdown_mean": -0.12,
                        "win_rate_mean": 0.55,
                        "turnover_cost_ratio": 0.0050,
                    },
                    "delta_metrics": {
                        "profitability_after_fee": 0.008,
                        "risk_adjusted_return_mean": 0.04,
                        "max_drawdown_mean": 0.02,
                        "win_rate_mean": 0.05,
                        "turnover_cost_ratio": -0.0008,
                    },
                    "verdict": "candidate_better",
                    "summary_line": "candidate 在多数指标上优于基线",
                }
            ],
            "next_actions": ["先人工看 compare_rows，再判断是否推进正式链。"],
        },
    )
    _write_json(
        tmp_path
        / "runtime_data"
        / "research"
        / "distribution_d_track"
        / "distribution_d_track_formal_pre_review_last.json",
        {
            "status": "ready",
            "review_summary": {
                "review_status": "ready_for_manual_formal_explanation_review",
                "ready_for_manual_formal_review": True,
                "manual_signoff_required": True,
                "recommended_usage_boundary": "manual_formal_review_only",
                "summary_line": "D轨已具备进入人工正式复核的只读条件。",
                "blocking_reasons": [],
            },
            "readiness_checks": {
                "long_window_thresholds": {
                    "replayed_window_count": 120,
                    "actionable_window_count": 59,
                },
                "latest_compare_preview": {
                    "held_exit_candidate_count": 3,
                    "held_reduce_candidate_count": 6,
                },
                "medium_hint_read": {
                    "medium_held_reduce_hint_count": 111,
                    "medium_held_observe_only_count": 13,
                    "reduce_hint_dominant": True,
                },
            },
            "next_actions": ["只允许进入人工正式复核，不允许直接接正式 held/exit。"],
        },
    )

    out = build_rl_research_view_model()

    assert out["status"] == "ok"
    assert out["case_meta"]["as_of_date"] == "2026-05-30"
    assert out["stable_env_shadow"]["hint"] == "neutral_or_transition"
    assert out["step_c_next_apply_candidate"]["field"] == "effective_scores"
    assert out["rl_input_boundary"]["removed_now"] == ["trader_intended_target_position"]
    assert out["rl_input_boundary"]["retained_now"] == ["held_keep", "held_reduce"]

    whitelist_rows = out["whitelist_rows"]
    assert len(whitelist_rows) == 13
    assert whitelist_rows[0]["来源"] == "review_case_pack"
    assert whitelist_rows[0]["边界"] == "research_only"
    assert whitelist_rows[0]["Owner"] == "zservices/preflight/review_case_pack_service.py"
    assert whitelist_rows[1]["状态"] == "ok"
    assert whitelist_rows[4]["边界"] == "offline_compare"
    assert whitelist_rows[4]["主指标区"] == "是"
    assert whitelist_rows[5]["来源"] == "distribution Phase 5 gate review"
    assert whitelist_rows[5]["Owner"] == "zservices/preflight/distribution_phase5_gate_review_service.py"
    assert whitelist_rows[6]["来源"] == "distribution T-track formal pre-review"
    assert whitelist_rows[6]["边界"] == "research_only/pre_review"
    assert whitelist_rows[7]["来源"] == "distribution R-track isolated ablation pre-review"
    assert whitelist_rows[7]["边界"] == "research_only/pre_review"
    assert whitelist_rows[8]["来源"] == "distribution R-track no-write ablation readout"
    assert whitelist_rows[8]["边界"] == "research_only/no_write_ablation"
    assert whitelist_rows[9]["来源"] == "distribution R-track isolated training spec review"
    assert whitelist_rows[9]["边界"] == "research_only/spec_review"
    assert whitelist_rows[10]["来源"] == "distribution R-track isolated training result readout"
    assert whitelist_rows[10]["边界"] == "research_only/isolated_training_result_readout"
    assert whitelist_rows[11]["来源"] == "distribution R-track baseline compare readout"
    assert whitelist_rows[11]["边界"] == "research_only/baseline_compare"
    assert whitelist_rows[12]["来源"] == "distribution D-track formal pre-review"
    assert whitelist_rows[12]["边界"] == "research_only/pre_review"

    review_rows = out["step_c_review_rows"]
    assert [row["字段"] for row in review_rows] == [
        "selection_scores_raw",
        "effective_scores",
        "ranked_symbols",
    ]
    assert review_rows[0]["ready_for_formal_deletion"] == "是"
    assert review_rows[1]["局部shadow摘要"] == "effective_scores replacement shadow 已跑完"

    formal_only_rows = out["formal_only_rows"]
    assert [row["source"] for row in formal_only_rows] == [
        "runtime_data/trading_plan_offline_eval_last.json",
        "runtime_data/promotion_evidence_last.json",
        "reports/trader_plans/YYYY-MM-DD/trading_plan_default.json",
    ]

    offline_compare_cards = out["offline_compare_cards"]
    assert len(offline_compare_cards) == 1
    assert offline_compare_cards[0]["scope"] == "same_direction_assist_apply_candidate"
    assert offline_compare_cards[0]["formal_apply_candidate_allowed"] is True
    assert offline_compare_cards[0]["allowed_consumers"] == "review_case_pack、cloud_review"
    assert offline_compare_cards[0]["forbidden_consumers"] == "formal_holding_decision_override、rl_training_label"

    phase5_cards = out["distribution_phase5_cards"]
    assert len(phase5_cards) == 1
    assert phase5_cards[0]["positive_tracks"] == "s_track、r_track"
    assert phase5_cards[0]["insufficient_tracks"] == "t_track、d_track"
    assert phase5_cards[0]["blocker_tracks"] == "d_track"
    assert phase5_cards[0]["caution_tracks"] == "t_track、s_track"
    assert phase5_cards[0]["ready_for_manual_review_tracks"] == "r_track"
    assert phase5_cards[0]["formal_promotion_allowed"] is False
    assert phase5_cards[0]["decision_hint"] == "still_research_only_blockers_present"
    assert phase5_cards[0]["track_cards"][0]["track_id"] == "t_track"
    assert phase5_cards[0]["track_cards"][1]["promotion_view"] == "positive_research_signal_but_sample_thin"

    pre_review_cards = out["distribution_t_track_pre_review_cards"]
    assert len(pre_review_cards) == 1
    assert pre_review_cards[0]["review_status"] == "ready_for_manual_formal_candidate_review"
    assert pre_review_cards[0]["recommended_usage_boundary"] == "formal_candidate"
    assert pre_review_cards[0]["formal_candidate_ready"] is True
    assert pre_review_cards[0]["candidate_preview_default_boundary"] == "是"
    assert pre_review_cards[0]["candidate_preview_fact_path"] == "runtime_data/distribution_risk_fact_history/2026-05-29__demo.json"
    assert pre_review_cards[0]["formal_active_scheduler_status"] == "wired_scheduler_only_formal_active"
    assert "scheduler-only formal_active 入口" in pre_review_cards[0]["formal_active_scheduler_human_read"]
    assert pre_review_cards[0]["candidate_preview_fact_snapshot_path"].endswith(
        "distribution_plan_adjustment_input_snapshots/distribution_risk_fact/2026-05-30__demo.json"
    )

    r_pre_review_cards = out["distribution_r_track_pre_review_cards"]
    assert len(r_pre_review_cards) == 1
    assert r_pre_review_cards[0]["review_status"] == "ready_for_isolated_ablation_design"
    assert r_pre_review_cards[0]["recommended_feature_pack"] == "distribution_risk_score、confidence_score"
    assert r_pre_review_cards[0]["deferred_features"] == "dragon_tiger_sell_pressure_score"
    r_no_write_cards = out["distribution_r_track_no_write_ablation_cards"]
    assert len(r_no_write_cards) == 1
    assert r_no_write_cards[0]["verdict_status"] == "worth_isolated_training_experiment"
    assert r_no_write_cards[0]["worth_isolated_training_experiment"] is True
    assert r_no_write_cards[0]["readout_is_formal_ablation_result"] is False
    assert r_no_write_cards[0]["training_started"] is False
    assert r_no_write_cards[0]["runtime_profile_registered"] is False
    r_spec_cards = out["distribution_r_track_isolated_training_spec_cards"]
    assert len(r_spec_cards) == 1
    assert r_spec_cards[0]["status"] == "isolated_training_spec_ready"
    assert r_spec_cards[0]["preflight_status"] == "design_ready_pending_candidate_runtime"
    assert r_spec_cards[0]["ready_for_isolated_training_spec"] is True
    assert r_spec_cards[0]["ready_for_training_run"] is False
    assert r_spec_cards[0]["first_pass_traders"] == "stable、trend"
    assert r_spec_cards[0]["expansion_traders"] == "opportunistic、explorer"
    assert r_spec_cards[0]["candidate_implementation_ready"] is False
    r_result_cards = out["distribution_r_track_isolated_training_result_cards"]
    assert len(r_result_cards) == 1
    assert r_result_cards[0]["status"] == "ready_for_manual_result_review"
    assert r_result_cards[0]["ready_for_manual_result_review"] is True
    assert r_result_cards[0]["ready_for_expansion_discussion"] is False
    assert r_result_cards[0]["formal_use_allowed"] is False
    assert r_result_cards[0]["requested_traders"] == "stable、trend"
    assert r_result_cards[0]["minimum_pass_traders"] == "stable"
    assert r_result_cards[0]["must_not_read_as"] == "formal_rl_promotion_decision、formal_rl_cutover"
    trader_rows = r_result_cards[0]["trader_rows"]
    assert len(trader_rows) == 2
    assert trader_rows[0]["trader_type"] == "stable"
    assert trader_rows[0]["quality_gate_passed"] == "是"
    assert trader_rows[0]["profitability_after_fee"] == "0.0180"
    assert trader_rows[1]["trader_type"] == "trend"
    assert trader_rows[1]["compare_quality_gate_passed"] == "否"
    assert trader_rows[1]["minimum_pass_conditions_met"] == "否"
    r_compare_cards = out["distribution_r_track_baseline_compare_cards"]
    assert len(r_compare_cards) == 1
    assert r_compare_cards[0]["status"] == "ready_for_manual_baseline_compare_review"
    assert r_compare_cards[0]["ready_for_manual_review"] is True
    assert r_compare_cards[0]["candidate_better_count"] == "1"
    assert r_compare_cards[0]["baseline_available_trader_count"] == "2"
    assert r_compare_cards[0]["all_baseline_available"] == "是"
    compare_rows = r_compare_cards[0]["compare_rows"]
    assert len(compare_rows) == 1
    assert compare_rows[0]["trader_type"] == "stable"
    assert compare_rows[0]["verdict"] == "candidate_better"
    assert compare_rows[0]["delta_profitability_after_fee"] == "0.0080"
    d_pre_review_cards = out["distribution_d_track_formal_pre_review_cards"]
    assert len(d_pre_review_cards) == 1
    assert d_pre_review_cards[0]["review_status"] == "ready_for_manual_formal_explanation_review"
    assert d_pre_review_cards[0]["ready_for_manual_formal_review"] is True
    assert d_pre_review_cards[0]["manual_signoff_required"] is True
    assert d_pre_review_cards[0]["recommended_usage_boundary"] == "manual_formal_review_only"

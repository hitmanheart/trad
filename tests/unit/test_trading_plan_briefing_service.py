"""
文件路径：tests/unit/test_trading_plan_briefing_service.py
文件名：test_trading_plan_briefing_service.py
文件职责：验证每日简报只读复用正式计划/选股快照，且不会把 signals 误当 orders。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.preflight.distribution_t_track_plan_adjustment_service import (
    generate_distribution_t_track_plan_adjustment,
)
from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_distribution_adjustment_calendar(repo_root: Path) -> None:
    path = repo_root / "trad_data" / "unified" / "trading_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cal_date,is_open\n20260529,1\n20260530,1\n", encoding="utf-8")


def _write_distribution_adjustment_dragon_tiger(repo_root: Path) -> None:
    path = repo_root / "trad_data" / "unified" / "raw" / "dragon_tiger" / "20260529_dragon_tiger.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        (
            "trade_date,ts_code,name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,"
            "net_amount,net_rate,amount_rate,float_values,reason\n"
            "2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n"
        ),
        encoding="utf-8",
    )


def _write_distribution_adjustment_fact(runtime_root: Path) -> None:
    _write_json(
        runtime_root / "distribution_risk_fact_last.json",
        {
            "status": "ready",
            "fact_map": {
                "688347.SH": {
                    "schema_version": "distribution_risk_fact_v1",
                    "as_of_date": "2026-05-29",
                    "ts_code": "688347.SH",
                    "risk_score": 78.0,
                    "risk_level": "high",
                    "confidence_score": 0.8,
                    "confidence_level": "high",
                    "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                    "usage_boundary": "research_only",
                },
                "002407.SZ": {
                    "schema_version": "distribution_risk_fact_v1",
                    "as_of_date": "2026-05-29",
                    "ts_code": "002407.SZ",
                    "risk_score": 92.0,
                    "risk_level": "critical",
                    "confidence_score": 0.9,
                    "confidence_level": "high",
                    "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                    "usage_boundary": "research_only",
                },
            },
        },
    )


def _write_distribution_adjustment_default_plan(plan_dir: Path) -> None:
    _write_json(
        plan_dir / "trading_plan_default.json",
        {
            "plan_metadata": {
                "as_of_date": "2026-05-30",
                "trader_type": "default",
                "generated_at": "2026-05-29T17:30:00+08:00",
                "generator_id": "demo:baseline",
                "plan_type": "official",
            },
            "trading_plan": {
                "orders": [
                    {
                        "symbol": "002407.SZ",
                        "action": "buy",
                        "action_type": "buy",
                        "quantity": 100,
                        "price": 20.0,
                        "value": 2000.0,
                    },
                    {
                        "symbol": "300001.SZ",
                        "action": "buy",
                        "action_type": "buy",
                        "quantity": 100,
                        "price": 10.0,
                        "value": 1000.0,
                    },
                ],
                "status": "success",
                "total_value": 3000.0,
            },
            "signals": [
                {
                    "symbol": "688347.SH",
                    "target_position": 0.5,
                    "current_position": 0.5,
                    "delta_target_position": 0.0,
                    "has_position": True,
                    "current_symbol_position": {"shares_total": 100.0, "has_position": True},
                },
                {
                    "symbol": "002407.SZ",
                    "target_position": 0.3,
                    "current_position": 0.0,
                    "delta_target_position": 0.3,
                    "has_position": False,
                },
                {
                    "symbol": "300001.SZ",
                    "target_position": 0.2,
                    "current_position": 0.0,
                    "delta_target_position": 0.2,
                    "has_position": False,
                },
            ],
            "diagnostics": {},
        },
    )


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


def test_trading_plan_briefing_report_uses_orders_and_selection_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.2}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            },
            "signals": [{"symbol": "999999.SH"}],
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "market_env_trader_suggestion": {"suggestions": {"stable": {"bias": "up"}, "trend": {"bias": "up"}}},
                "team_seat_budget": {
                    "seats": {
                        "stable": {"nav_target_ratio": 0.4, "max_gross_exposure": 0.6, "max_new_risk_this_cycle": 0.1},
                        "trend": {"nav_target_ratio": 0.3, "max_gross_exposure": 0.5, "max_new_risk_this_cycle": 0.1},
                    }
                },
                "team_gate": {
                    "facts_only": True,
                    "scope": "default_team_only",
                    "weights_by_trader": {"stable": 0.55, "trend": 0.45},
                    "weights_source_mode": "offline_eval_applied_market_env_policy",
                    "market_env_bias": {"mode": "shadow", "status": "ok", "reason": "policy_has_effect_under_gates"},
                },
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json",
        {
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["600001.SH", "600002.SH"]},
                "trend": {"selected_symbols": ["600001.SH", "600003.SH"]},
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "similar_days": [
                {
                    "trade_date": "2026-02-25",
                    "probability_market_top1": "trend_up",
                    "probability_market_top1_probability": 0.7,
                }
            ],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_breadth_daily_last.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "source_trade_date": as_of,
            "breadth": 0.527,
            "down_breadth": 0.451,
            "net_breadth": 0.076,
            "health_state": "neutral",
            "no_behavior_change": True,
            "market_state_crosscheck": {
                "status": "ready",
                "signal": "YELLOW",
                "risk_note": "two_sources_agree_one_source_diverges",
                "index_direction": "up",
                "sector_direction": "up",
                "stock_direction": "flat",
                "stock_breadth": 0.527,
                "sector_breadth_ratio": 0.606,
                "no_behavior_change": True,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "sector_env_validation_last.json",
        {
            "status": "research_only",
            "resonance_shadow_summary": {
                "status": "ready",
                "latest": {
                    "sector_heat_resonance_score": 0.6,
                },
                "no_behavior_change": True,
                "formal_consumers_changed": False,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "low_conviction_or_no_valid_order",
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "probability_market_top1=trend_up",
                    "source_lane": "real",
                    "hit_count": 2,
                    "last_hit_date": "2026-03-02",
                }
            ],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "position_sizing_posterior_last.json",
        {
            "generated_at": "2026-03-03T01:00:00+00:00",
            "governed": {
                "window_end_latest": as_of,
                "trader_credibility_summary": {
                    "schema_version": "trader_credibility_summary_v0",
                    "status": "ready",
                    "by_trader": {
                        "stable": {
                            "sample_count": 12,
                            "ready_horizons": 1,
                            "credibility_bucket": "credible_positive",
                        }
                    },
                },
                "regime_conditional_credibility": {
                    "status": "ready",
                    "policy": "readonly_reference_only",
                    "by_regime": {"bull": {}},
                },
                "rebalance_evidence_thresholds": {
                    "status": "readonly_diagnostic",
                    "threshold_source": "edge_lcb_positive_v0",
                    "policy": "只读诊断，不直接触发换仓、不替代 reentry/seat_budget/promotion_evidence",
                },
            },
            "diagnostics": {
                "status": "success",
                "reason": "ok",
                "ready_for_governed_enforce": True,
                "windows_used": 12,
                "traders_ready_count": 1,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "trading_plan_offline_eval_last.json",
        {
            "window_end": as_of,
            "results": {
                "stable__20": {
                    "trader_type": "stable",
                    "horizon": 20,
                    "candidate": {"metrics": {"success": True, "total_return": 0.08}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                }
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_trader_weight_policy_last.json",
        {
            "generated_at": "2026-03-03T01:05:00+00:00",
            "status": "ok",
            "window_end_latest": as_of,
            "inputs": {"trader_types": ["stable", "trend", "opportunistic", "explorer"]},
            "market_env_latest": {
                "environment": "trend_down",
                "risk_level": "medium",
                "model_version": "market_env_demo_v5",
            },
            "policy": {
                "by_environment": {
                    "trend_down": {"multipliers": {"stable": 1.1, "trend": 0.9}},
                    "trend_up": {"multipliers": {"stable": 0.9, "trend": 1.1}},
                }
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "team_seat_budget_last.json",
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
        tmp_path / "runtime_data" / "test" / "promotion_evidence_last.json",
        {
            "recommendation": {"decision": "continue_observe", "reason": "baseline_watch", "blockers": []},
            "profitability_gate": {"status": "pass"},
            "execution_sanity": {"status": "pass"},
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
                    "summary_line": "先修=trend；次修=stable；观察=opportunistic/explorer",
                    "priority_rule": "demo_rule",
                    "priority_rows": [
                        {
                            "trader_type": "trend",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.03,
                            "reason": "同时出现在 20d/60d promotion tail",
                            "next_focus": "优先做 trend 个性化修复",
                        },
                        {
                            "trader_type": "stable",
                            "priority_tier": "medium",
                            "blocking_horizons": ["20d"],
                            "weighted_top10_avg_return": 0.01,
                            "reason": "出现在 20d promotion tail",
                            "next_focus": "继续观察",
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
    _write_json(
        tmp_path / "runtime_data" / "test" / "tmp" / "style_fit_shadow_report_last.json",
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
        tmp_path / "runtime_data" / "test" / "tmp" / "structure_intent_report_last.json",
        {
            "status": "ready",
            "mode": "phase1b_scores",
            "research_only": True,
            "formal_use_allowed": False,
            "coverage_ratio": 0.75,
            "quality_status": "degraded",
            "missing_required_features": ["stock_behavior_missing_for_trade_date"],
            "producer_task_type": "structure_intent_report_refresh",
            "producer_trace_id": "trace-structure-1",
            "artifacts": {
                "report_last": "runtime_data/tmp/structure_intent_report_last.json",
                "manifest_last": "runtime_data/tmp/structure_intent_manifest_last.json",
            },
            "results": {
                "window_count_requested": 8,
                "window_count_ready": 6,
                "score_acceptance_read": {
                    "status": "passed",
                    "phase1c_allowed": True,
                    "score_rows": {
                        "pullback_quality": {
                            "high_bucket_sample_count": 22,
                            "very_low_bucket_sample_count": 18,
                            "mean_return_spread_5d_pct": 3.2,
                            "path_stat_confidence": 0.88,
                            "path_stat_confidence_bucket": "high",
                        },
                        "startup_strength": {
                            "high_bucket_sample_count": 20,
                            "very_low_bucket_sample_count": 16,
                            "mean_return_spread_5d_pct": 2.1,
                            "path_stat_confidence": 0.62,
                            "path_stat_confidence_bucket": "medium",
                        },
                        "distribution_risk_score": {
                            "high_bucket_sample_count": 19,
                            "very_low_bucket_sample_count": 21,
                            "mean_return_spread_5d_pct": -2.4,
                            "path_stat_confidence": 0.73,
                            "path_stat_confidence_bucket": "medium",
                        },
                        "breakdown_risk_score": {
                            "high_bucket_sample_count": 17,
                            "very_low_bucket_sample_count": 20,
                            "mean_return_spread_5d_pct": -1.8,
                            "path_stat_confidence": 0.31,
                            "path_stat_confidence_bucket": "low",
                        },
                    },
                },
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "tmp" / "theme_structure_research_readout_last.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "research_only": True,
            "formal_use_allowed": False,
            "member_window_segment": "safe",
            "member_snapshot_anchor_date": "2026-03-01",
            "member_lookahead_risk": "low",
            "theme_structure_status": "localized_resilience",
            "theme_structure_reason": "全市场偏弱，但少数主题仍有价格和资金承接。",
            "theme_structure_confidence": "medium",
            "theme_structure_brief_preview": {
                "schema_version": "theme_structure_brief_preview_v1",
                "status": "ready",
                "as_of_date": as_of,
                "theme_structure_status": "localized_resilience",
                "theme_structure_reason": "全市场偏弱，但少数主题仍有价格和资金承接。",
                "theme_structure_confidence": "medium",
                "themes": [
                    {
                        "theme_type": "concept",
                        "theme_name": "黄金概念",
                        "daily_pct_change": 1.56,
                        "net_amount": 64.0,
                        "theme_read": "flow_supported_rebound",
                        "confidence": "medium",
                    }
                ],
                "confidence": "medium",
                "evidence": {"market_breadth": 0.527, "sector_heat_resonance_score": 0.6},
                "risk_flags": ["not_diffusion_confirmed"],
                "input_data_freshness": {"market_breadth_as_of_date": as_of},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "stock_selection_quality_last.json",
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
        tmp_path / "runtime_data" / "test" / "tmp" / "held_action_score_report_last.json",
        {
            "as_of_date": as_of,
            "status": "ok",
            "evidence_mode": "supervised_shadow",
            "formal_use_allowed": False,
            "summary": {"held_action_count": 8},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "tmp" / "held_action_formal_candidate_evidence_last.json",
        {
            "as_of_date": as_of,
            "status": "ok",
            "evidence_mode": "formal_candidate",
            "formal_use_allowed": False,
            "same_direction_assist_stage": "h1_formal_candidate",
            "summary": {"headline": "stable 已具备 H2 候选，trend 继续观察"},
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
                    "held_action_count": 8,
                    "same_direction_count": 5,
                    "formal_candidate_allowed_count": 4,
                    "same_direction_rate": 0.625,
                    "formal_candidate_allowed_rate": 0.5,
                },
                "trend": {
                    "same_direction_assist_stage": "h1_formal_candidate",
                    "h2_candidate": False,
                    "formal_disabled_with_reason": "insufficient_samples",
                    "model_readiness": "insufficient_samples",
                    "held_action_count": 1,
                    "same_direction_count": 0,
                    "formal_candidate_allowed_count": 0,
                    "same_direction_rate": 0.0,
                    "formal_candidate_allowed_rate": 0.0,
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
        tmp_path / "runtime_data" / "test" / "tmp" / "held_action_same_direction_assist_apply_candidate_compare_last.json",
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
        tmp_path / "runtime_data" / "test" / "tmp" / "held_action_h3_independent_override_readiness_last.json",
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
                    "sample_count": 8,
                    "feature_count": 2,
                    "readiness_block_reasons": ["h3_compare_not_ready"],
                }
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "tmp" / "held_quality_for_team_gate_shadow_last.json",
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
            "by_trader": {"stable": {"held_action_count": 8, "same_direction_count": 5, "conflict_count": 3}},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "tmp" / "rl_step_c_selection_scores_raw_system_review_last.json",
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
        tmp_path / "runtime_data" / "test" / "tmp" / "rl_step_c_effective_scores_system_review_last.json",
        _effective_scores_bounded_transfer_review_payload(),
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "tmp" / "rl_step_c_ranked_symbols_system_review_last.json",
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
    _write_json(
        tmp_path / "runtime_data" / "test" / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json",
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
        tmp_path / "runtime_data" / "test" / "research" / "distribution_d_track" / "distribution_d_track_formal_pre_review_last.json",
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

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=True)

    assert out["status"] == "ok"
    assert out["orders_summary"]["order_count"] == 1
    assert out["orders_summary"]["symbols_preview"] == ["600001.SH"]
    assert out["governance_applied"]["status"] == "missing"
    assert out["top_picks"][0]["symbol"] == "600001.SH"
    assert out["top_picks"][0]["target_position_source"] == "order_target_snapshot"
    assert out["top_picks"][0]["local_intended_target_position_source"] == "order_target_snapshot"
    assert out["top_picks"][0]["local_intended_target_position_before_position_sizing"] == 0.2
    assert "trader_intended_target_position" not in out["top_picks"][0]
    assert out["top_picks"][0]["compat_order_target_snapshot_source"] == "legacy_alias_order_target_snapshot"
    stable_weight_source = out["team_weights"]["stable"]["weight_source_summary"]
    assert stable_weight_source["scope"] == "default_team_only"
    assert stable_weight_source["weights_source_mode"] == "offline_eval_applied_market_env_policy"
    assert stable_weight_source["team_gate_weight"] == 0.55
    assert stable_weight_source["market_env_bias_mode"] == "shadow"
    assert out["active_experience_warnings"][0]["code"] == "low_conviction_or_no_valid_order"
    assert out["active_experience_warnings"][0]["responsibility_layer"] == "upstream_selection"
    assert out["active_experience_warnings"][0]["owner_module"] == "zservices/training/stock_selection_quality_service.py"
    assert out["active_experience_warnings"][0]["evidence_mode"] == "formal_candidate"
    assert out["posterior_evidence"]["trader_credibility_summary"]["by_trader"]["stable"]["credibility_bucket"] == "credible_positive"
    assert out["posterior_evidence"]["regime_conditional_credibility"]["regime_count"] == 1
    assert out["posterior_evidence"]["rebalance_evidence_thresholds"]["threshold_source"] == "edge_lcb_positive_v0"
    market_crosscheck = out["market_breadth_crosscheck"]
    assert market_crosscheck["status"] == "ready"
    assert market_crosscheck["crosscheck_signal"] == "YELLOW"
    assert market_crosscheck["index_direction"] == "up"
    assert market_crosscheck["sector_direction"] == "up"
    assert market_crosscheck["stock_direction"] == "flat"
    assert market_crosscheck["no_behavior_change"] is True
    assert "orders" in market_crosscheck["forbidden_uses"]
    assert str(out["input_sources"]["market_breadth_daily"]).endswith("runtime_data/test/market_breadth_daily_last.json")
    stable_shadow = out["stable_env_shadow_summary"]
    assert stable_shadow["schema_version"] == "stable_env_shadow_summary_v1"
    assert stable_shadow["stable_env_shadow_hint"] == "mixed_or_divergent"
    assert stable_shadow["no_behavior_change"] is True
    assert "orders" in stable_shadow["forbidden_uses"]
    assert "sector_heat_resonance_level_code" not in (stable_shadow.get("sector_resonance") or {})
    assert "sector_heat_trend_phase_code" not in (stable_shadow.get("sector_resonance") or {})
    assert str(out["input_sources"]["sector_env_validation"]).endswith("runtime_data/test/sector_env_validation_last.json")
    structure_intent = out["structure_intent_research_summary"]
    assert structure_intent["status"] == "ready"
    assert structure_intent["mode"] == "phase1b_scores"
    assert structure_intent["research_only"] is True
    assert structure_intent["formal_use_allowed"] is False
    assert structure_intent["phase1c_allowed"] is True
    assert structure_intent["window_count_ready"] == 6
    assert structure_intent["window_count_requested"] == 8
    assert structure_intent["coverage_ratio"] == 0.75
    assert structure_intent["quality_status"] == "degraded"
    assert structure_intent["missing_required_features"] == ["stock_behavior_missing_for_trade_date"]
    assert structure_intent["score_rows"]["pullback_quality"]["high_bucket_sample_count"] == 22
    assert structure_intent["score_rows"]["distribution_risk_score"]["mean_return_spread_5d_pct"] == -2.4
    assert structure_intent["score_rows"]["pullback_quality"]["path_stat_confidence"] == 0.88
    assert structure_intent["score_rows"]["breakdown_risk_score"]["path_stat_confidence_bucket"] == "low"
    assert "orders" in structure_intent["forbidden_uses"]
    assert str(out["input_sources"]["structure_intent_report"]).endswith(
        "runtime_data/tmp/structure_intent_report_last.json"
    )
    theme_structure = out["theme_structure_brief"]
    assert theme_structure["status"] == "ready"
    assert theme_structure["theme_structure_status"] == "localized_resilience"
    assert theme_structure["member_window_segment"] == "safe"
    assert theme_structure["theme_count"] == 1
    assert theme_structure["themes"][0]["theme_name"] == "黄金概念"
    assert "orders" in theme_structure["forbidden_uses"]
    assert str(out["input_sources"]["theme_structure_research_readout"]).endswith(
        "runtime_data/tmp/theme_structure_research_readout_last.json"
    )
    t_track_pre_review = out["distribution_t_track_formal_pre_review"]
    assert t_track_pre_review["review_status"] == "ready_for_manual_formal_candidate_review"
    assert t_track_pre_review["recommended_usage_boundary"] == "formal_candidate"
    assert t_track_pre_review["formal_candidate_ready"] is True
    assert t_track_pre_review["formal_active_ready"] is False
    assert t_track_pre_review["manual_signoff_required"] is True
    assert t_track_pre_review["candidate_preview_status"] == "ready"
    assert t_track_pre_review["active_preview_adjustment_status"] == "baseline_only"
    assert str(out["input_sources"]["distribution_t_track_formal_pre_review"]).endswith(
        "runtime_data/test/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json"
    )
    d_track_pre_review = out["distribution_d_track_formal_pre_review"]
    assert d_track_pre_review["review_status"] == "ready_for_manual_formal_explanation_review"
    assert d_track_pre_review["ready_for_manual_formal_review"] is True
    assert d_track_pre_review["ready_for_formal_execution"] is False
    assert d_track_pre_review["manual_signoff_required"] is True
    assert d_track_pre_review["phase5_promotion_view"] == "positive_research_signal_with_long_window_support"
    assert d_track_pre_review["replayed_window_count"] == 120
    assert d_track_pre_review["actionable_window_count"] == 59
    assert d_track_pre_review["medium_reduce_hint_dominant"] is True
    assert str(out["input_sources"]["distribution_d_track_formal_pre_review"]).endswith(
        "runtime_data/test/research/distribution_d_track/distribution_d_track_formal_pre_review_last.json"
    )
    repair_priority = out["upstream_selection_repair_priority_summary"]
    assert repair_priority["status"] == "ready"
    assert repair_priority["priority_rows"][0]["trader_type"] == "trend"
    assert repair_priority["priority_rows"][0]["priority_tier"] == "high"
    layer1 = out["responsibility_layer_1_completion"]
    assert layer1["responsibility_layer"] == "layer_1_selector_upstream_candidate_quality"
    assert layer1["status"] == "complete_readonly_selector_responsibility_strict_money_split"
    assert layer1["selector_responsibility_review_ready"] is True
    assert layer1["formal_selector_model_change_allowed"] is False
    assert layer1["formal_selector_registry_change_allowed"] is False
    assert layer1["formal_selector_money_improvement_confirmed"] is False
    assert layer1["blockers"] == []
    layer1_handoff = out["responsibility_layer_1_capability_handoff"]
    assert layer1_handoff["status"] == "ready_for_selector_repair_plan_readonly"
    assert layer1_handoff["apply_path"] == "bounded_responsibility_transfer"
    assert layer1_handoff["script_added"] is False
    assert layer1_handoff["new_latest_or_history_added"] is False
    assert layer1_handoff["selected_repair_traders"] == ["trend", "stable"]
    assert layer1_handoff["responsibility_scope_validation"]["scope"] == (
        "layer_1_selector_candidate_quality_style_fit_repair_priority"
    )
    assert layer1_handoff["responsibility_scope_validation"]["selected_repair_traders"] == ["trend", "stable"]
    assert layer1_handoff["responsibility_scope_validation"]["priority_handoff_claim"] == (
        "selected_repair_priority_is_covered"
    )
    assert layer1_handoff["responsibility_scope_validation"]["paired_control_evidence_status"] == (
        "selected_pairs_need_review_or_run"
    )
    assert "final_portfolio_return" in layer1_handoff["responsibility_scope_validation"]["out_of_scope_hard_gates"]
    assert layer1_handoff["formal_selector_model_change_allowed"] is False
    assert layer1_handoff["formal_selector_registry_change_allowed"] is False
    assert layer1_handoff["formal_selector_money_claim_allowed"] is False
    strength_review = layer1_handoff["strength_explanation_supplier_review"]
    assert strength_review["status"] == "ready_for_manual_review_not_deletion"
    assert strength_review["replacement_source"] == "effective_scores_rank_based"
    assert strength_review["replacement_policy"] == "rank_based_effective_score_v1"
    assert strength_review["ready_for_formal_deletion"] is False
    assert strength_review["formal_behavior_apply_allowed"] is False
    assert "orders" in strength_review["forbidden_changes"]
    assert "effective_scores_formal_deletion_allowed" in strength_review["does_not_claim"]
    closure_readout = strength_review["manual_review_closure_readout"]
    assert closure_readout["status"] == "pending_manual_review"
    assert closure_readout["ack_state_source"] == "runtime_data/manual_review_ack.json"
    assert closure_readout["acknowledged"] is False
    assert closure_readout["formal_deletion_allowed_after_ack"] is False
    assert closure_readout["formal_behavior_apply_allowed_after_ack"] is False
    assert "delete_effective_scores_runtime_input" in closure_readout["does_not_unlock"]
    assert str(out["input_sources"]["fix_jiaqiang_stage1_rootcause"]).endswith(
        "runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json"
    )
    assert str(out["input_sources"]["stock_selection_quality"]).endswith(
        "runtime_data/stock_selection_quality_last.json"
    )
    held_assist = out["held_action_same_direction_assist"]
    assert held_assist["current_stage"] == "h1_formal_candidate"
    assert held_assist["eligible_traders"] == ["stable"]
    assert held_assist["by_trader"]["stable"]["h2_candidate"] is True
    assert held_assist["by_trader"]["trend"]["formal_disabled_with_reason"] == "insufficient_samples"
    assert held_assist["examples"][0]["score_source_semantics"] == "supervised_shadow_pending_readback_only"
    assert "不表示正式业务降级" in str(held_assist["examples"][0]["score_source_human_read"] or "")
    held_gate = out["held_action_same_direction_assist_gate"]
    assert held_gate["formal_apply_candidate_allowed"] is False
    assert held_gate["status"] == "await_apply_candidate_compare"
    assert held_gate["reason"] == "same_direction_assist_compare_not_passed"
    assert "same_direction_assist_compare_not_run" not in held_gate["system_blockers"]
    assert "same_direction_assist_compare_not_passed" in held_gate["system_blockers"]
    assert held_gate["blocking_attribution"]["scope"] == "readonly_h2_apply_candidate_diagnostics_only"
    assert held_gate["blocking_attribution"]["does_not_block"] == [
        "layer_2_current_phase_readonly_completion",
        "research_positive_record",
        "five_layer_current_phase_readonly_overview",
    ]
    assert held_gate["system_review_gate"]["promotion_evidence_status"] == "ready"
    assert held_gate["system_review_gate"]["profit_path_status"] == "ready"
    compare_summary = out["held_action_same_direction_assist_apply_candidate_compare"]
    assert compare_summary["system_review_status"] == "pending"
    assert compare_summary["blocking_reason"] == "compare_attribution_not_explained"
    assert compare_summary["candidate_compare"]["compare_scope"] == "same_direction_assist_apply_candidate"
    assert compare_summary["soft_gate_readout"]["scope"] == "h2_apply_candidate_profitability_advisory_only"
    assert compare_summary["soft_gate_readout"]["blocks_h2_apply_candidate_by_itself"] is False
    assert compare_summary["soft_gate_readout"]["blocks_layer_2_current_phase_readonly_completion"] is False
    assert "promotion_recommendation_blocked" in compare_summary["soft_gate_readout"]["must_not_read_as"]
    h3_readiness = out["held_action_h3_independent_override_readiness"]
    assert h3_readiness["status"] == "blocked_h3_frozen"
    assert h3_readiness["global_h3_enable_allowed"] is False
    assert h3_readiness["all_trader_enable_policy"] == "all_or_none"
    assert h3_readiness["by_trader"]["stable"]["sample_count"] == 8
    held_quality = out["held_quality_for_team_gate_shadow"]
    assert held_quality["status"] == "shadow_ready"
    assert held_quality["team_gate_formal_weight_allowed"] is False
    assert held_quality["by_trader"]["stable"]["held_action_count"] == 8
    held_apply_request = out["held_action_same_direction_assist_apply_request"]
    assert held_apply_request["request_status"] == "pending"
    assert held_apply_request["formal_apply_candidate_allowed"] is False
    assert held_apply_request["manual_decision_required"] is False
    assert held_apply_request["next_action"] == "wait_for_compare_or_missing_evidence"
    layer2 = out["responsibility_layer_2_completion"]
    assert layer2["responsibility_layer"] == "layer_2_style_fit_held_action_score"
    assert layer2["status"] == "complete_h0_to_h2_readonly_assist_h3_frozen"
    assert layer2["apply_path"] == "bounded_responsibility_transfer"
    assert layer2["h3_independent_override_allowed"] is False
    assert layer2["blockers"] == []
    h3_completion = out["held_action_h3_stage_completion"]
    assert h3_completion["status"] == "complete_readonly_h3_research_scaffold_formal_override_frozen"
    assert h3_completion["apply_path"] == "capital_behavior_change"
    assert h3_completion["global_h3_enable_allowed"] is False
    assert h3_completion["formal_apply_allowed"] is False
    assert h3_completion["team_gate_formal_weight_allowed"] is False
    assert h3_completion["rl_mainline_feedback_allowed"] is False
    assert h3_completion["blockers"] == []
    layer3 = out["responsibility_layer_3_completion"]
    assert layer3["responsibility_layer"] == "layer_3_posterior_position_confidence"
    assert layer3["status"] == "complete_readonly_posterior_confidence_strict_enforce_split"
    assert layer3["posterior_step_c_review_ready"] is True
    assert layer3["formal_position_sizing_enforce_allowed"] is True
    assert layer3["blockers"] == []
    team_gate_context = out["team_gate_context"]
    assert team_gate_context["policy_status"] == "ok"
    assert team_gate_context["seat_budget_status"] == "success"
    layer4 = out["responsibility_layer_4_completion"]
    assert layer4["responsibility_layer"] == "layer_4_team_gate_trader_weight_coordination"
    assert layer4["status"] == "complete_readonly_team_coordination_strict_apply_split"
    assert layer4["team_gate_coordination_review_ready"] is True
    assert layer4["formal_team_weight_change_allowed"] is True
    assert layer4["formal_seat_budget_behavior_change_allowed"] is False
    assert layer4["blockers"] == []
    layer5 = out["responsibility_layer_5_completion"]
    assert layer5["responsibility_layer"] == "layer_5_rl_retained_local_action_and_held_adjustment"
    assert layer5["status"] == "complete_rl_retention_boundary_readonly"
    assert layer5["formal_rl_mainline_change_allowed"] is False
    assert "local_intended_target_position_before_position_sizing" in layer5["retained_responsibilities"]
    assert "final_team_gate_decision" in layer5["forbidden_feedback_to_rl"]
    output_contract = layer5["rl_output_default_responsibility_contract"]
    assert output_contract["status"] == "current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion"
    assert "target_position" in output_contract["stable_signal_outputs_keep_for_now"]
    assert "orders" in output_contract["downstream_owned_outputs_not_rl_default"]
    assert output_contract["output_reduction_allowed"] is False
    assert output_contract["default_responsibility_expansion_allowed"] is False
    assert layer5["blockers"] == []
    overview = out["responsibility_layers_completion_overview"]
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
    readonly_precheck = (
        overview["rl_responsibility_migration_progress_summary"]
        ["rl_mainline_io_deletion_independent_workflow"]
        ["core_rl_retained_output_review"]
        ["learning_intent_behavior_source_contract_review"]
        ["feasibility_pre_review"]
        ["readonly_candidate_sample_precheck"]
    )
    assert "trading_plan_brief_and_review_case_pack" in readonly_precheck["readonly_consumers_attached"]
    assert readonly_precheck["release_allowed_now"] is False
    readonly_closure = readonly_precheck["readonly_consumer_attachment_closure"]
    assert readonly_closure["current_scope_complete"] is True
    assert readonly_closure["successor_released"] is False
    assert readonly_closure["behavior_change_allowed"] is False
    burden_contract = overview["handoff_first_burden_reduction_contract"]
    assert burden_contract["sequence"] == [
        "non_rl_responsibility_handoff_first",
        "then_reduce_rl_input_output_or_default_responsibility",
        "scoped_money_behavior_uses_existing_fail_safe_evidence",
    ]
    assert burden_contract["minimum_landed_reduction"] == (
        "selection_scores_raw_zero_behavior_runtime_input_cleanup_plus_effective_scores_rank_based_strength_wiring"
    )
    assert burden_contract["current_allowed_claim"] == (
        "selection_scores_raw_runtime_input_removed_signal_trace_preserved;effective_scores_rank_based_strength_wiring_landed_not_deletion;learning_intent_successor_behavior_source_released;h3_guarded_all_held_signals_owner_handoff;team_gate_default_weight_shadow_readonly;position_sizing_default_auto_fail_safe"
    )
    assert "money_weakness_blocks_readonly_handoff" in burden_contract["must_not_read_as"]
    overview_output_contract = overview["rl_output_default_responsibility_contract"]
    assert overview_output_contract["current_allowed_reduction"] == (
        "selection_scores_raw_input_cleanup_and_effective_scores_rank_based_strength_wiring"
    )
    assert overview_output_contract["output_reduction_allowed"] is False
    assert "final_decisions_can_feedback_to_rl" in overview_output_contract["must_not_read_as"]
    step_c_matrix = overview["step_c_field_matrix"]
    assert step_c_matrix["new_readboard_added"] is False
    assert step_c_matrix["by_field"]["selection_scores_raw"]["field_status"] == "zero_behavior_cleanup_applied"
    assert step_c_matrix["by_field"]["selection_scores_raw"]["action_allowed"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert step_c_matrix["by_field"]["effective_scores"]["field_status"] == "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    assert step_c_matrix["by_field"]["ranked_symbols"]["field_status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert step_c_matrix["final_status_summary"]["selection_scores_raw"]["final_read"] == (
        "runtime_input_removed_output_trace_preserved"
    )
    assert step_c_matrix["final_status_summary"]["effective_scores"]["final_read"] == (
        "bounded_strength_supplier_formal_wiring_landed_not_deletion"
    )
    assert step_c_matrix["final_status_summary"]["ranked_symbols"]["final_read"] == (
        "explicit_candidate_order_owner_handoff_guarded_not_deletion"
    )
    assert "ranked_symbols_owner_handoff_is_not_field_deletion" in step_c_matrix[
        "misread_guardrails"
    ]
    assert str(out["input_sources"]["held_action_formal_candidate_evidence"]).endswith(
        "runtime_data/tmp/held_action_formal_candidate_evidence_last.json"
    )
    assert str(out["input_sources"]["market_env_trader_weight_policy"]).endswith(
        "runtime_data/market_env_trader_weight_policy_last.json"
    )
    assert str(out["input_sources"]["team_seat_budget"]).endswith(
        "runtime_data/team_seat_budget_last.json"
    )
    assert str(out["input_sources"]["held_action_same_direction_assist_apply_candidate_compare"]).endswith(
        "runtime_data/tmp/held_action_same_direction_assist_apply_candidate_compare_last.json"
    )
    assert str(out["input_sources"]["held_action_h3_independent_override_readiness"]).endswith(
        "runtime_data/tmp/held_action_h3_independent_override_readiness_last.json"
    )
    assert str(out["input_sources"]["held_quality_for_team_gate_shadow"]).endswith(
        "runtime_data/tmp/held_quality_for_team_gate_shadow_last.json"
    )
    step_c_review = out["rl_step_c_selection_scores_raw_system_review"]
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
    step_c_next = out["rl_step_c_next_apply_candidate"]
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
    assert step_c_next["same_window_evidence_preparation"]["system_gate_snapshot"]["formal_mainline_change_allowed"] is False
    assert step_c_next["same_window_evidence_preparation"]["system_gate_snapshot"]["rl_closure_readiness_status"] == ""
    assert str(out["input_sources"]["rl_step_c_selection_scores_raw_system_review"]).endswith(
        "runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json"
    )
    effective_review = out["rl_step_c_effective_scores_system_review"]
    assert effective_review["field"] == "effective_scores"
    assert effective_review["system_review_status"] == "blocked"
    assert effective_review["apply_path"] == "bounded_responsibility_transfer"
    assert effective_review["apply_path_status"] == "ready_for_bounded_transfer_review"
    assert effective_review["bounded_transfer_review"]["replacement_policy"] == "rank_based_effective_score_v1"
    assert effective_review["bounded_transfer_review"]["formal_deletion_allowed"] is False
    assert effective_review["bounded_transfer_review"]["behavior_delta_scope"]["allowed_changes"] == [
        "confidence",
        "raw_strength",
        "effective_selection_score",
    ]
    assert "orders" in effective_review["bounded_transfer_review"]["behavior_delta_scope"]["forbidden_changes"]
    nested_effective_review = out["rl_step_c_system_reviews"]["effective_scores"]
    assert nested_effective_review["blocking_reason"] == "formal_behavior_blocked_but_bounded_transfer_review_allowed"
    assert nested_effective_review["bounded_transfer_review"]["rollback_plan"] == (
        "restore_effective_scores_runtime_input_keep_rank_based_shadow_audit_only"
    )
    assert str(out["input_sources"]["rl_step_c_effective_scores_system_review"]).endswith(
        "runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json"
    )
    ranked_review = out["rl_step_c_system_reviews"]["ranked_symbols"]
    assert ranked_review["field"] == "ranked_symbols"
    assert ranked_review["system_review_status"] == "blocked"
    assert ranked_review["soft_warnings"] == ["ranked_symbols_is_heavier_than_selection_scores_raw"]
    assert ranked_review["ranked_symbols_blocking_review"]["status"] == (
        "formal_owner_handoff_applied_keep_field_for_trace"
    )
    assert ranked_review["ranked_symbols_blocking_review"]["deletion_allowed"] is False
    assert "effective_scores_bounded_transfer_review_closed_not_deletion" in ranked_review[
        "ranked_symbols_blocking_review"
    ]["required_preconditions_before_next_review"]
    assert ranked_review["ranked_symbols_blocking_review"]["precondition_contracts"][
        "effective_scores_review_closure"
    ]["deletion_allowed_after_closure"] is False
    assert ranked_review["ranked_symbols_blocking_review"]["readonly_evidence_completeness_review"][
        "status"
    ] == "complete_readonly_blocking_evidence"
    assert ranked_review["ranked_symbols_blocking_review"]["readonly_evidence_completeness_review"][
        "bounded_transfer_review_allowed_after_evidence_complete"
    ] is True
    assert ranked_review["ranked_symbols_blocking_review"]["final_safety_contract"][
        "evidence_complete_does_not_unlock_deletion"
    ] is True
    assert "attempt_to_delete_ranked_symbols_runtime_input" in ranked_review[
        "ranked_symbols_blocking_review"
    ]["final_safety_contract"]["stop_conditions"]
    assert "delete_ranked_symbols_runtime_input" in ranked_review["ranked_symbols_blocking_review"]["forbidden_actions"]
    ranked_top_level_review = out["rl_step_c_ranked_symbols_system_review"]
    assert ranked_top_level_review["field"] == "ranked_symbols"
    assert ranked_top_level_review["system_review_status"] == "blocked"
    assert ranked_top_level_review["ranked_symbols_blocking_review"]["bounded_transfer_review_allowed"] is True
    assert str(out["input_sources"]["rl_step_c_ranked_symbols_system_review"]).endswith(
        "runtime_data/tmp/rl_step_c_ranked_symbols_system_review_last.json"
    )
    assert (tmp_path / "runtime_data" / "test" / "trading_plan_brief_last.json").exists()
    assert not (tmp_path / "runtime_data" / "trading_plan_brief_last.json").exists()


def test_trading_plan_briefing_prefers_matching_history_artifacts_for_as_of_date(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "total_value": 0, "status": "ok", "reason": "ready"},
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "market_env_trader_suggestion": {"suggestions": {}},
                "team_seat_budget": {"seats": {}},
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-03-05",
            "similar_days": [{"trade_date": "2026-03-04", "probability_market_top1": "wrong_latest"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_history" / f"{as_of}__000001.SH__demo.json",
        {
            "status": "ok",
            "as_of_date": as_of,
            "similar_days": [{"trade_date": "2026-02-25", "probability_market_top1": "history_match"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_breadth_daily_last.json",
        {
            "status": "ready",
            "as_of_date": "2026-03-05",
            "market_state_crosscheck": {"signal": "wrong_latest"},
            "no_behavior_change": True,
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_breadth_daily_history" / f"{as_of}_demo_market_breadth_daily.json",
        {
            "status": "ready",
            "as_of_date": as_of,
            "source_trade_date": as_of,
            "breadth": 0.41,
            "health_state": "weak",
            "no_behavior_change": True,
            "market_state_crosscheck": {
                "status": "ready",
                "signal": "RED",
                "risk_note": "index_up_but_sector_and_stock_down",
                "index_direction": "up",
                "sector_direction": "down",
                "stock_direction": "down",
                "no_behavior_change": True,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "sector_env_validation_history" / f"{as_of}_demo_sector_env_validation.json",
        {
            "status": "research_only",
            "resonance_shadow_summary": {
                "status": "ready",
                "latest": {
                    "sector_heat_resonance_score": -0.7,
                },
                "no_behavior_change": True,
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [{"code": "wrong_latest", "summary": "不应读取 latest"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_history" / f"{as_of}__demo.json",
        {
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "history_match",
                    "summary": "应该优先读取同日 history。",
                    "scope": "probability_market_top1=trend_up",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": as_of,
                }
            ],
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    assert out["regime_similarity_hint"]["top_similar_days"][0]["probability_market_top1"] == "history_match"
    assert out["market_breadth_crosscheck"]["crosscheck_signal"] == "RED"
    assert out["market_breadth_crosscheck"]["health_state"] == "weak"
    assert out["stable_env_shadow_summary"]["stable_env_shadow_hint"] == "risk_off_confirmed"
    assert out["active_experience_warnings"][0]["code"] == "history_match"
    assert out["active_experience_warnings"][0]["responsibility_layer"] == "cognitive_review"
    assert "market_env_regime_similarity_history" in str(out["input_sources"]["market_env_regime_similarity"])
    assert "market_breadth_daily_history" in str(out["input_sources"]["market_breadth_daily"])
    assert "review_memory_history" in str(out["input_sources"]["review_memory_last"])
    assert out["structure_intent_research_summary"]["status"] == "missing"
    assert out["theme_structure_brief"]["status"] == "missing"


def test_trading_plan_briefing_falls_back_to_latest_artifacts_when_history_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    _write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "trading_plan": {"orders": [], "total_value": 0, "status": "ok", "reason": "ready"},
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "market_env_trader_suggestion": {"suggestions": {}},
                "team_seat_budget": {"seats": {}},
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "market_env_regime_similarity_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-03-05",
            "similar_days": [{"trade_date": "2026-03-04", "probability_market_top1": "latest_only"}],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "test" / "review" / "review_memory_last.json",
        {
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有同日 history 时应回退到 latest。",
                    "scope": "probability_market_top1=trend_up",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": "2026-03-05",
                }
            ],
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    assert out["regime_similarity_hint"]["top_similar_days"][0]["probability_market_top1"] == "latest_only"
    assert out["active_experience_warnings"][0]["code"] == "latest_only"
    assert out["active_experience_warnings"][0]["evidence_mode"] == "formal_candidate"
    assert str(out["input_sources"]["market_env_regime_similarity"]).endswith("market_env_regime_similarity_last.json")
    assert str(out["input_sources"]["review_memory_last"]).endswith("review_memory_last.json")
    assert out["structure_intent_research_summary"]["status"] == "missing"
    assert out["theme_structure_brief"]["status"] == "missing"


def test_trading_plan_briefing_reads_formal_active_default_after_t_track_adjustment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-05-30"
    plan_root = tmp_path / "reports" / "trader_plans"
    runtime_root = tmp_path / "runtime_data"

    _write_distribution_adjustment_calendar(tmp_path)
    _write_distribution_adjustment_dragon_tiger(tmp_path)
    _write_distribution_adjustment_fact(runtime_root)
    _write_distribution_adjustment_default_plan(plan_root / as_of)

    adjusted = generate_distribution_t_track_plan_adjustment(
        as_of_date=as_of,
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=tmp_path,
        usage_boundary="formal_active",
        write=True,
    )
    assert adjusted["distribution_plan_adjustment"]["adjustment_status"] == "final_applied_formal"

    out = generate_trading_plan_briefing_report(
        as_of_date=as_of,
        write=False,
        plan_root=plan_root,
        output_root=runtime_root / "test",
    )

    assert out["status"] == "ok"
    assert str(out["input_sources"]["formal_team_plan"]).endswith(
        "reports/trader_plans/2026-05-30/trading_plan_default.json"
    )
    assert str(out["input_sources"]["trading_plan_default"]).endswith(
        "reports/trader_plans/2026-05-30/trading_plan_default.json"
    )
    assert out["orders_summary"]["order_count"] == 1
    assert out["orders_summary"]["symbols_preview"] == ["300001.SZ"]

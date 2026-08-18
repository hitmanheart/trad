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
        input_root / "tmp" / "rl_manual_compat_training_last.json",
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
        input_root / "team_seat_budget_last.json",
        {
            "generated_at": "2026-03-28T03:09:00+00:00",
            "apply_mode_effective": "preview",
            "reason": "ok",
            "change_reason_summary": {"frozen_seat_count": 2},
        },
    )

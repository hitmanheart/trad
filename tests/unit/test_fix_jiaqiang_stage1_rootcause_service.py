"""
文件路径：tests/unit/test_fix_jiaqiang_stage1_rootcause_service.py
文件名：test_fix_jiaqiang_stage1_rootcause_service.py
文件职责：
- 回归保护：RL 职责迁移阶段 1 根因复核报告必须保持只读；
- 锁住阶段 2 分流输出、历史落盘与边界引用。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard

from zservices.preflight.fix_jiaqiang_stage1_rootcause_service import (
    generate_fix_jiaqiang_stage1_rootcause_report,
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


def test_generate_fix_jiaqiang_stage1_rootcause_report_prefers_3b_when_candidate_pool_is_weak(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"

    _write_json(
        runtime_root / "stock_selection_quality_last.json",
        {
            "generated_at": "2026-04-16T13:31:15Z",
            "window_end": "2025-12-16",
            "by_trader": {
                "trend": {
                    "rank_ic_by_horizon": {
                        "5d": {"rank_ic_mean": 0.02, "sample_days": 5},
                        "10d": {"rank_ic_mean": 0.04, "sample_days": 5},
                        "20d": {"rank_ic_mean": -0.01, "sample_days": 5},
                        "60d": {"rank_ic_mean": -0.02, "sample_days": 5},
                    },
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.02},
                        "10d": {"avg_return": 0.03},
                        "20d": {"avg_return": -0.01},
                        "60d": {"avg_return": -0.02},
                    },
                    "decile_spread_by_horizon": {"10d": {"spread": 0.01}},
                },
                "stable": {
                    "rank_ic_by_horizon": {
                        "5d": {"rank_ic_mean": 0.01, "sample_days": 5},
                        "10d": {"rank_ic_mean": 0.02, "sample_days": 5},
                        "20d": {"rank_ic_mean": -0.03, "sample_days": 5},
                        "60d": {"rank_ic_mean": -0.04, "sample_days": 5},
                    },
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.01},
                        "10d": {"avg_return": 0.02},
                        "20d": {"avg_return": -0.03},
                        "60d": {"avg_return": -0.04},
                    },
                },
            },
        },
    )
    _write_json(
        runtime_root / "stock_selector_quality_repair_last.json",
        {
            "acceptance_protocol": {
                "version": "selector_money_first_v2",
                "window_weights_by_trader": {
                    "stable": {"5d": 0.05, "10d": 0.15, "20d": 0.40, "60d": 0.40},
                    "trend": {"5d": 0.10, "10d": 0.25, "20d": 0.40, "60d": 0.25},
                    "opportunistic": {"5d": 0.40, "10d": 0.35, "20d": 0.20, "60d": 0.05},
                    "explorer": {"5d": 0.25, "10d": 0.35, "20d": 0.30, "60d": 0.10},
                },
                "core_horizons_by_trader": {
                    "stable": ["20d", "60d"],
                    "trend": ["10d", "20d", "60d"],
                    "opportunistic": ["5d", "10d"],
                    "explorer": ["10d", "20d"],
                },
            },
            "acceptance_summary": {
                "status": "weighted_money_soft_penalty",
                "summary_line": "先看按 trader 风格加权后的 5d/10d/20d/60d 真钱层。",
            },
        },
    )
    _write_json(
        runtime_root / "promotion_evidence_last.json",
        {
            "generated_at": "2026-04-11T20:18:26+00:00",
            "profitability_gate": {
                "status": "fail",
                "reason": "candidate_worse_than_equal_weight: horizons=[20, 60]",
                "by_horizon": {
                    "20": {
                        "tail_diagnostics": {
                            "tail_mean_cand_minus_eq_ret": -0.06,
                            "tail_window_ends": ["2026-04-03", "2026-04-10"],
                            "weakest_traders": [
                                {
                                    "trader_type": "trend",
                                    "mean_cand_minus_eq_ret": -0.08,
                                    "negative_weeks": 2,
                                    "weeks_used": 2,
                                },
                                {
                                    "trader_type": "stable",
                                    "mean_cand_minus_eq_ret": -0.04,
                                    "negative_weeks": 2,
                                    "weeks_used": 2,
                                },
                            ],
                        }
                    },
                    "60": {
                        "tail_diagnostics": {
                            "tail_mean_cand_minus_eq_ret": -0.09,
                            "tail_window_ends": ["2026-04-03", "2026-04-10"],
                            "weakest_traders": [
                                {
                                    "trader_type": "trend",
                                    "mean_cand_minus_eq_ret": -0.12,
                                    "negative_weeks": 2,
                                    "weeks_used": 2,
                                }
                            ],
                        }
                    },
                },
            },
            "recommendation": {"decision": "propose_pause_and_investigate"},
        },
    )
    _write_json(
        runtime_root / "stock_selection_quality_weekly_rollup_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-04-16",
            "summary": {
                "lane_snapshot_counts": {"real_weekly": 2, "replay_weekly": 8},
                "lane_week_counts": {"real_weekly": 2, "replay_weekly": 3},
            },
        },
    )
    _write_json(
        runtime_root / "stock_selection_quality_regime_slice_last.json",
        {
            "status": "ok",
            "as_of_date": "2026-04-16",
            "summary": {"slice_row_count": 2},
            "slice_rows": [
                {
                    "trader_type": "trend",
                    "horizon": "20d",
                    "slice_kind": "market_env_probability_top1",
                    "slice_value": "trend_up",
                    "ic_ir": 0.32,
                },
                {
                    "trader_type": "trend",
                    "horizon": "20d",
                    "slice_kind": "market_env_probability_top1",
                    "slice_value": "trend_down",
                    "ic_ir": -0.11,
                },
            ],
        },
    )
    _write_json(
        runtime_root / "tmp" / "rl_training_homogeneity_last.json",
        {
            "as_of_date": "2026-04-15",
            "summary": {
                "divergence_alert_level": "ok",
                "research_gate_status": "pass",
                "research_gate_summary_line": "行为分化达标",
            },
        },
    )
    _write_json(
        runtime_root / "trading_plan_offline_eval_last.json",
        {"window_end": "2026-04-10", "results": {}},
    )
    _write_json(
        runtime_root / "profit_path_diagnostics_last.json",
        {
            "generated_at": "2026-04-12T09:11:50+00:00",
            "summary": {"headline": "team 已有窗口，但缺少 total_return。"},
            "aggregate": {
                "execution_constraint_loss": {
                    "status": "ready",
                    "loss_signal": "constraints_active",
                    "metric_key": "total_dropped_ranked_symbol_count",
                    "metric_value": 12,
                }
            },
            "results": {
                "loss_layer_summary": {
                    "status": "ready",
                    "aggregate": {
                        "execution_constraint_loss": {
                            "status": "ready",
                            "loss_signal": "constraints_active",
                            "metric_key": "total_dropped_ranked_symbol_count",
                            "metric_value": 12,
                        }
                    },
                },
                "seat_capacity_pressure": {
                    "team_budget_summary": {"reason": "ok"},
                },
                "behavior_quality_watch": {
                    "blockers": ["stale_plan_inputs_detected", "profitability_gate_failed"],
                },
            },
        },
    )
    _write_json(
        runtime_root / "team_seat_budget_last.json",
        {
            "reason": "ok",
            "apply_mode_effective": "preview",
            "evidence_source_summary": {"risk_hard_limits": {"status": "risk_capped"}},
        },
    )
    _write_json(
        runtime_root / "position_sizing_posterior_last.json",
        {
            "diagnostics": {
                "reason": "too_few_windows_per_trader",
                "ready_for_governed_enforce": False,
                "windows_used": 14,
                "traders_ready_count": 4,
            }
        },
    )
    _write_json(
        runtime_root / "position_sizing_mode_policy_last.json",
        {
            "decision": {"mode_selected": "kelly_cap_only"},
            "diagnostics": {"ready_for_governed_enforce": True},
        },
    )
    _write_json(
        runtime_root / "stock_selector_factor_matrix.json",
        {
            "current_production": {
                "version_id": "selector_v1",
                "feature_scope_by_trader": {"trend": "trend_scope_v1"},
            },
            "pending_review_experiments": [{}, {}],
        },
    )
    _write_json(
        reports_root / "2026-04-03" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 1,
                    "avg_pairwise_jaccard": None,
                }
            }
        },
    )
    _write_json(
        reports_root / "2026-04-02" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.26,
                    "consensus_count_stats": {"avg": 1.8},
                    "symbol_count_by_trader": {"stable": 4, "trend": 5, "opportunistic": 3, "explorer": 2},
                }
            }
        },
    )
    _write_json(
        reports_root / "2026-04-01" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.31,
                    "consensus_count_stats": {"avg": 2.1},
                    "symbol_count_by_trader": {"stable": 4, "trend": 4, "opportunistic": 3, "explorer": 3},
                }
            }
        },
    )
    _write_json(
        reports_root / "2026-03-31" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.28,
                    "consensus_count_stats": {"avg": 1.9},
                    "symbol_count_by_trader": {"stable": 3, "trend": 5, "opportunistic": 3, "explorer": 2},
                }
            }
        },
    )

    report = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=runtime_root,
        output_root=runtime_root,
        reports_root=reports_root,
        write=True,
        history_keep=3,
    )

    assert report["facts_only"] is True
    assert report["read_only"] is True
    stage2_split = _json_object(report, "stage2_split")
    assert stage2_split["decision"] == "prefer_3B_supervised"
    quality_section = _json_object(report, "quality_section")
    assert quality_section["profitability_gate_status"] == "fail"
    money_first = _json_object(quality_section, "selector_money_first_v2")
    assert money_first["policy_version"] == "selector_money_first_v2"
    assert _json_object(money_first, "core_horizons_by_trader")["opportunistic"] == ["5d", "10d"]
    assert _json_string_list(money_first, "ranking_by_weighted_top10")[0] == "trend"
    trend_money = next(row for row in _json_rows(money_first, "by_trader") if row["trader_type"] == "trend")
    assert _json_object(trend_money, "window_weights")["10d"] == 0.25
    weighted_top10_avg_return = trend_money["weighted_top10_avg_return"]
    assert isinstance(weighted_top10_avg_return, (int, float))
    assert weighted_top10_avg_return > 0.0
    assert "selector_money_first_v2=" in _json_string_list(stage2_split, "primary_evidence")[0]
    assert quality_section["weekly_rollup_status"] == "ok"
    assert _json_object(quality_section, "weekly_rollup_lane_snapshot_counts")["replay_weekly"] == 8
    assert quality_section["regime_slice_status"] == "ok"
    assert _json_object(_json_object(quality_section, "regime_slice_best_by_trader"), "trend")["best_slice_value"] == "trend_up"
    assert _json_object(_json_object(report, "downstream_section"), "loss_layer_summary")["status"] == "ready"
    boundary_section = _json_object(report, "boundary_section")
    assert _json_object(boundary_section, "profitability_gate_boundary")["status"] == "gate_and_promotion_only"
    assert _json_object(boundary_section, "seat_reentry_boundary")["status"] == "execution_governance_only"
    homogeneity_section = _json_object(report, "homogeneity_section")
    history_summary = _json_object(homogeneity_section, "signal_homogeneity_history_summary")
    assert history_summary["sample_count"] == 4
    assert history_summary["full_trader_sample_count"] == 3
    assert history_summary["status"] == "historical_ready"
    assert history_summary["latest_full_trader_sample_as_of_date"] == "2026-04-02"
    assert history_summary["latest_full_trader_sample_age_days_vs_latest_signal"] == 1
    rl_closure_readiness = _json_object(report, "rl_closure_readiness")
    assert rl_closure_readiness["status"] == "not_ready"
    assert rl_closure_readiness["formal_mainline_change_allowed"] is False
    assert rl_closure_readiness["step_c_review_ready"] is False
    assert _json_object(rl_closure_readiness, "current_evidence")["posterior_step_c_review_ready"] is True
    assert _json_object(quality_section, "upstream_selection_rootcause")["status"] == "ready"
    repair_priority = _json_object(quality_section, "upstream_selection_repair_priority")
    assert repair_priority["status"] == "ready"
    priority_rows = _json_rows(repair_priority, "priority_rows")
    assert priority_rows[0]["trader_type"] == "trend"
    assert priority_rows[0]["priority_tier"] == "high"
    assert priority_rows[0]["blocking_horizons"] == ["20d", "60d"]
    assert priority_rows[1]["trader_type"] == "stable"
    assert priority_rows[1]["priority_tier"] == "medium"
    deferred_candidate_review = _json_object(report, "deferred_candidate_review")
    assert deferred_candidate_review["status"] == "all_deferred"
    assert {row["key"] for row in _json_rows(deferred_candidate_review, "rows")} >= {
        "scarcity_value_score",
        "replacement_advantage_score",
        "bandit_shadow",
        "imitation_learning",
        "execution_intelligence",
    }
    assert _json_object(report, "source_refs")["status_checklist_doc"] == "docs/architecture/FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md"
    last_path = _json_object(report, "artifacts")["last_path"]
    assert isinstance(last_path, str)
    assert last_path.endswith("runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json")
    assert (runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_last.json").exists()
    assert len(list((runtime_root / "review" / "fix_jiaqiang_stage1_rootcause_history").glob("*.json"))) == 1


def test_rootcause_report_reconstructs_latest_full_trader_signal_homogeneity(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    day_dir = reports_root / "2026-04-18"

    _write_json(
        day_dir / "trading_plan_final.json",
        {"diagnostics": {}},
    )
    _write_json(day_dir / "trading_plan_stable.json", {"signals": [{"symbol": "AAA.SZ"}, {"symbol": "BBB.SZ"}]})
    _write_json(day_dir / "trading_plan_trend.json", {"signals": [{"symbol": "BBB.SZ"}, {"symbol": "CCC.SZ"}]})
    _write_json(day_dir / "trading_plan_opportunistic.json", {"signals": [{"symbol": "DDD.SZ"}]})
    _write_json(day_dir / "trading_plan_explorer.json", {"signals": [{"symbol": "AAA.SZ"}, {"symbol": "EEE.SZ"}]})
    _write_json(
        reports_root / "2026-04-01" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.99,
                }
            }
        },
    )

    report = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=runtime_root,
        output_root=runtime_root,
        reports_root=reports_root,
        write=False,
    )

    homogeneity_section = _json_object(report, "homogeneity_section")
    latest_signal_h = _json_object(homogeneity_section, "latest_signal_homogeneity")
    latest_informative_summary = _json_object(homogeneity_section, "latest_informative_signal_homogeneity_summary")
    divergence_facts = _json_object(homogeneity_section, "trader_style_divergence_facts")
    divergence_readiness = _json_object(homogeneity_section, "trader_style_divergence_review_readiness")
    history_summary = _json_object(homogeneity_section, "signal_homogeneity_history_summary")

    assert homogeneity_section["latest_signal_homogeneity_full_trader_ready"] is True
    assert homogeneity_section["latest_signal_homogeneity_informative"] is True
    assert homogeneity_section["latest_signal_homogeneity_symbol_count_total"] == 7
    latest_signal_homogeneity_path = homogeneity_section["latest_signal_homogeneity_path"]
    assert isinstance(latest_signal_homogeneity_path, str)
    assert latest_signal_homogeneity_path.endswith("2026-04-18/trading_plan_final.json")
    assert homogeneity_section["latest_signal_homogeneity_source"] == "reconstructed_from_per_trader_plans"
    assert latest_signal_h["trader_count"] == 4
    assert latest_signal_h["symbol_count_by_trader"] == {
        "explorer": 2,
        "opportunistic": 1,
        "stable": 2,
        "trend": 2,
    }
    stable_source_plan_path = _json_object(latest_signal_h, "source_plan_paths")["stable"]
    assert isinstance(stable_source_plan_path, str)
    assert stable_source_plan_path.endswith("trading_plan_stable.json")
    assert history_summary["sample_count"] == 2
    assert history_summary["full_trader_sample_count"] == 2
    assert history_summary["informative_full_trader_sample_count"] == 1
    assert history_summary["latest_full_trader_sample_as_of_date"] == "2026-04-18"
    assert _json_object(history_summary, "latest_full_trader_sample")["source"] == "reconstructed_from_per_trader_plans"
    assert latest_informative_summary["available"] is True
    assert latest_informative_summary["as_of_date"] == "2026-04-18"
    latest_informative_path = latest_informative_summary["path"]
    assert isinstance(latest_informative_path, str)
    assert latest_informative_path.endswith("2026-04-18/trading_plan_final.json")
    assert latest_informative_summary["source"] == "reconstructed_from_per_trader_plans"
    assert latest_informative_summary["total_symbol_count"] == 7
    assert latest_informative_summary["age_days_vs_latest_signal"] == 0
    assert divergence_facts["official_latest_full_trader_ready"] is True
    assert divergence_facts["official_latest_informative"] is True
    assert divergence_facts["official_latest_symbol_count_total"] == 7
    assert _json_object(divergence_facts, "latest_informative_signal_sample")["as_of_date"] == "2026-04-18"
    assert divergence_facts["review_focus"] == "observe_latest_official_sample"
    assert divergence_readiness["status"] == "ready_on_latest_official_sample"
    assert divergence_readiness["official_latest_informative"] is True
    assert divergence_readiness["latest_informative_sample_total_symbol_count"] == 7
    assert divergence_readiness["blocking_reasons"] == []
    assert "signal_homogeneity_latest_full_trader_sample_ready" in {
        row["id"] for row in _json_rows(report, "confirmed_facts")
    }
    assert "signal_homogeneity_latest_sample_too_thin" not in {
        row["id"] for row in _json_rows(report, "insufficient_evidence")
    }


def test_rootcause_report_reconstructs_latest_full_trader_signal_homogeneity_from_final_only_history(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"
    day_dir = reports_root / "2026-04-18"

    _write_json(
        day_dir / "trading_plan_final.json",
        {"diagnostics": {}},
    )
    _write_json(day_dir / "trading_plan_stable.json", {"signals": [{"symbol": "AAA.SZ"}, {"symbol": "BBB.SZ"}]})
    _write_json(day_dir / "trading_plan_trend.json", {"signals": [{"symbol": "BBB.SZ"}, {"symbol": "CCC.SZ"}]})
    _write_json(day_dir / "trading_plan_opportunistic.json", {"signals": [{"symbol": "DDD.SZ"}]})
    _write_json(day_dir / "trading_plan_explorer.json", {"signals": [{"symbol": "AAA.SZ"}, {"symbol": "EEE.SZ"}]})
    _write_json(
        reports_root / "2026-04-01" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.99,
                }
            }
        },
    )

    report = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=runtime_root,
        output_root=runtime_root,
        reports_root=reports_root,
        write=False,
    )

    homogeneity_section = _json_object(report, "homogeneity_section")
    latest_informative_summary = _json_object(homogeneity_section, "latest_informative_signal_homogeneity_summary")
    history_summary = _json_object(homogeneity_section, "signal_homogeneity_history_summary")

    latest_signal_homogeneity_path = homogeneity_section["latest_signal_homogeneity_path"]
    assert isinstance(latest_signal_homogeneity_path, str)
    assert latest_signal_homogeneity_path.endswith("2026-04-18/trading_plan_final.json")
    assert homogeneity_section["latest_signal_homogeneity_source"] == "reconstructed_from_per_trader_plans"
    assert homogeneity_section["latest_signal_homogeneity_informative"] is True
    assert latest_informative_summary["available"] is True
    assert latest_informative_summary["as_of_date"] == "2026-04-18"
    latest_informative_path = latest_informative_summary["path"]
    assert isinstance(latest_informative_path, str)
    assert latest_informative_path.endswith("2026-04-18/trading_plan_final.json")
    assert latest_informative_summary["source"] == "reconstructed_from_per_trader_plans"
    assert latest_informative_summary["total_symbol_count"] == 7
    assert history_summary["sample_count"] == 2
    assert history_summary["latest_full_trader_sample_as_of_date"] == "2026-04-18"
    latest_full_trader_sample_path = _json_object(history_summary, "latest_full_trader_sample")["path"]
    assert isinstance(latest_full_trader_sample_path, str)
    assert latest_full_trader_sample_path.endswith("2026-04-18/trading_plan_final.json")


def test_rootcause_report_exposes_latest_informative_summary_when_latest_official_has_no_symbols(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"

    latest_day = reports_root / "2026-04-18"
    informative_day = reports_root / "2026-04-17"

    _write_json(latest_day / "trading_plan_final.json", {"diagnostics": {}})
    _write_json(latest_day / "trading_plan_stable.json", {"signals": []})
    _write_json(latest_day / "trading_plan_trend.json", {"signals": []})
    _write_json(latest_day / "trading_plan_opportunistic.json", {"signals": []})
    _write_json(latest_day / "trading_plan_explorer.json", {"signals": []})

    _write_json(informative_day / "trading_plan_final.json", {"diagnostics": {}})
    _write_json(informative_day / "trading_plan_stable.json", {"signals": [{"symbol": "AAA.SZ"}]})
    _write_json(informative_day / "trading_plan_trend.json", {"signals": [{"symbol": "BBB.SZ"}]})
    _write_json(informative_day / "trading_plan_opportunistic.json", {"signals": [{"symbol": "CCC.SZ"}]})
    _write_json(informative_day / "trading_plan_explorer.json", {"signals": [{"symbol": "DDD.SZ"}]})

    report = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=runtime_root,
        output_root=runtime_root,
        reports_root=reports_root,
        write=False,
    )

    homogeneity_section = _json_object(report, "homogeneity_section")
    latest_informative_summary = _json_object(homogeneity_section, "latest_informative_signal_homogeneity_summary")
    divergence_facts = _json_object(homogeneity_section, "trader_style_divergence_facts")
    divergence_readiness = _json_object(homogeneity_section, "trader_style_divergence_review_readiness")
    history_summary = _json_object(homogeneity_section, "signal_homogeneity_history_summary")

    latest_signal_homogeneity_path = homogeneity_section["latest_signal_homogeneity_path"]
    assert isinstance(latest_signal_homogeneity_path, str)
    assert latest_signal_homogeneity_path.endswith("2026-04-18/trading_plan_final.json")
    assert homogeneity_section["latest_signal_homogeneity_informative"] is False
    assert homogeneity_section["latest_signal_homogeneity_symbol_count_total"] == 0
    assert latest_informative_summary["available"] is True
    assert latest_informative_summary["as_of_date"] == "2026-04-17"
    latest_informative_path = latest_informative_summary["path"]
    assert isinstance(latest_informative_path, str)
    assert latest_informative_path.endswith("2026-04-17/trading_plan_final.json")
    assert latest_informative_summary["total_symbol_count"] == 4
    assert latest_informative_summary["age_days_vs_latest_signal"] == 1
    assert divergence_facts["official_latest_full_trader_ready"] is True
    assert divergence_facts["official_latest_informative"] is False
    assert divergence_facts["official_latest_symbol_count_total"] == 0
    assert _json_object(divergence_facts, "latest_informative_signal_sample")["as_of_date"] == "2026-04-17"
    assert divergence_facts["review_focus"] == "wait_next_official_signal"
    assert divergence_readiness["status"] == "blocked_latest_official_sample_without_symbols"
    assert divergence_readiness["official_latest_informative"] is False
    assert divergence_readiness["latest_informative_sample_role"] == "historical_reference_only"
    assert divergence_readiness["latest_informative_sample_as_of_date"] == "2026-04-17"
    assert divergence_readiness["latest_informative_sample_total_symbol_count"] == 4
    assert "official_latest_sample_without_symbols" in set(_json_string_list(divergence_readiness, "blocking_reasons"))
    assert history_summary["latest_informative_full_trader_sample_as_of_date"] == "2026-04-17"
    assert "signal_homogeneity_latest_sample_without_symbols" in {
        row["id"] for row in _json_rows(report, "insufficient_evidence")
    }


def test_rootcause_report_uses_formal_team_plan_diagnostic_labels_when_history_source_is_missing(
    tmp_path: Path,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"

    _write_json(
        reports_root / "2026-04-18" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "symbol_count_by_trader": {
                        "stable": 1,
                        "trend": 1,
                        "opportunistic": 1,
                        "explorer": 1,
                    },
                }
            }
        },
    )

    report = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=runtime_root,
        output_root=runtime_root,
        reports_root=reports_root,
        write=False,
    )

    homogeneity_section = _json_object(report, "homogeneity_section")
    history_summary = _json_object(homogeneity_section, "signal_homogeneity_history_summary")

    assert homogeneity_section["latest_signal_homogeneity_source"] == "formal_team_plan_diagnostics"
    latest_full_trader_sample_path = history_summary["latest_full_trader_sample_path"]
    assert isinstance(latest_full_trader_sample_path, str)
    assert latest_full_trader_sample_path.endswith("2026-04-18/trading_plan_final.json")
    latest_full_trader_sample = _json_object(history_summary, "latest_full_trader_sample")
    assert latest_full_trader_sample["source"] == "formal_team_plan_diagnostics"
    assert latest_full_trader_sample["source_scope"] == "official_team_plan"


def test_rootcause_report_ignores_pre_epoch_formal_history(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    reports_root = tmp_path / "reports" / "trader_plans"

    _write_json(
        runtime_root / "accounting" / "account_epoch.json",
        {
            "schema_version": 1,
            "epoch_id": "trading_reset_20260618_125401",
            "reset_at": "2026-06-18",
            "initial_capital": 200000.0,
        },
    )
    _write_json(
        reports_root / "2026-06-17" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.99,
                    "symbol_count_by_trader": {"stable": 1, "trend": 1, "opportunistic": 1, "explorer": 1},
                }
            }
        },
    )
    _write_json(
        reports_root / "2026-06-18" / "trading_plan_final.json",
        {
            "diagnostics": {
                "signal_homogeneity": {
                    "facts_only": True,
                    "trader_count": 4,
                    "avg_pairwise_jaccard": 0.11,
                    "symbol_count_by_trader": {"stable": 2, "trend": 2, "opportunistic": 1, "explorer": 1},
                }
            }
        },
    )

    report = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=runtime_root,
        output_root=runtime_root,
        reports_root=reports_root,
        write=False,
    )

    history_summary = _json_object(_json_object(report, "homogeneity_section"), "signal_homogeneity_history_summary")
    assert history_summary["sample_count"] == 1
    assert history_summary["latest_full_trader_sample_as_of_date"] == "2026-06-18"

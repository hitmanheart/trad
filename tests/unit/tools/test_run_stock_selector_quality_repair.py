"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair.py
文件名：test_run_stock_selector_quality_repair.py
文件职责：验证选股修复编排入口会复用既有证据链，而不是另起第二套 selector 主链。
"""

from __future__ import annotations

import json
from pathlib import Path


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_run_stock_selector_quality_repair_builds_review_report(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {
            "canonical_horizons_days": [5, 10, 20, 60],
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {
                        "5d": {"sample_days": 12, "rank_ic_mean": -0.01, "ic_ir": -0.1},
                        "10d": {"sample_days": 12, "rank_ic_mean": -0.02, "ic_ir": -0.2},
                        "20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4},
                        "60d": {"sample_days": 12, "rank_ic_mean": -0.03, "ic_ir": -0.3},
                    },
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": -0.01, "avg_max_drawdown": 0.03, "worst_max_drawdown": 0.08},
                        "10d": {"avg_return": -0.015, "avg_max_drawdown": 0.04, "worst_max_drawdown": 0.09},
                        "20d": {"avg_return": -0.02, "avg_max_drawdown": 0.05, "worst_max_drawdown": 0.10},
                        "60d": {"avg_return": -0.03, "avg_max_drawdown": 0.06, "worst_max_drawdown": 0.12},
                    },
                    "decile_spread_by_horizon": {
                        "5d": {"spread": -0.01},
                        "10d": {"spread": -0.02},
                        "20d": {"spread": -0.03},
                        "60d": {"spread": -0.02},
                    },
                },
                "trend": {
                    "rank_ic_by_horizon": {
                        "5d": {"sample_days": 12, "rank_ic_mean": 0.02, "ic_ir": 0.1},
                        "10d": {"sample_days": 12, "rank_ic_mean": 0.03, "ic_ir": 0.15},
                        "20d": {"sample_days": 12, "rank_ic_mean": 0.04, "ic_ir": 0.2},
                        "60d": {"sample_days": 12, "rank_ic_mean": 0.03, "ic_ir": 0.12},
                    },
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.01, "avg_max_drawdown": 0.02, "worst_max_drawdown": 0.04},
                        "10d": {"avg_return": 0.015, "avg_max_drawdown": 0.03, "worst_max_drawdown": 0.05},
                        "20d": {"avg_return": 0.02, "avg_max_drawdown": 0.04, "worst_max_drawdown": 0.06},
                        "60d": {"avg_return": 0.01, "avg_max_drawdown": 0.05, "worst_max_drawdown": 0.07},
                    },
                    "decile_spread_by_horizon": {
                        "5d": {"spread": 0.01},
                        "10d": {"spread": 0.02},
                        "20d": {"spread": 0.03},
                        "60d": {"spread": 0.02},
                    },
                },
            }
        },
    )
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(
        runtime_dir / "stock_selection_factor_governance_last.json",
        {
            "status": "ok",
            "group_rollups": [
                {
                    "group_name": "fundamental_snapshot",
                    "readonly_governance_code": "degrade_watch",
                    "avg_rank_ic_mean": -0.06,
                    "avg_ic_ir": -0.7,
                    "latest_as_of_date": "2026-04-13",
                    "detail_row_count": 3,
                }
            ],
        },
    )
    _write_json(
        runtime_dir / "promotion_evidence_last.json",
        {
            "profitability_gate": {
                "status": "fail",
                "reason": "candidate_worse_than_equal_weight: horizons=[20, 60]",
            }
        },
    )
    _write_json(
        runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "summary_line": "先修=explorer/opportunistic/trend",
                    "priority_rows": [
                        {
                            "trader_type": "explorer",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.06,
                            "reason": "explorer 同时出现在 promotion tail",
                        },
                        {
                            "trader_type": "opportunistic",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.02,
                            "reason": "opportunistic 同时出现在 promotion tail",
                        },
                        {
                            "trader_type": "trend",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": 0.04,
                            "reason": "trend 同时出现在 promotion tail",
                        },
                    ],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selector_factor_matrix.json",
        {
            "current_production": {
                "feature_scope_by_trader": {
                    "stable": "shared_scope_all_traders",
                    "trend": "trend_minus_legacy_noise_keep_core_v1",
                    "opportunistic": "shared_scope_all_traders",
                    "explorer": "shared_scope_all_traders",
                }
            },
            "pending_review_experiments": [
                {
                    "run_id": "selector_quality_repair__pending_explorer",
                    "feature_scope_experiment": "fscope_e",
                    "target_traders": ["explorer"],
                }
            ],
            "experiment_records": [
                {
                    "run_id": "selector_quality_repair__adopted_trend",
                    "feature_scope_experiment": "fscope_t",
                    "target_traders": ["trend"],
                }
            ],
        },
    )

    out = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=True,
    )

    assert out["status"] == "review_required"
    assert out["decision"]["manual_review_required"] is True
    assert out["weak_traders"][0]["trader_type"] == "stable"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "fundamental_snapshot"
    assert out["acceptance_protocol"]["version"] == "selector_money_first_v2"
    assert out["acceptance_summary"]["status"] == "weighted_money_soft_penalty"
    assert "按 trader 风格加权的 5d/10d/20d/60d 真钱层" in out["acceptance_protocol"]["summary_line"]
    assert "轻微偏弱" in out["acceptance_summary"]["summary_line"]
    assert "profitability_gate 不再一票否决" in out["acceptance_protocol"]["priority_order"][2]["note"]
    assert out["acceptance_summary"]["factor_adoption_policy_layer"]["profitability_gate_policy"] == "global_health_hint_not_per_trader_hard_block"
    stable_row = next(item for item in out["acceptance_summary"]["weighted_money_layer"]["by_trader"] if item["trader_type"] == "stable")
    assert stable_row["window_weights"]["20d"] == 0.4
    assert stable_row["pool_health_layer"]["status"] == "soft_penalty"
    final_score_layer = out["acceptance_summary"]["final_score_layer"]
    assert final_score_layer["ranking"] == ["trend", "stable"]
    assert final_score_layer["best_trader"]["trader_type"] == "trend"
    assert final_score_layer["worst_trader"]["trader_type"] == "stable"
    priority_plan = out["priority_repair_plan"]
    assert priority_plan["status"] == "ready"
    rows_by_trader = {str(item["trader_type"]): item for item in priority_plan["recommendations"]}
    assert rows_by_trader["opportunistic"]["recommendation_status"] == "ready_to_run"
    assert rows_by_trader["opportunistic"]["feature_scope_experiment"] == "fscope_o"
    assert rows_by_trader["explorer"]["recommendation_status"] == "old_pending_evidence_insufficient"
    assert rows_by_trader["explorer"]["next_action"] == "mark_old_evidence_insufficient_do_not_rerun_same_scope_without_new_hypothesis"
    assert rows_by_trader["trend"]["recommendation_status"] == "already_active_in_production"
    assert "opportunistic" in priority_plan["focus_order"]
    assert out["inputs"]["paired_control_history_keep_runs"] == 6
    assert (runtime_dir / "stock_selector_quality_repair_last.json").exists()


def test_shared_dataset_cache_root_prefers_env_override(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    override_root = tmp_path / "selector_quality_cache_local"
    monkeypatch.setenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", str(override_root))

    out = repair_tool._paired_control_shared_dataset_cache_root(tmp_path / "runtime_data")

    assert out == override_root


def test_priority_repair_plan_marks_negative_pending_scope_as_do_not_adopt(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    _write_json(
        runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "priority_rows": [
                        {
                            "trader_type": "explorer",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.06,
                            "reason": "explorer 拖累 tail",
                        }
                    ],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "baseline.json",
        {
            "by_trader": {
                "explorer": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.01},
                        "10d": {"avg_return": -0.01},
                        "20d": {"avg_return": -0.02},
                        "60d": {"avg_return": -0.03},
                    }
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "candidate.json",
        {
            "by_trader": {
                "explorer": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": -0.01},
                        "10d": {"avg_return": -0.03},
                        "20d": {"avg_return": -0.04},
                        "60d": {"avg_return": -0.05},
                    }
                }
            }
        },
    )
    matrix = {
        "current_production": {
            "feature_scope_by_trader": {
                "explorer": "shared_scope_all_traders",
            }
        },
        "pending_review_experiments": [
            {
                "run_id": "candidate_run",
                "feature_scope_experiment": "fscope_e",
                "paired_control_run_id": "pair_demo",
                "paired_control_role": "explorer_only_delta",
                "target_traders": ["explorer"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate.json",
            }
        ],
        "experiment_records": [
            {
                "run_id": "baseline_run",
                "paired_control_run_id": "pair_demo",
                "paired_control_role": "baseline_shared",
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/baseline.json",
            },
            {
                "run_id": "candidate_run",
                "feature_scope_experiment": "fscope_e",
                "paired_control_run_id": "pair_demo",
                "paired_control_role": "explorer_only_delta",
                "target_traders": ["explorer"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate.json",
            },
        ],
    }

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-21",
        rootcause_payload=json.loads((runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json").read_text(encoding="utf-8")),
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "explorer"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_run_fallback_label_domain_experiment"
    assert row["suggested_command"] == ""
    assert row["fallback_label_domain_experiment"] == "selector_explorer_repair_confirmation_v1"
    assert row["fallback_label_paired_control_role"] == "explorer_label_only_delta"
    assert (
        "--retrain-trader-label-domain-experiment selector_explorer_repair_confirmation_v1"
        in row["fallback_label_suggested_command"]
    )
    assert row["paired_target_delta_summaries"][0]["delta_weighted_top10_avg_return"] < 0.0
    assert "旧方案为负需新设计=explorer" in plan["summary_line"]
    assert "标签新方案可跑=explorer" in plan["summary_line"]


def test_priority_repair_plan_marks_old_explorer_scope_insufficient_and_observes_weak_label_evidence(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    _write_json(
        runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "priority_rows": [
                        {
                            "trader_type": "explorer",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.06,
                            "reason": "explorer 拖累 tail",
                        }
                    ],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "baseline_label.json",
        {
            "by_trader": {
                "explorer": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": -0.060},
                        "10d": {"avg_return": -0.060},
                        "20d": {"avg_return": -0.060},
                        "60d": {"avg_return": -0.060},
                    }
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "candidate_label.json",
        {
            "by_trader": {
                "explorer": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": -0.059},
                        "10d": {"avg_return": -0.059},
                        "20d": {"avg_return": -0.059},
                        "60d": {"avg_return": -0.059},
                    }
                }
            }
        },
    )
    matrix = {
        "current_production": {
            "feature_scope_by_trader": {
                "explorer": "shared_scope_all_traders",
            }
        },
        "pending_review_experiments": [
            {
                "run_id": "old_fscope_e_without_delta",
                "feature_scope_experiment": "fscope_e",
                "paired_control_run_id": "pair_old_missing",
                "paired_control_role": "explorer_only_delta",
                "target_traders": ["explorer"],
            },
            {
                "run_id": "candidate_label_weak",
                "label_domain_experiment": "selector_explorer_repair_confirmation_v1",
                "trader_label_domain_experiment": "selector_explorer_repair_confirmation_v1",
                "paired_control_run_id": "pair_label_weak",
                "paired_control_role": "explorer_label_only_delta",
                "target_traders": ["explorer"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_label.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "explorer", "weighted_total_score": -0.0169},
                    ]
                },
            },
        ],
        "experiment_records": [
            {
                "run_id": "baseline_label_weak",
                "paired_control_run_id": "pair_label_weak",
                "paired_control_role": "baseline_shared",
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/baseline_label.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "explorer", "weighted_total_score": -0.0165},
                    ]
                },
            },
            {
                "run_id": "candidate_label_weak",
                "label_domain_experiment": "selector_explorer_repair_confirmation_v1",
                "trader_label_domain_experiment": "selector_explorer_repair_confirmation_v1",
                "paired_control_run_id": "pair_label_weak",
                "paired_control_role": "explorer_label_only_delta",
                "target_traders": ["explorer"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_label.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "explorer", "weighted_total_score": -0.0169},
                    ]
                },
            },
        ],
    }

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=json.loads((runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json").read_text(encoding="utf-8")),
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "label_domain_evidence_weak_observe"
    assert row["next_action"] == "observe_weak_label_evidence_or_design_new_hypothesis"
    assert row["old_scope_evidence_status"] == "old_pending_evidence_insufficient"
    assert "old_fscope_e_without_delta" in row["pending_review_run_ids"]
    assert "candidate_label_weak" in row["pending_review_run_ids"]
    assert row["paired_target_delta_summaries"][1]["top10_delta_materiality"] == "noise_band"
    assert "弱证据观察=explorer" in plan["summary_line"]
    assert "旧scope证据不足=explorer" in plan["summary_line"]


def test_priority_repair_plan_suggests_formal_label_for_negative_opportunistic_scope(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    _write_json(
        runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "priority_rows": [
                        {
                            "trader_type": "opportunistic",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.04,
                            "reason": "opportunistic 拖累真钱前排",
                        }
                    ],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "baseline_o.json",
        {
            "by_trader": {
                "opportunistic": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.03},
                        "10d": {"avg_return": 0.01},
                        "20d": {"avg_return": -0.02},
                        "60d": {"avg_return": -0.03},
                    }
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "candidate_o.json",
        {
            "by_trader": {
                "opportunistic": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.00},
                        "10d": {"avg_return": -0.02},
                        "20d": {"avg_return": -0.06},
                        "60d": {"avg_return": -0.08},
                    }
                }
            }
        },
    )
    matrix = {
        "current_production": {
            "feature_scope_by_trader": {
                "opportunistic": "shared_scope_all_traders",
            }
        },
        "pending_review_experiments": [
            {
                "run_id": "candidate_run_o",
                "feature_scope_experiment": "fscope_o",
                "paired_control_run_id": "pair_demo_o",
                "paired_control_role": "opportunistic_only_delta",
                "target_traders": ["opportunistic"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_o.json",
            }
        ],
        "experiment_records": [
            {
                "run_id": "baseline_run_o",
                "paired_control_run_id": "pair_demo_o",
                "paired_control_role": "baseline_shared",
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/baseline_o.json",
            },
            {
                "run_id": "candidate_run_o",
                "feature_scope_experiment": "fscope_o",
                "paired_control_run_id": "pair_demo_o",
                "paired_control_role": "opportunistic_only_delta",
                "target_traders": ["opportunistic"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_o.json",
            },
        ],
    }

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=json.loads((runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json").read_text(encoding="utf-8")),
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "opportunistic"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_run_fallback_label_domain_experiment"
    assert row["fallback_label_domain_experiment"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert row["fallback_label_paired_control_role"] == "opportunistic_label_only_delta"
    assert (
        "--retrain-trader-label-domain-experiment selector_opportunistic_style_horizon_weighting_v1"
        in row["fallback_label_suggested_command"]
    )
    assert "标签新方案可跑=opportunistic" in plan["summary_line"]


def test_priority_repair_plan_marks_latest_negative_stable_scope_as_do_not_adopt_without_rerun(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    _write_json(
        runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "priority_rows": [
                        {
                            "trader_type": "stable",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.03,
                            "reason": "stable 前排真钱层转负",
                        }
                    ],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "baseline_stable.json",
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.02},
                        "10d": {"avg_return": 0.03},
                        "20d": {"avg_return": 0.04},
                        "60d": {"avg_return": 0.05},
                    }
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "candidate_flat_stable.json",
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.02},
                        "10d": {"avg_return": 0.03},
                        "20d": {"avg_return": 0.04},
                        "60d": {"avg_return": 0.05},
                    }
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "candidate_negative_stable.json",
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": -0.01},
                        "10d": {"avg_return": -0.02},
                        "20d": {"avg_return": -0.10},
                        "60d": {"avg_return": -0.14},
                    }
                }
            }
        },
    )
    matrix = {
        "current_production": {
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
            }
        },
        "pending_review_experiments": [
            {
                "run_id": "stable_old_flat",
                "generated_at": "2026-04-23T09:40:06+00:00",
                "feature_scope_experiment": "fscope_s",
                "paired_control_run_id": "pair_stable_old",
                "paired_control_role": "stable_only_delta",
                "target_traders": ["stable"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_flat_stable.json",
            },
            {
                "run_id": "stable_latest_negative",
                "generated_at": "2026-04-23T12:15:42+00:00",
                "feature_scope_experiment": "fscope_s",
                "paired_control_run_id": "pair_stable_latest",
                "paired_control_role": "stable_only_delta",
                "target_traders": ["stable"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_negative_stable.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "stable", "weighted_total_score": -0.0296},
                    ]
                },
            },
        ],
        "experiment_records": [
            {
                "run_id": "baseline_stable_old",
                "generated_at": "2026-04-23T08:50:41+00:00",
                "paired_control_run_id": "pair_stable_old",
                "paired_control_role": "baseline_shared",
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/baseline_stable.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "stable", "weighted_total_score": 0.0075},
                    ]
                },
            },
            {
                "run_id": "stable_old_flat",
                "generated_at": "2026-04-23T09:40:06+00:00",
                "feature_scope_experiment": "fscope_s",
                "paired_control_run_id": "pair_stable_old",
                "paired_control_role": "stable_only_delta",
                "target_traders": ["stable"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_flat_stable.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "stable", "weighted_total_score": 0.0075},
                    ]
                },
            },
            {
                "run_id": "baseline_stable_latest",
                "generated_at": "2026-04-23T12:00:00+00:00",
                "paired_control_run_id": "pair_stable_latest",
                "paired_control_role": "baseline_shared",
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/baseline_stable.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "stable", "weighted_total_score": 0.0075},
                    ]
                },
            },
            {
                "run_id": "stable_latest_negative",
                "generated_at": "2026-04-23T12:15:42+00:00",
                "feature_scope_experiment": "fscope_s",
                "paired_control_run_id": "pair_stable_latest",
                "paired_control_role": "stable_only_delta",
                "target_traders": ["stable"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_negative_stable.json",
                "final_score_layer": {
                    "by_trader": [
                        {"trader_type": "stable", "weighted_total_score": -0.0296},
                    ]
                },
            },
        ],
    }

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=json.loads((runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json").read_text(encoding="utf-8")),
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["trader_type"] == "stable"
    assert row["recommendation_status"] == "pending_review_negative_do_not_adopt"
    assert row["next_action"] == "do_not_adopt_same_preset_run_fallback_label_domain_experiment"
    assert row["fallback_label_domain_experiment"] == "selector_stable_compounding_quality_floor_v1"
    assert (
        "--retrain-trader-label-domain-experiment selector_stable_compounding_quality_floor_v1"
        in row["fallback_label_suggested_command"]
    )
    assert row["paired_target_delta_summaries"][-1]["candidate_run_id"] == "stable_latest_negative"
    assert row["paired_target_delta_summaries"][-1]["top10_delta_materiality"] == "material_negative"
    assert "旧方案为负需新设计=stable" in plan["summary_line"]
    assert "标签新方案可跑=stable" in plan["summary_line"]


def test_run_stock_selector_quality_repair_applies_stable_compounding_quality_floor_label_domain_experiment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__stable_compounding_quality_floor_label",
            "paired_control_run_id": "pair_demo_selector_s_001",
            "paired_control_role": "stable_label_only_delta",
            "training_parameter_snapshot": {
                "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            },
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-23",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_trader_label_domain_experiment="selector_stable_compounding_quality_floor_v1",
        retrain_paired_control_run_id="pair_demo_selector_s_001",
    )

    overrides = dict(captured["label_spec_overrides_by_trader"] or {})
    assert list(overrides.keys()) == ["stable"]
    assert overrides["stable"]["label_family"] == "stable_compounding_quality_floor_v1"
    assert out["inputs"]["retrain_paired_control_role"] == "stable_label_only_delta"
    assert out["experiment_accounting"]["trader_label_domain_experiment"] == (
        "selector_stable_compounding_quality_floor_v1"
    )
    assert out["paired_control_plan"]["target_traders"] == ["stable"]


def test_priority_repair_plan_marks_positive_research_only_result_as_production_candidate(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    _write_json(
        runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json",
        {
            "quality_section": {
                "upstream_selection_repair_priority": {
                    "status": "ready",
                    "priority_rows": [
                        {
                            "trader_type": "opportunistic",
                            "priority_tier": "high",
                            "blocking_horizons": ["20d", "60d"],
                            "weighted_top10_avg_return": -0.0241,
                            "reason": "opportunistic 拖累真钱前排",
                        }
                    ],
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "baseline_o_pos.json",
        {
            "by_trader": {
                "opportunistic": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": -0.0013},
                        "10d": {"avg_return": -0.0297},
                        "20d": {"avg_return": -0.0577},
                        "60d": {"avg_return": -0.0329},
                    }
                }
            }
        },
    )
    _write_json(
        runtime_dir / "stock_selection_quality_history" / "candidate_o_pos.json",
        {
            "by_trader": {
                "opportunistic": {
                    "topk_quality_by_horizon": {
                        "5d": {"avg_return": 0.0098},
                        "10d": {"avg_return": 0.1013},
                        "20d": {"avg_return": 0.2094},
                        "60d": {"avg_return": 0.4293},
                    }
                }
            }
        },
    )
    matrix = {
        "current_production": {
            "feature_scope_by_trader": {
                "opportunistic": "shared_scope_all_traders",
            }
        },
        "pending_review_experiments": [
            {
                "run_id": "candidate_run_o_pos",
                "label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                "research_only_label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                "record_status": "research_only_tested_pending_review",
                "reference_kind": "paired_control_research_only_reference",
                "can_support_formal_adopt": False,
                "paired_control_run_id": "pair_demo_o_pos",
                "paired_control_role": "opportunistic_label_only_delta",
                "target_traders": ["opportunistic"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_o_pos.json",
                "final_score_layer": {
                    "by_trader": [
                        {
                            "trader_type": "opportunistic",
                            "weighted_total_score": 0.0535,
                            "weighted_top10_avg_return": 0.1027,
                        }
                    ]
                },
            }
        ],
        "experiment_records": [
            {
                "run_id": "baseline_run_o_pos",
                "record_status": "retrained_reference",
                "paired_control_run_id": "pair_demo_o_pos",
                "paired_control_role": "baseline_shared",
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/baseline_o_pos.json",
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
                "run_id": "candidate_run_o_pos",
                "label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                "research_only_label_domain_experiment": "selector_opportunistic_style_horizon_weighting_v1",
                "record_status": "research_only_tested_pending_review",
                "reference_kind": "paired_control_research_only_reference",
                "can_support_formal_adopt": False,
                "paired_control_run_id": "pair_demo_o_pos",
                "paired_control_role": "opportunistic_label_only_delta",
                "target_traders": ["opportunistic"],
                "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/candidate_o_pos.json",
                "final_score_layer": {
                    "by_trader": [
                        {
                            "trader_type": "opportunistic",
                            "weighted_total_score": 0.0535,
                            "weighted_top10_avg_return": 0.1027,
                        }
                    ]
                },
            },
        ],
    }

    plan = repair_tool._build_priority_repair_plan(
        runtime_dir=runtime_dir,
        as_of_date="2026-04-23",
        rootcause_payload=json.loads((runtime_dir / "review" / "fix_jiaqiang_stage1_rootcause_last.json").read_text(encoding="utf-8")),
        factor_matrix_payload=matrix,
    )

    row = plan["recommendations"][0]
    assert row["recommendation_status"] == "positive_ready_for_production_candidate"
    assert row["next_action"] == "manual_adopt_positive_manifest_to_production"
    assert row["production_candidate_label_domain_experiment"] == "selector_opportunistic_style_horizon_weighting_v1"
    assert row["production_candidate_run_ids"] == ["candidate_run_o_pos"]
    assert "正向可进生产候选=opportunistic" in plan["summary_line"]


def test_run_stock_selector_quality_repair_can_retrain_and_adopt(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-13", "models": []})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {"success": True, "manifest_path": str(manifest_path.as_posix()), "version_id_after": "selector_v2"},
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=True,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["status"] == "adopted"
    assert out["retrain_result"]["success"] is True
    assert out["adopt_result"]["version_id_after"] == "selector_v2"


def test_run_stock_selector_quality_repair_updates_independent_factor_matrix(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo_scope.json"
    manifest_payload = {
        "as_of_date": "2026-04-13",
        "job_id": "demo_scope",
        "training_profile_id": "profile_demo_scope",
        "feature_scope_by_trader": {
            "stable": "shared_scope_all_traders",
            "trend": "trend_minus_legacy_noise_keep_core_v1",
            "opportunistic": "shared_scope_all_traders",
            "explorer": "shared_scope_all_traders",
        },
        "feature_scope_signature_by_trader": {
            "stable": "shared_scope_all_traders",
            "trend": "gap_up_freq_20d_return_skew_20d",
            "opportunistic": "shared_scope_all_traders",
            "explorer": "shared_scope_all_traders",
        },
        "feature_scope_details_by_trader": {
            "trend": {
                "scope_id": "trend_minus_legacy_noise_keep_core_v1",
                "feature_scope_signature": "gap_up_freq_20d_return_skew_20d",
                "excluded_features": ["gap_up_freq_20d", "return_skew_20d"],
                "resolved_excluded_feature_names": ["gap_up_freq_20d", "return_skew_20d"],
                "feature_cols": ["return_20d", "trend_persistence_10d"],
            }
        },
        "scope_evidence_run_ids": ["pair_demo_scope_001"],
        "scope_decision_note": "trend 个性因子已验证改善",
        "models": [],
    }
    _write_json(manifest_path, manifest_payload)

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "training_profile_id": "profile_demo_scope",
            "paired_control_run_id": "pair_demo_scope_001",
            "paired_control_role": "trend_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo_scope.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo_scope.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
            "feature_scope_by_trader": manifest_payload["feature_scope_by_trader"],
        },
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "version_id_after": "selector_scope_v1",
            "current": {
                "version_id": "selector_scope_v1",
                "updated_at": "2026-04-16T22:00:00",
                "metadata": {
                    "manifest_path": str(manifest_path.as_posix()),
                    "feature_scope_by_trader": manifest_payload["feature_scope_by_trader"],
                    "feature_scope_signature_by_trader": manifest_payload["feature_scope_signature_by_trader"],
                    "scope_evidence_run_ids": manifest_payload["scope_evidence_run_ids"],
                    "scope_decision_note": manifest_payload["scope_decision_note"],
                    "note": "demo_adopt",
                },
            },
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=True,
        env_tag="global",
        note="demo",
        write=True,
        retrain_feature_scope_experiment="fscope_t",
        retrain_paired_control_run_id="pair_demo_scope_001",
    )

    matrix_path = runtime_dir / "stock_selector_factor_matrix.json"
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
    assert matrix_path.exists()
    assert out["factor_matrix_path"] == matrix_path.as_posix()
    assert matrix["schema_version"] == "stock_selector_factor_matrix_v1"
    assert matrix["current_production"]["version_id"] == "selector_scope_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["scope_id"] == "trend_minus_legacy_noise_keep_core_v1"
    assert matrix["active_scopes_by_trader"]["trend"]["excluded_features"] == ["gap_up_freq_20d", "return_skew_20d"]
    assert matrix["per_trader_scopes"]["trend"][0]["status"] == "active"
    assert matrix["experiment_records"][0]["record_status"] == "adopted"
    assert matrix["experiment_records"][0]["paired_control_run_id"] == "pair_demo_scope_001"
    assert "stock_selector_quality_repair_last.json" not in matrix["human_readable_contract"]


def test_rebuild_factor_matrix_from_history_records_pending_experiments(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "demo_pending_manifest.json"
    _write_json(
        manifest_path,
        {
            "training_profile_id": "profile_pending",
            "feature_scope_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "opportunistic_minus_amplitude_watch_v1",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "shared_scope_all_traders",
                "trend": "shared_scope_all_traders",
                "opportunistic": "fx_amplitude_mean_20d",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {
                "opportunistic": {
                    "scope_id": "opportunistic_minus_amplitude_watch_v1",
                    "feature_scope_signature": "fx_amplitude_mean_20d",
                    "excluded_features": ["amplitude_mean_20d"],
                    "resolved_excluded_feature_names": ["amplitude_mean_20d"],
                    "feature_cols": ["return_5d", "return_10d"],
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-04-16__selector_quality_repair__baseline.json",
        {
            "run_id": "selector_quality_repair__baseline",
            "generated_at": "2026-04-16T09:00:00+00:00",
            "inputs": {"as_of_date": "2026-04-16"},
            "experiment_accounting": {
                "experiment_domain": "baseline_or_replay",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": [],
                    "excluded_features": [],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": "pair_pending",
                "paired_control_role": "baseline_shared",
            },
            "adopt_result": {"success": False},
        },
    )
    _write_json(
        history_dir / "2026-04-16__selector_quality_repair__pending.json",
        {
            "run_id": "selector_quality_repair__pending",
            "generated_at": "2026-04-16T10:00:00+00:00",
            "inputs": {"as_of_date": "2026-04-16"},
            "experiment_accounting": {
                "experiment_domain": "factor_domain",
                "feature_scope_experiment": "fscope_o",
                "feature_delta_summary": {
                    "effective_scope_delta_traders": ["opportunistic"],
                    "excluded_features": ["amplitude_mean_20d"],
                    "excluded_feature_groups": [],
                },
            },
            "retrain_result": {
                "success": True,
                "manifest_path": manifest_path.as_posix(),
                "training_profile_id": "profile_pending",
                "paired_control_run_id": "pair_pending",
                "paired_control_role": "opportunistic_only_delta",
            },
            "acceptance_summary": {
                "status": "weighted_money_soft_penalty",
                "final_score_layer": {
                    "status": "weighted_money_soft_penalty",
                    "by_trader": [
                        {
                            "trader_type": "opportunistic",
                            "weighted_total_score": -0.01,
                            "weighted_status": "negative",
                        }
                    ],
                },
            },
            "adopt_result": {"success": False},
        },
    )

    out = repair_tool._rebuild_stock_selector_factor_matrix_from_history(
        matrix_path=runtime_dir / "stock_selector_factor_matrix.json",
        runtime_dir=runtime_dir,
        repair_history_dir=history_dir,
    )

    matrix = json.loads((runtime_dir / "stock_selector_factor_matrix.json").read_text(encoding="utf-8"))
    assert out["status"] == "rebuilt"
    assert out["experiment_record_count"] == 2
    assert out["pending_review_count"] == 1
    assert {row["record_status"] for row in matrix["experiment_records"]} == {
        "retrained_reference",
        "tested_success_pending_review",
    }
    assert matrix["pending_review_experiments"][0]["record_status"] == "tested_success_pending_review"
    assert matrix["pending_review_experiments"][0]["paired_control_role"] == "opportunistic_only_delta"
    assert matrix["pending_review_experiments"][0]["excluded_features"] == ["amplitude_mean_20d"]
    assert repair_tool._matrix_manifest_path_matches(
        "/app/runtime_data/stock_selection_lgbm_ranker/demo_pending_manifest.json",
        "runtime_data/stock_selection_lgbm_ranker/demo_pending_manifest.json",
    )


def test_run_stock_selector_quality_repair_report_prefers_frozen_snapshot_path(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo_frozen.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo_history.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["stock_selection_quality_snapshot_path"] == "runtime_data/stock_selection_quality_last.json"
    assert out["stock_selection_quality_frozen_snapshot_path"] == "runtime_data/stock_selection_quality_history/demo_frozen.json"
    assert out["stock_selection_quality_history_path"] == "runtime_data/stock_selection_quality_history/demo_history.json"


def test_run_stock_selector_quality_repair_failed_retrain_does_not_fallback_to_old_quality(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {"20d": {"avg_return": 0.12}},
                    "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": 0.1, "ic_ir": 0.2}},
                    "decile_spread_by_horizon": {"20d": {"spread": 0.1}},
                }
            }
        },
    )
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": False,
            "error": "shared_dataset_build_incomplete",
            "manifest_path": "",
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "",
            "stock_selection_quality_frozen_snapshot_path": "",
            "stock_selection_quality_history_path": "",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["retrain_result"]["success"] is False
    assert out["acceptance_summary"]["status"] == "training_failed_no_fresh_quality"
    assert out["acceptance_summary"]["final_score_layer"]["ranking"] == []
    assert "shared_dataset_build_incomplete" in out["acceptance_summary"]["summary_line"]
    assert out["adopt_readiness"]["status"] == "blocked_artifact_incomplete"
    assert "当前不能 adopt" in out["adopt_readiness"]["headline"]


def test_build_report_adopt_readiness_returns_not_paired_control_candidate_when_pair_identity_missing() -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    out = repair_tool._build_report_adopt_readiness(
        factor_matrix_payload={},
        effective_quality_payload={},
        acceptance_summary={},
        retrain_result={},
        paired_control_plan={},
    )

    assert out["status"] == "not_paired_control_candidate"
    assert out["paired_control_run_id"] == ""
    assert out["paired_control_role"] == ""
    assert out["target_traders"] == []


def test_build_report_adopt_readiness_returns_missing_baseline_pair_when_baseline_absent(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    candidate_path = runtime_dir / "stock_selection_quality_history" / "candidate.json"
    _write_json(
        candidate_path,
        {
            "by_trader": {
                "stable": {
                    "topk_quality_by_horizon": {
                        "20d": {"avg_return": 0.02},
                        "60d": {"avg_return": 0.03},
                    }
                }
            }
        },
    )

    out = repair_tool._build_report_adopt_readiness(
        factor_matrix_payload={
            "experiment_records": [
                {
                    "run_id": "candidate_only",
                    "paired_control_run_id": "pair_demo_missing_base",
                    "paired_control_role": "stable_only_delta",
                    "stock_selection_quality_history_path": candidate_path.as_posix(),
                }
            ]
        },
        effective_quality_payload={},
        acceptance_summary={},
        retrain_result={
            "success": True,
            "paired_control_run_id": "pair_demo_missing_base",
            "paired_control_role": "stable_only_delta",
        },
        paired_control_plan={
            "paired_control_run_id": "pair_demo_missing_base",
            "paired_control_role": "stable_only_delta",
            "target_traders": ["stable"],
        },
    )

    assert out["status"] == "missing_baseline_pair"
    assert out["paired_control_run_id"] == "pair_demo_missing_base"
    assert out["paired_control_role"] == "stable_only_delta"
    assert out["reasons"] == ["missing_baseline_shared_record"]


def test_run_stock_selector_quality_repair_report_uses_refresh_history_when_only_refresh_snapshot(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    monkeypatch.setattr(
        repair_tool,
        "_refresh_training_manifest_snapshot",
        lambda **kwargs: {
            "success": True,
            "mode": "reuse_existing_training_snapshot",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_history/refresh_demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/refresh_demo.json",
            "summary_by_trader": {},
            "training_group_candidates": [],
        },
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=True,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["stock_selection_quality_snapshot_path"] == "runtime_data/stock_selection_quality_history/refresh_demo.json"
    assert out["stock_selection_quality_frozen_snapshot_path"] == "runtime_data/stock_selection_quality_history/refresh_demo.json"
    assert out["stock_selection_quality_history_path"] == "runtime_data/stock_selection_quality_history/refresh_demo.json"


def test_run_stock_selector_quality_repair_passes_retrain_scope(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__fgx_stock_behavior_daily_frame",
            "training_parameter_snapshot": {"excluded_feature_groups": ["stock_behavior_daily_frame"]},
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "label_distribution_by_trader": {"stable": {"train": {"p50": 0.01}}},
            "market_state_slice_diagnostics_by_trader": {
                "stable": {"val": {"20d": {"by_market_trend_direction": [{"slice_value": "bullish"}]}}}
            },
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_exclude_feature_groups=["stock_behavior_daily_frame"],
        retrain_exclude_features=[],
        retrain_new_feature_coverage_gate_mode="repair_soft_drop",
        retrain_max_date_yyyymmdd="20260412",
    )

    assert captured["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert captured["new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert captured["max_date_yyyymmdd_override"] == "20260412"
    assert out["inputs"]["retrain_exclude_feature_groups"] == ["stock_behavior_daily_frame"]
    assert out["inputs"]["retrain_new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert out["inputs"]["retrain_max_date_yyyymmdd"] == "20260412"
    assert out["retrain_result"]["training_parameter_snapshot"]["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert out["retrain_result"]["stock_selection_quality_frozen_snapshot_path"].endswith("stock_selection_quality_history/demo.json")


def test_run_stock_selector_quality_repair_passes_per_trader_feature_scope_spec(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__ptfs",
            "training_parameter_snapshot": {
                "feature_scope_by_trader": {
                    "stable": "stable_minus_crash_tail_v1",
                    "trend": "shared_scope_all_traders",
                }
            },
            "feature_scope_by_trader": {
                "stable": "stable_minus_crash_tail_v1",
                "trend": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "fx_crash_tail_ratio_20d",
                "trend": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {},
            "paired_control_run_id": "pair_demo_001",
            "paired_control_role": "stable_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "label_distribution_by_trader": {"stable": {"train": {"p50": 0.01}}},
            "market_state_slice_diagnostics_by_trader": {
                "stable": {"val": {"20d": {"by_market_trend_direction": [{"slice_value": "bullish"}]}}}
            },
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)
    scope_spec = {
        "by_trader": {
            "stable": {
                "scope_id": "stable_minus_crash_tail_v1",
                "excluded_features": ["crash_tail_ratio_20d"],
                "fit_reason": "stable 更怕尾部急跌，把 crash_tail 暴露先降下来更像稳健质量持有。",
                "expected_money_improvement": "优先看 stable 的 20d/60d top10 avg_return 与 mean_cand_minus_eq_ret 是否少亏或转正。",
                "risk_guardrail": "不要把 stable 带成过度保守，导致趋势段完全吃不到。",
            }
        },
        "scope_evidence_run_ids": ["selector_quality_repair_225238"],
        "scope_decision_note": "stable 先减 crash_tail 暴露，其余 trader 保持共享基线",
        "paired_control_run_id": "pair_demo_001",
        "paired_control_role": "stable_only_delta",
    }
    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader=scope_spec,
    )

    assert captured["feature_scope_spec_by_trader"] == {
        "by_trader": {
            "stable": {
                "scope_id": "stable_minus_crash_tail_v1",
                "excluded_features": ["crash_tail_ratio_20d"],
                "fit_reason": "stable 更怕尾部急跌，把 crash_tail 暴露先降下来更像稳健质量持有。",
                "expected_money_improvement": "优先看 stable 的 20d/60d top10 avg_return 与 mean_cand_minus_eq_ret 是否少亏或转正。",
                "risk_guardrail": "不要把 stable 带成过度保守，导致趋势段完全吃不到。",
            },
            "trend": {
                "scope_id": "shared_scope_all_traders",
                "excluded_feature_groups": [],
                "excluded_features": [],
            },
        },
        "scope_evidence_run_ids": ["selector_quality_repair_225238"],
        "scope_decision_note": "stable 先减 crash_tail 暴露，其余 trader 保持共享基线",
        "paired_control_run_id": "pair_demo_001",
        "paired_control_role": "stable_only_delta",
    }
    assert ((out["inputs"].get("retrain_feature_scope_spec_by_trader") or {}).get("by_trader") or {}).get("stable", {}).get("scope_id") == "stable_minus_crash_tail_v1"
    assert ((out["inputs"].get("retrain_effective_feature_scope_spec_by_trader") or {}).get("by_trader") or {}).get("trend", {}).get("scope_id") == "shared_scope_all_traders"
    assert ((out["retrain_result"].get("feature_scope_by_trader") or {}).get("stable")) == "stable_minus_crash_tail_v1"
    assert str(out["retrain_result"].get("stock_selection_quality_frozen_snapshot_path") or "").endswith("stock_selection_quality_history/demo.json")
    assert out["retrain_result"]["paired_control_run_id"] == "pair_demo_001"
    assert out["retrain_result"]["paired_control_role"] == "stable_only_delta"
    assert out["paired_control_plan"]["target_trader"] == "stable"
    assert out["experiment_accounting"]["experiment_domain"] == "factor_domain"
    assert out["experiment_accounting"]["has_label_domain_delta"] is False
    assert out["experiment_accounting"]["has_factor_domain_delta"] is True
    assert out["experiment_accounting"]["feature_delta_summary"]["effective_scope_delta_traders"] == ["stable"]
    assert out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["scope_id"] == "stable_minus_crash_tail_v1"
    assert "稳健质量持有" in out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["fit_reason"]
    assert "20d/60d top10 avg_return" in out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["expected_money_improvement"]
    assert "过度保守" in out["experiment_accounting"]["feature_scope_hypothesis_by_trader"]["stable"]["risk_guardrail"]


def test_run_stock_selector_quality_repair_merges_paired_control_metadata_without_manual_json(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__baseline_shared",
            "paired_control_run_id": "pair_20260414_demo",
            "paired_control_role": "baseline_shared",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader={"by_trader": {}},
        retrain_paired_control_run_id="pair_20260414_demo",
        retrain_paired_control_role="baseline_shared",
    )

    assert captured["feature_scope_spec_by_trader"] == {
        "by_trader": {
            "stable": {
                "scope_id": "shared_scope_all_traders",
                "excluded_feature_groups": [],
                "excluded_features": [],
            },
            "trend": {
                "scope_id": "shared_scope_all_traders",
                "excluded_feature_groups": [],
                "excluded_features": [],
            },
        },
        "paired_control_run_id": "pair_20260414_demo",
        "paired_control_role": "baseline_shared",
        "scope_evidence_run_ids": [],
        "scope_decision_note": "paired_control:baseline_shared; target=none; non_target_traders_forced_to_shared_scope_for_fair_compare",
    }
    assert out["inputs"]["retrain_paired_control_run_id"] == "pair_20260414_demo"
    assert out["inputs"]["retrain_paired_control_role"] == "baseline_shared"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"
    assert out["paired_control_plan"]["effective_scope_ids_by_trader"]["stable"] == "shared_scope_all_traders"


def test_run_stock_selector_quality_repair_reuses_training_snapshot_without_polluting_live_latest(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    live_latest = {
        "source": "candidate_history_live_scores",
        "by_trader": {
            "stable": {
                "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4}},
                "topk_quality_by_horizon": {"20d": {"avg_return": -0.02}},
                "decile_spread_by_horizon": {"20d": {"spread": -0.03}},
            }
        },
    }
    _write_json(runtime_dir / "stock_selection_quality_last.json", live_latest)
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "fail", "reason": "candidate_worse_than_equal_weight"}})

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-03_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-03"})
    training_snapshot = {
        "source": "training_manifest_full_features",
        "as_of_date": "2026-04-03",
        "metadata": {"source_manifest_name": manifest_path.name},
        "by_trader": {
            "stable": {
                "feature_group_ic_by_horizon": {
                    "10d": {
                        "stock_daily_state": {"rank_ic_mean": -0.12, "ic_ir": -1.2, "feature_count": 3},
                        "fina_indicator_pit_provider": {"rank_ic_mean": 0.08, "ic_ir": 0.7, "feature_count": 2},
                    }
                }
            }
        },
    }
    hist_path = runtime_dir / "stock_selection_quality_history" / "2026-04-03_stock_selection_quality__training_manifest__demo.json"
    _write_json(hist_path, training_snapshot)
    # 更新一份“时间更近但分组更差”的快照，验证工具会优先选择分组更完整的那份。
    downgraded_snapshot = {
        "source": "training_manifest_full_features",
        "as_of_date": "2026-04-03",
        "metadata": {"source_manifest_name": manifest_path.name},
        "by_trader": {
            "stable": {
                "feature_group_ic_by_horizon": {
                    "10d": {
                        "ungrouped": {"rank_ic_mean": 0.2, "ic_ir": 2.0, "feature_count": 10},
                    }
                }
            }
        },
    }
    downgraded_path = runtime_dir / "stock_selection_quality_history" / "2026-04-03_stock_selection_quality__selector_quality_repair__demo.json"
    _write_json(downgraded_path, downgraded_snapshot)

    out = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["refresh_training_manifest_snapshot_result"]["mode"] == "reuse_existing_training_snapshot"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "stock_daily_state"
    assert out["decision"]["should_refresh_training_manifest_snapshot"] is False
    assert out["refresh_training_manifest_snapshot_result"]["stock_selection_quality_snapshot_path"].endswith(
        "2026-04-03_stock_selection_quality__training_manifest__demo.json"
    )
    latest_after = json.loads((runtime_dir / "stock_selection_quality_last.json").read_text(encoding="utf-8"))
    assert latest_after["source"] == "candidate_history_live_scores"


def test_run_stock_selector_quality_repair_forces_non_target_traders_back_to_shared_scope(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__paired_control",
            "paired_control_run_id": "pair_demo_002",
            "paired_control_role": "stable_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend", "opportunistic"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader={
            "by_trader": {
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v1",
                    "excluded_features": ["crash_tail_ratio_20d"],
                },
                "trend": {
                    "scope_id": "trend_custom_should_be_ignored",
                    "excluded_features": ["trend_persistence_10d"],
                },
            },
        },
        retrain_paired_control_run_id="pair_demo_002",
        retrain_paired_control_role="stable_only_delta",
    )

    effective_scope = captured["feature_scope_spec_by_trader"]
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "stable_minus_crash_tail_v1"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["ignored_override_traders"] == ["trend"]
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_label_only_delta_roles(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__label_delta",
            "paired_control_run_id": "pair_demo_label_001",
            "paired_control_role": "explorer_label_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_label_spec_overrides_by_trader={
            "by_trader": {
                "explorer": {
                    "label_family": "industry_neutral_structural_repair_v1",
                    "industry_neutral_label": True,
                }
            }
        },
        retrain_paired_control_run_id="pair_demo_label_001",
        retrain_paired_control_role="explorer_label_only_delta",
    )

    effective_scope = captured["feature_scope_spec_by_trader"]
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["explorer"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["target_trader"] == "explorer"
    assert out["paired_control_plan"]["ignored_override_traders"] == []
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_multi_target_label_only_delta_roles(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__multi_label_delta",
            "paired_control_run_id": "pair_demo_mix1_001",
            "paired_control_role": "stable_opportunistic_label_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_label_spec_overrides_by_trader={
            "by_trader": {
                "stable": {
                    "label_family": "raw_return_v1",
                    "industry_neutral_label": False,
                },
                "opportunistic": {
                    "label_family": "asymmetric_offense_v2",
                    "industry_neutral_label": True,
                    "label_epsilon": 0.003,
                },
            }
        },
        retrain_paired_control_run_id="pair_demo_mix1_001",
        retrain_paired_control_role="stable_opportunistic_label_delta",
    )

    effective_scope = captured["feature_scope_spec_by_trader"]
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["target_trader"] == ""
    assert out["paired_control_plan"]["target_traders"] == ["stable", "opportunistic"]
    assert out["paired_control_plan"]["ignored_override_traders"] == []
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_opportunistic_only_factor_delta(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__opportunistic_scope",
            "paired_control_run_id": "pair_demo_o_scope_001",
            "paired_control_role": "opportunistic_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader={
            "by_trader": {
                "opportunistic": {
                    "scope_id": "opportunistic_minus_amplitude_v1",
                    "excluded_features": ["amplitude_mean_20d"],
                },
                "stable": {
                    "scope_id": "stable_should_be_ignored",
                    "excluded_features": ["crash_tail_ratio_20d"],
                },
            }
        },
        retrain_paired_control_run_id="pair_demo_o_scope_001",
        retrain_paired_control_role="opportunistic_only_delta",
    )

    effective_scope = captured["feature_scope_spec_by_trader"]
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "opportunistic_minus_amplitude_v1"
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["explorer"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["target_trader"] == "opportunistic"
    assert out["paired_control_plan"]["ignored_override_traders"] == ["stable"]
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_supports_explorer_only_factor_delta(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__explorer_scope",
            "paired_control_run_id": "pair_demo_e_scope_001",
            "paired_control_role": "explorer_only_delta",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_spec_by_trader={
            "by_trader": {
                "explorer": {
                    "scope_id": "explorer_minus_amplitude_v1",
                    "excluded_features": ["amplitude_mean_20d"],
                },
                "trend": {
                    "scope_id": "trend_should_be_ignored",
                    "excluded_features": ["trend_persistence_10d"],
                },
            }
        },
        retrain_paired_control_run_id="pair_demo_e_scope_001",
        retrain_paired_control_role="explorer_only_delta",
    )

    effective_scope = captured["feature_scope_spec_by_trader"]
    assert effective_scope["by_trader"]["explorer"]["scope_id"] == "explorer_minus_amplitude_v1"
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["trend"]["scope_id"] == "shared_scope_all_traders"
    assert effective_scope["by_trader"]["opportunistic"]["scope_id"] == "shared_scope_all_traders"
    assert out["paired_control_plan"]["target_trader"] == "explorer"
    assert out["paired_control_plan"]["ignored_override_traders"] == ["trend"]
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_prunes_old_paired_control_history(tmp_path: Path) -> None:
    import os
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    history_dir = runtime_dir / "stock_selector_quality_repair_history"
    frozen_dir = runtime_dir / "stock_selection_quality_history"
    cache_root = tmp_path / "selector_quality_repair_cache_local"
    os.environ["STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT"] = str(cache_root)
    history_dir.mkdir(parents=True, exist_ok=True)
    frozen_dir.mkdir(parents=True, exist_ok=True)
    base_ts = 1_700_000_000
    for idx in range(13):
        run_id = f"pair_demo_{idx:02d}"
        frozen_path = frozen_dir / f"{run_id}.json"
        _write_json(frozen_path, {"source": "training_manifest_full_features"})
        history_path = history_dir / f"2026-04-13__old_{idx:02d}.json"
        _write_json(
            history_path,
            {
                "inputs": {
                    "retrain_paired_control_run_id": run_id,
                    "retrain_paired_control_role": "baseline_shared",
                },
                "retrain_result": {
                    "paired_control_run_id": run_id,
                    "paired_control_role": "baseline_shared",
                    "stock_selection_quality_frozen_snapshot_path": frozen_path.as_posix(),
                },
            },
        )
        os.utime(history_path, (base_ts + idx, base_ts + idx))
        os.utime(frozen_path, (base_ts + idx, base_ts + idx))
        cache_dir = cache_root / repair_tool._safe_path_segment(run_id)
        cache_dir.mkdir(parents=True, exist_ok=True)
        _write_json(cache_dir / "demo.json", {"run_id": run_id})

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=True,
        retrain_paired_control_run_id="pair_demo_current",
        retrain_paired_control_role="baseline_shared",
        paired_control_history_keep_runs=12,
    )

    retention = out["paired_control_retention"]
    assert retention["enabled"] is True
    assert any(path.endswith("old_00.json") for path in retention["pruned_history_files"])
    assert not (history_dir / "2026-04-13__old_00.json").exists()
    assert not (frozen_dir / "pair_demo_00.json").exists()
    assert any(path.endswith(repair_tool._safe_path_segment("pair_demo_00")) for path in retention["pruned_shared_dataset_cache_dirs"])
    assert not (cache_root / repair_tool._safe_path_segment("pair_demo_00")).exists()
    assert len(retention["kept_paired_control_run_ids"]) == 12


def test_run_stock_selector_quality_repair_applies_shared_label_domain_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__shared_label_domain",
            "paired_control_run_id": "pair_demo_l1_001",
            "paired_control_role": "shared_label_raw_return_delta",
            "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            "training_parameter_snapshot": {
                "sample_time_decay_half_life_days": kwargs.get("sample_time_decay_half_life_days"),
                "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            },
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "label_distribution_by_trader": {"stable": {"train": {"p50": 0.01}}},
            "market_state_slice_diagnostics_by_trader": {
                "stable": {"val": {"20d": {"by_market_trend_direction": [{"slice_value": "bullish"}]}}}
            },
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_shared_label_domain_experiment="l4_raw_return_plus_no_industry_neutral",
        retrain_paired_control_run_id="pair_demo_l1_001",
    )

    assert captured["sample_time_decay_half_life_days"] == 84
    overrides = dict(captured["label_spec_overrides_by_trader"] or {})
    assert overrides["stable"]["label_family"] == "raw_return_v1"
    assert overrides["stable"]["industry_neutral_label"] is False
    assert overrides["explorer"]["label_family"] == "raw_return_v1"
    assert out["inputs"]["retrain_shared_label_domain_experiment"] == "l4_raw_return_plus_no_industry_neutral"
    assert out["inputs"]["retrain_paired_control_role"] == "shared_raw_return_no_industry_neutral_delta"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"
    assert out["paired_control_plan"]["effective_scope_ids_by_trader"]["stable"] == "shared_scope_all_traders"
    assert out["experiment_accounting"]["experiment_domain"] == "label_domain"
    assert out["experiment_accounting"]["label_domain_experiment"] == "l4_raw_return_plus_no_industry_neutral"
    assert out["experiment_accounting"]["label_domain_experiment_kind"] == "shared_label_domain"
    assert out["experiment_accounting"]["shared_label_domain_experiment"] == "l4_raw_return_plus_no_industry_neutral"
    assert out["experiment_accounting"]["trader_label_domain_experiment"] == ""
    assert out["experiment_accounting"]["has_label_domain_delta"] is True
    assert out["experiment_accounting"]["has_factor_domain_delta"] is False
    assert out["retrain_result"]["label_distribution_by_trader"]["stable"]["train"]["p50"] == 0.01
    assert out["retrain_result"]["market_state_slice_diagnostics_by_trader"]["stable"]["val"]["20d"]["by_market_trend_direction"][0]["slice_value"] == "bullish"


def test_run_stock_selector_quality_repair_applies_trader_label_domain_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__trader_label_domain",
            "paired_control_run_id": "pair_demo_label_e_001",
            "paired_control_role": "explorer_label_only_delta",
            "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            "training_parameter_snapshot": {
                "sample_time_decay_half_life_days": kwargs.get("sample_time_decay_half_life_days"),
                "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            },
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-21",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_trader_label_domain_experiment="label_e_repair_tail_guard_008",
        retrain_paired_control_run_id="pair_demo_label_e_001",
    )

    assert captured["sample_time_decay_half_life_days"] == 84
    overrides = dict(captured["label_spec_overrides_by_trader"] or {})
    assert list(overrides.keys()) == ["explorer"]
    assert overrides["explorer"]["label_family"] == "structural_repair_v1"
    assert overrides["explorer"]["tail_risk_threshold"] == 0.08
    assert out["inputs"]["retrain_label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["inputs"]["retrain_shared_label_domain_experiment"] == ""
    assert out["inputs"]["retrain_trader_label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["inputs"]["retrain_paired_control_role"] == "explorer_label_only_delta"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"
    assert out["paired_control_plan"]["target_traders"] == ["explorer"]
    assert out["paired_control_plan"]["effective_scope_ids_by_trader"]["explorer"] == "shared_scope_all_traders"
    assert out["experiment_accounting"]["experiment_domain"] == "label_domain"
    assert out["experiment_accounting"]["label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["experiment_accounting"]["label_domain_experiment_kind"] == "per_trader_label_domain"
    assert out["experiment_accounting"]["shared_label_domain_experiment"] == ""
    assert out["experiment_accounting"]["trader_label_domain_experiment"] == "label_e_repair_tail_guard_008"
    assert out["experiment_accounting"]["label_override_traders"] == ["explorer"]


def test_run_stock_selector_quality_repair_applies_next_selector_hypothesis_presets(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured_runs: list[dict[str, object]] = []

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured_runs.append(dict(kwargs))
        role = str(kwargs.get("paired_control_role") or "")
        overrides = dict(kwargs.get("label_spec_overrides_by_trader") or {})
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__next_selector_hypothesis",
            "paired_control_run_id": str(kwargs.get("paired_control_run_id") or ""),
            "paired_control_role": role,
            "label_spec_overrides_by_trader": overrides,
            "training_parameter_snapshot": {
                "sample_time_decay_half_life_days": kwargs.get("sample_time_decay_half_life_days"),
                "label_spec_overrides_by_trader": overrides,
            },
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    explorer_out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-21",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_trader_label_domain_experiment="selector_explorer_repair_confirmation_v1",
        retrain_paired_control_run_id="pair_demo_selector_e_001",
    )
    opportunistic_out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-21",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_trader_label_domain_experiment="selector_opportunistic_front_row_drawdown_guard_v1",
        retrain_paired_control_run_id="pair_demo_selector_o_001",
    )

    explorer_overrides = dict(captured_runs[0]["label_spec_overrides_by_trader"] or {})
    assert list(explorer_overrides.keys()) == ["explorer"]
    assert explorer_overrides["explorer"]["label_family"] == "structural_repair_v1"
    assert explorer_overrides["explorer"]["label_epsilon"] == 0.008
    assert explorer_overrides["explorer"]["tail_risk_threshold"] == 0.10
    assert explorer_out["inputs"]["retrain_paired_control_role"] == "explorer_label_only_delta"
    assert explorer_out["experiment_accounting"]["trader_label_domain_experiment"] == (
        "selector_explorer_repair_confirmation_v1"
    )
    assert explorer_out["paired_control_plan"]["target_traders"] == ["explorer"]

    opportunistic_overrides = dict(captured_runs[1]["label_spec_overrides_by_trader"] or {})
    assert list(opportunistic_overrides.keys()) == ["opportunistic"]
    assert opportunistic_overrides["opportunistic"]["label_family"] == "front_row_drawdown_guard_v1"
    assert opportunistic_overrides["opportunistic"]["label_epsilon"] == 0.007
    assert opportunistic_overrides["opportunistic"]["tail_risk_threshold"] == 0.08
    assert opportunistic_out["inputs"]["retrain_paired_control_role"] == "opportunistic_label_only_delta"
    assert opportunistic_out["experiment_accounting"]["trader_label_domain_experiment"] == (
        "selector_opportunistic_front_row_drawdown_guard_v1"
    )
    assert opportunistic_out["paired_control_plan"]["target_traders"] == ["opportunistic"]


def test_run_stock_selector_quality_repair_applies_research_only_trader_label_domain_experiment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__research_only_trader_label_domain",
            "paired_control_run_id": "pair_demo_research_o_001",
            "paired_control_role": "opportunistic_label_only_delta",
            "training_parameter_snapshot": {
                "allow_experimental_research_label_families": kwargs.get(
                    "allow_experimental_research_label_families"
                ),
                "label_spec_overrides_by_trader": dict(kwargs.get("label_spec_overrides_by_trader") or {}),
            },
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-23",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_research_trader_label_domain_experiment="selector_opportunistic_style_horizon_weighting_v1",
        retrain_paired_control_run_id="pair_demo_research_o_001",
    )

    overrides = dict(captured["label_spec_overrides_by_trader"] or {})
    assert list(overrides.keys()) == ["opportunistic"]
    assert overrides["opportunistic"]["label_family"] == "opportunistic_style_horizon_weighting_v1"
    assert captured["allow_experimental_research_label_families"] is True
    assert out["inputs"]["retrain_research_trader_label_domain_experiment"] == (
        "selector_opportunistic_style_horizon_weighting_v1"
    )
    assert out["inputs"]["retrain_allow_experimental_research_label_families"] is True
    assert out["inputs"]["retrain_paired_control_role"] == "opportunistic_label_only_delta"
    assert out["reference_classification"]["reference_kind"] == "paired_control_research_only_reference"
    assert out["reference_classification"]["can_support_formal_adopt"] is False
    assert out["experiment_accounting"]["label_domain_experiment_kind"] == "research_only_trader_label_domain"
    assert out["experiment_accounting"]["research_only_label_domain_experiment"] == (
        "selector_opportunistic_style_horizon_weighting_v1"
    )
    assert out["experiment_accounting"]["evidence_strength"] == "research_only"
    assert out["paired_control_plan"]["target_traders"] == ["opportunistic"]


def test_run_stock_selector_quality_repair_blocks_auto_adopt_for_research_only_label_experiment(
    tmp_path: Path,
) -> None:
    import pytest
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    with pytest.raises(ValueError, match="research_only_label_domain_experiment_cannot_auto_adopt"):
        repair_tool.run_stock_selector_quality_repair(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date="2026-04-23",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            refresh_training_manifest_snapshot=False,
            manifest_path=None,
            run_retrain=False,
            auto_adopt=True,
            env_tag="global",
            note="demo",
            write=False,
            retrain_research_trader_label_domain_experiment="selector_opportunistic_style_horizon_weighting_v1",
            retrain_paired_control_run_id="pair_demo_research_o_002",
        )


def test_run_stock_selector_quality_repair_applies_feature_scope_experiment_preset(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__fscope_s",
            "paired_control_run_id": "pair_demo_fscope_s_001",
            "paired_control_role": "stable_only_delta",
            "feature_scope_by_trader": {
                "stable": "stable_minus_crash_tail_v2",
                "trend": "shared_scope_all_traders",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_signature_by_trader": {
                "stable": "stable_minus_crash_tail_v2",
                "trend": "shared_scope_all_traders",
                "opportunistic": "shared_scope_all_traders",
                "explorer": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {
                "stable": {
                    "scope_id": "stable_minus_crash_tail_v2",
                    "excluded_features": ["crash_tail_ratio_20d"],
                }
            },
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_frozen_snapshot_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_history_path": "runtime_data/stock_selection_quality_history/demo.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-15",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_feature_scope_experiment="fscope_s",
        retrain_paired_control_run_id="pair_demo_fscope_s_001",
    )

    effective_scope = dict(captured["feature_scope_spec_by_trader"] or {})
    assert effective_scope["by_trader"]["stable"]["scope_id"] == "stable_minus_crash_tail_v2"
    assert effective_scope["by_trader"]["stable"]["excluded_features"] == ["crash_tail_ratio_20d"]
    assert effective_scope["scope_evidence_run_ids"] == [
        "selector_quality_repair__moe_train_20260413_225238",
        "selector_quality_repair__moe_train_20260414_001206",
    ]
    assert effective_scope["paired_control_role"] == "stable_only_delta"
    assert out["inputs"]["retrain_feature_scope_experiment"] == "fscope_s"
    assert out["inputs"]["retrain_feature_scope_experiment_note"] == "FScope-S: stable_only_delta"
    assert out["inputs"]["retrain_paired_control_role"] == "stable_only_delta"
    assert out["experiment_accounting"]["feature_scope_experiment"] == "fscope_s"
    assert out["reference_classification"]["reference_kind"] == "paired_control_formal_reference"


def test_run_stock_selector_quality_repair_blocks_mixing_feature_scope_and_label_presets(tmp_path: Path) -> None:
    import pytest
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    with pytest.raises(ValueError, match="feature_scope_experiment_conflicts_with_label_domain_experiment"):
        repair_tool.run_stock_selector_quality_repair(
            runtime_dir=runtime_dir,
            model_dir=model_dir,
            as_of_date="2026-04-15",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            refresh_training_manifest_snapshot=False,
            manifest_path=None,
            run_retrain=False,
            auto_adopt=False,
            env_tag="global",
            note="demo",
            write=False,
            retrain_feature_scope_experiment="fscope_s",
            retrain_shared_label_domain_experiment="l1_raw_return_all",
            retrain_paired_control_run_id="pair_demo_conflict_001",
        )


def test_update_recent_success_index_keeps_latest_three_successful_runs(tmp_path: Path) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    history_dir = tmp_path / "stock_selector_quality_repair_history"
    output_path = tmp_path / "stock_selector_quality_repair_recent_success_last.json"
    history_dir.mkdir(parents=True, exist_ok=True)

    def _report(run_no: int, *, success: bool, domain: str) -> dict:
        return {
            "run_id": f"selector_quality_repair__demo_{run_no}",
            "generated_at": f"2026-04-14T0{run_no}:00:00Z",
            "inputs": {
                "as_of_date": "2026-04-14",
                "trader_types": ["stable", "trend"],
                "retrain_paired_control_run_id": f"pair_demo_{run_no}",
                "retrain_paired_control_role": "baseline_shared",
            },
            "experiment_accounting": {
                "experiment_domain": domain,
                "shared_label_domain_experiment": "l2_industry_neutral_off_all" if domain == "label_domain" else "",
                "feature_delta_summary": {
                    "excluded_feature_groups": ["stock_behavior_daily_frame"] if domain == "factor_domain" else [],
                    "excluded_features": [],
                    "effective_scope_delta_traders": ["stable"] if domain == "factor_domain" else [],
                },
            },
            "retrain_result": {
                "success": success,
                "paired_control_run_id": f"pair_demo_{run_no}",
                "paired_control_role": "baseline_shared",
                "manifest_path": f"runtime_data/stock_selection_lgbm_ranker/demo_{run_no}.json",
                "training_profile_id": f"profile_demo_{run_no}",
                "stock_selection_quality_history_path": f"runtime_data/stock_selection_quality_history/demo_{run_no}.json",
            },
        }

    _write_json(history_dir / "2026-04-14__r1.json", _report(1, success=True, domain="factor_domain"))
    _write_json(history_dir / "2026-04-14__r2.json", _report(2, success=False, domain="label_domain"))
    _write_json(history_dir / "2026-04-14__r3.json", _report(3, success=True, domain="label_domain"))
    _write_json(history_dir / "2026-04-14__r4.json", _report(4, success=True, domain="mixed_domain"))
    _write_json(history_dir / "2026-04-14__r5.json", _report(5, success=True, domain="factor_domain"))

    out = repair_tool._update_recent_success_index(
        repair_history_dir=history_dir,
        output_path=output_path,
        keep_count=3,
    )

    assert output_path.exists()
    assert out["keep_count"] == 3
    assert [row["run_id"] for row in out["rows"]] == [
        "selector_quality_repair__demo_5",
        "selector_quality_repair__demo_4",
        "selector_quality_repair__demo_3",
    ]

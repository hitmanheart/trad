"""
文件路径：tests/unit/tools/test_show_stock_selection_quality_summary.py
文件名：test_show_stock_selection_quality_summary.py
文件职责：
- 验证 ICIR CLI 摘要会明确输出来源边界与 horizon 样本边界；
- 防止后续又把 latest 缺少 60d 误写成"能力缺失"。
"""

from __future__ import annotations

from tools.show_stock_selection_quality_summary import _print_text_summary


def test_print_text_summary_surfaces_source_and_missing_horizon_notes(capsys) -> None:
    payload = {
        "as_of_date": "2026-04-03",
        "window_start": "2026-03-20",
        "window_end": "2026-04-03",
        "feature_set_version": "candidate_history_live_scores",
        "label_family_version": "label_v7",
        "training_profile_id": "profile_demo",
        "source": "candidate_history_live_scores",
        "execution_mode": "candidate_history_backfill",
        "canonical_horizons_days": [5, 10, 20, 60],
        "by_trader": {
            "stable": {
                "candidate_pool_stats": {
                    "avg_candidate_count": 10,
                    "min_candidate_count": 8,
                    "max_candidate_count": 12,
                    "coverage_days": 3,
                },
                "rank_ic_by_horizon": {
                    "5d": {
                        "rank_ic_mean": 0.11,
                        "ic_ir": 0.9,
                        "positive_rate": 0.66,
                        "sample_days": 3,
                    },
                    "60d": {
                        "rank_ic_mean": 0.0,
                        "ic_ir": 0.0,
                        "positive_rate": 0.0,
                        "sample_days": 0,
                    }
                },
                "topk_quality_by_horizon": {
                    "5d": {
                        "avg_return": 0.02,
                        "q10_return": -0.01,
                        "max_loss": -0.03,
                    },
                    "60d": {
                        "avg_return": 0.0,
                        "q10_return": 0.0,
                        "max_loss": 0.0,
                    }
                },
            }
        },
    }

    _print_text_summary(payload)

    out = capsys.readouterr().out
    assert "source: candidate_history_live_scores" in out
    assert "source_hint: 这份 latest 更贴近线上最近候选排序质量" in out
    assert "horizon_hint: latest 暂缺 10d, 20d, 60d" in out
    assert "adopt_priority_weighted: 先看按 trader 风格加权的 5d/10d/20d/60d topk_avg_return" in out
    assert "adopt_priority_breadth: 再看前排整体宽口径" in out
    assert "adopt_priority_gate: 同时看 profitability_gate / mean_cand_minus_eq_ret" in out
    assert "adopt_priority_soft: 对 stable/trend 重点补看 20d/60d，对 opportunistic/explorer 重点补看 5d/10d" in out
    assert "adopt_priority_sorting: rank_ic / decile_spread 只做辅助解释" in out
    assert "sample_days=3" in out


def test_print_text_summary_surfaces_selector_acceptance_summary(capsys) -> None:
    payload = {
        "as_of_date": "2026-04-15",
        "window_start": "2026-04-01",
        "window_end": "2026-04-15",
        "feature_set_version": "candidate_history_live_scores",
        "label_family_version": "label_v9",
        "training_profile_id": "profile_selector_demo",
        "source": "candidate_history_live_scores",
        "execution_mode": "candidate_history_backfill",
        "canonical_horizons_days": [5, 10, 20, 60],
        "by_trader": {
            "opportunistic": {
                "candidate_pool_stats": {
                    "avg_candidate_count": 18,
                    "min_candidate_count": 14,
                    "max_candidate_count": 22,
                    "coverage_days": 6,
                },
                "rank_ic_by_horizon": {
                    "5d": {
                        "rank_ic_mean": 0.12,
                        "ic_ir": 1.2,
                        "positive_rate": 0.66,
                        "sample_days": 6,
                    }
                },
                "topk_quality_by_horizon": {
                    "5d": {
                        "avg_return": 0.031,
                        "q10_return": -0.012,
                        "max_loss": -0.041,
                    }
                },
            }
        },
    }
    repair_payload = {
        "acceptance_protocol": {
            "version": "selector_money_first_v2",
            "summary_line": "先看按 trader 风格加权的 5d/10d/20d/60d 真钱层，再看前排整体宽口径，再看整体股票池三档状态，回撤低权重，最后才看排序解释。",
        },
        "acceptance_summary": {
            "status": "weighted_money_ready",
            "summary_line": "当前目标 trader 加权真钱层为正，整体股票池未触发红线。",
            "final_score_layer": {
                "status": "weighted_money_ready",
                "summary_line": "综合总分最高=opportunistic(+0.0198)",
                "overall_mean_score": 0.0198,
                "by_trader": [
                    {
                        "trader_type": "opportunistic",
                        "rank": 1,
                        "weighted_total_score": 0.0198,
                        "weighted_top10_avg_return": 0.0285,
                        "pool_status": "healthy_or_improving",
                    }
                ],
            },
            "weighted_money_layer": {
                "by_trader": [
                    {
                        "trader_type": "opportunistic",
                        "weighted_money_layer": {
                            "weighted_top10_avg_return": 0.0285,
                            "status": "improving_or_flat",
                        },
                        "breadth_layer": {"status": "positive_or_flat"},
                        "pool_health_layer": {"status": "healthy_or_improving"},
                        "weighted_total_score": 0.0198,
                    }
                ]
            },
        },
    }

    _print_text_summary(payload, trader_filter="opportunistic", repair_payload=repair_payload)

    out = capsys.readouterr().out
    assert "selector_acceptance:" in out
    assert "acceptance_protocol: version=selector_money_first_v2" in out
    assert "acceptance_summary: status=weighted_money_ready" in out
    assert "acceptance_final_score: status=weighted_money_ready" in out
    assert "final_score[opportunistic]: rank=1" in out
    assert "acceptance[opportunistic]: weighted_top10=0.0285" in out
    assert "total_score=0.0198" in out
    assert "pool_status=healthy_or_improving" in out


def test_print_text_summary_surfaces_selector_scope_summary(capsys) -> None:
    payload = {
        "as_of_date": "2026-04-15",
        "window_start": "2026-04-01",
        "window_end": "2026-04-15",
        "feature_set_version": "candidate_history_live_scores",
        "label_family_version": "label_v9",
        "training_profile_id": "profile_selector_demo",
        "source": "candidate_history_live_scores",
        "execution_mode": "candidate_history_backfill",
        "canonical_horizons_days": [5, 10, 20, 60],
        "by_trader": {},
    }
    repair_payload = {
        "reference_classification": {
            "reference_kind": "paired_control_formal_reference",
        },
        "paired_control_plan": {
            "enabled": True,
            "paired_control_role": "stable_only_delta",
            "paired_control_run_id": "pair_demo_scope_001",
        },
        "inputs": {
            "retrain_effective_feature_scope_spec_by_trader": {
                "scope_decision_note": "只改 stable，其余 trader 强制回 shared baseline。",
            }
        },
        "retrain_result": {
            "training_parameter_snapshot": {
                "scope_evidence_run_ids": ["scope_run_001", "scope_run_002"],
            },
            "feature_scope_by_trader": {
                "stable": "stable_scope_v2",
                "trend": "shared_scope_all_traders",
            },
            "feature_scope_details_by_trader": {
                "stable": {
                    "excluded_feature_groups": ["stock_behavior_daily_frame"],
                    "excluded_features": ["crash_tail_ratio_20d"],
                    "fit_reason": "减少尾部噪声暴露",
                    "expected_money_improvement": "稳定型少踩大回撤票",
                    "risk_guardrail": "不能明显伤害 trend",
                },
                "trend": {
                    "excluded_feature_groups": [],
                    "excluded_features": [],
                },
            },
        },
    }

    _print_text_summary(payload, repair_payload=repair_payload)

    out = capsys.readouterr().out
    assert "selector_scope:" in out
    assert "reference_kind=paired_control_formal_reference" in out
    assert "paired_control_role=stable_only_delta" in out
    assert "paired_control_run_id=pair_demo_scope_001" in out
    assert "scope_decision_note: 只改 stable，其余 trader 强制回 shared baseline。" in out
    assert "scope_evidence_run_ids: scope_run_001, scope_run_002" in out
    assert "scope[stable]: scope_id=stable_scope_v2" in out
    assert "excluded_groups=1" in out
    assert "excluded_features=1" in out
    assert "fit_reason=减少尾部噪声暴露" in out
    assert "shared_dataset_cache:" in out


def test_print_text_summary_surfaces_selector_cache_summary(capsys, tmp_path) -> None:
    payload = {
        "as_of_date": "2026-04-15",
        "window_start": "2026-04-01",
        "window_end": "2026-04-15",
        "feature_set_version": "candidate_history_live_scores",
        "label_family_version": "label_v9",
        "training_profile_id": "profile_selector_demo",
        "source": "candidate_history_live_scores",
        "execution_mode": "candidate_history_backfill",
        "canonical_horizons_days": [5, 10, 20, 60],
        "by_trader": {},
    }
    cache_root = tmp_path / "runtime_data" / "tmp" / "selector_quality_repair" / "shared_dataset_build_cache"
    cache_dir = cache_root / "pair_demo__12345678"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "demo.bin").write_bytes(b"a" * 1024)
    repair_payload = {
        "inputs": {"paired_control_history_keep_runs": 6},
        "paired_control_retention": {
            "kept_paired_control_run_ids": ["pair_demo_scope_001"],
            "pruned_shared_dataset_cache_dirs": [],
        },
        "retrain_result": {
            "shared_dataset_build_reuse": {
                "cache_root": str(cache_root),
            }
        },
    }

    _print_text_summary(payload, repair_payload=repair_payload)

    out = capsys.readouterr().out
    assert "cache_summary: keep_runs=6" in out
    assert "dir_count=1" in out
    assert "cache_kept_runs: pair_demo_scope_001" in out

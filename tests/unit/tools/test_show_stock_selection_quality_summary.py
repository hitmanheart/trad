"""
文件路径：tests/unit/tools/test_show_stock_selection_quality_summary.py
文件名：test_show_stock_selection_quality_summary.py
文件职责：
- 验证 ICIR CLI 摘要会明确输出来源边界与 horizon 样本边界；
- 防止后续又把 latest 缺少 60d 误写成“能力缺失”。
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
    assert "adopt_priority_hard: 先看 20d/60d topk_avg_return" in out
    assert "adopt_priority_gate: 同时看 profitability_gate / mean_cand_minus_eq_ret" in out
    assert "adopt_priority_soft: 再看 5d/10d topk_avg_return" in out
    assert "adopt_priority_sorting: rank_ic / decile_spread 只做辅助解释" in out
    assert "sample_days=3" in out

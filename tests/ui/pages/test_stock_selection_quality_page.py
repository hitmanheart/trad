from __future__ import annotations

from unittest.mock import MagicMock, patch


def test_stock_selection_quality_page_renders_selector_acceptance_summary() -> None:
    from zui.pages.stock_selection_quality_page import StockSelectionQualityPage

    view_model = {
        "status": "ready",
        "path": "runtime_data/stock_selection_quality_last.json",
        "weekly_rollup_path": "runtime_data/stock_selection_quality_weekly_rollup_last.json",
        "regime_slice_path": "runtime_data/stock_selection_quality_regime_slice_last.json",
        "factor_governance_path": "runtime_data/stock_selection_factor_governance_last.json",
        "selector_quality_repair_path": "runtime_data/stock_selector_quality_repair_last.json",
        "as_of_date": "2026-04-15",
        "window_start": "2026-04-01",
        "window_end": "2026-04-15",
        "training_profile_id": "profile_demo",
        "feature_set_version": "feature_v1",
        "feature_set_lifecycle": "history_only",
        "feature_set_history_only": True,
        "label_family_version": "label_v1",
        "source": "stock_selection_history_live_scores",
        "execution_mode": "live_selector_history_topk_posterior",
        "source_human_summary": {},
        "canonical_horizons": ["5d", "10d", "20d", "60d"],
        "available_horizons": ["5d", "10d"],
        "missing_horizons": ["20d", "60d"],
        "traders": [],
        "horizons": [],
        "feature_groups": [],
        "weekly_rollup_rows": [],
        "weekly_rollup_windows": [],
        "weekly_rollup_summary": {},
        "regime_slice_rows": [],
        "regime_slice_kinds": [],
        "regime_slice_summary": {},
        "factor_governance_groups": [],
        "factor_governance_details": [],
        "factor_governance_summary": {},
        "factor_governance_human_summary": {},
        "selector_acceptance_protocol": {
            "version": "selector_money_first_v2",
            "summary_line": "先看按 trader 风格加权的 5d/10d/20d/60d 真钱层。",
        },
        "selector_acceptance_summary": {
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
                        "weighted_status": "improving_or_flat",
                        "breadth_status": "positive_or_flat",
                        "pool_status": "healthy_or_improving",
                    }
                ],
            },
        },
        "selector_acceptance_rows": [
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
        ],
        "selector_scope_summary": {
            "reference_kind": "paired_control_formal_reference",
            "paired_control_role": "stable_only_delta",
            "paired_control_run_id": "pair_demo_scope_001",
            "target_trader": "stable",
            "target_traders": [],
            "scope_decision_note": "只改 stable，其余 trader 保持 shared baseline。",
            "scope_evidence_run_ids": ["scope_run_001"],
        },
        "selector_scope_rows": [
            {
                "trader_type": "stable",
                "scope_id": "stable_scope_v2",
                "excluded_group_count": 1,
                "excluded_feature_count": 1,
                "fit_reason": "减少尾部噪声暴露",
                "expected_money_improvement": "稳定型少踩大回撤票",
                "risk_guardrail": "不能明显伤害 trend",
            }
        ],
        "selector_cache_summary": {
            "cache_root": "runtime_data/tmp/selector_quality_repair/shared_dataset_build_cache",
            "keep_run_count": 6,
            "cache_dir_count": 1,
            "total_size_bytes": 2048,
            "rows": [{"cache_key": "pair_demo__12345678", "size_bytes": 2048}],
            "kept_paired_control_run_ids": ["pair_demo_scope_001"],
            "pruned_shared_dataset_cache_dirs": [],
        },
        "intervention_summary": {},
        "metadata": {
            "all_requested_traders_mature": True,
            "selector_version_ids_observed": ["selector_demo"],
            "recent_mature_window_by_trader": {
                "explorer": {
                    "label_maturity_horizon_days": 60,
                    "mature_signal_days": 5,
                    "window_start": "2026-03-01",
                    "window_end": "2026-04-15",
                }
            },
        },
        "raw": {},
        "weekly_rollup_status": "ok",
        "regime_slice_status": "ok",
        "factor_governance_status": "ok",
        "selector_quality_repair_status": "review_required",
    }

    with (
        patch("zui.pages.stock_selection_quality_page.build_stock_selection_quality_view_model", return_value=view_model),
        patch("zui.pages.stock_selection_quality_page.st") as mock_st,
    ):
        mock_st.expander.return_value = MagicMock()
        page = StockSelectionQualityPage()
        page.render_content()

    markdown_calls = [str(call.args[0]) for call in mock_st.markdown.call_args_list if call.args]
    write_calls = [str(call.args[0]) for call in mock_st.write.call_args_list if call.args]
    assert any("Selector 风格加权验收" in item for item in markdown_calls)
    assert any("Selector 范围 / 配对实验" in item for item in markdown_calls)
    assert any("共享构建缓存" in item for item in markdown_calls)
    assert any("weighted_money_ready" in item for item in write_calls)
    assert any("综合总分最高=opportunistic" in item for item in write_calls)
    assert any("pair_demo_scope_001" in item for item in write_calls)
    assert mock_st.dataframe.called
    rendered_frames = [call.args[0] for call in mock_st.dataframe.call_args_list if call.args]
    assert any("完整标签成熟期（最长后验）" in frame.columns for frame in rendered_frames)

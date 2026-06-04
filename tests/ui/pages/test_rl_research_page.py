"""
文件路径：tests/ui/pages/test_rl_research_page.py
文件名：test_rl_research_page.py
文件职责：验证 RL研究专项页的只读研究边界展示与页面 render 缓存行为。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


def _mock_columns(count: int) -> list[MagicMock]:
    return [MagicMock() for _ in range(int(count))]


def test_rl_research_page_track_result_texts_use_fixed_templates() -> None:
    from zui.pages.rl_research_page import (
        _d_track_result_text,
        _r_track_result_text,
        _s_track_result_text,
        _t_track_result_text,
    )

    t_text = _t_track_result_text(
        {
            "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件。",
            "formal_active_scheduler_status": "wired_scheduler_only_formal_active",
        }
    )
    s_text = _s_track_result_text({"summary_line": "S轨长窗没有证实整体收益改善。", "metrics_text": "window_count=120"})
    r_text = _r_track_result_text(
        {"summary_line": "R轨真实训练没有证成可上线价值。"},
        {"traders_compared": 4, "candidate_better_count": 0, "candidate_worse_count": 3, "candidate_mixed_count": 1},
    )
    d_text = _d_track_result_text({"summary_line": "D轨已有解释层 research-only 证据。", "latest_compare_text": "delta_future_return_5d_mean=-0.026"})

    assert t_text.startswith("复核摘要：")
    assert "｜自动入口状态：" in t_text
    assert s_text.startswith("研究结果：")
    assert "｜长窗指标：" in s_text
    assert r_text.startswith("训练结论：")
    assert "｜同窗对比：" in r_text
    assert d_text.startswith("解释结果：")
    assert "｜对比补充：" in d_text


def test_rl_research_page_renders_distribution_pre_review_sections() -> None:
    from zui.pages.rl_research_page import RlResearchPage

    view_model = {
        "status": "ready",
        "generated_at": "2026-05-31T08:00:00Z",
        "case_meta": {
            "as_of_date": "2026-05-30",
            "source_lane": "research_only",
            "facts_only": True,
        },
        "whitelist_rows": [{"key": "distribution_t_track_formal_pre_review", "scope": "research_only"}],
        "formal_only_rows": [{"key": "formal_trading_plan", "scope": "formal_only"}],
        "stable_env_shadow": {
            "status": "ready",
            "hint": "shadow_only",
            "no_behavior_change": True,
            "facts_only": True,
            "formal_consumers_changed": False,
            "usage_boundary": "shadow_only",
        },
        "step_c_next_apply_candidate": {
            "field": "distribution_risk_fact",
            "status": "pending_review",
            "apply_path": "readonly_or_zero_behavior",
            "apply_path_status": "research_only",
            "headline": "当前只允许研究态观察。",
            "path_human_read": "不能读作正式交易放行。",
            "source_of_truth": "runtime_data/research/step_c_next_apply_candidate_last.json",
        },
        "step_c_review_rows": [{"field": "distribution_risk_fact", "status": "research_only"}],
        "offline_compare_cards": [],
        "distribution_phase5_cards": [],
        "distribution_r_track_pre_review_cards": [
            {
                "status": "ready",
                "review_status": "ready_for_isolated_ablation_design",
                "ready_for_isolated_ablation_design": True,
                "summary_line": "R轨已具备进入 isolated ablation 设计的只读条件。",
                "blocking_reasons": "-",
                "recommended_feature_pack": "distribution_risk_score、confidence_score",
                "deferred_features": "dragon_tiger_sell_pressure_score",
                "feature_rows_text": "distribution_risk_score:ready、confidence_score:ready",
                "thresholds_text": "replayed_window_count=120、candidate_ready_count=24",
                "next_actions": ["只允许继续做 isolated/no-write 研究设计。"],
            }
        ],
        "distribution_r_track_no_write_ablation_cards": [],
        "distribution_r_track_isolated_training_spec_cards": [],
        "distribution_r_track_isolated_training_result_cards": [
            {
                "status": "ready_for_manual_result_review",
                "review_status": "ready_for_manual_result_review",
                "ready_for_manual_result_review": True,
                "ready_for_expansion_discussion": False,
                "ready_for_formal_promotion": False,
                "formal_use_allowed": False,
                "usage_boundary": "research_only/result_readout",
                "claim_boundary": "isolated_training_result_readout_only",
                "summary_line": "R轨首轮 stable+trend 隔离训练已完成且保持隔离边界；当前可进入人工结果复核，但暂不建议直接扩圈。",
                "blocking_reasons": "-",
                "requested_traders": "stable、trend",
                "completed_traders": "stable、trend",
                "failed_traders": "-",
                "minimum_pass_traders": "stable",
                "isolation_breach_traders": "-",
                "completed_trader_count": "2",
                "failed_trader_count": "0",
                "minimum_pass_trader_count": "1",
                "must_not_read_as": "formal_rl_promotion_decision、formal_rl_cutover",
                "next_actions": ["当前只允许人工复核 stable+trend 隔离结果。"],
                "trader_rows": [
                    {
                        "trader_type": "stable",
                        "success": "是",
                        "manifest_status": "completed",
                        "isolation_boundary_preserved": "是",
                        "minimum_pass_conditions_met": "是",
                        "quality_gate_passed": "是",
                        "compare_quality_gate_passed": "是",
                        "promotion_decision": "keep_incumbent",
                        "registry_write_skip_reason": "registry_write_disabled",
                        "serving_snapshot_status": "skipped",
                        "profitability_after_fee": "0.0180",
                        "risk_adjusted_return_mean": "0.7200",
                        "max_drawdown_mean": "-0.1000",
                        "turnover_cost_ratio": "0.0042",
                    }
                ],
            }
        ],
        "distribution_r_track_baseline_compare_cards": [
            {
                "status": "ready_for_manual_baseline_compare_review",
                "review_status": "ready_for_manual_baseline_compare_review",
                "ready_for_manual_review": True,
                "summary_line": "R轨 baseline vs candidate 同窗对比已就绪，可人工复核开/不开 R 的同窗差异。",
                "blocking_reasons": "-",
                "candidate_readout_path": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json",
                "baseline_registry_path": "runtime_data/trader_rl_incumbent_registry.json",
                "bootstrap_registry_path": "runtime_data/trader_rl_bootstrap_incumbent_registry.json",
                "traders_compared": "stable、trend",
                "candidate_trader_count": "2",
                "baseline_available_trader_count": "2",
                "baseline_missing_trader_count": "0",
                "candidate_better_count": "1",
                "candidate_worse_count": "0",
                "candidate_mixed_count": "1",
                "all_baseline_available": "是",
                "compare_rows": [
                    {
                        "trader_type": "stable",
                        "baseline_available": "是",
                        "baseline_source": "runtime_data/trader_rl_incumbent_registry.json",
                        "verdict": "candidate_better",
                        "summary_line": "candidate 在多数指标上优于基线",
                        "candidate_profitability_after_fee": "0.0180",
                        "baseline_profitability_after_fee": "0.0100",
                        "delta_profitability_after_fee": "0.0080",
                        "candidate_risk_adjusted_return_mean": "0.7200",
                        "baseline_risk_adjusted_return_mean": "0.6800",
                        "delta_risk_adjusted_return_mean": "0.0400",
                        "candidate_max_drawdown_mean": "-0.1000",
                        "baseline_max_drawdown_mean": "-0.1200",
                        "delta_max_drawdown_mean": "0.0200",
                        "candidate_win_rate_mean": "0.6000",
                        "baseline_win_rate_mean": "0.5500",
                        "delta_win_rate_mean": "0.0500",
                        "candidate_turnover_cost_ratio": "0.0040",
                        "baseline_turnover_cost_ratio": "0.0050",
                        "delta_turnover_cost_ratio": "-0.0010",
                    }
                ],
                "next_actions": ["先人工看 compare_rows，再判断是否推进正式链。"],
            }
        ],
        "distribution_d_track_formal_pre_review_cards": [
            {
                "review_status": "ready_for_manual_formal_explanation_review",
                "ready_for_manual_formal_review": True,
                "manual_signoff_required": True,
                "recommended_usage_boundary": "research_only_explanation_input",
                "summary_line": "D轨已有解释层 research-only 证据。",
                "blocking_reasons": "-",
                "thresholds_text": "replayed_window_count>=120",
                "latest_compare_text": "delta_future_return_5d_mean=-0.026",
                "medium_hint_text": "reduce_hint_dominant=true",
                "next_actions": ["仅作为人工正式复核输入，不接 held/exit 执行链"],
            }
        ],
        "distribution_t_track_pre_review_cards": [
            {
                "review_status": "ready_for_manual_formal_candidate_review",
                "recommended_usage_boundary": "formal_candidate",
                "formal_candidate_ready": True,
                "manual_signoff_required": True,
                "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件；当前 09:00 scheduler-only formal_active 自动入口已固定接线，人工签出提示只服务手动受控入口。",
                "formal_active_ready": False,
                "candidate_preview_status": "ready",
                "candidate_preview_adjustment_status": "final_generated_formal_candidate",
                "candidate_preview_default_boundary": "default_kept_on_baseline",
                "active_preview_status": "ready",
                "active_preview_adjustment_status": "final_applied_formal",
                "candidate_preview_fact_path": "runtime_data/research/distribution_risk_fact_last.json",
                "candidate_preview_fact_snapshot_path": "",
                "active_preview_fact_path": "runtime_data/research/distribution_risk_fact_last.json",
                "active_preview_fact_snapshot_path": "",
                "formal_active_scheduler_status": "wired_scheduler_only_formal_active",
                "formal_active_scheduler_human_read": "当前 09:00 自动任务已固定走 scheduler-only formal_active 入口；若 pre-review 或边界护栏不满足，执行端仍会自动降级。",
                "blocking_reasons": "-",
                "thresholds_text": "window_count>=120",
                "next_actions": ["09:00 自动入口已接上；人工签出提示只服务手动受控入口。"],
            }
        ],
        "rl_input_boundary": {
            "removed_now": ["rl_profitability_summary"],
            "retained_now": ["step_c_shadow_summary"],
        },
    }

    with (
        patch("zui.pages.rl_research_page.build_rl_research_view_model", return_value=view_model),
        patch("zui.pages.rl_research_page.st") as mock_st,
    ):
        mock_st.columns.side_effect = _mock_columns
        page = RlResearchPage()
        page.render_content()

    warning_calls = [str(call.args[0]) for call in mock_st.warning.call_args_list if call.args]
    markdown_calls = [str(call.args[0]) for call in mock_st.markdown.call_args_list if call.args]
    write_calls = [str(call.args[0]) for call in mock_st.write.call_args_list if call.args]
    caption_calls = [str(call.args[0]) for call in mock_st.caption.call_args_list if call.args]
    metric_labels = [str(call.args[0]) for call in mock_st.metric.call_args_list if call.args]
    info_calls = [str(call.args[0]) for call in mock_st.info.call_args_list if call.args]

    assert any("只读展示" in text and "正式交易结论" in text for text in warning_calls)
    assert any("一页读懂" in text for text in markdown_calls)
    assert any("T轨结论" in text for text in metric_labels)
    assert any("S轨结论" in text for text in metric_labels)
    assert any("R轨结论" in text for text in metric_labels)
    assert any("D轨结论" in text for text in metric_labels)
    assert any("D轨人工解释复核边界（只读）" in text for text in markdown_calls)
    assert any("R轨 隔离消融预检（isolated ablation pre-review，只读）" in text for text in markdown_calls)
    assert any("R轨 隔离训练结果读板（isolated training result readout，只读）" in text for text in markdown_calls)
    assert any("T轨手动入口边界说明（只读）" in text for text in markdown_calls)
    assert any("当前主线结论（先看这个）" in text for text in markdown_calls)
    assert any("T轨已具备进入 formal_candidate 的人工复核条件" in text for text in write_calls)
    assert any("R轨当前结论：4 个 Trader 修复后真实隔离训练都没有证成可上线收益" in text for text in info_calls)
    assert any("09:00 自动正式修订已在生产链固定运行" in text for text in info_calls)
    assert any("09:00自动入口" in text for text in write_calls)
    assert any("R轨已具备进入 isolated ablation 设计的只读条件" in text for text in write_calls)
    assert any("只允许继续做 isolated/no-write 研究设计" in text for text in write_calls)
    assert any("R轨首轮 stable+trend 隔离训练已完成且保持隔离边界" in text for text in write_calls)
    assert any("R轨 baseline vs candidate 同窗对比已就绪，可人工复核开/不开 R 的同窗差异" in text for text in write_calls)
    assert any("当前只允许人工复核 stable+trend 隔离结果" in text for text in write_calls)
    assert any("仅作为人工正式复核输入，不接 held/exit 执行链" in text for text in write_calls)
    assert any("不能解读为: formal_rl_promotion_decision、formal_rl_cutover" in text for text in caption_calls)
    assert any("特征状态: distribution_risk_score:ready、confidence_score:ready" in text for text in caption_calls)
    assert any("阈值: replayed_window_count=120、candidate_ready_count=24" in text for text in caption_calls)
    assert any("R轨 基线 vs 候选同窗对比（baseline vs candidate，只读）" in text for text in markdown_calls)
    assert any("复核状态" in text for text in metric_labels)
    assert any("候选更好数" in text for text in metric_labels)


def test_render_rl_research_page_reuses_cached_instance(monkeypatch) -> None:
    from zui.pages import page_renders

    class _FakeStreamlit:
        def __init__(self) -> None:
            self.session_state: dict[str, object] = {}

    instances: list[object] = []
    render_calls: list[str] = []

    class _FakePage:
        def __init__(self) -> None:
            instances.append(self)

        def render(self) -> None:
            render_calls.append("render")

    fake_st = _FakeStreamlit()
    monkeypatch.setattr(page_renders, "st", fake_st)

    with patch("zui.pages.rl_research_page.RlResearchPage", _FakePage):
        page_renders.render_rl_research_page()
        page_renders.render_rl_research_page()

    assert len(instances) == 1
    assert render_calls == ["render", "render"]
    assert "page_instance_rl_research" in fake_st.session_state

"""
文件路径：tests/unit/test_promotion_review_cognitive_readout.py
文件名：test_promotion_review_cognitive_readout.py
文件职责：验证晋升审核页会按 window_end 读取复盘案卷、长期记忆与质量摘要。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zui.pages.promotion_review_page import (
    _build_review_cognitive_display_blocks,
    _build_review_cognitive_summary,
    _format_backtest_validity_line,
    _load_review_case_pack_snapshot,
    _load_review_memory_snapshot,
    _load_rl_attribution_snapshot,
    _load_strategy_quality_snapshot,
    _status_text,
)
from zui.pages.stock_selection_info_page import (
    _load_current_selector_training_readout,
    _select_quality_horizon_key,
)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_promotion_review_status_text_humanizes_common_codes() -> None:
    assert _status_text("ok") == "正常"
    assert _status_text("pending_review") == "等待人工审核"
    assert _status_text("fail") == "失败"
    assert _status_text("") == "暂缺"


@pytest.mark.parametrize("page_name", ["overview", "promotion"])
@pytest.mark.parametrize("memory_date,quality_date", [
    ("2026-08-26", "2026-09-01"),
    ("2026-10-16", "2026-10-16"),
    (None, None),
])
def test_cognitive_snapshot_fallback_labels_each_content_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    page_name: str, memory_date: str | None, quality_date: str | None,
) -> None:
    from zui.pages import promotion_review_page as promotion, system_overview_page as overview

    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "review"
    monkeypatch.setattr(promotion, "REVIEW_ROOT", review_root)
    memory: dict[str, object] = {
        "as_of_date": memory_date,
        "generated_at": "2026-10-16T12:00:00Z",
        "active_experience_warnings": [{"summary": "旧经验", "last_hit_date": "2026-01-01"}],
    }
    quality: dict[str, object] = {
        "as_of_date": quality_date,
        "summary": {"primary_focus_code": "sample", "primary_focus_summary": "旧修复建议"},
    }
    _write_json(review_root / "review_memory_last.json", memory)
    _write_json(review_root / "strategy_quality_last.json", quality)
    protected = {p: p.read_bytes() for p in review_root.glob("*.json")}
    for _ in range(2):
        if page_name == "overview":
            summary = overview._build_cognitive_readout_summary(
                review_memory=overview._load_review_memory_snapshot(),
                strategy_quality=overview._load_strategy_quality_snapshot(),
            )
            display = overview._build_cognitive_readout_display_blocks(summary)
        else:
            summary = promotion._build_review_cognitive_summary(
                review_case_pack={"case_meta": {"as_of_date": "2026-10-16"}},
                review_memory=promotion._load_review_memory_snapshot(as_of_date="2026-10-16"),
                strategy_quality=promotion._load_strategy_quality_snapshot(as_of_date="2026-10-16"),
            )
            display = promotion._build_review_cognitive_display_blocks(summary)
        assert summary["warning_count"] == 1
        assert f"日期={memory_date or 'unavailable'}" in str(display["warning_header"])
        assert f"日期={quality_date or 'unavailable'}" in str(display["primary_focus_line"])
        assert "当前" not in str(display["primary_focus_line"])
        assert "开盘前" not in str(display["warning_header"])
        assert f"日期={memory_date or 'unavailable'}" in str(display["source_caption"])
        assert f"日期={quality_date or 'unavailable'}" in str(display["source_caption"])
        assert all(p.read_bytes() == content for p, content in protected.items())


@pytest.mark.parametrize("payload,expected_date", [
    ({"window_end": "2026-10-16", "inputs": {"offline_eval_window_end": "2026-09-30"}}, "2026-10-16"),
    ({"inputs": {"offline_eval_window_end": "2026-10-16"}}, "2026-10-16"),
    ({}, None),
])
def test_promotion_render_passes_displayed_evidence_window_to_review_loader(
    monkeypatch: pytest.MonkeyPatch, payload: dict[str, object], expected_date: str | None,
) -> None:
    from unittest.mock import MagicMock

    from zui.pages import promotion_review_page as page_module

    fake_st = MagicMock()
    fake_st.button.return_value = False
    fake_st.columns.side_effect = lambda count: [MagicMock() for _ in range(count)]
    monkeypatch.setattr(page_module, "st", fake_st)
    monkeypatch.setattr(page_module, "_read_json", lambda _path: payload)
    monkeypatch.setattr(page_module, "promotion_evidence_item_id", lambda _payload: "test")
    monkeypatch.setattr(page_module, "_resolve_current_fair25d_window_end", lambda: None)
    monkeypatch.setattr(page_module, "_render_execution_sanity_summary", lambda _payload: None)
    monkeypatch.setattr(page_module, "_load_team_seat_feedback_review", lambda: None)
    review_loader = MagicMock(side_effect=RuntimeError("review_loader_reached"))
    monkeypatch.setattr(page_module, "_load_review_case_pack_snapshot", review_loader)
    page = page_module.PromotionReviewPage.__new__(page_module.PromotionReviewPage)
    with pytest.raises(RuntimeError, match="review_loader_reached"):
        page.render_content()
    review_loader.assert_called_once_with(as_of_date=expected_date)


def test_current_selector_training_readout_uses_registry_manifest_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    manifest_path = tmp_path / "runtime_data" / "stock_selection_lgbm_ranker" / "demo.json"
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {
            "current": {
                "version_id": "lgbm_ranker__demo",
                "updated_at": "2026-07-16T15:00:00+08:00",
                "metadata": {"manifest_path": "/app/runtime_data/stock_selection_lgbm_ranker/demo.json"},
            },
            "history": [{"version_id": "lgbm_ranker__previous"}],
        },
    )
    _write_json(
        manifest_path,
        {
            "timestamp": "2026-07-16T14:00:00+08:00",
            "as_of_date": "2026-07-15",
            "job_id": "weekly_lgbm__demo",
            "training_profile_id": "profile_demo",
            "models": [
                {
                    "trader_type": "trend",
                    "success": True,
                    "horizon_days": 10,
                    "stock_selection_quality_summary": {
                        "topk_quality_by_horizon": {
                            "10": {"avg_return": 0.12, "positive_rate": 0.6, "avg_max_drawdown": 0.08}
                        },
                        "rank_ic_by_horizon": {"10": {"rank_ic_mean": 0.2, "ic_ir": 1.5, "sample_days": 40}},
                    },
                }
            ],
        },
    )

    readout = _load_current_selector_training_readout()

    assert readout["status"] == "ready"
    assert readout["current_version_id"] == "lgbm_ranker__demo"
    assert readout["previous_version_id"] == "lgbm_ranker__previous"
    assert readout["success_trader_count"] == 1
    rows = readout["rows"]
    assert isinstance(rows, list)
    assert rows[0]["实际评估窗口"] == "10"
    assert rows[0]["Top10 平均收益"] == "12.00%"
    assert rows[0]["平均最大回撤幅度"] == "8.00%"


def test_current_selector_training_readout_uses_nearest_standard_window_when_needed() -> None:
    window = _select_quality_horizon_key(
        topk_by_horizon={"5d": {}, "10d": {}, "20d": {}},
        rank_ic_by_horizon={"5d": {}, "10d": {}, "20d": {}},
        target_horizon=12,
    )

    assert window == "10d"


def test_promotion_review_formats_backtest_validity_with_symbol_samples() -> None:
    line = _format_backtest_validity_line(
        {
            "review_status": "requires_manual_review",
            "manual_review_required": True,
            "reasons": ["delisting_or_inactive_symbol_present"],
            "delisting_affected_count": 1,
            "delisting_affected_symbols_sample": ["000003.SZ"],
            "adj_factor_missing_count": 1,
            "adj_factor_missing_symbols_sample": ["000002.SZ"],
        }
    )

    assert "需人工复核=是" in line
    assert "退市/非上市样例=000003.SZ" in line
    assert "缺复权样例=000002.SZ" in line


def test_promotion_review_loaders_prefer_matching_history_by_window_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-07"
    review_root = tmp_path / "runtime_data" / "review"
    _write_json(
        review_root / "review_case_pack_history" / f"{as_of}__real__demo.json",
        {
            "case_meta": {"case_id": f"{as_of}__real", "as_of_date": as_of, "source_lane": "real"},
            "local_hypothesis_candidates": [{"code": "low_conviction_or_no_valid_order"}],
            "governance_summary": {
                "current_market_env_governance_summary": {
                    "status": "ok",
                    "scope": "current_governance_fact",
                    "summary_boundary": "只读补充当前治理事实，不改写 market_plan_summary.market_env 的历史计划快照。",
                    "as_of_date_max": as_of,
                    "feature_profile": "index_core_v5",
                    "model_feature_count": 16,
                    "model_version_id": "market_env_demo_v5",
                    "daily_facts_pointer_path": "runtime_data/market_env_daily_facts_last.json",
                    "generated_at_utc": "2026-03-07T10:00:00+00:00",
                    "metrics": {
                        "semantic_agreement_rate_mean": 0.31,
                        "turn_capture_rate_mean": 0.22,
                        "calibrated_low_confidence_rate_mean": 0.19,
                        "confidence_overconfidence_rate_mean": 0.02,
                    },
                },
                "distribution_t_track_formal_pre_review": {
                    "review_status": "ready_for_manual_formal_candidate_review",
                    "recommended_usage_boundary": "formal_candidate",
                    "formal_candidate_ready": True,
                    "manual_signoff_required": True,
                    "summary_line": "T轨已具备进入 formal_candidate 的人工复核条件。",
                    "blocking_reasons": [],
                },
                "distribution_d_track_formal_pre_review": {
                    "review_status": "ready_for_manual_formal_explanation_review",
                    "recommended_usage_boundary": "manual_formal_review_only",
                    "ready_for_manual_formal_review": True,
                    "manual_signoff_required": True,
                    "summary_line": "D轨已具备进入人工正式复核的只读条件。",
                    "blocking_reasons": [],
                },
                "distribution_phase5_gate_review": {
                    "status": "ready",
                    "decision_hint": "ready_for_track_specific_manual_review_only",
                    "summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
                    "positive_tracks": ["t_track", "r_track"],
                    "blocker_tracks": [],
                    "caution_tracks": [],
                    "ready_for_manual_review_tracks": ["t_track", "r_track"],
                    "optional_retired_candidate_tracks": ["s_track"],
                    "track_review_summaries": [
                        {
                            "track_id": "t_track",
                            "promotion_view": "long_window_positive_but_still_research_only",
                            "summary_line": "T轨已具备进入 formal_candidate 前的人工研究复核条件。",
                        },
                        {
                            "track_id": "r_track",
                            "promotion_view": "isolated_no_write_ablation_positive_readout",
                            "summary_line": "R轨可进入隔离设计前的人工研究复核。",
                        },
                    ],
                },
            },
        },
    )
    _write_json(
        review_root / "review_memory_history" / f"{as_of}__demo.json",
        {
            "summary": {
                "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            },
            "active_experience_warnings": [
                {
                    "code": "low_conviction_or_no_valid_order",
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "probability_market_top1=trend_down",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 2,
                    "last_hit_date": as_of,
                }
            ]
        },
    )
    _write_json(
        review_root / "strategy_quality_history" / f"{as_of}__demo.json",
        {
            "summary": {
                "case_count": 6,
                "issue_type_count": 2,
                "primary_focus_code": "low_conviction_or_no_valid_order",
                "primary_focus_summary": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "rl_attribution_history" / f"{as_of}__demo.json",
        {
            "status": "ok",
            "global_summary": {
                "headline": "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。",
                "claim_boundary": "该摘要只用于帮助定位 RL 当前最值得优先看的问题层，不替代正式 offline_eval / promotion_evidence 结论。",
                "next_focus": "先按 root_cause_priority 的第一项回跳对应正式证据，再决定是补训练、补执行还是补治理。",
            },
            "root_cause_priority": [
                {
                    "code": "selection_quality_weak",
                    "weight": 0.5,
                    "summary": "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。",
                    "evidence_refs": ["by_trader.stable", "by_trader.trend"],
                }
            ],
            "by_trader": {
                "stable": {
                    "root_cause_code": "selection_quality_weak",
                    "recommended_next_focus": "先回看 `stable` 的 ICIR / 因子治理。",
                }
            },
        },
    )

    case_pack = _load_review_case_pack_snapshot(as_of_date=as_of)
    memory = _load_review_memory_snapshot(as_of_date=as_of)
    quality = _load_strategy_quality_snapshot(as_of_date=as_of)
    rl_attribution = _load_rl_attribution_snapshot(as_of_date=as_of)
    out = _build_review_cognitive_summary(
        review_case_pack=case_pack,
        review_memory=memory,
        strategy_quality=quality,
        rl_attribution=rl_attribution,
    )

    assert out["case_id"] == f"{as_of}__real"
    assert out["warning_count"] == 1
    assert out["primary_focus_code"] == "low_conviction_or_no_valid_order"
    assert out["source_lane_priority_order"] == ["real", "paper", "backfill", "replay"]
    assert out["rl_attribution_headline"] == "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。"
    assert out["local_hypothesis_codes"] == ["low_conviction_or_no_valid_order"]
    assert out["governance_market_env_feature_profile"] == "index_core_v5"
    assert out["governance_market_env_model_feature_count"] == 16
    assert out["governance_market_env_model_version_id"] == "market_env_demo_v5"
    assert out["governance_market_env_semantic_agreement_rate_mean"] == 0.31
    assert out["governance_t_track_review_status"] == "ready_for_manual_formal_candidate_review"
    assert out["governance_t_track_recommended_usage_boundary"] == "formal_candidate"
    assert "governance_d_track_review_status" not in out
    assert "governance_d_track_recommended_usage_boundary" not in out
    assert out["governance_phase5_decision_hint"] == "ready_for_track_specific_manual_review_only"
    assert out["governance_phase5_ready_for_manual_review_tracks"] == ["t_track"]
    assert "review_case_pack_history" in str(out["review_case_pack_path"])
    assert "review_memory_history" in str(out["review_memory_path"])
    assert "strategy_quality_history" in str(out["strategy_quality_path"])
    assert "rl_attribution_history" in str(out["rl_attribution_path"])


def test_build_review_cognitive_display_blocks_locks_user_facing_copy() -> None:
    display = _build_review_cognitive_display_blocks(
        {
            "as_of_date": "2026-03-07",
            "source_lane": "real",
            "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            "local_hypothesis_count": 1,
            "local_hypothesis_codes": ["low_conviction_or_no_valid_order"],
            "primary_focus_summary": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
            "rl_attribution_headline": "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。",
            "rl_attribution_claim_boundary": "该摘要只用于帮助定位 RL 当前最值得优先看的问题层，不替代正式 offline_eval / promotion_evidence 结论。",
            "rl_attribution_next_focus": "先按 root_cause_priority 的第一项回跳对应正式证据，再决定是补训练、补执行还是补治理。",
            "rl_attribution_root_cause_priority": [
                {
                    "code": "selection_quality_weak",
                    "weight": 0.5,
                    "summary": "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。",
                    "evidence_refs": ["by_trader.stable", "by_trader.trend"],
                }
            ],
            "rl_attribution_by_trader": {
                "stable": {
                    "root_cause_code": "selection_quality_weak",
                    "execution_quality_summary": {
                        "evidence_source": "research_policy_raw_seat_local",
                    },
                    "recommended_next_focus": "先回看 `stable` 的 ICIR / 因子治理。",
                }
            },
            "warnings": [
                {
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "probability_market_top1=trend_down",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 2,
                    "last_hit_date": "2026-03-07",
                }
            ],
            "review_case_pack_path": "runtime_data/review/review_case_pack_last.json",
            "review_memory_path": "runtime_data/review/review_memory_last.json",
            "strategy_quality_path": "runtime_data/review/strategy_quality_last.json",
            "rl_attribution_path": "runtime_data/rl_attribution_last.json",
            "governance_market_env_summary_boundary": "只读补充当前治理事实，不改写 market_plan_summary.market_env 的历史计划快照。",
            "governance_market_env_as_of_date_max": "2026-03-07",
            "governance_market_env_feature_profile": "index_core_v5",
            "governance_market_env_model_feature_count": 16,
            "governance_market_env_model_version_id": "market_env_demo_v5",
            "governance_market_env_daily_facts_pointer_path": "runtime_data/market_env_daily_facts_last.json",
            "governance_market_env_generated_at_utc": "2026-03-07T10:00:00+00:00",
            "governance_market_env_semantic_agreement_rate_mean": 0.31,
            "governance_market_env_turn_capture_rate_mean": 0.22,
            "governance_market_env_calibrated_low_confidence_rate_mean": 0.19,
            "governance_market_env_confidence_overconfidence_rate_mean": 0.02,
            "governance_t_track_review_status": "ready_for_manual_formal_candidate_review",
            "governance_t_track_recommended_usage_boundary": "formal_candidate",
            "governance_t_track_formal_candidate_ready": True,
            "governance_t_track_manual_signoff_required": True,
            "governance_t_track_summary_line": "T轨已具备进入 formal_candidate 的人工复核条件。",
            "governance_t_track_blocking_reasons": [],
            "governance_phase5_status": "ready",
            "governance_phase5_decision_hint": "ready_for_track_specific_manual_review_only",
            "governance_phase5_summary_line": "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。",
            "governance_phase5_positive_tracks": ["t_track"],
            "governance_phase5_blocker_tracks": [],
            "governance_phase5_caution_tracks": [],
            "governance_phase5_ready_for_manual_review_tracks": ["t_track"],
            "governance_phase5_optional_retired_candidate_tracks": ["s_track"],
            "governance_phase5_track_review_summaries": [
                {
                    "track_id": "t_track",
                    "promotion_view": "long_window_positive_but_still_research_only",
                    "summary_line": "T轨已具备进入 formal_candidate 前的人工研究复核条件。",
                },
            ],
        }
    )

    assert display["lane_priority_line"] == "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"
    assert display["case_summary_line"] == "- 案卷摘要：复盘日期=2026-03-07；来源链路=正式真实(real)；性质=正式优先；候选原因数=1"
    assert display["hypothesis_line"] == "- 本地候选原因：low_conviction_or_no_valid_order"
    assert display["primary_focus_line"] == "- 快照首要修复点（日期=unavailable）： 近期高频问题是有效订单不足，应优先看信号强度和候选质量。"
    assert display["warning_header"] == "- 快照经验提醒（日期=unavailable）："
    assert display["warning_lines"] == [
        "  - 计划层信号偏弱，说明当前更像观望而不是强行出手。｜影响范围：probability_market_top1=trend_down｜来源：正式真实(real)｜性质：正式优先｜命中次数：2｜最近命中：2026-03-07"
    ]
    assert display["governance_market_env_header"] == "- 案卷治理市场环境（只读）："
    assert display["governance_market_env_summary_line"] == "- 案卷治理市场环境：特征画像=index_core_v5/16维；数据日期=2026-03-07；模型版本=market_env_demo_v5"
    assert display["governance_market_env_metric_line"] == "- 案卷治理关键指标：语义一致率=31.00%；转折捕获=22.00%；校准后低置信度=19.00%；过度自信=2.00%"
    assert display["governance_market_env_boundary_line"] == "- 边界说明：只读补充当前治理事实，不改写 market_plan_summary.market_env 的历史计划快照。"
    assert display["governance_market_env_source_line"] == "- 数据来源：指针文件=runtime_data/market_env_daily_facts_last.json；生成时间=2026-03-07T10:00:00+00:00"
    assert display["distribution_phase5_header"] == "- Phase 5 分轨门槛摘要（只读）："
    assert display["distribution_phase5_summary_line"] == (
        "- Phase 5 案卷结论：状态=ready；决策提示=ready_for_track_specific_manual_review_only；"
        "Phase 5 当前只做 research-only 分轨门槛读板，不产生任何正式放行结论。"
    )
    assert display["distribution_phase5_track_bucket_line"] == (
        "- Phase 5 轨道分层：正向轨道=t_track；可进人工复核轨道=t_track"
    )
    assert display["distribution_phase5_track_lines"] == [
        "  - t_track｜promotion_view=long_window_positive_but_still_research_only｜T轨已具备进入 formal_candidate 前的人工研究复核条件。",
    ]
    assert display["distribution_track_review_header"] == "- 出货风险复核摘要（只读）："
    assert display["distribution_track_review_lines"] == [
        "- T轨 formal pre-review：状态=ready_for_manual_formal_candidate_review；建议边界=formal_candidate；已满足正式候选=true；需要人工签收=true；T轨已具备进入 formal_candidate 的人工复核条件。",
    ]
    assert display["rl_attribution_header"] == "- RL 归因摘要（只读）："
    assert display["rl_attribution_headline_line"] == "  - 快照判断：更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。"
    assert display["rl_attribution_claim_boundary_line"] == "  - 结论边界：该摘要只用于帮助定位 RL 当前最值得优先看的问题层，不替代正式 offline_eval / promotion_evidence 结论。"
    assert display["rl_attribution_next_focus_line"] == "  - 下一步：先按 root_cause_priority 的第一项回跳对应正式证据，再决定是补训练、补执行还是补治理。"
    assert display["rl_attribution_priority_header"] == "- RL 根因优先级："
    assert display["rl_attribution_priority_lines"] == [
        "  - 上游选股质量偏弱｜权重：50%｜更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。"
    ]
    assert display["rl_attribution_trader_header"] == "- RL 按 Trader 提示："
    assert display["rl_attribution_trader_lines"] == [
        "  - stable：上游选股质量偏弱｜执行事实来源：research-only policy RAW 回放｜下一步：先回看 `stable` 的 ICIR / 因子治理。"
    ]
    assert (
        display["source_caption"]
        == "来源：案卷=`runtime_data/review/review_case_pack_last.json`；长期记忆=`runtime_data/review/review_memory_last.json`（日期=unavailable）；策略质量=`runtime_data/review/strategy_quality_last.json`（日期=unavailable）；RL归因=`runtime_data/rl_attribution_last.json`"
    )


def test_build_review_cognitive_summary_and_display_keep_empty_state_clean() -> None:
    out = _build_review_cognitive_summary(
        review_case_pack=None,
        review_memory=None,
        strategy_quality=None,
    )
    display = _build_review_cognitive_display_blocks(out)

    assert out["case_id"] == ""
    assert out["as_of_date"] == ""
    assert out["source_lane"] == ""
    assert out["local_hypothesis_count"] == 0
    assert out["local_hypothesis_codes"] == []
    assert out["warning_count"] == 0
    assert out["warnings"] == []
    assert out["case_count"] == 0
    assert out["issue_type_count"] == 0
    assert out["primary_focus_code"] == ""
    assert out["governance_market_env_feature_profile"] == ""
    assert out["governance_market_env_model_feature_count"] is None
    assert out["review_case_pack_path"] == ""
    assert out["review_memory_path"] == ""
    assert out["strategy_quality_path"] == ""
    assert out["rl_attribution_path"] == ""
    assert display["case_summary_line"] == ""
    assert display["lane_priority_line"] == ""
    assert display["hypothesis_line"] == ""
    assert display["primary_focus_line"] == ""
    assert display["warning_header"] == ""
    assert display["warning_lines"] == []
    assert display["governance_market_env_header"] == ""
    assert display["governance_market_env_summary_line"] == ""
    assert display["governance_market_env_metric_line"] == ""
    assert display["governance_market_env_boundary_line"] == ""
    assert display["governance_market_env_source_line"] == ""
    assert display["distribution_phase5_header"] == ""
    assert display["distribution_phase5_summary_line"] == ""
    assert display["distribution_phase5_track_bucket_line"] == ""
    assert display["distribution_phase5_track_lines"] == []
    assert display["distribution_track_review_header"] == ""
    assert display["distribution_track_review_lines"] == []
    assert display["rl_attribution_header"] == ""
    assert display["rl_attribution_headline_line"] == ""
    assert display["rl_attribution_claim_boundary_line"] == ""
    assert display["rl_attribution_next_focus_line"] == ""
    assert display["rl_attribution_priority_header"] == ""
    assert display["rl_attribution_priority_lines"] == []
    assert display["rl_attribution_trader_header"] == ""
    assert display["rl_attribution_trader_lines"] == []
    assert display["source_caption"] == ""


def test_promotion_review_loaders_fall_back_to_latest_when_history_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    review_root = tmp_path / "runtime_data" / "review"
    _write_json(
        review_root / "review_case_pack_last.json",
        {
            "case_meta": {"case_id": "2026-03-08__real", "as_of_date": "2026-03-08", "source_lane": "real"},
            "local_hypothesis_candidates": [{"code": "latest_only"}],
        },
    )
    _write_json(
        review_root / "review_memory_last.json",
        {
            "summary": {"source_lane_priority_order": ["real", "paper", "backfill", "replay"]},
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有 history 时应回退到 latest。",
                    "scope": "probability_market_top1=trend_up",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 1,
                    "last_hit_date": "2026-03-08",
                }
            ],
        },
    )
    _write_json(
        review_root / "strategy_quality_last.json",
        {
            "summary": {
                "case_count": 1,
                "issue_type_count": 1,
                "primary_focus_code": "latest_only",
                "primary_focus_summary": "没有 history 时应回退到 latest。",
            }
        },
    )

    case_pack = _load_review_case_pack_snapshot(as_of_date="2026-03-07")
    memory = _load_review_memory_snapshot(as_of_date="2026-03-07")
    quality = _load_strategy_quality_snapshot(as_of_date="2026-03-07")

    assert case_pack is not None
    assert memory is not None
    assert quality is not None
    assert str(case_pack.get("_snapshot_path") or "").endswith("review_case_pack_last.json")
    assert str(memory.get("_snapshot_path") or "").endswith("review_memory_last.json")
    assert str(quality.get("_snapshot_path") or "").endswith("strategy_quality_last.json")

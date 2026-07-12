"""
文件路径：tests/unit/test_system_overview_cognitive_readout.py
文件名：test_system_overview_cognitive_readout.py
文件职责：验证系统概览页对长期记忆与质量摘要的人话汇总口径。
"""

from __future__ import annotations

from typing import TypeGuard

from zui.pages.system_overview_page import (
    _build_cognitive_readout_display_blocks,
    _build_cognitive_readout_summary,
    _status_text,
)


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(
        isinstance(row, dict) and all(isinstance(key, str) for key in row)
        for row in value
    )


def test_build_cognitive_readout_summary_prefers_existing_warning_and_primary_focus() -> None:
    out = _build_cognitive_readout_summary(
        review_memory={
            "summary": {
                "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            },
            "active_experience_warnings": [
                {
                    "code": "trade_gate_blocked",
                    "summary": "风控或门禁阻断较多，先确认是否属于该出手环境。",
                    "scope": "probability_market_top1=trend_down",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 2,
                    "last_hit_date": "2026-03-28",
                }
            ],
            "_snapshot_path": "runtime_data/review/review_memory_last.json",
        },
        strategy_quality={
            "summary": {
                "case_count": 8,
                "issue_type_count": 3,
                "primary_focus_code": "trade_gate_blocked",
                "primary_focus_summary": "近期门禁阻断偏多，应先核对是不是该放宽，还是市场本来就不适合出手。",
            },
            "_snapshot_path": "runtime_data/review/strategy_quality_last.json",
        },
        cloud_review={
            "status": "ok",
            "guard_grade": "A",
            "primary_cause": {
                "code": "trade_gate_blocked",
                "summary": "云端判断门禁阻断是近期主因。",
            },
            "recommendations": ["先看 trade_gate 是否本来就该保守"],
            "_snapshot_path": "runtime_data/review/cloud_review_last.json",
        },
        rl_attribution={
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
            "_snapshot_path": "runtime_data/rl_attribution_last.json",
        },
    )

    assert out["warning_count"] == 1
    assert out["case_count"] == 8
    assert out["primary_focus_code"] == "trade_gate_blocked"
    assert out["source_lane_priority_order"] == ["real", "paper", "backfill", "replay"]
    assert out["cloud_guard_grade"] == "A"
    assert out["cloud_primary_cause_code"] == "trade_gate_blocked"
    assert out["rl_attribution_headline"] == "更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。"
    assert out["rl_attribution_path"] == "runtime_data/rl_attribution_last.json"
    warnings = out["warnings"]
    assert _is_json_rows(warnings)
    assert warnings[0]["source_lane"] == "real"
    assert str(out["review_memory_path"]).endswith("review_memory_last.json")
    assert str(out["strategy_quality_path"]).endswith("strategy_quality_last.json")
    assert str(out["cloud_review_path"]).endswith("cloud_review_last.json")


def test_system_overview_status_text_humanizes_common_codes() -> None:
    assert _status_text("completed") == "已完成"
    assert _status_text("running") == "运行中"
    assert _status_text("missing") == "暂缺"
    assert _status_text("") == "暂缺"


def test_build_cognitive_readout_display_blocks_locks_user_facing_copy() -> None:
    display = _build_cognitive_readout_display_blocks(
        {
            "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            "primary_focus_summary": "近期门禁阻断偏多，应先核对是不是该放宽，还是市场本来就不适合出手。",
            "cloud_primary_cause_summary": "云端判断门禁阻断是近期主因。",
            "warnings": [
                {
                    "summary": "风控或门禁阻断较多，先确认是否属于该出手环境。",
                    "scope": "probability_market_top1=trend_down",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 2,
                    "last_hit_date": "2026-03-28",
                }
            ],
            "cloud_recommendations": ["先看 trade_gate 是否本来就该保守"],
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
                    "recommended_next_focus": "先回看 `stable` 的 ICIR / 因子治理。",
                }
            },
            "review_memory_path": "runtime_data/review/review_memory_last.json",
            "strategy_quality_path": "runtime_data/review/strategy_quality_last.json",
            "cloud_review_path": "runtime_data/review/cloud_review_last.json",
            "rl_attribution_path": "runtime_data/rl_attribution_last.json",
        }
    )

    assert display["lane_priority_line"] == "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"
    assert display["primary_focus_line"] == "- 当前最该优先修： 近期门禁阻断偏多，应先核对是不是该放宽，还是市场本来就不适合出手。"
    assert display["cloud_primary_cause_line"] == "- 云端主因判断： 云端判断门禁阻断是近期主因。"
    assert display["warning_header"] == "- 开盘前经验提醒："
    assert display["warning_lines"] == [
        "  - 风控或门禁阻断较多，先确认是否属于该出手环境。｜范围=probability_market_top1=trend_down｜来源=正式真实(real)｜性质=正式优先｜命中=2｜最近=2026-03-28"
    ]
    assert display["cloud_recommendation_header"] == "- 云端建议（只读）："
    assert display["cloud_recommendation_lines"] == ["  - 先看 trade_gate 是否本来就该保守"]
    assert display["rl_attribution_header"] == "- RL 归因摘要（只读）："
    assert display["rl_attribution_headline_line"] == "  - 当前判断：更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。"
    assert display["rl_attribution_claim_boundary_line"] == "  - 结论边界：该摘要只用于帮助定位 RL 当前最值得优先看的问题层，不替代正式 offline_eval / promotion_evidence 结论。"
    assert display["rl_attribution_next_focus_line"] == "  - 下一步：先按 root_cause_priority 的第一项回跳对应正式证据，再决定是补训练、补执行还是补治理。"
    assert display["rl_attribution_priority_header"] == "- RL 根因优先级："
    assert display["rl_attribution_priority_lines"] == [
        "  - 上游选股质量偏弱｜权重=50%｜更多 trader 表现出上游选股质量变弱，先回看 ICIR / 因子治理。"
    ]
    assert display["rl_attribution_trader_header"] == "- RL 按 Trader 提示："
    assert display["rl_attribution_trader_lines"] == [
        "  - stable：上游选股质量偏弱｜下一步=先回看 `stable` 的 ICIR / 因子治理。"
    ]
    assert (
        display["source_caption"]
        == "来源：memory=`runtime_data/review/review_memory_last.json`；quality=`runtime_data/review/strategy_quality_last.json`；cloud=`runtime_data/review/cloud_review_last.json`；rl=`runtime_data/rl_attribution_last.json`"
    )


def test_build_cognitive_readout_summary_and_display_keep_empty_state_clean() -> None:
    out = _build_cognitive_readout_summary(
        review_memory=None,
        strategy_quality=None,
        cloud_review=None,
    )
    display = _build_cognitive_readout_display_blocks(out)

    assert out["warning_count"] == 0
    assert out["case_count"] == 0
    assert out["issue_type_count"] == 0
    assert out["primary_focus_code"] == ""
    assert out["cloud_guard_grade"] == ""
    assert out["warnings"] == []
    assert out["review_memory_path"] == ""
    assert out["strategy_quality_path"] == ""
    assert out["cloud_review_path"] == ""
    assert display["lane_priority_line"] == ""
    assert display["primary_focus_line"] == ""
    assert display["cloud_primary_cause_line"] == ""
    assert display["warning_header"] == ""
    assert display["warning_lines"] == []
    assert display["cloud_recommendation_header"] == ""
    assert display["cloud_recommendation_lines"] == []
    assert display["rl_attribution_header"] == ""
    assert display["rl_attribution_headline_line"] == ""
    assert display["rl_attribution_claim_boundary_line"] == ""
    assert display["rl_attribution_next_focus_line"] == ""
    assert display["rl_attribution_priority_header"] == ""
    assert display["rl_attribution_priority_lines"] == []
    assert display["rl_attribution_trader_header"] == ""
    assert display["rl_attribution_trader_lines"] == []
    assert display["source_caption"] == ""

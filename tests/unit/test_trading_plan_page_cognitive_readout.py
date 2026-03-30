"""
文件路径：tests/unit/test_trading_plan_page_cognitive_readout.py
文件名：test_trading_plan_page_cognitive_readout.py
文件职责：验证交易计划页 view model 会按计划日期读取长期记忆与质量摘要。
"""

from __future__ import annotations

import json
from pathlib import Path

from zui.pages.trading_plan_page import _build_trading_plan_experience_display
from zui.pages.trading_plan_page_modules.trading_plan_page_view_models import (
    _build_view_plan_from_raw_plan,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_build_view_plan_from_raw_plan_reads_cognitive_history_for_selected_date(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of_date = "2026-03-03"
    _write_json(
        tmp_path / "runtime_data" / "review" / "review_memory_history" / f"{as_of_date}__demo.json",
        {
            "active_experience_warnings": [
                {
                    "code": "low_conviction_or_no_valid_order",
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "market_environment=bear",
                    "source_lane": "real",
                    "hit_count": 3,
                    "last_hit_date": as_of_date,
                }
            ]
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "review" / "strategy_quality_history" / f"{as_of_date}__demo.json",
        {
            "summary": {
                "case_count": 5,
                "issue_type_count": 2,
                "primary_focus_code": "low_conviction_or_no_valid_order",
                "primary_focus_summary": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
            }
        },
    )

    out = _build_view_plan_from_raw_plan(
        as_of_date=as_of_date,
        raw_plan={"trading_plan": {"orders": []}, "diagnostics": {"market_env": {"status": "failed"}}},
        plan_path="reports/trader_plans/2026-03-03/trading_plan_default.json",
    )

    assert out["active_experience_warnings"][0]["code"] == "low_conviction_or_no_valid_order"
    assert out["strategy_quality"]["summary"]["primary_focus_code"] == "low_conviction_or_no_valid_order"
    assert out["review_memory_summary"] == {}
    assert "review_memory_history" in str(out["_source"]["review_memory_path"])
    assert "strategy_quality_history" in str(out["_source"]["strategy_quality_path"])


def test_build_trading_plan_experience_display_locks_user_facing_copy() -> None:
    display = _build_trading_plan_experience_display(
        {
            "active_experience_warnings": [
                {
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "market_environment=bear",
                    "source_lane": "real",
                    "research_candidate": False,
                    "hit_count": 3,
                    "last_hit_date": "2026-03-03",
                }
            ],
            "review_memory_summary": {
                "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
            },
            "strategy_quality": {
                "summary": {
                    "case_count": 5,
                    "issue_type_count": 2,
                    "primary_focus_code": "low_conviction_or_no_valid_order",
                    "primary_focus_summary": "近期高频问题是有效订单不足，应优先看信号强度和候选质量。",
                    "source_lane_priority_order": ["real", "paper", "backfill", "replay"],
                }
            },
            "_source": {
                "review_memory_path": "runtime_data/review/review_memory_last.json",
                "strategy_quality_path": "runtime_data/review/strategy_quality_last.json",
            },
        }
    )

    assert display["lane_priority_line"] == "- 经验优先级：正式真实(real) > 纸面验证(paper) > 历史回放(backfill/replay，研究候选)"
    assert display["primary_focus_line"] == "- 当前最该优先修： 近期高频问题是有效订单不足，应优先看信号强度和候选质量。"
    assert display["warning_header"] == "- 开盘前优先提醒："
    assert display["warning_lines"] == [
        "  - 计划层信号偏弱，说明当前更像观望而不是强行出手。｜范围=market_environment=bear｜来源=正式真实(real)｜性质=正式优先｜命中=3｜最近=2026-03-03"
    ]
    assert (
        display["source_caption"]
        == "来源：memory=`runtime_data/review/review_memory_last.json`；quality=`runtime_data/review/strategy_quality_last.json`"
    )


def test_build_trading_plan_experience_display_keeps_empty_state_clean() -> None:
    display = _build_trading_plan_experience_display(
        {
            "active_experience_warnings": [],
            "review_memory_summary": {},
            "strategy_quality": {"summary": {}},
            "_source": {},
        }
    )

    assert display["lane_priority_line"] == ""
    assert display["primary_focus_line"] == ""
    assert display["warning_header"] == ""
    assert display["warning_lines"] == []
    assert display["source_caption"] == ""


def test_build_view_plan_from_raw_plan_falls_back_to_latest_snapshot_paths_when_history_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of_date = "2026-03-03"
    _write_json(
        tmp_path / "runtime_data" / "review" / "review_memory_last.json",
        {
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有 history 时应回退到 latest。",
                    "scope": "market_environment=bull",
                    "source_lane": "real",
                    "hit_count": 1,
                    "last_hit_date": "2026-03-05",
                }
            ]
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "review" / "strategy_quality_last.json",
        {
            "summary": {
                "case_count": 1,
                "issue_type_count": 1,
                "primary_focus_code": "latest_only",
                "primary_focus_summary": "没有 history 时应回退到 latest。",
            }
        },
    )

    out = _build_view_plan_from_raw_plan(
        as_of_date=as_of_date,
        raw_plan={"trading_plan": {"orders": []}, "diagnostics": {"market_env": {"status": "failed"}}},
        plan_path="reports/trader_plans/2026-03-03/trading_plan_default.json",
    )

    assert out["active_experience_warnings"][0]["code"] == "latest_only"
    assert out["strategy_quality"]["summary"]["primary_focus_code"] == "latest_only"
    assert str(out["_source"]["review_memory_path"]).endswith("review_memory_last.json")
    assert str(out["_source"]["strategy_quality_path"]).endswith("strategy_quality_last.json")

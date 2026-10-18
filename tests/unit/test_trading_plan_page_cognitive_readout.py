"""
文件路径：tests/unit/test_trading_plan_page_cognitive_readout.py
文件名：test_trading_plan_page_cognitive_readout.py
文件职责：验证交易计划页 view model 会按计划日期读取长期记忆与质量摘要。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zui.pages.trading_plan_page import (
    _build_opening_overview_readout,
    _build_trading_plan_experience_display,
    _build_view_plan_from_raw_plan,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(item) for item in value]


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_build_view_plan_from_raw_plan_reads_cognitive_history_for_selected_date(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of_date = "2026-03-03"
    _write_json(
        tmp_path / "runtime_data" / "review" / "review_memory_history" / f"{as_of_date}__demo.json",
        {
            "as_of_date": as_of_date,
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "low_conviction_or_no_valid_order",
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "probability_market_top1=trend_down",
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
            "as_of_date": as_of_date,
            "status": "ok",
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
        plan_path="reports/trader_plans/2026-03-03/trading_plan_final.json",
    )

    warnings = _require_object_rows(out["active_experience_warnings"])
    assert warnings[0]["code"] == "low_conviction_or_no_valid_order"
    strategy_quality = _require_object(out["strategy_quality"])
    strategy_quality_summary = _require_object(strategy_quality["summary"])
    assert strategy_quality_summary["primary_focus_code"] == "low_conviction_or_no_valid_order"
    assert out["review_memory_summary"] == {}
    source = _require_object(out["_source"])
    assert "review_memory_history" in str(source["review_memory_path"])
    assert "strategy_quality_history" in str(source["strategy_quality_path"])


def test_build_view_plan_from_raw_plan_uses_plan_metadata_generated_at(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    out = _build_view_plan_from_raw_plan(
        as_of_date="2026-03-03",
        raw_plan={
            "plan_metadata": {"generated_at": "2026-03-03T17:30:00+08:00"},
            "trading_plan": {"orders": []},
            "diagnostics": {"market_env": {"status": "failed"}},
        },
        plan_path="reports/trader_plans/2026-03-03/trading_plan_final.json",
    )

    assert out["generated_at"] == "2026-03-03T17:30:00+08:00"


def test_build_view_plan_from_raw_plan_marks_missing_generated_at_explicitly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    out = _build_view_plan_from_raw_plan(
        as_of_date="2026-03-03",
        raw_plan={
            "plan_metadata": {},
            "trading_plan": {"orders": []},
            "diagnostics": {"market_env": {"status": "failed"}},
        },
        plan_path="reports/trader_plans/2026-03-03/trading_plan_final.json",
    )

    assert out["generated_at"] == "生成时间缺失"


def test_build_trading_plan_experience_display_locks_user_facing_copy() -> None:
    display = _build_trading_plan_experience_display(
        {
            "active_experience_warnings": [
                {
                    "summary": "计划层信号偏弱，说明当前更像观望而不是强行出手。",
                    "scope": "probability_market_top1=trend_down",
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
        "  - 计划层信号偏弱，说明当前更像观望而不是强行出手。｜范围=probability_market_top1=trend_down｜来源=正式真实(real)｜性质=正式优先｜命中=3｜最近=2026-03-03"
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


def test_build_view_plan_from_raw_plan_accepts_same_date_latest_when_history_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of_date = "2026-03-03"
    _write_json(
        tmp_path / "runtime_data" / "review" / "review_memory_last.json",
        {
            "as_of_date": as_of_date,
            "status": "ok",
            "active_experience_warnings": [
                {
                    "code": "latest_only",
                    "summary": "没有 history 时应回退到 latest。",
                    "scope": "probability_market_top1=trend_up",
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
            "as_of_date": as_of_date,
            "status": "ok",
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
        plan_path="reports/trader_plans/2026-03-03/trading_plan_final.json",
    )

    warnings = _require_object_rows(out["active_experience_warnings"])
    assert warnings[0]["code"] == "latest_only"
    strategy_quality = _require_object(out["strategy_quality"])
    strategy_quality_summary = _require_object(strategy_quality["summary"])
    assert strategy_quality_summary["primary_focus_code"] == "latest_only"
    source = _require_object(out["_source"])
    assert str(source["review_memory_path"]).endswith("review_memory_last.json")
    assert str(source["strategy_quality_path"]).endswith("strategy_quality_last.json")


@pytest.mark.parametrize("use_history", [False, True])
@pytest.mark.parametrize(("content_date", "status"), [
    ("2026-03-02", "ok"), ("2026-03-04", "ok"), (None, "ok"),
    ("2026-02-30", "ok"), ("20260303", "ok"), ("2026-03-03", "failed"),
    ("2026-03-03", None),
])
def test_view_plan_does_not_present_wrong_date_or_failed_cognition_as_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    content_date: str | None, status: str | None, use_history: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of_date = "2026-03-03"
    paths: list[Path] = []
    for name in ("review_memory", "strategy_quality"):
        path = tmp_path / "runtime_data" / "review"
        path = path / f"{name}_history" / f"{as_of_date}__demo.json" if use_history else path / f"{name}_last.json"
        payload: dict[str, object] = {
            "as_of_date": content_date, "status": status,
            "active_experience_warnings": [{"code": "stale", "last_hit_date": as_of_date}],
            "summary": {"primary_focus_summary": "stale focus", "case_count": 5},
        }
        _write_json(path, payload)
        paths.append(path)
    original = [path.read_bytes() for path in paths]
    for _attempt in range(2):
        out = _build_view_plan_from_raw_plan(
            as_of_date=as_of_date,
            raw_plan={"trading_plan": {"orders": []}, "diagnostics": {}},
            plan_path="reports/trader_plans/2026-03-03/trading_plan_final.json",
        )
        assert out["active_experience_warnings"] == []
        assert out["review_memory_summary"] == {}
        assert out["strategy_quality"] == {}
        display = _build_trading_plan_experience_display(out)
        assert display["warning_header"] == ""
        assert display["primary_focus_line"] == ""
        source = _require_object(out["_source"])
        assert str(source["review_memory_path"]).endswith(paths[0].name)
        assert str(source["strategy_quality_path"]).endswith(paths[1].name)
    assert [path.read_bytes() for path in paths] == original
    for path in paths:
        _write_json(path, {
            "as_of_date": as_of_date, "status": "ok",
            "active_experience_warnings": [{"code": "recovered", "last_hit_date": "2025-01-01"}],
            "summary": {"primary_focus_summary": "recovered focus"},
        })
    recovered = _build_view_plan_from_raw_plan(
        as_of_date=as_of_date,
        raw_plan={"trading_plan": {"orders": []}, "diagnostics": {}},
        plan_path="reports/trader_plans/2026-03-03/trading_plan_final.json",
    )
    warnings = _require_object_rows(recovered["active_experience_warnings"])
    assert warnings[0]["code"] == "recovered"
    assert warnings[0]["last_hit_date"] == "2025-01-01"
    quality = _require_object(recovered["strategy_quality"])
    assert _require_object(quality["summary"])["primary_focus_summary"] == "recovered focus"


def test_build_opening_overview_readout_separates_assigned_signals_from_current_positions() -> None:
    out = _build_opening_overview_readout(
        full_plan={
            "diagnostics": {"team_seat_budget": {"global_budget": {"target_gross_exposure": 0.9}}},
            "trader_evidence": {
                "seat_state_snapshot_summary": {"as_of_date": "2026-06-16", "seat_count": 4},
                "seat_state_snapshot_summary_by_trader": {
                    "stable": {
                        "seat_id": "stable",
                        "status": "active",
                        "assigned_signal_count": 3,
                        "approved_buying_power": 45000.0,
                        "deployable_cash": 45000.0,
                        "committed_capital": 0.0,
                        "positions_summary": {
                            "symbol_count": 0,
                            "sellable_symbol_count": 0,
                            "locked_symbol_count": 0,
                        },
                        "constraints_applied": ["theme_crowding"],
                        "evidence_source_summary": {},
                    }
                }
            }
        }
    )

    trader_rows = out.get("trader_rows")
    assert isinstance(trader_rows, list)
    stable_row = next(row for row in trader_rows if row.get("trader") == "稳健席位")
    assert stable_row["今日归属信号"] == "3"
    assert stable_row["当前持仓数"] == "0"

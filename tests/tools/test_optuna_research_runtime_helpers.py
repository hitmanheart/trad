"""
文件路径：tests/tools/test_optuna_research_runtime_helpers.py
文件名：test_optuna_research_runtime_helpers.py
文件职责：验证 Optuna research 共享聚合 helper 的确定性统计语义。
"""

from __future__ import annotations

from tools.optuna_research_runtime_helpers import build_curriculum_alignment, pick_top_count_entry


def test_pick_top_count_entry_returns_empty_summary_for_empty_input() -> None:
    assert pick_top_count_entry({}) == {"key": "", "count": 0, "share": 0.0}


def test_pick_top_count_entry_is_deterministic_and_ignores_negative_total() -> None:
    assert pick_top_count_entry({"b": 2, "a": 2, "negative": -1}) == {
        "key": "a",
        "count": 2,
        "share": 0.5,
    }


def test_build_curriculum_alignment_fallback_matches_current_course() -> None:
    result = build_curriculum_alignment(
        trader_type="stable",
        schedule_defaults={},
        requested_window_days=80,
        requested_window_size=20,
        schedule_mode="formal",
    )

    assert result["base_schedule_source"] == "formal_default_fallback"
    assert result["base_window_days"] == 80
    assert result["base_recent_adaptation_window_days"] == 45
    assert result["base_current_market_window_days"] == 30

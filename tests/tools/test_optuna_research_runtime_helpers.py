"""
文件路径：tests/tools/test_optuna_research_runtime_helpers.py
文件名：test_optuna_research_runtime_helpers.py
文件职责：验证 Optuna research 共享聚合 helper 的确定性统计语义。
"""

from __future__ import annotations

from tools.optuna_research_runtime_helpers import pick_top_count_entry


def test_pick_top_count_entry_returns_empty_summary_for_empty_input() -> None:
    assert pick_top_count_entry({}) == {"key": "", "count": 0, "share": 0.0}


def test_pick_top_count_entry_is_deterministic_and_ignores_negative_total() -> None:
    assert pick_top_count_entry({"b": 2, "a": 2, "negative": -1}) == {
        "key": "a",
        "count": 2,
        "share": 0.5,
    }

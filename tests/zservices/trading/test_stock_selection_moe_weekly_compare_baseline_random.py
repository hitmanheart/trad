"""
文件路径：tests/zservices/trading/test_stock_selection_moe_weekly_compare_baseline_random.py
文件名：test_stock_selection_moe_weekly_compare_baseline_random.py
文件职责：回归测试：baseline random 的 seed/抽样应可复现、无重复、长度正确。
"""

from __future__ import annotations


def test_stable_int_seed_is_deterministic() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _stable_int_seed

    s1 = _stable_int_seed(["2026-02-01", "stable", "baseline_random"])
    s2 = _stable_int_seed(["2026-02-01", "stable", "baseline_random"])
    s3 = _stable_int_seed(["2026-02-01", "stable", "baseline_amount"])
    assert isinstance(s1, int)
    assert s1 == s2
    assert s1 != s3


def test_baseline_random_two_runs_get_distinct_seeds() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _stable_int_seed

    # Two-batch baseline: only the run_idx differs.
    s0 = _stable_int_seed(["trace", "2026-W01", "stable", "baseline_random", "0"])
    s1 = _stable_int_seed(["trace", "2026-W01", "stable", "baseline_random", "1"])
    assert s0 != s1


def test_pick_random_topk_unique_and_reproducible() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _pick_random_topk

    symbols = [f"S{i}" for i in range(50)]
    out1 = _pick_random_topk(symbols=symbols, k=12, seed=123)
    out2 = _pick_random_topk(symbols=symbols, k=12, seed=123)
    out3 = _pick_random_topk(symbols=symbols, k=12, seed=124)
    assert len(out1) == 12
    assert len(set(out1)) == 12
    assert out1 == out2
    assert out1 != out3


def test_topk_ssot_stage1_is_fixed() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _topk_ssot_stage1

    assert _topk_ssot_stage1(trader_type="stable") == 12
    assert _topk_ssot_stage1(trader_type="trend") == 18
    assert _topk_ssot_stage1(trader_type="opportunistic") == 25
    assert _topk_ssot_stage1(trader_type="explorer") == 30

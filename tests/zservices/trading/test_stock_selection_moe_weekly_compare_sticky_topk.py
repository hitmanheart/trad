"""
文件路径：tests/zservices/trading/test_stock_selection_moe_weekly_compare_sticky_topk.py
文件名：test_stock_selection_moe_weekly_compare_sticky_topk.py
文件职责：回归测试：sticky TopK（降换手）实验逻辑应可预测、无重复、size 稳定。
"""

from __future__ import annotations


def test_apply_sticky_topk_disabled_when_no_prev_or_ratio_zero() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _apply_sticky_topk

    out, diag = _apply_sticky_topk(prev=None, curr=["A", "B", "C"], keep_ratio=0.5)
    assert out == ["A", "B", "C"]
    assert diag.get("status") == "disabled_or_no_prev"

    out2, diag2 = _apply_sticky_topk(prev=["X", "Y"], curr=["A", "B"], keep_ratio=0.0)
    assert out2 == ["A", "B"]
    assert diag2.get("status") == "disabled_or_no_prev"


def test_apply_sticky_topk_keeps_prefix_and_fills_from_curr() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _apply_sticky_topk

    prev = ["P1", "P2", "P3", "P4"]
    curr = ["C1", "P2", "C2", "C3"]
    out, diag = _apply_sticky_topk(prev=prev, curr=curr, keep_ratio=0.5)  # k=4 -> keep_n=2

    # Keep first half of prev, then fill from curr in order, no duplicates, size == k
    assert len(out) == 4
    assert len(set(out)) == 4
    assert out[:2] == ["P1", "P2"]
    assert diag.get("status") == "ok"
    assert int(diag.get("keep_n") or -1) == 2


def test_apply_sticky_topk_backfills_from_prev_when_curr_has_duplicates_or_too_short() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _apply_sticky_topk

    prev = ["P1", "P2", "P3", "P4"]
    curr = ["P2", "P2"]  # k=1? actually k=len(curr)=2 (duplicates)
    out, diag = _apply_sticky_topk(prev=prev, curr=curr, keep_ratio=0.5)

    assert len(out) == 2
    assert len(set(out)) == 2
    assert diag.get("status") == "ok"

from __future__ import annotations


def test_summarize_order_rejections_empty() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _summarize_order_rejections

    out = _summarize_order_rejections({})
    assert int(out.get("total_orders") or 0) == 0
    assert int(out.get("rejected_orders") or 0) == 0
    assert out.get("rejection_rate") is None


def test_summarize_order_rejections_counts_and_reasons() -> None:
    from zservices.trading.stock_selection_moe_weekly_compare_service import _summarize_order_rejections

    raw = {
        "order_history": [
            {"status": "filled", "tags": {}},
            {"status": "rejected", "tags": {"rejection_reason": "Stock is suspended"}},
            {"status": "rejected", "tags": {"rejection_reason": "Stock is suspended"}},
            {"status": "rejected", "tags": {"rejection_reason": "Order price exceeds price limit"}},
            {"status": "pending", "tags": {"cash_constrained_partial_fill": True}},
        ]
    }
    out = _summarize_order_rejections(raw)
    assert int(out.get("total_orders") or 0) == 5
    assert int(out.get("rejected_orders") or 0) == 3
    assert abs(float(out.get("rejection_rate") or 0.0) - 0.6) < 1e-12

    reasons = out.get("rejection_reasons")
    assert isinstance(reasons, dict)
    assert int(reasons.get("Stock is suspended") or 0) == 2
    assert int(reasons.get("Order price exceeds price limit") or 0) == 1
    assert int(out.get("cash_constrained_partial_fills") or 0) == 1

# tests/zservices/trading/test_trading_plan_offline_eval_execution_diagnostics.py

from __future__ import annotations

from zservices.trading.trading_plan_offline_evaluation_service import _extract_execution_diagnostics


def test_extract_execution_diagnostics_includes_cash_utilization_and_hints() -> None:
    # Minimal engine-like result (facts-only).
    result = {
        "portfolio_history": [
            {"date": "2026-01-01", "portfolio_value": 100.0, "cash": 100.0, "positions": {"AAA": 0.0}},
            {"date": "2026-01-02", "portfolio_value": 100.0, "cash": 80.0, "positions": {"AAA": 20.0}},
            {"date": "2026-01-03", "portfolio_value": 100.0, "cash": 70.0, "positions": {"AAA": 30.0}},
        ],
        "trade_history": [
            {"execution_time": "2026-01-02T09:30:00Z"},
        ],
        "order_history": [
            {"status": "FILLED", "tags": {}, "fee": 0.0, "slippage": 0.0, "executed_quantity": 1.0},
            {"status": "REJECTED", "tags": {"rejection_reason": "min_trade_value"}},
        ],
    }

    # Planned signals: sparse and light exposure -> should produce hints.
    signals_by_date = {
        "2026-01-01": [],
        "2026-01-02": [{"symbol": "AAA", "target_position": 0.10}],
        "2026-01-03": [],
    }

    diag = _extract_execution_diagnostics(
        result=result,
        signals_by_date=signals_by_date,
        window_end="2026-01-03",
    )

    cu = diag.get("cash_utilization")
    assert isinstance(cu, dict)
    assert cu.get("avg_cash_ratio") is not None
    assert float(cu["avg_cash_ratio"]) > 0.0

    sw = diag.get("signals_window")
    assert isinstance(sw, dict)
    assert float(sw.get("avg_sum_target_position") or 0.0) < 0.8

    orders = diag.get("orders")
    assert isinstance(orders, dict)
    assert int(orders.get("rejected") or 0) == 1

    hints = diag.get("hints")
    assert isinstance(hints, list)
    joined = "\n".join([str(x) for x in hints])
    assert "现金占比偏高" in joined or "资金使用效率偏低" in joined
    assert "计划明显轻仓/空仓" in joined or "计划偏轻仓" in joined
    assert "订单拒绝" in joined

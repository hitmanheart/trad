"""
文件路径: tests/unit/zservices/test_offline_eval_execution_diagnostics_orders.py
文件名: test_offline_eval_execution_diagnostics_orders.py
主要功能/职责: 验证离线评估 execution_diagnostics 能从 order_history/trade_history 汇总"成交失败原因/成本/可交易性"事实字段（facts-only）。
"""

from __future__ import annotations

from datetime import datetime

import pytest

from zcore.execution.paper_trading import PaperTradingOrder, PaperTradingVenue
from zservices.trading.trading_plan_offline_evaluation_service import (
    _build_execution_day_owner_snapshots,
    _extract_execution_diagnostics,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


@pytest.mark.parametrize(("cash", "expected_quantity"), [(12.0, 0.0), (15.0002, 1.0)])
def test_star_minimum_fee_diagnostics_use_actual_fill(cash: float, expected_quantity: float) -> None:
    venue = PaperTradingVenue(name="star", config={
        "initial_capital": cash,
        "fee": {"model": "RealisticFeeModel"},
    })
    now = datetime(2026, 1, 5, 9, 30)
    venue.set_time(now)
    order = PaperTradingOrder(
        asset_id="688001.SH", quantity=201, limit_price=10.0,
        order_type="limit", side="buy", timestamp=now,
    )
    venue.send_order(order)
    assert order.executed_quantity == expected_quantity
    assert len(venue.trades) == int(expected_quantity > 0)
    row = order.to_dict()
    diagnostics = _extract_execution_diagnostics(
        result={"order_history": [row], "trade_history": [trade.to_dict() for trade in venue.trades]},
        signals_by_date={}, window_end="2026-01-05",
    )
    orders = _require_mapping(diagnostics["orders"])
    if expected_quantity:
        assert orders["partially_filled"] == orders["cash_constrained_partial_fill"] == 1
        assert orders["rejected"] == 0
        assert order.tags["cash_constrained_executed_qty"] == expected_quantity
    else:
        assert orders["rejected"] == 1
        assert orders["partially_filled"] == orders["cash_constrained_partial_fill"] == 0
        assert order.tags == {"rejection_reason": "Insufficient cash"}
        legacy_rejected = {**row, "tags": {**order.tags, "cash_constrained_partial_fill": True}}
        legacy_orders = _require_mapping(_extract_execution_diagnostics(
            result={"order_history": [legacy_rejected], "trade_history": []},
            signals_by_date={}, window_end="2026-01-05",
        )["orders"])
        assert legacy_orders == orders
    assert venue.portfolio.get_cash() == pytest.approx(cash - (15.0002 if expected_quantity else 0.0))


def test_execution_diagnostics_includes_orders_summary_and_cost() -> None:
    result = {
        "portfolio_history": [{"date": "2020-01-01"}, {"date": "2020-01-02"}],
        "trade_history": [
            {
                "asset_id": "000001.SZ",
                "executed_quantity": 100.0,
                "executed_price": 10.0,
                "execution_time": "2020-01-02T09:30:00",
                "fees": 1.0,
                "slippage": 0.01,
                "action": "buy",
            }
        ],
        "order_history": [
            {
                "order_id": "o1",
                "asset_id": "000001.SZ",
                "quantity": 100.0,
                "limit_price": 10.0,
                "side": "buy",
                "timestamp": "2020-01-02T09:30:00",
                "status": "FILLED",
                "tags": {},
                "fee": 1.0,
                "executed_price": 10.0,
                "executed_quantity": 100.0,
            },
            {
                "order_id": "o2",
                "asset_id": "000002.SZ",
                "quantity": 100.0,
                "limit_price": 11.0,
                "side": "buy",
                "timestamp": "2020-01-02T09:30:00",
                "status": "REJECTED",
                "tags": {"rejection_reason": "Insufficient cash"},
                "fee": 0.0,
                "executed_price": 0.0,
                "executed_quantity": 0.0,
            },
        ],
    }
    diag = _extract_execution_diagnostics(
        result=result,
        signals_by_date={"2020-01-02": [{"symbol": "000001.SZ", "target_position": 0.1}]},
        window_end="2020-01-02",
    )

    assert diag["facts_only"] is True
    orders = _require_mapping(diag["orders"])
    assert orders["total"] == 2
    assert orders["filled"] == 1
    assert orders["rejected"] == 1
    rejection_reasons = _require_mapping(orders["rejection_reasons"])
    assert rejection_reasons["Insufficient cash"] == 1
    cost = _require_mapping(diag["cost"])
    assert cost["fees_total"] == 1.0
    assert cost["turnover"] == 100.0 * 10.0

    # Plan-derived exposure summary (helps explain profitability gate outcomes).
    signals_window = _require_mapping(diag["signals_window"])
    assert signals_window["facts_only"] is True
    assert signals_window["days_total"] == 1
    assert signals_window["days_with_any_signal"] == 1
    assert signals_window["avg_nonzero_count"] == 1.0
    assert signals_window["avg_sum_target_position"] == 0.1


def test_build_execution_day_owner_snapshots_use_next_day_execution_contract() -> None:
    execution_meta_by_date = {
        "2026-01-03": {
            "plan_day": "2026-01-02",
            "signals": [
                {
                    "symbol": "AAA",
                    "target_position": 0.5,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                }
            ],
            "orders": [
                {
                    "symbol": "AAA",
                    "action": "buy",
                    "quantity": 100,
                    "price": 10.0,
                    "transaction_cost_estimate": 0.12,
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "policy_scope": "seat",
                }
            ],
        }
    }

    owners = _build_execution_day_owner_snapshots(execution_meta_by_date=execution_meta_by_date)

    owners_by_day = _require_mapping(owners["2026-01-03"])
    owner = _require_mapping(owners_by_day["AAA"])
    assert owner["owner_trader"] == "stable"
    assert owner["seat_id"] == "stable"

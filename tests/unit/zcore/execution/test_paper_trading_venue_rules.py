"""
文件路径：tests/unit/zcore/execution/test_paper_trading_venue_rules.py
文件名：test_paper_trading_venue_rules.py
主要功能/职责：为 PaperTradingVenue 的 A 股关键撮合/约束规则提供单元测试（防回归）。
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from zcore.execution.i_order import OrderStatus
from zcore.execution.paper_trading import (
    ConstantFeeModel,
    ConstantSlippageModel,
    PaperTradingOrder,
    PaperTradingVenue,
    RealisticFeeModel,
    VolumeBasedSlippageModel,
)


def _mk_order(*, symbol: str, qty: float, price: float, side: str) -> PaperTradingOrder:
    return PaperTradingOrder(
        asset_id=symbol,
        quantity=qty,
        limit_price=price,
        order_type="limit",
        side=side,
        timestamp=datetime(2026, 1, 2, 9, 30),
    )


def test_buy_quantity_must_be_multiple_of_100_rejected() -> None:
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})
    venue.set_time(datetime(2026, 1, 2, 9, 30))

    order_id = venue.send_order(_mk_order(symbol="000001.SZ", qty=50, price=10.0, side="buy"))
    order = venue.get_order_status(order_id)

    assert order is not None
    assert order.status == OrderStatus.REJECTED
    assert order.tags.get("rejection_reason") == "Buy quantity must be a multiple of 100"


def test_t1_rule_blocks_same_day_sell() -> None:
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})
    venue.set_time(datetime(2026, 1, 2, 9, 30))

    # Buy today -> creates a position lot with purchase_date == today.
    buy_id = venue.send_order(_mk_order(symbol="000001.SZ", qty=100, price=10.0, side="buy"))
    buy = venue.get_order_status(buy_id)
    assert buy is not None
    assert buy.status == OrderStatus.FILLED

    # Attempt to sell on the same day -> should violate T+1.
    sell_id = venue.send_order(_mk_order(symbol="000001.SZ", qty=100, price=10.0, side="sell"))
    sell = venue.get_order_status(sell_id)

    assert sell is not None
    assert sell.status == OrderStatus.REJECTED
    assert sell.tags.get("rejection_reason") == "T+1 rule violation: shares bought today cannot be sold today"


@pytest.mark.parametrize(
    ("side", "limit_price"),
    [
        ("buy", 11.11),  # above +10%
        ("sell", 8.88),  # below -10%
    ],
)
def test_price_limit_blocks_outside_limits(side: str, limit_price: float) -> None:
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})

    # For sell orders, ensure we have a sellable position (purchase_date < today) so
    # the rejection reason is from the price-limit rule (not from position/T+1 checks).
    if side == "sell":
        venue.portfolio.add_position_lot(
            asset_id="000001.SZ",
            quantity=100.0,
            cost_price=10.0,
            purchase_date=date(2026, 1, 2),
        )
        venue.set_time(datetime(2026, 1, 3, 9, 30))
    else:
        venue.set_time(datetime(2026, 1, 2, 9, 30))
    venue.set_previous_close_prices({"000001.SZ": 10.0})

    order_id = venue.send_order(_mk_order(symbol="000001.SZ", qty=100, price=limit_price, side=side))
    order = venue.get_order_status(order_id)

    assert order is not None
    assert order.status == OrderStatus.REJECTED
    assert order.tags.get("rejection_reason") == "Order price exceeds price limit"


def test_insufficient_cash_partial_fill_rounds_down_to_lot_size() -> None:
    # With 1500 cash and 10 price, max affordable under 100-share lot size is 100 shares.
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1500.0})
    venue.set_time(datetime(2026, 1, 2, 9, 30))

    order_id = venue.send_order(_mk_order(symbol="000001.SZ", qty=300, price=10.0, side="buy"))
    order = venue.get_order_status(order_id)
    assert order is not None

    assert order.status == OrderStatus.PARTIALLY_FILLED
    assert order.executed_quantity == pytest.approx(100.0)


def test_selects_fee_and_slippage_models_by_config() -> None:
    venue = PaperTradingVenue(
        name="t",
        config={
            "initial_capital": 1_000_000.0,
            "fee": {"model": "RealisticFeeModel", "params": {}},
            "slippage": {"model": "VolumeBasedSlippageModel", "params": {}},
        },
    )

    assert isinstance(venue.fee_model, RealisticFeeModel)
    assert isinstance(venue.slippage_model, VolumeBasedSlippageModel)

    # Default selection still works.
    venue2 = PaperTradingVenue(name="t2", config={"initial_capital": 1_000_000.0})
    assert isinstance(venue2.fee_model, ConstantFeeModel)
    assert isinstance(venue2.slippage_model, ConstantSlippageModel)

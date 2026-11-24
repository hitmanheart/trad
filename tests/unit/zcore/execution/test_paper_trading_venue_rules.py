"""
文件路径：tests/unit/zcore/execution/test_paper_trading_venue_rules.py
文件名：test_paper_trading_venue_rules.py
主要功能/职责：为 PaperTradingVenue 的 A 股关键撮合/约束规则提供单元测试（防回归）。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime

import pytest
from hypothesis import given, strategies as st

from zcore.execution.i_order import OrderStatus
from zcore.execution.paper_trading import (
    ConstantFeeModel,
    ConstantSlippageModel,
    PaperTradingOrder,
    PaperTradingVenue,
    RealisticFeeModel,
    VolumeBasedSlippageModel,
)


@pytest.fixture(autouse=True)
def isolated_test_environment() -> Iterator[None]:
    """PaperTradingVenue is pure in-memory state and needs no application DI reset."""
    yield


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


@pytest.mark.parametrize(("quantity", "accepted"), [(100, False), (199, False), (200, True), (201, True), (299, True), (200.5, False)])
def test_star_submission_minimum_and_increment(quantity: float, accepted: bool) -> None:
    venue = PaperTradingVenue(name="star", config={"initial_capital": 100_000.0})
    order = _mk_order(symbol="688001.SH", qty=quantity, price=10.0, side="buy")
    venue.send_order(order)
    assert (order.status == OrderStatus.FILLED) is accepted


@pytest.mark.parametrize("realistic_fee", [False, True])
def test_star_valid_submission_partial_fill_can_be_below_minimum(realistic_fee: bool) -> None:
    venue = PaperTradingVenue(name="star-partial", config={
        "initial_capital": 1500.0,
        "fee": {"model": "RealisticFeeModel" if realistic_fee else "ConstantFeeModel", "params": {}},
    })
    order = _mk_order(symbol="688001.SH", qty=201, price=10.0, side="buy")
    venue.send_order(order)
    assert order.status == OrderStatus.PARTIALLY_FILLED
    assert order.executed_quantity == (149.0 if realistic_fee else 150.0)
    assert order.tags.get("cash_constrained_partial_fill") is True
    assert order.tags.get("cash_constrained_executed_qty") == order.executed_quantity
    assert venue.portfolio.get_cash() >= -1e-6
    assert venue.portfolio.get_total_position("688001.SH") == order.executed_quantity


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


# ===== 新增：涨跌停真实数据 + 停牌检查 =====


def test_price_limit_uses_real_stk_limit_data() -> None:
    """真实涨跌停价优先于 ±10% fallback（覆盖创业板 ±20% 场景）。"""
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})
    venue.set_time(datetime(2026, 1, 2, 9, 30))
    venue.set_previous_close_prices({"300001.SZ": 10.0})
    # 创业板 ±20%：up_limit=12.0, down_limit=8.0
    venue.update_price_limits({"300001.SZ": {"up_limit": 12.0, "down_limit": 8.0}})

    # 11.5 超过 ±10% 的 11.0，但在 ±20% 的 12.0 以内 -> 应通过
    oid = venue.send_order(_mk_order(symbol="300001.SZ", qty=100, price=11.5, side="buy"))
    order = venue.get_order_status(oid)
    assert order is not None
    assert order.status == OrderStatus.FILLED

    # 12.5 超过 ±20% 的 12.0 -> 应拒绝
    oid2 = venue.send_order(_mk_order(symbol="300001.SZ", qty=100, price=12.5, side="buy"))
    order2 = venue.get_order_status(oid2)
    assert order2 is not None
    assert order2.status == OrderStatus.REJECTED
    assert order2.tags.get("rejection_reason") == "Order price exceeds price limit"


def test_price_limit_blocks_at_exact_limits_conservative() -> None:
    """保守语义：涨停价不可买、跌停价不可卖（避免回测"纸面成交"）。"""
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})
    venue.set_previous_close_prices({"000001.SZ": 10.0})
    venue.update_price_limits({"000001.SZ": {"up_limit": 11.0, "down_limit": 9.0}})

    venue.set_time(datetime(2026, 1, 2, 9, 30))
    oid = venue.send_order(_mk_order(symbol="000001.SZ", qty=100, price=11.0, side="buy"))
    order = venue.get_order_status(oid)
    assert order is not None
    assert order.status == OrderStatus.REJECTED
    assert order.tags.get("rejection_reason") == "Order price exceeds price limit"

    # For sell orders, ensure we have a sellable position (purchase_date < today).
    venue2 = PaperTradingVenue(name="t2", config={"initial_capital": 1_000_000.0})
    venue2.update_price_limits({"000001.SZ": {"up_limit": 11.0, "down_limit": 9.0}})
    venue2.portfolio.add_position_lot(
        asset_id="000001.SZ",
        quantity=100.0,
        cost_price=10.0,
        purchase_date=date(2026, 1, 2),
    )
    venue2.set_time(datetime(2026, 1, 3, 9, 30))
    oid2 = venue2.send_order(_mk_order(symbol="000001.SZ", qty=100, price=9.0, side="sell"))
    order2 = venue2.get_order_status(oid2)
    assert order2 is not None
    assert order2.status == OrderStatus.REJECTED
    assert order2.tags.get("rejection_reason") == "Order price exceeds price limit"


def test_suspended_stock_order_rejected() -> None:
    """停牌股订单直接 REJECTED。"""
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})
    venue.set_time(datetime(2026, 1, 2, 9, 30))
    venue.update_suspended_stocks({"600000.SH"})

    oid = venue.send_order(_mk_order(symbol="600000.SH", qty=100, price=10.0, side="buy"))
    order = venue.get_order_status(oid)
    assert order is not None
    assert order.status == OrderStatus.REJECTED
    assert order.tags.get("rejection_reason") == "Stock is suspended"


def test_non_suspended_stock_not_blocked() -> None:
    """非停牌股不受停牌检查影响。"""
    venue = PaperTradingVenue(name="t", config={"initial_capital": 1_000_000.0})
    venue.set_time(datetime(2026, 1, 2, 9, 30))
    venue.update_suspended_stocks({"600000.SH"})

    oid = venue.send_order(_mk_order(symbol="000001.SZ", qty=100, price=10.0, side="buy"))
    order = venue.get_order_status(oid)
    assert order is not None
    assert order.status == OrderStatus.FILLED


@pytest.mark.parametrize(
    (
        "initial_cash",
        "side",
        "quantity",
        "price",
        "position_day",
        "position_quantity",
        "suspended",
        "previous_close",
        "expected_status",
        "expected_reason",
        "expected_executed_quantity",
    ),
    [
        pytest.param(10_000.0, "buy", 100.0, 10.0, None, 0.0, False, None, OrderStatus.FILLED, None, 100.0, id="buy_full_fill"),
        pytest.param(1_500.0, "buy", 300.0, 10.0, None, 0.0, False, None, OrderStatus.PARTIALLY_FILLED, None, 100.0, id="buy_cash_partial_fill"),
        pytest.param(999.0, "buy", 100.0, 10.0, None, 0.0, False, None, OrderStatus.REJECTED, "Insufficient cash", 0.0, id="buy_cash_rejected"),
        pytest.param(10_000.0, "buy", 50.0, 10.0, None, 0.0, False, None, OrderStatus.REJECTED, "Buy quantity must be a multiple of 100", 0.0, id="buy_non_lot_rejected"),
        pytest.param(10_000.0, "buy", 100.0, 10.0, None, 0.0, True, None, OrderStatus.REJECTED, "Stock is suspended", 0.0, id="suspended_symbol_rejected"),
        pytest.param(10_000.0, "buy", 100.0, 11.0, None, 0.0, False, 10.0, OrderStatus.REJECTED, "Order price exceeds price limit", 0.0, id="buy_at_limit_rejected"),
        pytest.param(10_000.0, "sell", 100.0, 10.0, date(2026, 1, 2), 100.0, False, None, OrderStatus.FILLED, None, 100.0, id="sell_prior_day_position"),
        pytest.param(10_000.0, "sell", 100.0, 10.0, date(2026, 1, 3), 100.0, False, None, OrderStatus.REJECTED, "T+1 rule violation: shares bought today cannot be sold today", 0.0, id="sell_same_day_locked_position"),
        pytest.param(10_000.0, "sell", 200.0, 10.0, date(2026, 1, 2), 100.0, False, None, OrderStatus.REJECTED, "Insufficient position", 0.0, id="sell_exceeds_position"),
    ],
)
def test_order_rule_decision_table(
    initial_cash: float,
    side: str,
    quantity: float,
    price: float,
    position_day: date | None,
    position_quantity: float,
    suspended: bool,
    previous_close: float | None,
    expected_status: OrderStatus,
    expected_reason: str | None,
    expected_executed_quantity: float,
) -> None:
    """订单方向、资金、整手、停牌、价格、持仓和 T+1 的正式边界表。"""
    venue = PaperTradingVenue(name="decision-table", config={"initial_capital": initial_cash})
    now = datetime(2026, 1, 3, 9, 30)
    venue.set_time(now)
    if position_day is not None:
        venue.portfolio.add_position_lot(
            asset_id="000001.SZ",
            quantity=position_quantity,
            cost_price=10.0,
            purchase_date=position_day,
        )
    if suspended:
        venue.update_suspended_stocks({"000001.SZ"})
    if previous_close is not None:
        venue.set_previous_close_prices({"000001.SZ": previous_close})

    order = venue.get_order_status(
        venue.send_order(_mk_order(symbol="000001.SZ", qty=quantity, price=price, side=side))
    )

    assert order is not None
    assert order.status == expected_status
    assert order.executed_quantity == pytest.approx(expected_executed_quantity)
    if expected_reason is not None:
        assert order.tags.get("rejection_reason") == expected_reason


@given(
    cash=st.integers(min_value=0, max_value=200_000),
    requested_lots=st.integers(min_value=1, max_value=30),
    price_cents=st.integers(min_value=100, max_value=20_000),
)
def test_buy_fill_never_exceeds_cash_or_requested_lot_quantity(
    cash: int,
    requested_lots: int,
    price_cents: int,
) -> None:
    """任意合法买单都不得产生负现金或非整手成交。"""
    initial_cash = float(cash)
    requested_quantity = float(requested_lots * 100)
    price = float(price_cents) / 100.0
    venue = PaperTradingVenue(name="property-cash", config={"initial_capital": initial_cash})
    venue.set_time(datetime(2026, 1, 2, 9, 30))

    order_id = venue.send_order(_mk_order(symbol="000001.SZ", qty=requested_quantity, price=price, side="buy"))
    order = venue.get_order_status(order_id)

    assert order is not None
    assert venue.portfolio.get_cash() >= -1e-6
    assert 0.0 <= order.executed_quantity <= requested_quantity
    assert int(order.executed_quantity) % 100 == 0
    assert venue.portfolio.get_total_position("000001.SZ") == pytest.approx(order.executed_quantity)
    assert venue.portfolio.get_cash() + order.executed_quantity * price == pytest.approx(initial_cash)


@pytest.mark.parametrize(
    ("sellable_lots", "locked_lots", "requested_lots", "expected_status", "expected_rejection"),
    [
        pytest.param(3, 2, 1, OrderStatus.FILLED, None, id="partial-sellable-position"),
        pytest.param(3, 2, 3, OrderStatus.FILLED, None, id="all-sellable-position"),
        pytest.param(
            3, 2, 4, OrderStatus.REJECTED,
            "T+1 rule violation: shares bought today cannot be sold today",
            id="one-lot-above-sellable",
        ),
        pytest.param(
            3, 2, 5, OrderStatus.REJECTED,
            "T+1 rule violation: shares bought today cannot be sold today",
            id="all-position-includes-locked-lots",
        ),
        pytest.param(
            0, 2, 1, OrderStatus.REJECTED,
            "T+1 rule violation: shares bought today cannot be sold today",
            id="only-locked-position",
        ),
        pytest.param(3, 2, 6, OrderStatus.REJECTED, "Insufficient position", id="one-lot-above-total"),
        pytest.param(0, 2, 3, OrderStatus.REJECTED, "Insufficient position", id="only-locked-and-above-total"),
    ],
)
def test_t1_rule_never_consumes_locked_same_day_lots(
    sellable_lots: int,
    locked_lots: int,
    requested_lots: int,
    expected_status: OrderStatus,
    expected_rejection: str | None,
) -> None:
    """卖单只能消费前一交易日已可卖仓位，不能穿透当日锁定 lot。"""
    venue = PaperTradingVenue(name="property-t1", config={"initial_capital": 100_000.0})
    now = datetime(2026, 1, 5, 9, 30)
    venue.set_time(now)
    if sellable_lots:
        venue.portfolio.add_position_lot(
            asset_id="000001.SZ",
            quantity=float(sellable_lots * 100),
            cost_price=10.0,
            purchase_date=date(2025, 12, 31),
        )
    venue.portfolio.add_position_lot(
        asset_id="000001.SZ",
        quantity=float(locked_lots * 100),
        cost_price=10.0,
        purchase_date=now.date(),
    )
    requested_quantity = float(requested_lots * 100)
    total_before = venue.portfolio.get_total_position("000001.SZ")

    sell_order = PaperTradingOrder(
        asset_id="000001.SZ",
        quantity=requested_quantity,
        limit_price=10.0,
        order_type="limit",
        side="sell",
        timestamp=now,
    )
    order_id = venue.send_order(sell_order)
    order = venue.get_order_status(order_id)

    assert order is not None
    assert order.status == expected_status
    assert order.tags.get("rejection_reason") == expected_rejection
    expected_fill = requested_quantity if expected_status == OrderStatus.FILLED else 0.0
    assert order.executed_quantity == expected_fill
    total_after = venue.portfolio.get_total_position("000001.SZ")
    sellable_after = venue.portfolio.get_sellable_position("000001.SZ", now.date())
    assert total_after == pytest.approx(total_before - expected_fill)
    assert total_after - sellable_after == pytest.approx(locked_lots * 100)


@given(
    cash=st.integers(min_value=0, max_value=200_000),
    requested_lots=st.integers(min_value=1, max_value=30),
    price_cents=st.integers(min_value=100, max_value=20_000),
)
def test_same_execution_input_has_deterministic_paper_result(
    cash: int,
    requested_lots: int,
    price_cents: int,
) -> None:
    """相同订单、时间和市场输入必须产生相同的状态、成交量与账户事实。"""
    requested_quantity = float(requested_lots * 100)
    price = float(price_cents) / 100.0

    def execute_once() -> tuple[OrderStatus, float, float, float]:
        venue = PaperTradingVenue(name="property-deterministic", config={"initial_capital": float(cash)})
        venue.set_time(datetime(2026, 1, 2, 9, 30))
        order = _mk_order(symbol="000001.SZ", qty=requested_quantity, price=price, side="buy")
        order.order_id = "fixed-order-id"
        result = venue.get_order_status(venue.send_order(order))
        assert result is not None
        return (
            result.status,
            result.executed_quantity,
            venue.portfolio.get_cash(),
            venue.portfolio.get_total_position("000001.SZ"),
        )

    assert execute_once() == execute_once()

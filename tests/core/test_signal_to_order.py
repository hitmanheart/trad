"""
文件路径：tests/core/test_signal_to_order.py
文件名：test_signal_to_order.py
文件职责：验证信号转订单的方向、优先级、资金上限与整手交易行为。
"""

from __future__ import annotations

from share.contracts.trading_signal_contracts import MarketSnapshot, OrderSide, Signal
from zcore.signal_to_order import SignalConverter


class PortfolioStub:
    """提供 SignalConverter 所需的最小持仓读取接口。"""

    def __init__(
        self,
        *,
        decision_value: float,
        available_cash: float,
        positions: dict[str, int],
    ) -> None:
        self._decision_value = decision_value
        self._available_cash = available_cash
        self._positions = positions

    def get_decision_value(self) -> float:
        return self._decision_value

    def get_available_cash(self) -> float:
        return self._available_cash

    def get_total_position(self, symbol: str) -> int:
        return self._positions.get(symbol, 0)


def test_convert_prioritizes_sell_orders_before_buy_orders() -> None:
    converter = SignalConverter()
    portfolio = PortfolioStub(
        decision_value=100_000.0,
        available_cash=100_000.0,
        positions={"SELL": 1_000},
    )
    market_data: MarketSnapshot = {
        "BUY": {"last_price": 10.0},
        "SELL": {"last_price": 10.0},
    }

    orders = converter.convert(
        [Signal(symbol="BUY", target_position=0.10), Signal(symbol="SELL", target_position=0.05)],
        portfolio,
        market_data,
    )

    assert [(order.asset_id, order.side, order.quantity) for order in orders] == [
        ("SELL", OrderSide.SELL, 500),
        ("BUY", OrderSide.BUY, 1_000),
    ]


def test_convert_caps_buy_orders_by_cash_and_rounds_to_a_share_lot() -> None:
    converter = SignalConverter()
    portfolio = PortfolioStub(
        decision_value=100_000.0,
        available_cash=10_000.0,
        positions={},
    )
    market_data: MarketSnapshot = {"BUY": {"last_price": 10.0}}

    orders = converter.convert([Signal(symbol="BUY", target_position=1.0)], portfolio, market_data)

    assert [(order.asset_id, order.side, order.quantity) for order in orders] == [
        ("BUY", OrderSide.BUY, 900),
    ]

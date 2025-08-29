import unittest

from datetime import date, datetime

from core.data.structures import OrderSide, Signal
from core.execution.i_order import IOrder
from core.execution.i_portfolio import IPortfolio
from core.signal_to_order import SignalConverter
from strategies.planner import Planner
from strategies.risk.risk_manager import RiskManager


class MockPortfolio(IPortfolio):
    def __init__(self, initial_cash: float = 0.0, market_data=None):
        self.initial_capital = initial_cash
        self.cash = initial_cash
        self.positions = {}
        self.market_data = market_data or {}

    def get_total_value(self) -> float:
        total_value = self.cash
        for symbol, quantity in self.positions.items():
            if symbol in self.market_data:
                total_value += quantity * self.market_data[symbol]["price"]
        return total_value

    def get_decision_value(self) -> float:
        return self.get_total_value()

    def get_current_positions(self) -> dict:
        return self.positions

    def get_available_cash(self) -> float:
        return self.cash

    # --- Implementation of abstract methods ---

    def update_on_fill(self, order: IOrder, execution_time: datetime, fill_quantity: float) -> None:
        pass

    def get_position(self, symbol: str) -> float:
        return self.positions.get(symbol, 0.0)

    def get_all_positions(self) -> dict[str, float]:
        return self.positions

    def get_cash(self) -> float:
        return self.cash

    def freeze_cash(self, amount: float) -> None:
        pass

    def unfreeze_cash(self, amount: float) -> None:
        pass

    def get_available_position(self, symbol: str, current_date: date) -> float:
        return self.get_position(symbol)

    def freeze_position(self, symbol: str, quantity: float, current_date: date) -> None:
        pass

    def unfreeze_position(self, symbol: str, quantity: float) -> None:
        pass

    def create_performance_report(self) -> dict[str, any]:
        return {}

    def to_dict(self) -> dict[str, any]:
        return {
            "cash": self.cash,
            "positions": self.positions,
            "total_value": self.get_total_value(),
        }


class TestPlanner(unittest.TestCase):
    def setUp(self):
        self.risk_manager = RiskManager()
        self.signal_converter = SignalConverter()
        self.planner = Planner(
            risk_manager=self.risk_manager,
            signal_converter=self.signal_converter,
            max_order_size=0.25,
            min_order_size=0.01,
            cash_buffer_ratio=0.05,
        )

        self.latest_market_data = {
            "STOCK_A": {"price": 100.0, "timestamp": datetime.now()},
            "STOCK_B": {"price": 50.0, "timestamp": datetime.now()},
            "STOCK_C": {"price": 200.0, "timestamp": datetime.now()},
        }

        self.portfolio = MockPortfolio(initial_cash=100000.0, market_data=self.latest_market_data)
        self.portfolio.positions = {"STOCK_A": 100}  # 100 * 100 = 10000

    def test_generate_trading_plan_buy_and_sell(self):
        # Arrange
        signals = [
            # To trigger a buy order of at least 100 shares, the target value needs to increase significantly.
            # Current value: 10k. Total portfolio value: 110k.
            # New target: Let's aim for a target value of 25k for STOCK_A.
            # New target_position = 25000 / 110000 ~= 0.227
            Signal(symbol="STOCK_A", target_position=0.23, signal_source="test"),
            Signal(symbol="STOCK_B", target_position=0.15, signal_source="test"),
            Signal(symbol="STOCK_C", target_position=0.0, signal_source="test"),
        ]

        self.portfolio.positions = {"STOCK_A": 100}  # 100 shares * $100/share = $10,000
        # total value = 100k cash + 10k stock = 110k

        # Act
        trading_plan = self.planner.generate_trading_plan(signals, self.portfolio, self.latest_market_data)

        # Assert
        self.assertIsInstance(trading_plan, list)
        self.assertEqual(len(trading_plan), 2)

        order_a = next((o for o in trading_plan if o.asset_id == "STOCK_A"), None)
        order_b = next((o for o in trading_plan if o.asset_id == "STOCK_B"), None)

        self.assertIsNotNone(order_a)
        self.assertEqual(order_a.side, OrderSide.BUY)
        # Total value 110k. Target 110k * 0.23 = 25.3k. Current 10k. Buy 15.3k. 15300/100 = 153 shares. Rounded down to 100.
        self.assertAlmostEqual(order_a.quantity, 100, delta=1)

        self.assertIsNotNone(order_b)
        self.assertEqual(order_b.side, OrderSide.BUY)
        # Total value is 110k. Target for B is 110k * 0.15 = 16.5k. Price is 50. 16500/50 = 330 shares. Rounded down to 300.
        self.assertAlmostEqual(order_b.quantity, 300, delta=1)

    def test_generate_trading_plan_with_rebalance(self):
        # Arrange
        signals = [
            # To trigger a sell of 100 shares, target position should be 0.
            Signal(symbol="STOCK_A", target_position=0.0, signal_source="test"),
            Signal(symbol="STOCK_B", target_position=0.20, signal_source="test"),
        ]
        self.portfolio.positions = {"STOCK_A": 100}  # 100 shares * $100/share = $10,000
        # total value = 100k cash + 10k stock = 110k

        # Act
        trading_plan = self.planner.generate_trading_plan(signals, self.portfolio, self.latest_market_data)

        # Assert
        self.assertEqual(len(trading_plan), 2)

        order_a = next(o for o in trading_plan if o.asset_id == "STOCK_A")
        order_b = next(o for o in trading_plan if o.asset_id == "STOCK_B")

        self.assertEqual(order_a.side, OrderSide.SELL)
        # Total value 110k. Target 0. Current 10k. Sell 10k. 10000/100 = 100 shares.
        self.assertAlmostEqual(order_a.quantity, 100, delta=1)

        self.assertEqual(order_b.side, OrderSide.BUY)
        # Total value 110k. Target 22k. Price 50. 22000/50 = 440 shares. Rounded down to 400.
        self.assertAlmostEqual(order_b.quantity, 400, delta=1)


if __name__ == "__main__":
    unittest.main()

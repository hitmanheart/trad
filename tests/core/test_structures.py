import queue
import unittest

from datetime import datetime
from unittest.mock import MagicMock

from core.data.structures import Portfolio
from core.events import OrderEvent
from core.exceptions import InsufficientFundsError, InsufficientPositionError


class TestPortfolio(unittest.TestCase):
    def setUp(self):
        self.initial_capital = 100000.0
        self.start_date = datetime(2023, 1, 1)
        self.event_queue = queue.Queue()
        self.market_data = MagicMock()
        self.portfolio = Portfolio(
            initial_capital=self.initial_capital,
            start_date=self.start_date,
            event_queue=self.event_queue,
            market_data=self.market_data,
        )

    def test_execute_market_order_buy_insufficient_funds(self):
        """测试资金不足时购买引发 InsufficientFundsError"""
        order = OrderEvent(
            strategy_tag="test_strategy",
            symbol="AAPL",
            order_type="MARKET",
            quantity=1_000_000,  # 远超资金
            direction="BUY",
        )
        price = 150.0
        with self.assertRaises(InsufficientFundsError):
            self.portfolio.execute_market_order(order, price)
        # 验证现金和持仓没有变化
        self.assertEqual(self.portfolio.cash, self.initial_capital)
        self.assertNotIn("AAPL", self.portfolio.positions)

    def test_execute_market_order_sell_insufficient_position(self):
        """测试持仓不足时出售引发 InsufficientPositionError"""
        order = OrderEvent(
            strategy_tag="test_strategy",
            symbol="AAPL",
            order_type="MARKET",
            quantity=10,  # 没有持仓
            direction="SELL",
        )
        price = 150.0
        with self.assertRaises(InsufficientPositionError):
            self.portfolio.execute_market_order(order, price)
        # 验证现金和持仓没有变化
        self.assertEqual(self.portfolio.cash, self.initial_capital)
        self.assertNotIn("AAPL", self.portfolio.positions)

    def test_execute_market_order_sell_partial_insufficient_position(self):
        """测试部分持仓不足时出售引发 InsufficientPositionError"""
        # 先建立部分持仓
        self.portfolio.positions["AAPL"] = 20
        self.portfolio.cash = 80_000  # 假设之前有交易
        order = OrderEvent(
            strategy_tag="test_strategy",
            symbol="AAPL",
            order_type="MARKET",
            quantity=30,  # 超过现有 20 股
            direction="SELL",
        )
        price = 150.0
        with self.assertRaises(InsufficientPositionError):
            self.portfolio.execute_market_order(order, price)
        # 验证现金和持仓没有变化
        self.assertEqual(self.portfolio.cash, 80_000)
        self.assertEqual(self.portfolio.positions.get("AAPL"), 20)


if __name__ == "__main__":
    unittest.main()

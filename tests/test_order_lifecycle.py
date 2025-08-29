import unittest
from datetime import datetime, date
from core.data.structures import MarketData
from core.execution.i_order import OrderStatus
from core.execution.paper_trading import PaperTradingVenue, PaperTradingOrder, PaperTradingTrade

class TestOrderLifecycle(unittest.TestCase):

    def setUp(self):
        """初始化测试环境"""
        config = {
            "initial_cash": 100000.0,
            "fee": {"model": "ConstantFeeModel", "rate": 0.0003, "min_fee": 5.0},
            "slippage": {"model": "ConstantSlippageModel", "spread": 0.01}
        }
        self.venue = PaperTradingVenue(venue_id="test_venue", config=config, account_tag="test_lifecycle")
        self.venue.set_time(datetime(2023, 1, 5, 9, 30))
        self.venue.set_previous_close_prices({"STOCK.000001": 10.0})

    def _create_market_snapshot(self, price: float) -> dict:
        """辅助函数，用于创建市场快照"""
        return {
            "STOCK.000001": {"close": price, "price": price}
        }

    def test_successful_buy_order_lifecycle(self):
        """测试成功的买入订单生命周期"""
        initial_cash = self.venue.portfolio.get_cash()
        order_price = 10.0
        order_quantity = 100

        # 1. 创建并发送买入订单
        order = PaperTradingOrder(
            asset_id="STOCK.000001",
            quantity=order_quantity,
            limit_price=order_price,
            order_type="limit",
            side="buy",
            timestamp=self.venue.current_time
        )
        # 按照异步模式，send_order 返回 order_id
        order_id = self.venue.send_order(order)
        self.assertIsNotNone(order_id, "send_order should return a valid order ID")

        # 2. 验证订单提交后，资金被冻结 (通过检查投资组合状态)
        self.assertGreater(self.venue.portfolio.frozen_cash, 0, "Frozen cash should be greater than 0 after sending order")
        self.assertLess(self.venue.portfolio.get_available_cash(), initial_cash, "Available cash should decrease after sending order")

        # 3. 处理订单
        market_snapshot = self._create_market_snapshot(10.0)
        trades = self.venue.process_orders(self.venue.current_time, market_snapshot)
        
        # 4. 验证成交后的投资组合状态
        self.assertEqual(len(trades), 1, "Should generate one trade record")
        trade = trades[0]

        # 通过 venue 查询订单的最终状态，而不是直接访问原始 order 对象
        final_order = self.venue.get_order_status(order_id)
        self.assertIsNotNone(final_order, f"Order {order_id} not found in venue.")
        self.assertEqual(final_order.status, OrderStatus.FILLED, "Order status should be FILLED")
        
        self.assertEqual(self.venue.portfolio.frozen_cash, 0, "Frozen cash should be 0 after order is filled")
        
        final_cash = initial_cash - (trade.executed_price * trade.executed_quantity) - trade.fees
        self.assertAlmostEqual(self.venue.portfolio.get_cash(), final_cash, places=4)
        self.assertEqual(self.venue.portfolio.get_position(asset_id="STOCK.000001"), order_quantity)

    def test_successful_sell_order_lifecycle(self):
        """测试成功的卖出订单生命周期"""
        # 准备持仓
        sell_quantity = 200
        self.venue.portfolio.add_position_lot(
            asset_id="STOCK.000001", 
            quantity=sell_quantity, 
            cost_price=9.0, 
            purchase_date=date(2023, 1, 3)
        )
        initial_cash = self.venue.portfolio.get_cash()
        initial_position = self.venue.portfolio.get_position(asset_id="STOCK.000001")

        # 1. 创建并发送卖出订单
        order_price = 10.5
        order = PaperTradingOrder(
            asset_id="STOCK.000001",
            quantity=sell_quantity,
            limit_price=order_price,
            order_type="limit",
            side="sell",
            timestamp=self.venue.current_time
        )
        order_id = self.venue.send_order(order)
        self.assertIsNotNone(order_id, "send_order should return a valid order ID")

        # 2. 验证订单提交后，持仓被冻结
        self.assertEqual(self.venue.portfolio.get_frozen_position("STOCK.000001"), sell_quantity)
        self.assertEqual(self.venue.portfolio.get_available_position("STOCK.000001", self.venue.current_time.date()), 0)

        # 3. 处理订单
        market_snapshot = self._create_market_snapshot(10.5)
        trades = self.venue.process_orders(self.venue.current_time, market_snapshot)

        # 4. 验证成交后的投资组合状态
        self.assertEqual(len(trades), 1)
        trade = trades[0]

        final_order = self.venue.get_order_status(order_id)
        self.assertIsNotNone(final_order, f"Order {order_id} not found in venue.")
        self.assertEqual(final_order.status, OrderStatus.FILLED, "Order status should be FILLED")

        self.assertEqual(self.venue.portfolio.get_frozen_position("STOCK.000001"), 0)
        
        final_cash = initial_cash + (trade.executed_price * trade.executed_quantity) - trade.fees
        self.assertAlmostEqual(self.venue.portfolio.get_cash(), final_cash, places=4)
        self.assertEqual(self.venue.portfolio.get_position(asset_id="STOCK.000001"), 0)

    def test_cancel_buy_order(self):
        """测试取消买入订单并解冻资金"""
        initial_cash = self.venue.portfolio.get_cash()
        order_price = 10.0
        order_quantity = 100

        # 1. 创建并发送买入订单
        order = PaperTradingOrder(
            asset_id="STOCK.000001",
            quantity=order_quantity,
            limit_price=order_price,
            order_type="limit",
            side="buy",
            timestamp=self.venue.current_time
        )
        order_id = self.venue.send_order(order)
        self.assertIsNotNone(order_id, "send_order should return a valid order ID")
        self.assertGreater(self.venue.portfolio.frozen_cash, 0, "Frozen cash should be greater than 0 after sending order")

        # 2. 取消订单
        self.venue.cancel_order(order_id)
        
        # 3. 验证订单状态和资金解冻
        final_order = self.venue.get_order_status(order_id)
        self.assertIsNotNone(final_order, f"Order {order_id} not found in venue.")
        self.assertEqual(final_order.status, OrderStatus.CANCELED)
        
        self.assertEqual(self.venue.portfolio.frozen_cash, 0)
        self.assertAlmostEqual(self.venue.portfolio.get_available_cash(), initial_cash, places=4)
        self.assertAlmostEqual(self.venue.portfolio.get_cash(), initial_cash, places=4)

    def test_cancel_sell_order(self):
        """测试取消卖出订单并解冻持仓"""
        # 准备持仓
        sell_quantity = 200
        self.venue.portfolio.add_position_lot(
            asset_id="STOCK.000001", 
            quantity=sell_quantity, 
            cost_price=9.0, 
            purchase_date=date(2023, 1, 3)
        )
        initial_position = self.venue.portfolio.get_position(asset_id="STOCK.000001")

        # 1. 创建并发送卖出订单
        order = PaperTradingOrder(
            asset_id="STOCK.000001",
            quantity=sell_quantity,
            limit_price=10.5,
            order_type="limit",
            side="sell",
            timestamp=self.venue.current_time
        )
        order_id = self.venue.send_order(order)
        self.assertIsNotNone(order_id, "send_order should return a valid order ID")
        self.assertEqual(self.venue.portfolio.get_frozen_position("STOCK.000001"), sell_quantity)

        # 2. 取消订单
        self.venue.cancel_order(order_id)

        # 3. 验证订单状态和持仓解冻
        final_order = self.venue.get_order_status(order_id)
        self.assertIsNotNone(final_order, f"Order {order_id} not found in venue.")
        self.assertEqual(final_order.status, OrderStatus.CANCELED)
        self.assertEqual(self.venue.portfolio.get_frozen_position("STOCK.000001"), 0)
        self.assertEqual(self.venue.portfolio.get_available_position("STOCK.000001", self.venue.current_time.date()), initial_position)
        self.assertEqual(self.venue.portfolio.get_position("STOCK.000001"), initial_position)

    def test_buy_order_insufficient_funds(self):
        """测试买入订单因资金不足而被拒绝"""
        initial_cash = self.venue.portfolio.get_cash()

        # 设置一个非常高的价格，确保资金不足
        order_price = self.venue.portfolio.get_cash() * 2
        order_quantity = 100

        # 创建并发送订单
        order = PaperTradingOrder(
            asset_id="STOCK.000001",
            quantity=order_quantity,
            limit_price=order_price,
            order_type="limit",
            side="buy",
            timestamp=self.venue.current_time
        )
        order_id = self.venue.send_order(order)

        # 验证订单被拒绝 (通过 venue 查询)
        final_order = self.venue.get_order_status(order_id)
        self.assertIsNotNone(final_order, f"Order {order_id} not found in venue.")
        self.assertEqual(final_order.status, OrderStatus.REJECTED)

        # 验证资金没有被冻结，总现金不变
        self.assertEqual(self.venue.portfolio.frozen_cash, 0)
        self.assertAlmostEqual(self.venue.portfolio.get_cash(), initial_cash, places=4)

if __name__ == '__main__':
    unittest.main()
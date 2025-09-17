import os
import sys
import unittest
from datetime import datetime, timedelta

# 确保可以从项目根目录导入模块
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from core.execution.i_order import OrderStatus
from core.execution.paper_trading import PaperTradingOrder, PaperTradingVenue


class TestPaperTradingVenue(unittest.TestCase):
    def setUp(self):
        """每个用例前初始化一个新的撮合场与初始时间。"""
        PaperTradingVenue.clear_instances()
        # 使用 _match_on_send=True，便于用例中下单即撮合
        self.venue = PaperTradingVenue.get_instance("test_venue", _match_on_send=True)
        # 设置初始资金与时间
        self.venue.portfolio.reset(1_000_000.0)
        self.start_time = datetime(2023, 1, 1, 9, 30)
        self.venue.set_time(self.start_time)

    def tearDown(self):
        """用例后清理单例缓存。"""
        PaperTradingVenue.clear_instances()

    def test_t1_rule_violation(self):
        """测试T+1规则：当天买入的股票不能当天卖出。"""
        self.venue.set_time(self.start_time)
        self.venue.portfolio.set_cash(2000)  # 确保现金足够
        # 先买入 100 股（10元）
        buy_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time,
        )
        buy_order_id = self.venue.send_order(buy_order)
        filled_buy_order = self.venue.get_order_status(buy_order_id)
        self.assertIsNotNone(filled_buy_order)
        self.assertEqual(filled_buy_order.status, OrderStatus.FILLED)

        # 更新组合（成交日在当前日）
        buy_trade = self.venue.trades[-1]
        self.venue.portfolio.update_on_fill(buy_trade)

        # 当天尝试卖出 100 股，应被 T+1 拒绝
        sell_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time,
        )
        sell_order_id = self.venue.send_order(sell_order)
        rejected_sell_order = self.venue.get_order_status(sell_order_id)
        self.assertIsNotNone(rejected_sell_order)
        self.assertEqual(rejected_sell_order.status, OrderStatus.REJECTED)
        self.assertIn("T+1", rejected_sell_order.tags.get("rejection_reason", ""))

    def test_buy_quantity_rule(self):
        """测试买入数量必须为100的整数倍。"""
        self.venue.set_time(self.start_time)
        # 非法数量：150（应被拒绝）
        buy_order_invalid = PaperTradingOrder(
            asset_id="SH600000",
            quantity=150,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time,
        )
        invalid_order_id = self.venue.send_order(buy_order_invalid)
        rejected_order = self.venue.get_order_status(invalid_order_id)
        self.assertIsNotNone(rejected_order)
        self.assertEqual(rejected_order.status, OrderStatus.REJECTED)
        self.assertIn("multiple of 100", rejected_order.tags.get("rejection_reason", ""))

        # 合法数量：200（应成交）
        buy_order_valid = PaperTradingOrder(
            asset_id="SH600000",
            quantity=200,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time,
        )
        valid_order_id = self.venue.send_order(buy_order_valid)
        filled_order = self.venue.get_order_status(valid_order_id)
        self.assertIsNotNone(filled_order)
        self.assertEqual(filled_order.status, OrderStatus.FILLED)

    def test_odd_lot_sell_rule(self):
        """测试卖出碎股允许：先持有120股，先卖20再卖100均应成功。"""
        self.venue.set_time(self.start_time)
        # 前一日买入，满足 T+1 可卖
        self.venue.portfolio.add_position_lot(
            "SH600000", 120, 9.0, (self.start_time - timedelta(days=1)).date()
        )

        # 卖出20股（碎股）
        sell_order_odd = PaperTradingOrder(
            asset_id="SH600000",
            quantity=20,
            limit_price=10.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time,
        )
        sell_order_odd_id = self.venue.send_order(sell_order_odd)
        filled_sell_order_odd = self.venue.get_order_status(sell_order_odd_id)
        self.assertIsNotNone(filled_sell_order_odd)
        self.assertEqual(filled_sell_order_odd.status, OrderStatus.FILLED)

        # 卖出剩余100股
        sell_order_full = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time,
        )
        sell_order_full_id = self.venue.send_order(sell_order_full)
        filled_sell_order_full = self.venue.get_order_status(sell_order_full_id)
        self.assertIsNotNone(filled_sell_order_full)
        self.assertEqual(filled_sell_order_full.status, OrderStatus.FILLED)

    def test_t1_sell_success(self):
        """测试T+1卖出成功：前一日买入的100股今日可卖。"""
        self.venue.set_time(self.start_time)
        self.venue.portfolio.add_position_lot(
            "SH600000", 100, 9.0, (self.start_time - timedelta(days=1)).date()
        )
        sell_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time,
        )
        sell_order_id = self.venue.send_order(sell_order)
        filled_sell_order = self.venue.get_order_status(sell_order_id)
        self.assertIsNotNone(filled_sell_order)
        self.assertEqual(filled_sell_order.status, OrderStatus.FILLED)

    def test_price_limit_rule(self):
        """测试涨跌停板规则：上穿11.0买入价拒绝，下穿9.0卖出价拒绝（昨收10.0）。"""
        self.venue.set_time(self.start_time)
        self.venue.set_previous_close_prices({"SH600000": 10.0})

        # 超过涨停（11.1）买入应拒绝
        buy_order_upper = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=11.1,
            order_type="limit",
            side="buy",
            timestamp=self.start_time,
        )
        buy_order_id = self.venue.send_order(buy_order_upper)
        rejected_buy_order = self.venue.get_order_status(buy_order_id)
        self.assertIsNotNone(rejected_buy_order)
        self.assertEqual(rejected_buy_order.status, OrderStatus.REJECTED)
        self.assertIn("exceeds price limit", rejected_buy_order.tags.get("rejection_reason", ""))

        # 昨日持仓，低于跌停（8.9）卖出应拒绝
        self.venue.portfolio.add_position_lot(
            "SH600000", 100, 10.0, (self.start_time - timedelta(days=1)).date()
        )
        sell_order_lower = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=8.9,
            order_type="limit",
            side="sell",
            timestamp=self.start_time,
        )
        sell_order_id = self.venue.send_order(sell_order_lower)
        rejected_sell_order = self.venue.get_order_status(sell_order_id)
        self.assertIsNotNone(rejected_sell_order)
        self.assertEqual(rejected_sell_order.status, OrderStatus.REJECTED)
        self.assertIn("exceeds price limit", rejected_sell_order.tags.get("rejection_reason", ""))

    def test_realistic_fee_model(self):
        """测试真实的A股手续费模型。"""
        config = {
            "initial_capital": 1_000_000.0,
            "fee": {
                "model": "RealisticFeeModel",
                "params": {
                    "commission_rate": 0.0003,
                    "min_commission": 5.0,
                    "stamp_duty_rate": 0.001,
                    "transfer_fee_rate": 0.00002,
                },
            },
            "slippage": {"model": "ConstantSlippageModel", "slippage_bps": 0.0},
        }
        venue = PaperTradingVenue.get_instance("fee_test", config=config, _match_on_send=True)
        venue.set_time(self.start_time)

        # 买入 1000 股 @10
        buy_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=1000,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time,
        )
        buy_order_id = venue.send_order(buy_order)
        filled_buy_order = venue.get_order_status(buy_order_id)
        self.assertIsNotNone(filled_buy_order)
        self.assertAlmostEqual(filled_buy_order.fee, 5.2, places=2)
        self.assertEqual(filled_buy_order.status, OrderStatus.FILLED)

        # 更新持仓
        self.assertGreater(len(venue.trades), 0)
        buy_trade = venue.trades[-1]
        venue.portfolio.update_on_fill(buy_trade)

        # 次日卖出 1000 股 @11
        venue.set_time(self.start_time + timedelta(days=1))
        sell_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=1000,
            limit_price=11.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time + timedelta(days=1),
        )
        sell_order_id = venue.send_order(sell_order)
        filled_sell_order = venue.get_order_status(sell_order_id)
        self.assertIsNotNone(filled_sell_order)
        self.assertEqual(filled_sell_order.status, OrderStatus.FILLED)
        self.assertAlmostEqual(filled_sell_order.fee, 16.22, places=2)

    def test_volume_based_slippage_model(self):
        """测试基于交易量的滑点模型（价格影响=0.001*sqrt(成交额)）。"""
        config = {
            "initial_capital": 1_000_000.0,
            "slippage": {"model": "VolumeBasedSlippageModel", "price_impact_factor": 0.001},
            "fee": {"model": "ConstantFeeModel", "fee_rate": 0.0},
        }
        venue = PaperTradingVenue.get_instance("slippage_test", config=config, _match_on_send=True)
        venue.set_time(self.start_time)

        # 买入 10000 股 @10
        buy_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=10000,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time,
        )
        buy_order_id = venue.send_order(buy_order)
        filled_buy_order = venue.get_order_status(buy_order_id)
        self.assertIsNotNone(filled_buy_order)
        self.assertAlmostEqual(filled_buy_order.executed_price, 10.3162, places=4)
        self.assertEqual(filled_buy_order.status, OrderStatus.FILLED)


if __name__ == "__main__":
    unittest.main()

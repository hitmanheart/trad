import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../../..')))

import unittest
from datetime import datetime, timedelta

from core.execution.i_order import OrderStatus
from core.execution.paper_trading import (PaperTradingOrder, PaperTradingVenue)


class TestPaperTradingVenue(unittest.TestCase):
    def setUp(self):
        """Set up a new PaperTradingVenue for each test."""
        PaperTradingVenue.clear_instances()
        # Use _match_on_send=True for immediate order matching in tests
        self.venue = PaperTradingVenue.get_instance("test_venue", _match_on_send=True)
        self.venue.portfolio.reset(1_000_000.0)
        self.start_time = datetime(2023, 1, 1, 9, 30)
        self.venue.set_time(self.start_time)

    def tearDown(self):
        """Clean up after each test."""
        PaperTradingVenue.clear_instances()

    def test_t1_rule_violation(self):
        """测试T+1规则，当天买入的股票不能当天卖出"""
        self.venue.set_time(self.start_time)
        self.venue.portfolio.set_cash(2000) # Ensure enough cash
        
        # Buy order
        buy_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time
        )
        buy_order_id = self.venue.send_order(buy_order)
        
        # Manually process the trade since we are in control here
        buy_trade = self.venue.trades[-1]
        self.venue.portfolio.update_on_fill(buy_trade)

        filled_buy_order = self.venue.get_order_status(buy_order_id)
        self.assertIsNotNone(filled_buy_order)
        self.assertEqual(filled_buy_order.status, OrderStatus.FILLED)

        # Try to sell on the same day
        sell_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.5,
            order_type="limit",
            side="sell",
            timestamp=self.start_time
        )
        sell_order_id = self.venue.send_order(sell_order)
        rejected_sell_order = self.venue.get_order_status(sell_order_id)
        self.assertIsNotNone(rejected_sell_order)
        self.assertEqual(rejected_sell_order.status, OrderStatus.REJECTED)
        self.assertIn("T+1", rejected_sell_order.tags.get("rejection_reason", ""))

    def test_buy_quantity_rule(self):
        """测试买入必须是100的整数倍"""
        self.venue.set_time(self.start_time)
        
        # Invalid quantity
        buy_order_invalid = PaperTradingOrder(
            asset_id="SH600000",
            quantity=150,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time
        )
        invalid_order_id = self.venue.send_order(buy_order_invalid)
        rejected_order = self.venue.get_order_status(invalid_order_id)
        self.assertIsNotNone(rejected_order)
        self.assertEqual(rejected_order.status, OrderStatus.REJECTED)
        self.assertIn("multiple of 100", rejected_order.tags["rejection_reason"])

        # Valid quantity
        buy_order_valid = PaperTradingOrder(
            asset_id="SH600000",
            quantity=200,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time
        )
        valid_order_id = self.venue.send_order(buy_order_valid)
        filled_order = self.venue.get_order_status(valid_order_id)
        self.assertIsNotNone(filled_order)
        self.assertEqual(filled_order.status, OrderStatus.FILLED)

    def test_odd_lot_sell_rule(self):
        """测试卖出碎股规则"""
        self.venue.set_time(self.start_time)
        self.venue.portfolio.add_position_lot("SH600000", 120, 9.0, (self.start_time - timedelta(days=1)).date())

        # Sell odd lot - should be allowed
        sell_order_odd = PaperTradingOrder(
            asset_id="SH600000",
            quantity=20,
            limit_price=10.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time
        )
        sell_order_odd_id = self.venue.send_order(sell_order_odd)
        filled_sell_order_odd = self.venue.get_order_status(sell_order_odd_id)
        self.assertIsNotNone(filled_sell_order_odd)
        self.assertEqual(filled_sell_order_odd.status, OrderStatus.FILLED)

        # Sell remaining - should be allowed
        sell_order_full = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time
        )
        sell_order_full_id = self.venue.send_order(sell_order_full)
        filled_sell_order_full = self.venue.get_order_status(sell_order_full_id)
        self.assertIsNotNone(filled_sell_order_full)
        self.assertEqual(filled_sell_order_full.status, OrderStatus.FILLED)

    def test_t1_sell_success(self):
        """测试T+1卖出成功"""
        self.venue.set_time(self.start_time)
        self.venue.portfolio.add_position_lot("SH600000", 100, 9.0, (self.start_time - timedelta(days=1)).date())

        sell_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=10.5,
            order_type="limit",
            side="sell",
            timestamp=self.start_time
        )
        sell_order_id = self.venue.send_order(sell_order)
        filled_sell_order = self.venue.get_order_status(sell_order_id)
        self.assertIsNotNone(filled_sell_order)
        self.assertEqual(filled_sell_order.status, OrderStatus.FILLED)

    def test_price_limit_rule(self):
        """测试涨跌停板规则"""
        self.venue.set_time(self.start_time)
        self.venue.set_previous_close_prices({"SH600000": 10.0})

        # Exceeds upper limit (11.0)
        buy_order_upper = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=11.1,
            order_type="limit",
            side="buy",
            timestamp=self.start_time
        )
        buy_order_id = self.venue.send_order(buy_order_upper)
        rejected_buy_order = self.venue.get_order_status(buy_order_id)
        self.assertIsNotNone(rejected_buy_order)
        self.assertEqual(rejected_buy_order.status, OrderStatus.REJECTED)
        self.assertIn("exceeds price limit", rejected_buy_order.tags.get("rejection_reason", ""))

        # Below lower limit (9.0)
        self.venue.portfolio.add_position_lot("SH600000", 100, 10.0, (self.start_time - timedelta(days=1)).date())
        sell_order_lower = PaperTradingOrder(
            asset_id="SH600000",
            quantity=100,
            limit_price=8.9,
            order_type="limit",
            side="sell",
            timestamp=self.start_time
        )
        sell_order_id = self.venue.send_order(sell_order_lower)
        rejected_sell_order = self.venue.get_order_status(sell_order_id)
        self.assertIsNotNone(rejected_sell_order)
        self.assertEqual(rejected_sell_order.status, OrderStatus.REJECTED)
        self.assertIn("exceeds price limit", rejected_sell_order.tags.get("rejection_reason", ""))

    def test_realistic_fee_model(self):
        """测试真实的A股手续费模型"""
        config = {
            "initial_capital": 1_000_000.0,
            "fee": {
                "model": "RealisticFeeModel",
                "params": {
                    "commission_rate": 0.0003,
                    "min_commission": 5.0,
                    "stamp_duty_rate": 0.001,
                    "transfer_fee_rate": 0.00002
                }
            },
            "slippage": {
                "model": "ConstantSlippageModel",
                "slippage_bps": 0.0
            }
        }
        # 使用 get_instance 获取 venue，并传入配置
        venue = PaperTradingVenue.get_instance("fee_test", config=config, _match_on_send=True)
        venue.set_time(self.start_time)

        # Buy order
        buy_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=1000,
            limit_price=10.0,
            order_type="limit",
            side="buy",
            timestamp=self.start_time
        )
        buy_order_id = venue.send_order(buy_order)
        filled_buy_order = venue.get_order_status(buy_order_id)
        self.assertIsNotNone(filled_buy_order)
        
        # Expected fee: commission = 1000 * 10 * 0.0003 = 3.0 (use 5.0 min), transfer_fee = 1000 * 10 * 0.00002 = 0.2. Total = 5.2
        self.assertAlmostEqual(filled_buy_order.fee, 5.2, places=2)
        self.assertEqual(filled_buy_order.status, OrderStatus.FILLED)

        # Manually update portfolio to reflect the filled buy order
        self.assertGreater(len(venue.trades), 0)
        buy_trade = venue.trades[-1]
        venue.portfolio.update_on_fill(buy_trade)

        # Sell order (now that portfolio is updated)
        venue.set_time(self.start_time + timedelta(days=1))
        sell_order = PaperTradingOrder(
            asset_id="SH600000",
            quantity=1000,
            limit_price=11.0,
            order_type="limit",
            side="sell",
            timestamp=self.start_time + timedelta(days=1)
        )
        sell_order_id = venue.send_order(sell_order)
        filled_sell_order = venue.get_order_status(sell_order_id)
        self.assertIsNotNone(filled_sell_order)
        self.assertEqual(filled_sell_order.status, OrderStatus.FILLED)

        # Expected fee: commission = 1000 * 11 * 0.0003 = 3.3 (use 5.0 min), stamp_duty = 1000 * 11 * 0.001 = 11.0, transfer_fee = 1000 * 11 * 0.00002 = 0.22. Total = 5.0 + 11.0 + 0.22 = 16.22
        self.assertAlmostEqual(filled_sell_order.fee, 16.22, places=2)

    def test_volume_based_slippage_model(self):
        """测试基于交易量的滑点模型"""
        config = {
            "initial_capital": 1_000_000.0,
            "slippage": {
                "model": "VolumeBasedSlippageModel",
                "price_impact_factor": 0.001
            },
            "fee": {
                "model": "ConstantFeeModel",
                "fee_rate": 0.0
            }
        }
        # 使用 get_instance 获取 venue
        venue = PaperTradingVenue.get_instance("slippage_test", config=config, _match_on_send=True)
        venue.set_time(self.start_time)

        # Buy order
        buy_order = PaperTradingOrder(
            asset_id="SH600000", 
            quantity=10000, 
            limit_price=10.0, 
            order_type="limit", 
            side="buy", 
            timestamp=self.start_time
        )
        buy_order_id = venue.send_order(buy_order)
        filled_buy_order = venue.get_order_status(buy_order_id)
        self.assertIsNotNone(filled_buy_order)

        # Expected slippage = 0.001 * sqrt(10000 * 10.0) = 0.3162
        # Expected execution price = 10.0 + 0.3162 = 10.3162
        self.assertAlmostEqual(filled_buy_order.executed_price, 10.3162, places=4)
        self.assertEqual(filled_buy_order.status, OrderStatus.FILLED)


if __name__ == '__main__':
    unittest.main()
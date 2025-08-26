import unittest

import pandas as pd

from strategies.planner import Planner
from strategies.risk.risk_manager import RiskManager


class TestPlanner(unittest.TestCase):
    def setUp(self):
        # 创建测试用的计划器
        self.risk_manager = RiskManager()
        self.planner = Planner(
            risk_manager=self.risk_manager,
            max_order_size=0.1,  # 单笔最大订单比例
            min_order_size=0.01,  # 单笔最小订单比例
            execution_batches=3,  # 执行批次
            cash_buffer_ratio=0.05,  # 现金缓冲比例
        )

        # 创建测试用的市场数据
        self.market_data = pd.DataFrame(
            {
                "symbol": ["000001.SH", "600036.SH", "300059.SZ", "000002.SH", "601318.SH"],
                "price": [35.2, 28.5, 42.8, 15.6, 60.3],
                "volume": [1000000, 800000, 500000, 1200000, 900000],
                "change": [0.02, 0.015, -0.01, 0.03, 0.005],
                "liquidity_score": [0.9, 0.85, 0.7, 0.95, 0.8],
            }
        )

        # 创建测试用的投资组合
        self.portfolio = {
            "cash": 50000,  # 现金数量
            "assets": {
                "000001.SH": {"quantity": 100, "price": 35.2},  # 价值3520
                "600036.SH": {"quantity": 200, "price": 28.5},  # 价值5700
                "300059.SZ": {"quantity": 150, "price": 42.8},  # 价值6420
            },
            "total_value": 50000 + 3520 + 5700 + 6420,  # 总价值65640
        }

        # 创建测试用的交易信号（已经过再平衡调整）
        self.signals = {
            "000001.SH": {
                "signal_type": "持有",
                "confidence": 0.85,
                "target_position": 0.1,
                "target_position_value": 6564.0,
                "current_position_value": 3520.0,
                "position_difference": 3044.0,
                "adjusted_target_position": 0.1,
                "rebalance_adjustment": 1.0,
            },
            "600036.SH": {
                "signal_type": "持有",
                "confidence": 0.75,
                "target_position": 0.1,
                "target_position_value": 6564.0,
                "current_position_value": 5700.0,
                "position_difference": 864.0,
                "adjusted_target_position": 0.1,
                "rebalance_adjustment": 1.0,
            },
            "300059.SZ": {
                "signal_type": "减持",
                "confidence": 0.6,
                "target_position": 0.05,
                "target_position_value": 3282.0,
                "current_position_value": 6420.0,
                "position_difference": -3138.0,
                "adjusted_target_position": 0.05,
                "rebalance_adjustment": 1.0,
            },
            "000002.SH": {
                "signal_type": "买入",
                "confidence": 0.9,
                "target_position": 0.15,
                "target_position_value": 9846.0,
                "current_position_value": 0.0,
                "position_difference": 9846.0,
                "adjusted_target_position": 0.15,
                "rebalance_adjustment": 1.0,
            },
        }

    def test_generate_trading_plan(self):
        # 测试生成交易计划
        trading_plan = self.planner.generate_trading_plan(self.signals, self.portfolio, self.market_data)

        # 检查交易计划是否合理
        self.assertIsInstance(trading_plan, dict)
        self.assertGreater(len(trading_plan), 0)

        # 检查每个订单是否包含必要的字段
        for _symbol, order in trading_plan.items():
            self.assertIn("signal_type", order)
            self.assertIn("quantity", order)
            self.assertIn("price", order)
            self.assertIn("value", order)
            self.assertIn("batch", order)
            self.assertIn("priority", order)

        # 验证买入信号的订单数量是否为正
        self.assertGreater(trading_plan["000001.SH"]["quantity"], 0)
        self.assertGreater(trading_plan["000002.SH"]["quantity"], 0)

        # 验证减持信号的订单数量是否为负
        self.assertLess(trading_plan["300059.SZ"]["quantity"], 0)

        # 验证持有信号的订单数量是否为0或很小
        self.assertAlmostEqual(trading_plan["600036.SH"]["quantity"], 0, delta=1)

    def test__generate_orders(self):
        # 测试生成订单
        orders = self.planner._generate_orders(self.signals, self.portfolio, self.market_data)

        # 检查订单是否合理
        self.assertIsInstance(orders, dict)
        self.assertEqual(len(orders), len(self.signals))

        # 检查每个订单是否包含必要的字段
        for _symbol, order in orders.items():
            self.assertIn("signal_type", order)
            self.assertIn("quantity", order)
            self.assertIn("price", order)
            self.assertIn("value", order)

        # 验证数量计算是否正确
        # 000001.SH: 需要买入 (6564 - 3520) / 35.2 = 86.48 股
        self.assertAlmostEqual(orders["000001.SH"]["quantity"], 86, delta=1)

        # 300059.SZ: 需要卖出 (3282 - 6420) / 42.8 = -73.32 股
        self.assertAlmostEqual(orders["300059.SZ"]["quantity"], -73, delta=1)

    def test__allocate_cash(self):
        # 测试现金分配
        # 总可用现金 = 50000 * (1 - 0.05) = 47500
        # 总需求 = 3044 + 864 + 9846 = 13754
        # 应该有足够的现金
        cash_allocation = self.planner._allocate_cash(self.signals, self.portfolio)

        self.assertIsInstance(cash_allocation, dict)
        self.assertEqual(
            len(cash_allocation), len([s for s in self.signals if self.signals[s]["signal_type"] in ["买入", "加仓"]])
        )

        # 验证现金分配是否合理
        total_allocated = sum(cash_allocation.values())
        total_needed = sum(
            self.signals[s]["position_difference"] for s in self.signals if self.signals[s]["position_difference"] > 0
        )

        self.assertLessEqual(total_allocated, self.portfolio["cash"] * (1 - self.planner.cash_buffer_ratio))
        self.assertAlmostEqual(total_allocated, total_needed, delta=10)

    def test__optimize_execution_batches(self):
        # 测试执行批次优化
        orders = self.planner._generate_orders(self.signals, self.portfolio, self.market_data)

        batched_orders = self.planner._optimize_execution_batches(orders, self.market_data)

        # 检查批次分配是否合理
        for _symbol, order in batched_orders.items():
            self.assertIn("batch", order)
            self.assertGreaterEqual(order["batch"], 1)
            self.assertLessEqual(order["batch"], self.planner.execution_batches)

        # 高流动性、高优先级的订单应该分配到较早的批次
        high_liquidity_symbol = "000002.SH"  # 流动性评分0.95
        low_liquidity_symbol = "300059.SZ"  # 流动性评分0.7

        self.assertLess(batched_orders[high_liquidity_symbol]["batch"], batched_orders[low_liquidity_symbol]["batch"])

    def test_apply_risk_check(self):
        # 测试风险检查
        orders = self.planner._generate_orders(self.signals, self.portfolio, self.market_data)

        # 修改一个订单使其风险过高
        orders["000002.SH"]["quantity"] = 10000  # 非常大的订单

        validated_orders = self.planner._apply_risk_check(orders, self.portfolio)

        # 验证风险检查是否生效
        self.assertLess(validated_orders["000002.SH"]["quantity"], orders["000002.SH"]["quantity"])
        self.assertLessEqual(
            abs(validated_orders["000002.SH"]["value"]) / self.portfolio["total_value"], self.planner.max_order_size
        )


if __name__ == "__main__":
    unittest.main()

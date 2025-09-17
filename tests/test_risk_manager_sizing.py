import unittest
from unittest.mock import Mock

import pandas as pd

from core.position_sizing.position_sizer import PositionSizer
from core.trading_context import TradingContext
from strategies.risk.risk_manager import RiskManager


class TestRiskManagerSizing(unittest.TestCase):
    def setUp(self):
        """设置测试环境"""
        config = {"max_position_size": 0.2, "max_daily_drawdown": 0.05, "max_consecutive_losses": 3}
        self.risk_manager = RiskManager(config)

        # 创建 mock 对象
        self.env_policy = Mock()
        self.context = TradingContext(config)

        # 创建 PositionSizer 实例
        self.position_sizer = PositionSizer(self.risk_manager, self.env_policy, self.context)

    def test_size_positions_normal_case(self):
        """测试正常情况下的仓位调整"""
        target_positions = {"AAPL": 0.3, "GOOGL": 0.2, "MSFT": 0.1}
        available_cash = 100000

        result = self.risk_manager.size_positions(target_positions, available_cash)

        # 验证结果不为空
        self.assertIsNotNone(result)
        # 验证所有资产都在结果中
        self.assertIn("AAPL", result)
        self.assertIn("GOOGL", result)
        self.assertIn("MSFT", result)

    def test_size_positions_exceed_limit(self):
        """测试仓位超出限制的情况"""
        target_positions = {
            "AAPL": 0.5,  # 超过默认最大仓位限制 0.2
            "GOOGL": 0.1,
        }
        available_cash = 100000

        result = self.risk_manager.size_positions(target_positions, available_cash)

        # 验证 AAPL 的仓位被限制在最大值
        self.assertAlmostEqual(result["AAPL"], 0.2, places=2)

    def test_determine_target_positions_normal_case(self):
        """测试 PositionSizer 的 determine_target_positions 方法正常情况"""
        # 准备测试数据
        raw_signals = pd.DataFrame(
            {"symbol": ["AAPL", "GOOGL", "MSFT"], "signal_strength": [0.8, 0.6, 0.4]}
        )

        # 设置 mock 返回值
        self.env_policy.get_adjustment_factor.return_value = 1.0

        # 执行测试
        result = self.position_sizer.determine_target_positions(raw_signals)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertIn("symbol", result.columns)
        self.assertIn("target_position", result.columns)
        self.assertEqual(len(result), 3)

    def test_determine_target_positions_empty_signals(self):
        """测试 PositionSizer 的 determine_target_positions 方法处理空信号"""
        # 准备测试数据
        raw_signals = pd.DataFrame({"symbol": [], "signal_strength": []})

        # 设置 mock 返回值
        self.env_policy.get_adjustment_factor.return_value = 1.0

        # 执行测试
        result = self.position_sizer.determine_target_positions(raw_signals)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertIn("symbol", result.columns)
        self.assertIn("target_position", result.columns)
        self.assertEqual(len(result), 0)

    def test_determine_target_positions_with_adjustment_factor(self):
        """测试 PositionSizer 的 determine_target_positions 方法处理环境调整因子"""
        # 准备测试数据
        raw_signals = pd.DataFrame({"symbol": ["AAPL", "GOOGL"], "signal_strength": [0.8, 0.6]})

        # 设置 mock 返回值
        self.env_policy.get_adjustment_factor.return_value = 0.5

        # 执行测试
        result = self.position_sizer.determine_target_positions(raw_signals)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertIn("symbol", result.columns)
        self.assertIn("target_position", result.columns)
        self.assertEqual(len(result), 2)

    def test_determine_target_positions_negative_signals(self):
        """测试 PositionSizer 的 determine_target_positions 方法处理负信号"""
        # 准备测试数据
        raw_signals = pd.DataFrame({"symbol": ["AAPL", "GOOGL"], "signal_strength": [-0.8, 0.6]})

        # 设置 mock 返回值
        self.env_policy.get_adjustment_factor.return_value = 1.0

        # 执行测试
        result = self.position_sizer.determine_target_positions(raw_signals)

        # 验证结果
        self.assertIsInstance(result, pd.DataFrame)
        self.assertIn("symbol", result.columns)
        self.assertIn("target_position", result.columns)
        self.assertEqual(len(result), 2)


if __name__ == "__main__":
    unittest.main()

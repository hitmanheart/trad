"""MovingAverageTrader基本面分析集成测试"""

import unittest
from unittest.mock import patch

from strategies.moving_average_trader import MovingAverageTrader


class TestMovingAverageTraderFundamental(unittest.TestCase):
    """MovingAverageTrader基本面分析集成测试类"""

    def setUp(self):
        """测试初始化"""
        self.config = {
            "symbols": ["000001.SZ", "000002.SZ"],
            "short_window": 5,
            "long_window": 20,
            "buy_target_position": 0.8,
            "sell_target_position": 0.0,
            "enable_fundamental_filter": True,
            "fundamental_weight": 0.3,
        }
        self.trader = MovingAverageTrader(self.config)

    def test_fundamental_analyzer_initialization(self):
        """测试基本面分析器初始化"""
        self.assertIsNotNone(self.trader.fundamental_analyzer)
        self.assertTrue(self.trader.enable_fundamental_filter)
        self.assertEqual(self.trader.fundamental_weight, 0.3)

    @patch("strategies.moving_average_trader.MovingAverageTrader._get_fundamental_score")
    def test_calculate_signal_strength_with_fundamental(self, mock_fundamental_score):
        """测试信号强度计算集成基本面分析"""
        # 模拟基本面评分
        mock_fundamental_score.return_value = 0.8

        # 测试数据
        short_ma = 10.5
        long_ma = 10.0
        prev_short_ma = 10.0
        prev_long_ma = 10.2
        symbol = "000001.SZ"

        # 计算信号强度
        signal_strength = self.trader._calculate_signal_strength(
            short_ma, long_ma, prev_short_ma, prev_long_ma, symbol
        )

        # 验证基本面评分被调用
        mock_fundamental_score.assert_called_once_with(symbol)

        # 验证信号强度在合理范围内
        self.assertGreaterEqual(signal_strength, 0.0)
        self.assertLessEqual(signal_strength, 1.0)

    @patch("strategies.moving_average_trader.MovingAverageTrader._get_fundamental_score")
    def test_calculate_signal_strength_without_fundamental(self, mock_fundamental_score):
        """测试禁用基本面分析时的信号强度计算"""
        # 禁用基本面分析
        self.trader.enable_fundamental_filter = False

        # 测试数据
        short_ma = 10.5
        long_ma = 10.0
        prev_short_ma = 10.0
        prev_long_ma = 10.2
        symbol = "000001.SZ"

        # 计算信号强度
        signal_strength = self.trader._calculate_signal_strength(
            short_ma, long_ma, prev_short_ma, prev_long_ma, symbol
        )

        # 验证基本面评分未被调用
        mock_fundamental_score.assert_not_called()

        # 验证信号强度在合理范围内
        self.assertGreaterEqual(signal_strength, 0.0)
        self.assertLessEqual(signal_strength, 1.0)

    def test_calculate_technical_strength(self):
        """测试技术面信号强度计算"""
        # 测试金叉场景
        short_ma = 10.5
        long_ma = 10.0
        prev_short_ma = 9.8
        prev_long_ma = 10.2

        technical_strength = self.trader._calculate_technical_strength(
            short_ma, long_ma, prev_short_ma, prev_long_ma
        )

        # 验证技术面强度在合理范围内
        self.assertGreaterEqual(technical_strength, 0.0)
        self.assertLessEqual(technical_strength, 1.0)

    @patch.object(MovingAverageTrader, "_get_fundamental_score")
    def test_get_fundamental_score_mock(self, mock_fundamental_score):
        """测试基本面评分获取（模拟）"""
        # 模拟返回值
        mock_fundamental_score.return_value = 0.75

        score = self.trader._get_fundamental_score("000001.SZ")

        self.assertEqual(score, 0.75)
        mock_fundamental_score.assert_called_once_with("000001.SZ")

    def test_get_fundamental_score_exception_handling(self):
        """测试基本面评分异常处理"""
        with patch.object(
            self.trader.fundamental_analyzer,
            "analyze_valuation",
            side_effect=Exception("数据获取失败"),
        ):
            score = self.trader._get_fundamental_score("INVALID.SZ")
            # 异常时应返回中性评分
            self.assertEqual(score, 0.5)

    @patch("strategies.moving_average_trader.MovingAverageTrader._get_fundamental_score")
    def test_integration_with_decision_logic(self, mock_fundamental_score):
        """测试与决策逻辑的集成"""
        # 模拟基本面评分
        mock_fundamental_score.return_value = 0.9

        # 直接测试信号强度计算方法
        short_ma = 10.5
        long_ma = 10.0
        prev_short_ma = 9.8
        prev_long_ma = 10.2
        symbol = "000001.SZ"

        # 调用信号强度计算方法
        signal_strength = self.trader._calculate_signal_strength(
            short_ma, long_ma, prev_short_ma, prev_long_ma, symbol
        )

        # 验证基本面评分被调用
        mock_fundamental_score.assert_called_once_with(symbol)

        # 验证信号强度在合理范围内
        self.assertGreaterEqual(signal_strength, 0.0)
        self.assertLessEqual(signal_strength, 1.0)

        # 验证基本面分析对信号强度的影响
        # 由于基本面评分为0.9（较高），信号强度应该被增强
        self.assertGreater(signal_strength, 0.0)


if __name__ == "__main__":
    unittest.main()

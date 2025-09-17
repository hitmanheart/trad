import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from strategies.valuation_deviation_detector import (
    ValuationDeviationConfig,
    ValuationDeviationDetector,
)


class TestValuationDeviationDetector(unittest.TestCase):
    """估值偏差检测器测试"""

    def setUp(self):
        """测试初始化"""
        self.config = ValuationDeviationConfig(
            short_term_days=20,
            medium_term_days=60,
            long_term_days=252,
            undervalued_percentile=0.2,
            overvalued_percentile=0.8,
        )
        self.detector = ValuationDeviationDetector(config=self.config)

        # 创建测试数据
        self.dates = pd.date_range("2023-01-01", "2024-01-01", freq="D")
        np.random.seed(42)

        # 模拟估值数据 - 创建明显的低估和高估情况
        pe_values = np.random.normal(15, 3, len(self.dates))
        pe_values[-1] = 8  # 当前PE明显偏低

        pb_values = np.random.normal(2.5, 0.5, len(self.dates))
        pb_values[-1] = 1.2  # 当前PB明显偏低

        self.valuation_data = pd.DataFrame(
            {
                "pe_ratio": pe_values,
                "pb_ratio": pb_values,
                "ps_ratio": np.random.normal(3, 0.8, len(self.dates)),
                "pcf_ratio": np.random.normal(8, 2, len(self.dates)),
            },
            index=self.dates,
        )

        # 模拟资金流数据
        self.fund_flow_data = pd.DataFrame(
            {
                "net_inflow": np.random.normal(0, 1000000, len(self.dates)),
                "total_volume": np.random.normal(10000000, 2000000, len(self.dates)),
            },
            index=self.dates,
        )

        # 最近20天设置为资金流入，确保比例超过阈值
        for i in range(20):
            self.fund_flow_data.iloc[-(i + 1), 0] = 1000000  # 净流入1M
            self.fund_flow_data.iloc[-(i + 1), 1] = 10000000  # 总成交量10M，比例=10%

    def test_config_initialization(self):
        """测试配置初始化"""
        self.assertEqual(self.config.short_term_days, 20)
        self.assertEqual(self.config.undervalued_percentile, 0.2)
        self.assertEqual(self.config.pe_weight, 0.3)

    def test_calculate_valuation_percentiles(self):
        """测试估值分位数计算"""
        result = self.detector.calculate_valuation_percentiles(
            symbol="000001", valuation_data=self.valuation_data
        )

        self.assertIn("symbol", result)
        self.assertIn("percentiles", result)
        self.assertIn("current_valuation", result)

        # 检查短期分位数
        short_term = result["percentiles"].get("short_term", {})
        self.assertIn("pe_percentile", short_term)
        self.assertIn("pb_percentile", short_term)

        # 由于我们设置了明显偏低的PE和PB，分位数应该很低
        self.assertLess(short_term["pe_percentile"], 30)
        self.assertLess(short_term["pb_percentile"], 30)

    def test_identify_deviation_signals(self):
        """测试偏差信号识别"""
        percentile_result = self.detector.calculate_valuation_percentiles(
            symbol="000001", valuation_data=self.valuation_data
        )

        signals = self.detector._identify_deviation_signals(percentile_result)

        self.assertIn("undervalued_signals", signals)
        self.assertIn("overvalued_signals", signals)
        self.assertIn("neutral_signals", signals)

        # 应该检测到低估信号
        self.assertGreater(len(signals["undervalued_signals"]), 0)
        self.assertGreater(signals["undervalued_strength"], 0)

    def test_analyze_fund_behavior(self):
        """测试资金行为分析"""
        behavior = self.detector._analyze_fund_behavior(
            symbol="000001", fund_flow_data=self.fund_flow_data, current_date=str(self.dates[-1])
        )

        self.assertIn("net_inflow_ratio", behavior)
        self.assertIn("inflow_trend", behavior)
        self.assertIn("behavior_score", behavior)

        # 由于我们设置了资金流入，应该检测到正面信号
        self.assertGreater(behavior["net_inflow_ratio"], 0)
        self.assertEqual(behavior["inflow_trend"], "strong_inflow")

    def test_calculate_deviation_score(self):
        """测试偏差评分计算"""
        # 模拟偏差信号
        deviation_signals = {
            "undervalued_signals": [
                {"metric": "pe", "signal_strength": 0.8},
                {"metric": "pb", "signal_strength": 0.7},
            ],
            "overvalued_signals": [],
            "undervalued_strength": 0.75,
            "overvalued_strength": 0,
        }

        # 模拟资金行为
        fund_behavior = {"behavior_score": 5.0}

        score = self.detector._calculate_deviation_score(deviation_signals, fund_behavior)

        # 应该是正分（低估+资金流入）
        self.assertGreater(score, 0)
        self.assertLessEqual(abs(score), self.config.max_deviation_score)

    def test_generate_investment_suggestion(self):
        """测试投资建议生成"""
        # 测试强烈买入建议
        suggestion = self.detector._generate_investment_suggestion(
            deviation_score=7.5, deviation_signals={"undervalued_signals": [{"metric": "pe"}]}
        )

        self.assertEqual(suggestion["action"], "strong_buy")
        self.assertIn("reason", suggestion)

        # 测试卖出建议
        suggestion = self.detector._generate_investment_suggestion(
            deviation_score=-7.5, deviation_signals={"overvalued_signals": [{"metric": "pe"}]}
        )

        self.assertEqual(suggestion["action"], "strong_sell")

        # 测试持有建议
        suggestion = self.detector._generate_investment_suggestion(
            deviation_score=0.5, deviation_signals={"neutral_signals": [{"metric": "pe"}]}
        )

        self.assertEqual(suggestion["action"], "hold")

    def test_calculate_confidence_level(self):
        """测试置信度计算"""
        # 高置信度情况
        deviation_signals = {
            "undervalued_signals": [{"metric": "pe"}, {"metric": "pb"}, {"metric": "ps"}],
            "overvalued_signals": [],
        }
        fund_behavior = {"behavior_score": 6.0}

        confidence = self.detector._calculate_confidence_level(deviation_signals, fund_behavior)
        self.assertEqual(confidence, "high")

        # 低置信度情况
        deviation_signals = {"undervalued_signals": [{"metric": "pe"}], "overvalued_signals": []}
        fund_behavior = {"behavior_score": 1.0}

        confidence = self.detector._calculate_confidence_level(deviation_signals, fund_behavior)
        self.assertEqual(confidence, "low")

    def test_detect_valuation_deviation_complete(self):
        """测试完整的估值偏差检测流程"""
        result = self.detector.detect_valuation_deviation(
            symbol="000001", valuation_data=self.valuation_data, fund_flow_data=self.fund_flow_data
        )

        # 检查返回结果结构
        required_keys = [
            "symbol",
            "current_date",
            "percentile_analysis",
            "deviation_signals",
            "fund_behavior",
            "deviation_score",
            "investment_suggestion",
            "confidence_level",
        ]

        for key in required_keys:
            self.assertIn(key, result)

        # 检查具体结果
        self.assertEqual(result["symbol"], "000001")
        self.assertIsInstance(result["deviation_score"], (int, float))
        self.assertIn(
            result["investment_suggestion"]["action"],
            ["strong_buy", "buy", "hold", "sell", "strong_sell"],
        )
        self.assertIn(result["confidence_level"], ["high", "medium", "low"])

        # 由于设置了明显低估+资金流入，应该是买入建议
        self.assertIn(result["investment_suggestion"]["action"], ["buy", "strong_buy"])

    def test_detect_valuation_deviation_no_fund_data(self):
        """测试无资金流数据的情况"""
        result = self.detector.detect_valuation_deviation(
            symbol="000001", valuation_data=self.valuation_data, fund_flow_data=None
        )

        self.assertNotIn("error", result)
        self.assertEqual(result["fund_behavior"]["inflow_trend"], "neutral")
        self.assertEqual(result["fund_behavior"]["behavior_score"], 0)

    def test_detect_valuation_deviation_insufficient_data(self):
        """测试数据不足的情况"""
        # 创建数据点很少的数据
        small_data = self.valuation_data.head(5)

        result = self.detector.detect_valuation_deviation(
            symbol="000001", valuation_data=small_data
        )

        # 应该能处理但可能有警告或降级处理
        self.assertIn("symbol", result)

    def test_batch_detect_deviation(self):
        """测试批量检测"""
        symbols = ["000001", "000002"]

        # Mock数据获取，实际使用时需要集成数据加载器
        with patch.object(self.detector, "detect_valuation_deviation") as mock_detect:
            mock_detect.return_value = {
                "symbol": "000001",
                "deviation_score": 5.0,
                "investment_suggestion": {"action": "buy"},
            }

            results = self.detector.batch_detect_deviation(
                symbols=symbols, valuation_data=self.valuation_data
            )

            self.assertEqual(len(results), len(symbols))
            self.assertIn("000001", results)
            self.assertIn("000002", results)

    def test_edge_cases(self):
        """测试边界情况"""
        # 测试空数据
        empty_data = pd.DataFrame()
        result = self.detector.calculate_valuation_percentiles(
            symbol="000001", valuation_data=empty_data
        )
        self.assertIn("error", result)

        # 测试包含NaN的数据
        nan_data = self.valuation_data.copy()
        nan_data.iloc[-10:, :] = np.nan

        result = self.detector.detect_valuation_deviation(symbol="000001", valuation_data=nan_data)

        # 应该能处理NaN值
        self.assertNotIn("error", result)

    def test_config_validation(self):
        """测试配置验证"""
        # 测试无效配置
        invalid_config = ValuationDeviationConfig(
            undervalued_percentile=0.9,  # 应该小于overvalued_percentile
            overvalued_percentile=0.1,
        )

        # 检测器应该能处理或警告无效配置
        detector = ValuationDeviationDetector(config=invalid_config)
        self.assertIsNotNone(detector)


class TestValuationDeviationConfig(unittest.TestCase):
    """估值偏差配置测试"""

    def test_default_config(self):
        """测试默认配置"""
        config = ValuationDeviationConfig()

        self.assertEqual(config.short_term_days, 20)
        self.assertEqual(config.undervalued_percentile, 0.2)
        self.assertEqual(config.overvalued_percentile, 0.8)
        self.assertEqual(
            config.pe_weight
            + config.pb_weight
            + config.ps_weight
            + config.pcf_weight
            + config.fund_flow_weight,
            1.0,
        )

    def test_custom_config(self):
        """测试自定义配置"""
        config = ValuationDeviationConfig(short_term_days=30, pe_weight=0.4, pb_weight=0.3)

        self.assertEqual(config.short_term_days, 30)
        self.assertEqual(config.pe_weight, 0.4)
        self.assertEqual(config.pb_weight, 0.3)


if __name__ == "__main__":
    unittest.main()

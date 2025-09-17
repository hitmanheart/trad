import unittest
from datetime import datetime
from unittest.mock import Mock

import numpy as np
import pandas as pd

from autogen.evaluator import StrategyEvaluator


class TestStrategyEvaluator(unittest.TestCase):
    """测试StrategyEvaluator类的功能"""

    def setUp(self):
        """设置测试环境"""
        # 创建模拟的回测引擎
        self.mock_backtesting_engine = Mock()

        # 创建适应度权重配置
        self.fitness_weights = {
            "stable": {
                "total_return": 0.3,
                "sharpe_ratio": 0.4,
                "max_drawdown": -0.3,
                "novelty_score": 0.1,
            },
            "trend": {
                "total_return": 0.5,
                "sharpe_ratio": 0.2,
                "max_drawdown": -0.2,
                "novelty_score": 0.1,
            },
            "opportunistic": {
                "total_return": 0.4,
                "sharpe_ratio": 0.3,
                "max_drawdown": -0.2,
                "novelty_score": 0.1,
            },
            "explorer": {
                "total_return": 0.2,
                "sharpe_ratio": 0.2,
                "max_drawdown": -0.1,
                "novelty_score": 0.5,
            },
        }

        self.evaluator = StrategyEvaluator(
            backtesting_engine=self.mock_backtesting_engine, fitness_weights=self.fitness_weights
        )

    def test_init_with_valid_parameters(self):
        """测试使用有效参数初始化"""
        self.assertIsNotNone(self.evaluator.backtesting_engine)
        self.assertEqual(self.evaluator.fitness_weights, self.fitness_weights)

    def test_init_with_none_backtesting_engine(self):
        """测试使用None回测引擎初始化应该抛出异常"""
        with self.assertRaises(ValueError) as context:
            StrategyEvaluator(None, self.fitness_weights)
        self.assertIn("Backtesting engine must be provided", str(context.exception))

    def test_init_with_none_fitness_weights(self):
        """测试使用None适应度权重初始化应该抛出异常"""
        with self.assertRaises(ValueError) as context:
            StrategyEvaluator(self.mock_backtesting_engine, None)
        self.assertIn("Fitness weights must be provided", str(context.exception))

    def test_evaluate_with_successful_backtest(self):
        """测试成功回测的评估"""
        # 准备测试数据
        strategy_config = {
            "symbols": ["AAPL", "GOOG"],
            "params": {"indicators": {"rsi": {"class": "RSI", "period": 14}}},
        }

        start_date = datetime(2023, 1, 1)
        end_date = datetime(2023, 12, 31)

        # 创建模拟的投资组合历史数据
        dates = pd.date_range(start_date, end_date, freq="D")
        portfolio_history = pd.DataFrame(
            {"total_value": np.linspace(10000, 12000, len(dates))}, index=dates
        )

        # 创建模拟的交易历史
        trade_history = [
            {"profit": 100, "symbol": "AAPL"},
            {"profit": -50, "symbol": "GOOG"},
            {"profit": 200, "symbol": "AAPL"},
        ]

        # 创建模拟的市场环境历史
        market_env_history = pd.DataFrame({"environment": ["bull"] * len(dates)}, index=dates)

        # 模拟回测结果
        backtest_results = {"portfolio_history": portfolio_history, "trade_history": trade_history}

        # 配置模拟回测引擎
        self.mock_backtesting_engine.run_single_strategy_backtest.return_value = backtest_results

        # 执行评估
        all_data = {
            "AAPL": pd.DataFrame({"close": [100, 101, 102]}),
            "GOOG": pd.DataFrame({"close": [200, 201, 202]}),
        }

        result = self.evaluator.evaluate(
            strategy_config=strategy_config,
            start_date=start_date,
            end_date=end_date,
            all_data=all_data,
            market_env_history=market_env_history,
        )

        # 验证结果结构
        self.assertIn("general_performance", result)
        self.assertIn("contextual_performance", result)
        self.assertIn("trader_fitness", result)
        self.assertIn("novelty_score", result)
        self.assertIn("portfolio_values", result)
        self.assertIn("phenotype", result)

        # 验证通用性能指标
        general_perf = result["general_performance"]
        self.assertIn("total_return", general_perf)
        self.assertIn("sharpe_ratio", general_perf)
        self.assertIn("max_drawdown", general_perf)
        self.assertIn("win_rate", general_perf)

        # 验证交易员适应度
        trader_fitness = result["trader_fitness"]
        for trader_type in ["stable", "trend", "opportunistic", "explorer"]:
            self.assertIn(trader_type, trader_fitness)
            self.assertIsInstance(trader_fitness[trader_type], (int, float))

    def test_get_default_evaluation(self):
        """测试默认评估结果"""
        result = self.evaluator._get_default_evaluation()

        # 验证结构完整性
        required_keys = [
            "general_performance",
            "contextual_performance",
            "trader_fitness",
            "novelty_score",
            "portfolio_values",
            "phenotype",
        ]

        for key in required_keys:
            self.assertIn(key, result)

        # 验证默认值
        general_perf = result["general_performance"]
        self.assertEqual(general_perf["total_return"], 0.0)
        self.assertEqual(general_perf["sharpe_ratio"], 0.0)

        trader_fitness = result["trader_fitness"]
        for trader_type in ["stable", "trend", "opportunistic", "explorer"]:
            self.assertEqual(trader_fitness[trader_type], 0.0)


if __name__ == "__main__":
    unittest.main()

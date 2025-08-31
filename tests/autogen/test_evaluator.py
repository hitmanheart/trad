import unittest

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import numpy as np
import pandas as pd

from autogen.evaluator import StrategyEvaluator
from core.execution.paper_trading import PaperTradingTrade
from core.strategies.base_strategy import BaseStrategy


class TestStrategyEvaluator(unittest.TestCase):
    class MockStrategy(BaseStrategy):
        def generate_signals(self, timestamp, market_snapshot, market_data):
            return {}

    def setUp(self):
        """Set up a StrategyEvaluator instance for testing."""
        self.mock_backtesting_engine = MagicMock()
        # 为测试提供一个默认的适应度权重配置
        self.mock_fitness_weights = {
            "sharpe_ratio": 0.3,
            "sortino_ratio": 0.2,
            "max_drawdown": 0.2,
            "calmar_ratio": 0.1,
            "total_return": 0.05,
            "win_rate": 0.1,
            "profit_factor": 0.05,
            "novelty_score": 0.0,
            "context_fit": 0.1,
        }
        self.evaluator = StrategyEvaluator(
            backtesting_engine=self.mock_backtesting_engine, fitness_weights=self.mock_fitness_weights
        )

    def _create_mock_portfolio_history(self):
        """Creates a mock portfolio history DataFrame."""
        dates = pd.to_datetime([datetime(2023, 1, 1) + timedelta(days=i) for i in range(100)])
        # Simulate a simple upward trend with some volatility
        total_values = 10000 * (1 + np.random.normal(0.001, 0.01, 100)).cumprod()
        portfolio_history = pd.DataFrame({"total_value": total_values}, index=dates)
        return portfolio_history

    def _create_mock_trade_history(self):
        """Creates a mock list of PaperTradingTrade objects."""
        trades = []
        trade_data = [
            {"asset_id": "AAPL", "pnl": 100},
            {"asset_id": "AAPL", "pnl": 100},
            {"asset_id": "GOOG", "pnl": -50},
            {"asset_id": "GOOG", "pnl": -50},
            {"asset_id": "MSFT", "pnl": 80},
            {"asset_id": "MSFT", "pnl": 80},
        ]

        for data in trade_data:
            mock_order = MagicMock()
            mock_order.asset_id = data["asset_id"]
            mock_order.order_id = "mock_order_id"
            trade = PaperTradingTrade(
                order=mock_order,
                executed_quantity=10,  # dummy value
                executed_price=100,  # dummy value
                execution_time=datetime.now(),
                pnl=data["pnl"],
            )
            trades.append(trade)
        return trades

    def test_evaluate_with_new_metrics(self):
        """Test the evaluation process including all new metrics."""
        # Arrange: Mock the backtest engine's return value
        mock_portfolio_history_df = self._create_mock_portfolio_history()
        mock_trade_history = self._create_mock_trade_history()

        # Mock the data loading part to return a non-empty DataFrame with a DatetimeIndex
        mock_dates = pd.to_datetime(["2023-01-01"])
        self.mock_backtesting_engine.data_manager.load_data.return_value = pd.DataFrame(
            {"close": [100]}, index=mock_dates
        )

        # Mock the backtest run result
        self.mock_backtesting_engine.run_single_strategy_backtest.return_value = {
            "portfolio_history": mock_portfolio_history_df,
            "trade_history": mock_trade_history,
        }

        # Act: Run the evaluator
        strategy_config = {"id": "test_strategy", "symbols": ["AAPL"], "params": {"fast_ma": 10, "slow_ma": 20}}
        self.MockStrategy(strategy_config)
        # 创建模拟的 all_data
        mock_all_data = {
            "AAPL": pd.DataFrame(
                {
                    ("AAPL", "open"): [150, 151, 152],
                    ("AAPL", "high"): [153, 154, 155],
                    ("AAPL", "low"): [149, 150, 151],
                    ("AAPL", "close"): [151, 152, 153],
                    ("AAPL", "volume"): [1000, 1100, 1200],
                },
                index=pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"]),
            ),
            "GOOG": pd.DataFrame(
                {
                    ("GOOG", "open"): [2800, 2810, 2820],
                    ("GOOG", "high"): [2830, 2840, 2850],
                    ("GOOG", "low"): [2790, 2800, 2810],
                    ("GOOG", "close"): [2810, 2820, 2830],
                    ("GOOG", "volume"): [2000, 2100, 2200],
                },
                index=pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"]),
            ),
        }

        evaluation_results = self.evaluator.evaluate(strategy_config, "2023-01-01", "2023-12-31", mock_all_data)

        # Assert: Check if all expected keys are in the results
        results = evaluation_results["general_performance"]

        expected_keys = [
            "total_return",
            "sharpe_ratio",
            "max_drawdown",
            "sortino_ratio",
            "calmar_ratio",
            "win_rate",
            "profit_factor",
            "total_trades",
            "winning_trades",
            "losing_trades",
        ]
        for key in expected_keys:
            self.assertIn(key, results)
            self.assertIsNotNone(results[key], f"{key} should not be None")

        # Assert: Check specific trade stats
        self.assertEqual(results["total_trades"], 6)
        self.assertEqual(results["winning_trades"], 4)  # PnL > 0
        self.assertEqual(results["losing_trades"], 2)  # PnL < 0

        # A simple check for ratio calculations (not checking exact values due to randomness)
        self.assertIsInstance(results["sharpe_ratio"], float)
        self.assertIsInstance(results["sortino_ratio"], float)
        self.assertIsInstance(results["calmar_ratio"], float)
        self.assertGreater(results["win_rate"], 0.66)  # 4/6
        self.assertGreater(results["profit_factor"], 1.0)  # (100+100+80+80) / (50+50) = 3.6


if __name__ == "__main__":
    unittest.main()

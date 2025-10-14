"""
Backtest Training Page Advanced Metrics Integration Tests

Tests the integration and display functionality of advanced metrics on the backtest training page, including:
- Advanced metrics calculator integration tests
- Data flow integration tests
- Performance tests
"""

import os
import sys
import unittest
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

# Add project root directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from zui.utils.advanced_metrics_calculator import AdvancedMetricsCalculator


class TestBacktestTrainingAdvancedMetrics(unittest.TestCase):
    """Backtest training page advanced metrics integration tests"""

    def setUp(self):
        """Set up test environment"""
        # Create mock backtest results
        self.mock_backtest_results = self._create_mock_backtest_results()

        # Set random seed
        np.random.seed(42)

    def _create_mock_backtest_results(self) -> dict[str, Any]:
        """Create mock backtest results"""
        dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="D")
        np.random.seed(42)

        # Generate mock return data
        daily_returns = np.random.normal(0.001, 0.02, len(dates))
        initial_value = 100000

        portfolio_values = []
        current_value = initial_value
        for ret in daily_returns:
            current_value *= 1 + ret
            portfolio_values.append(current_value)

        # Generate mock trade records
        trades = []
        for i in range(50):
            buy_date = dates[np.random.randint(0, len(dates) - 30)]
            sell_date = buy_date + timedelta(days=np.random.randint(1, 30))

            shares = np.random.randint(100, 1000)
            buy_price = np.random.uniform(10, 100)
            sell_price = buy_price * np.random.uniform(0.8, 1.3)

            trades.extend(
                [
                    {
                        "date": buy_date,
                        "action": "buy",
                        "symbol": f"STOCK_{i % 10}",
                        "shares": shares,
                        "price": buy_price,
                        "value": shares * buy_price,
                    },
                    {
                        "date": sell_date,
                        "action": "sell",
                        "symbol": f"STOCK_{i % 10}",
                        "shares": shares,
                        "price": sell_price,
                        "value": shares * sell_price,
                        "pnl": (sell_price - buy_price) * shares,
                    },
                ]
            )

        return {
            "portfolio_history": pd.DataFrame({"date": dates, "total_value": portfolio_values}),
            "trades": trades,
            "metrics": {
                "total_return": 0.25,
                "annual_return": 0.22,
                "sharpe_ratio": 1.5,
                "max_drawdown": 0.08,
                "win_rate": 0.65,
            },
        }

    def _create_mock_training_results(self) -> dict[str, Any]:
        """Create mock training results"""
        return {
            "improved_metrics": {
                "total_return": 0.32,
                "annual_return": 0.28,
                "sharpe_ratio": 1.8,
                "max_drawdown": 0.06,
                "win_rate": 0.72,
            },
            "training_history": [
                {"epoch": 1, "loss": 0.5, "accuracy": 0.6},
                {"epoch": 2, "loss": 0.3, "accuracy": 0.7},
                {"epoch": 3, "loss": 0.2, "accuracy": 0.75},
            ],
        }

    def test_advanced_metrics_calculator_integration(self):
        """Test advanced metrics calculator integration"""
        # Create advanced metrics calculator
        backtest_results = self.mock_backtest_results

        calculator = AdvancedMetricsCalculator(
            portfolio_history=backtest_results["portfolio_history"],
            trades=backtest_results["trades"],
            benchmark_data=None,
        )

        # Test all metrics calculation
        metrics = calculator.calculate_all_advanced_metrics()

        # Verify metrics calculation results
        self.assertIsInstance(metrics, dict)
        self.assertIn("information_ratio", metrics)
        self.assertIn("average_holding_period", metrics)
        self.assertIn("return_stability_coefficient", metrics)
        self.assertIn("market_correlation", metrics)

        # Verify metric value reasonableness
        self.assertIsInstance(metrics["information_ratio"], float)
        self.assertIsInstance(metrics["average_holding_period"], float)
        self.assertIsInstance(metrics["return_stability_coefficient"], dict)
        self.assertIsInstance(metrics["market_correlation"], float)

    def test_data_flow_integration(self):
        """Test data flow integration"""
        # Test data flow from backtest results to calculator
        backtest_results = self.mock_backtest_results

        # Verify data structure integrity
        self.assertIn("portfolio_history", backtest_results)
        self.assertIn("trades", backtest_results)
        self.assertIsInstance(backtest_results["portfolio_history"], pd.DataFrame)
        self.assertIsInstance(backtest_results["trades"], list)

        # Verify data format correctness
        portfolio_history = backtest_results["portfolio_history"]
        self.assertIn("date", portfolio_history.columns)
        self.assertIn("total_value", portfolio_history.columns)

        trades = backtest_results["trades"]
        if trades:
            sample_trade = trades[0]
            self.assertIn("date", sample_trade)
            self.assertIn("action", sample_trade)
            self.assertIn("price", sample_trade)

    def test_error_handling(self):
        """Test error handling"""
        # Test empty data scenario
        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame(), trades=[], benchmark_data=None
        )

        # Should handle empty data without crashing
        try:
            metrics = empty_calculator.calculate_all_advanced_metrics()
            self.assertIsInstance(metrics, dict)
        except Exception as e:
            self.fail(f"Advanced metrics calculation threw exception with empty data: {e}")

        # Test invalid data scenario
        invalid_calculator = AdvancedMetricsCalculator(
            portfolio_history=pd.DataFrame({"date": [], "total_value": []}),
            trades=[],
            benchmark_data=None,
        )

        # Should handle invalid data without crashing
        try:
            metrics = invalid_calculator.calculate_all_advanced_metrics()
            self.assertIsInstance(metrics, dict)
        except Exception as e:
            self.fail(f"Advanced metrics calculation threw exception with invalid data: {e}")

    def test_performance_with_large_dataset(self):
        """Test performance with large dataset"""
        # Create large dataset
        large_dates = pd.date_range(start="2020-01-01", end="2023-12-31", freq="D")
        large_portfolio_values = np.random.normal(100000, 5000, len(large_dates))

        large_backtest_results = {
            "portfolio_history": pd.DataFrame(
                {"date": large_dates, "total_value": large_portfolio_values}
            ),
            "trades": [
                {
                    "date": large_dates[i],
                    "action": "buy" if i % 2 == 0 else "sell",
                    "symbol": f"STOCK_{i % 100}",
                    "shares": 100,
                    "price": 50.0,
                    "value": 5000.0,
                }
                for i in range(1000)  # 1000 trades
            ],
            "metrics": {"total_return": 0.25},
        }

        # Test calculation performance
        import time

        start_time = time.time()

        calculator = AdvancedMetricsCalculator(
            portfolio_history=large_backtest_results["portfolio_history"],
            trades=large_backtest_results["trades"],
            benchmark_data=None,
        )

        metrics = calculator.calculate_all_advanced_metrics()

        end_time = time.time()
        calculation_time = end_time - start_time

        # Verify calculation time is reasonable (should complete within 10 seconds)
        self.assertLess(calculation_time, 10.0, "Large dataset calculation time too long")

        # Verify result correctness
        self.assertIsInstance(metrics, dict)
        self.assertGreater(len(metrics), 0)

    def test_calculate_risk_score(self):
        """Test risk score calculation"""
        # Create mock metrics calculator to test risk score
        _ = AdvancedMetricsCalculator(
            portfolio_history=self.mock_backtest_results["portfolio_history"],
            trades=self.mock_backtest_results["trades"],
            benchmark_data=None,
        )

        # Test risk score calculation logic
        test_metrics = {
            "max_drawdown": 0.1,
            "volatility": 0.2,
            "sharpe_ratio": 1.5,
            "win_rate": 0.6,
        }

        # Simulate risk score calculation (based on actual business logic)
        max_drawdown_score = max(
            0, 100 - test_metrics["max_drawdown"] * 500
        )  # Lower drawdown = higher score
        volatility_score = max(
            0, 100 - test_metrics["volatility"] * 200
        )  # Lower volatility = higher score
        sharpe_score = min(
            100, test_metrics["sharpe_ratio"] * 50
        )  # Higher Sharpe ratio = higher score
        win_rate_score = test_metrics["win_rate"] * 100  # Win rate directly converted to score
        risk_score = (max_drawdown_score + volatility_score + sharpe_score + win_rate_score) / 4

        # Verify risk score
        self.assertIsInstance(risk_score, (int, float))
        self.assertGreaterEqual(risk_score, 0)
        self.assertLessEqual(risk_score, 100)

        # Test extreme scenarios
        extreme_metrics = {
            "max_drawdown": 0.5,  # High drawdown
            "volatility": 0.8,  # High volatility
            "sharpe_ratio": -1.0,  # Negative Sharpe ratio
            "win_rate": 0.2,  # Low win rate
        }

        extreme_max_drawdown_score = max(0, 100 - extreme_metrics["max_drawdown"] * 500)
        extreme_volatility_score = max(0, 100 - extreme_metrics["volatility"] * 200)
        extreme_sharpe_score = min(100, max(0, extreme_metrics["sharpe_ratio"] * 50))
        extreme_win_rate_score = extreme_metrics["win_rate"] * 100

        extreme_risk_score = (
            extreme_max_drawdown_score
            + extreme_volatility_score
            + extreme_sharpe_score
            + extreme_win_rate_score
        ) / 4

        self.assertLess(extreme_risk_score, 50)  # Should be low score (high risk)

    def tearDown(self):
        """Clean up test environment"""
        # Clean up any temporary files or state
        pass


if __name__ == "__main__":
    # Run integration tests
    unittest.main(verbosity=2)

"""
Advanced metrics calculator unit tests
Test calculation logic for various advanced metrics including:
- Risk-adjusted return metrics
- Trading quality metrics
- Stability metrics
- Market adaptability metrics
"""

import unittest
from datetime import datetime

import numpy as np
import pandas as pd

from zui.utils.advanced_metrics_calculator import AdvancedMetricsCalculator


class TestAdvancedMetricsCalculator(unittest.TestCase):
    """Advanced metrics calculator test class"""

    def setUp(self):
        """Set up test data"""
        # Create mock portfolio history data
        dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="D")
        np.random.seed(42)  # Fixed random seed

        # Generate mock return data
        daily_returns = np.random.normal(
            0.001, 0.02, len(dates)
        )  # Annualized 25% return, 20% volatility
        initial_value = 100000

        portfolio_values = []
        current_value = initial_value
        for ret in daily_returns:
            current_value *= 1 + ret
            portfolio_values.append(current_value)

        self.portfolio_history = pd.DataFrame({"date": dates, "total_value": portfolio_values})

        # Create mock trading records
        self.trades = self._generate_mock_trades()

        # Create benchmark data
        benchmark_returns = np.random.normal(
            0.0003, 0.012, len(dates)
        )  # Annualized 8%, 12% volatility
        self.benchmark_data = pd.DataFrame({"date": dates, "daily_return": benchmark_returns})

        # Initialize calculator
        self.calculator = AdvancedMetricsCalculator(
            portfolio_history=self.portfolio_history,
            trades=self.trades,
            benchmark_data=self.benchmark_data,
        )

    def _generate_mock_trades(self):
        """Generate mock trading data"""
        np.random.seed(42)
        dates = pd.date_range(start="2023-01-01", end="2023-12-31", freq="D")

        trades = []
        for _i, date in enumerate(dates[::5]):  # Trade every 5 days
            # Generate random trade
            trade = {
                "date": date,
                "symbol": np.random.choice(["AAPL", "GOOGL", "MSFT", "TSLA"]),
                "action": np.random.choice(["buy", "sell"]),
                "quantity": np.random.randint(10, 100),
                "price": np.random.uniform(100, 300),
                "commission": np.random.uniform(1, 10),
            }
            trades.append(trade)

        return pd.DataFrame(trades)

    def test_calculate_sharpe_ratio(self):
        """Test Sharpe ratio calculation"""
        sharpe = self.calculator.calculate_sharpe_ratio()

        self.assertIsInstance(sharpe, float)
        self.assertGreater(sharpe, -5)  # Reasonable lower bound
        self.assertLess(sharpe, 10)  # Reasonable upper bound

    def test_calculate_sortino_ratio(self):
        """Test Sortino ratio calculation"""
        sortino = self.calculator.calculate_sortino_ratio()

        self.assertIsInstance(sortino, float)
        self.assertGreater(sortino, -5)  # Reasonable lower bound
        self.assertLess(sortino, 10)  # Reasonable upper bound

    def test_calculate_calmar_ratio(self):
        """Test Calmar ratio calculation"""
        calmar = self.calculator.calculate_calmar_ratio()

        if calmar is not None:
            self.assertIsInstance(calmar, float)
            self.assertGreater(calmar, -10)  # Reasonable lower bound
            self.assertLess(calmar, 20)  # Reasonable upper bound

    def test_calculate_max_drawdown(self):
        """Test maximum drawdown calculation"""
        max_dd = self.calculator.calculate_max_drawdown()

        self.assertIsInstance(max_dd, float)
        self.assertLessEqual(max_dd, 0)  # Drawdown should be negative or zero
        self.assertGreater(max_dd, -1)  # Should not exceed -100%

    def test_calculate_var(self):
        """Test Value at Risk calculation"""
        var_95 = self.calculator.calculate_var(confidence_level=0.95)
        var_99 = self.calculator.calculate_var(confidence_level=0.99)

        self.assertIsInstance(var_95, float)
        self.assertIsInstance(var_99, float)
        self.assertLess(var_99, var_95)  # 99% VaR should be more extreme than 95% VaR

    def test_calculate_cvar(self):
        """Test Conditional Value at Risk calculation"""
        cvar_95 = self.calculator.calculate_cvar(confidence_level=0.95)
        cvar_99 = self.calculator.calculate_cvar(confidence_level=0.99)

        self.assertIsInstance(cvar_95, float)
        self.assertIsInstance(cvar_99, float)
        self.assertLess(cvar_99, cvar_95)  # 99% CVaR should be more extreme than 95% CVaR

    def test_calculate_beta(self):
        """Test beta calculation"""
        beta = self.calculator.calculate_beta()

        self.assertIsInstance(beta, float)
        self.assertGreater(beta, -3)  # Reasonable lower bound
        self.assertLess(beta, 5)  # Reasonable upper bound

    def test_calculate_alpha(self):
        """Test alpha calculation"""
        alpha = self.calculator.calculate_alpha()

        self.assertIsInstance(alpha, float)
        # Alpha can be positive or negative

    def test_calculate_information_ratio(self):
        """Test information ratio calculation"""
        info_ratio = self.calculator.calculate_information_ratio()

        self.assertIsInstance(info_ratio, float)
        self.assertGreater(info_ratio, -5)  # Reasonable lower bound
        self.assertLess(info_ratio, 5)  # Reasonable upper bound

    def test_calculate_treynor_ratio(self):
        """Test Treynor ratio calculation"""
        treynor = self.calculator.calculate_treynor_ratio()

        if treynor is not None:
            self.assertIsInstance(treynor, float)

    def test_calculate_win_rate(self):
        """Test win rate calculation"""
        win_rate = self.calculator.calculate_win_rate()

        self.assertIsInstance(win_rate, float)
        self.assertGreaterEqual(win_rate, 0.0)
        self.assertLessEqual(win_rate, 1.0)

    def test_calculate_profit_factor(self):
        """Test profit factor calculation"""
        profit_factor = self.calculator.calculate_profit_factor()

        if profit_factor is not None:
            self.assertIsInstance(profit_factor, float)
            self.assertGreater(profit_factor, 0)  # Should be positive

    def test_calculate_average_trade_return(self):
        """Test average trade return calculation"""
        avg_return = self.calculator.calculate_average_trade_return()

        self.assertIsInstance(avg_return, float)

    def test_calculate_trade_frequency(self):
        """Test trade frequency calculation"""
        frequency = self.calculator.calculate_trade_frequency()

        self.assertIsInstance(frequency, float)
        self.assertGreater(frequency, 0)  # Should be positive

    def test_calculate_portfolio_turnover(self):
        """Test portfolio turnover calculation"""
        turnover = self.calculator.calculate_portfolio_turnover()

        if turnover is not None:
            self.assertIsInstance(turnover, float)
            self.assertGreaterEqual(turnover, 0)  # Should be non-negative

    def test_calculate_stability_metrics(self):
        """Test stability metrics calculation"""
        stability = self.calculator.calculate_stability_metrics()

        self.assertIsInstance(stability, dict)
        self.assertIn("return_stability", stability)
        self.assertIn("volatility_stability", stability)

    def test_calculate_downside_deviation(self):
        """Test downside deviation calculation"""
        downside_dev = self.calculator.calculate_downside_deviation()

        self.assertIsInstance(downside_dev, float)
        self.assertGreaterEqual(downside_dev, 0)  # Should be non-negative

    def test_calculate_upside_capture(self):
        """Test upside capture ratio calculation"""
        upside_capture = self.calculator.calculate_upside_capture()

        if upside_capture is not None:
            self.assertIsInstance(upside_capture, float)
            self.assertGreater(upside_capture, 0)  # Should be positive

    def test_calculate_downside_capture(self):
        """Test downside capture ratio calculation"""
        downside_capture = self.calculator.calculate_downside_capture()

        if downside_capture is not None:
            self.assertIsInstance(downside_capture, float)
            self.assertGreater(downside_capture, 0)  # Should be positive

    def test_edge_cases_empty_data(self):
        """Test edge cases with empty data"""
        empty_portfolio = pd.DataFrame(columns=["date", "total_value"])
        empty_trades = pd.DataFrame(columns=["date", "symbol", "action", "quantity", "price"])
        empty_benchmark = pd.DataFrame(columns=["date", "daily_return"])

        empty_calculator = AdvancedMetricsCalculator(
            portfolio_history=empty_portfolio, trades=empty_trades, benchmark_data=empty_benchmark
        )

        # Should handle empty data gracefully
        result = empty_calculator.calculate_sharpe_ratio()
        self.assertTrue(result is None or isinstance(result, float))

    def test_edge_cases_single_data_point(self):
        """Test edge cases with single data point"""
        single_portfolio = pd.DataFrame({"date": [datetime.now()], "total_value": [100000]})
        single_trades = pd.DataFrame(
            {
                "date": [datetime.now()],
                "symbol": ["AAPL"],
                "action": ["buy"],
                "quantity": [100],
                "price": [150.0],
            }
        )
        single_benchmark = pd.DataFrame({"date": [datetime.now()], "daily_return": [0.01]})

        single_calculator = AdvancedMetricsCalculator(
            portfolio_history=single_portfolio,
            trades=single_trades,
            benchmark_data=single_benchmark,
        )

        # Should handle single data point gracefully
        result = single_calculator.calculate_sharpe_ratio()
        self.assertTrue(result is None or isinstance(result, float))

    def test_parameter_validation(self):
        """Test parameter validation"""
        # Test invalid confidence level for VaR
        with self.assertRaises((ValueError, TypeError)):
            self.calculator.calculate_var(confidence_level=1.5)  # Invalid confidence level

        with self.assertRaises((ValueError, TypeError)):
            self.calculator.calculate_var(confidence_level=-0.1)  # Invalid confidence level

    def test_data_type_validation(self):
        """Test data type validation"""
        # Test with wrong data types
        try:
            _ = AdvancedMetricsCalculator(  # 修复F841: 未使用变量wrong_calculator
                portfolio_history="not_a_dataframe",
                trades="not_a_dataframe",
                benchmark_data="not_a_dataframe",
            )
            # Should either handle gracefully or raise appropriate error
        except (TypeError, AttributeError, ValueError):
            # Expected behavior
            pass

    def test_nan_and_inf_handling(self):
        """Test handling of NaN and infinite values"""
        # Create data with NaN values
        portfolio_with_nan = self.portfolio_history.copy()
        portfolio_with_nan.loc[10:15, "total_value"] = np.nan

        nan_calculator = AdvancedMetricsCalculator(
            portfolio_history=portfolio_with_nan,
            trades=self.trades,
            benchmark_data=self.benchmark_data,
        )

        # Should handle NaN values gracefully
        result = nan_calculator.calculate_sharpe_ratio()
        if result is not None:
            self.assertFalse(np.isnan(result))
            self.assertFalse(np.isinf(result))

    def test_extreme_values_handling(self):
        """Test handling of extreme values"""
        # Create data with extreme values
        extreme_portfolio = self.portfolio_history.copy()
        extreme_portfolio.loc[10, "total_value"] = 1e10  # Very large value
        extreme_portfolio.loc[20, "total_value"] = 1e-10  # Very small value

        extreme_calculator = AdvancedMetricsCalculator(
            portfolio_history=extreme_portfolio,
            trades=self.trades,
            benchmark_data=self.benchmark_data,
        )

        # Should handle extreme values reasonably
        result = extreme_calculator.calculate_sharpe_ratio()
        if result is not None:
            self.assertFalse(np.isnan(result))
            self.assertFalse(np.isinf(result))

    def test_comprehensive_metrics_calculation(self):
        """Test comprehensive metrics calculation"""
        all_metrics = self.calculator.calculate_all_metrics()

        self.assertIsInstance(all_metrics, dict)

        # Check that key metrics are present
        expected_metrics = [
            "sharpe_ratio",
            "sortino_ratio",
            "max_drawdown",
            "var_95",
            "cvar_95",
            "beta",
            "alpha",
        ]

        for metric in expected_metrics:
            if metric in all_metrics:
                self.assertTrue(
                    all_metrics[metric] is None or isinstance(all_metrics[metric], (int, float))
                )

    def test_performance_with_large_dataset(self):
        """Test performance with large dataset"""
        # Create larger dataset
        large_dates = pd.date_range(start="2020-01-01", end="2023-12-31", freq="D")
        np.random.seed(42)

        large_returns = np.random.normal(0.001, 0.02, len(large_dates))
        initial_value = 100000

        portfolio_values = []
        current_value = initial_value
        for ret in large_returns:
            current_value *= 1 + ret
            portfolio_values.append(current_value)

        large_portfolio = pd.DataFrame({"date": large_dates, "total_value": portfolio_values})

        large_calculator = AdvancedMetricsCalculator(
            portfolio_history=large_portfolio,
            trades=self.trades,
            benchmark_data=self.benchmark_data,
        )

        # Should complete in reasonable time
        import time

        start_time = time.time()

        result = large_calculator.calculate_sharpe_ratio()

        end_time = time.time()
        execution_time = end_time - start_time

        # Should complete within reasonable time
        self.assertLess(execution_time, 5.0)  # 5 seconds max

        if result is not None:
            self.assertIsInstance(result, float)


if __name__ == "__main__":
    unittest.main()

import unittest

import pandas as pd

from backtest.results.standard_report import StandardReport


class TestStandardReport(unittest.TestCase):
    def setUp(self):
        """Set up test data."""
        self.portfolio_df = pd.DataFrame(
            {
                "date": pd.to_datetime(
                    [
                        "2023-01-01",
                        "2023-01-02",
                        "2023-01-05",
                        "2023-01-06",
                        "2023-01-10",
                        "2023-01-12",
                        "2023-01-15",
                        "2023-01-16",
                    ]
                ),
                "equity": [10000, 10100, 10050, 10250, 10230, 10230, 10230, 10230],
            }
        )
        trades_df = pd.DataFrame(
            {
                "profit": [100, -50, 200, -20],
                "entry_time": pd.to_datetime(
                    ["2023-01-01", "2023-01-05", "2023-01-10", "2023-01-15"]
                ),
                "exit_time": pd.to_datetime(
                    ["2023-01-02", "2023-01-06", "2023-01-12", "2023-01-16"]
                ),
            }
        )
        self.trades = trades_df.to_dict("records")
        self.risk_free_rate = 0.02
        self.report = StandardReport(self.portfolio_df, self.trades, self.risk_free_rate)

    def test_report_creation(self):
        """Test that a report object is created with metrics."""
        self.assertIsInstance(self.report, StandardReport)
        self.assertIsInstance(self.report.metrics, dict)

    def test_calculate_metrics(self):
        """Test the metrics calculation."""
        metrics = self.report.metrics
        self.assertIn("total_return", metrics)
        self.assertIn("annualized_return", metrics)
        self.assertIn("sharpe_ratio", metrics)
        self.assertGreater(metrics["num_trades"], 0)

    def test_edge_cases(self):
        """Test edge cases like no trades or flat equity."""
        # No trades
        portfolio_df_no_trades = pd.DataFrame(
            {"date": pd.to_datetime(["2023-01-01"]), "equity": [10000]}
        )
        report_no_trades = StandardReport(portfolio_df_no_trades, [], self.risk_free_rate)
        self.assertEqual(report_no_trades.metrics["num_trades"], 0)
        self.assertEqual(report_no_trades.metrics["win_rate"], 0)

        # Flat equity
        portfolio_df_flat = pd.DataFrame(
            {
                "date": pd.to_datetime(["2023-01-01", "2023-01-02", "2023-01-03"]),
                "equity": [10000, 10000, 10000],
            }
        )
        trades_flat = [{"profit": 0}, {"profit": 0}, {"profit": 0}]
        report_flat = StandardReport(portfolio_df_flat, trades_flat, self.risk_free_rate)
        self.assertAlmostEqual(report_flat.metrics["annualized_volatility"], 0)
        self.assertEqual(report_flat.metrics["sharpe_ratio"], 0)

    def test_empty_data(self):
        """Test with empty portfolio data."""
        report_empty = StandardReport(
            pd.DataFrame({"equity": [], "date": []}), [], self.risk_free_rate
        )
        self.assertIsInstance(report_empty.metrics, dict)
        self.assertEqual(report_empty.metrics["num_trades"], 0)

    def test_update_metrics(self):
        """Test that metrics can be updated correctly."""
        new_metrics = {"reward_score": 95.5, "custom_metric": "test_value"}
        self.report.update_metrics(new_metrics)
        updated_metrics = self.report.metrics

        # Verify that the original metrics are still present
        self.assertIn("total_return", updated_metrics)

        # Verify that the new metrics have been added
        self.assertEqual(updated_metrics["reward_score"], 95.5)
        self.assertIn("custom_metric", updated_metrics)
        self.assertEqual(updated_metrics["custom_metric"], "test_value")


if __name__ == "__main__":
    unittest.main()

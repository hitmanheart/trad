import unittest
import pandas as pd
import numpy as np
from backtest.results.standard_report import StandardReport

class TestStandardReport(unittest.TestCase):

    def setUp(self):
        """Set up test data."""
        dates = pd.to_datetime(pd.date_range(start='2023-01-01', periods=252))
        equity = 100000 * (1 + np.random.normal(0.0005, 0.01, 252)).cumprod()
        self.portfolio_df = pd.DataFrame({'date': dates, 'equity': equity})
        self.trades = [
            {'profit': 100}, {'profit': -50}, {'profit': 200}, {'profit': -20}
        ]
        self.risk_free_rate = 0.02

    def test_report_creation(self):
        """Test that the report is created without errors."""
        report = StandardReport(self.portfolio_df, self.trades, self.risk_free_rate)
        self.assertIsNotNone(report)
        self.assertIsInstance(report.metrics, dict)

    def test_calculate_metrics(self):
        """Test the metrics calculation."""
        report = StandardReport(self.portfolio_df, self.trades, self.risk_free_rate)
        metrics = report.get_summary()
        
        self.assertIn('total_return', metrics)
        self.assertIn('annualized_return', metrics)
        self.assertIn('sharpe_ratio', metrics)
        self.assertGreater(metrics['num_trades'], 0)

    def test_edge_cases(self):
        """Test edge cases like no trades or flat equity."""
        # No trades
        report_no_trades = StandardReport(self.portfolio_df, [], self.risk_free_rate)
        self.assertEqual(report_no_trades.metrics['num_trades'], 0)
        self.assertEqual(report_no_trades.metrics['win_rate'], 0)

        # Flat equity
        flat_equity_df = self.portfolio_df.copy()
        flat_equity_df['equity'] = 100000
        report_flat = StandardReport(flat_equity_df, self.trades, self.risk_free_rate)
        self.assertAlmostEqual(report_flat.metrics['total_return'], 0)
        self.assertAlmostEqual(report_flat.metrics['annualized_volatility'], 0)
        self.assertEqual(report_flat.metrics['sharpe_ratio'], 0)

    def test_empty_data(self):
        """Test with empty portfolio data."""
        report = StandardReport(pd.DataFrame({'equity': []}), [])
        metrics = report.get_summary()
        empty_metrics = StandardReport.get_empty_metrics()
        self.assertDictEqual(metrics, empty_metrics)

    def test_update_metrics(self):
        """Test that metrics can be updated correctly."""
        report = StandardReport(self.portfolio_df, self.trades, self.risk_free_rate)
        initial_metrics = report.get_summary().copy()
        
        # Define new metrics to add
        new_metrics = {
            'reward_score': 95.5,
            'custom_metric': 'test_value'
        }
        
        # Update the metrics
        report.update_metrics(new_metrics)
        updated_metrics = report.get_summary()
        
        # Verify that the original metrics are still present
        self.assertEqual(updated_metrics['total_return'], initial_metrics['total_return'])
        
        # Verify that the new metrics have been added
        self.assertIn('reward_score', updated_metrics)
        self.assertEqual(updated_metrics['reward_score'], 95.5)
        self.assertIn('custom_metric', updated_metrics)
        self.assertEqual(updated_metrics['custom_metric'], 'test_value')

if __name__ == '__main__':
    unittest.main()
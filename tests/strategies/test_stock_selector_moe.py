import unittest

from unittest.mock import MagicMock, patch

import pandas as pd
import torch

from strategies.stock_selector import StockSelector


class TestStockSelectorMoE(unittest.TestCase):
    @patch("strategies.stock_selector.StockPoolManager")
    @patch("strategies.stock_selector.DataProcessor")
    @patch("strategies.stock_selector.DataLoader")
    @patch("strategies.stock_selector.MarketEnvJudge")
    def setUp(self, mock_market_env_judge, mock_data_loader, mock_data_processor, mock_stock_pool_manager):
        """
        Set up for the tests.
        """
        self.config = {
            "use_moe": True,
            "stable_stocks_limit": 2,
            "trend_stocks_limit": 2,
            "opportunistic_stocks_limit": 2,
            "explorer_stocks_limit": 2,
        }

        # Mock the constructor of StockSelector's dependencies
        self.mock_market_judge = mock_market_env_judge.return_value
        self.mock_data_loader = mock_data_loader.get_instance.return_value
        self.mock_data_processor = mock_data_processor.return_value
        self.mock_stock_pool_manager = mock_stock_pool_manager.return_value

        self.stock_selector = StockSelector(config=self.config)

        # Now, manually mock the instances on the stock_selector object
        self.stock_selector.market_judge = self.mock_market_judge
        self.stock_selector.data_loader = self.mock_data_loader
        self.stock_selector.data_processor = self.mock_data_processor
        self.stock_selector.stock_pool_manager = self.mock_stock_pool_manager
        self.stock_selector.gating_network = MagicMock()

        # Mock stock pool
        self.mock_stock_pool = pd.DataFrame(
            {"ts_code": ["600000.SH", "600001.SH", "600002.SH", "600003.SH", "600004.SH"]}
        )
        self.stock_selector.stock_pool_manager.get_stock_pool.return_value = self.mock_stock_pool
        self.stock_selector.update_stock_pool()

    def _mock_data(self):
        """
        Mocks the data returned by the data loader and processor.
        """
        # Mock market environment
        self.stock_selector.market_judge.analyze_market_environment.return_value = {
            "market_state": "牛市",
            "probabilities": [0.1, 0.7, 0.1, 0.05, 0.05],
        }

        # Mock fundamental, technical, and event data
        mock_fundamental_data = pd.DataFrame(
            {
                "ts_code": self.mock_stock_pool["ts_code"],
                "pe_ttm": [10, 15, 20, 25, 30],
                "pb": [1, 1.5, 2, 2.5, 3],
                "dv_ratio": [0.03, 0.02, 0.01, 0.015, 0.025],
                "debt_to_assets": [0.4, 0.5, 0.6, 0.7, 0.8],
            }
        )
        mock_technical_data = pd.DataFrame(
            {
                "ts_code": self.mock_stock_pool["ts_code"],
                "rsi": [60, 70, 40, 80, 50],
                "macd": [0.1, 0.2, -0.1, 0.3, 0.0],
                "cci": [100, 150, -50, 200, 0],
                "atr": [0.5, 0.6, 0.4, 0.7, 0.55],
                "mom": [1, 2, -1, 3, 0.5],
            }
        )
        mock_event_data = pd.DataFrame(
            {"ts_code": self.mock_stock_pool["ts_code"], "sentiment_score": [0.8, 0.6, 0.2, 0.9, 0.5]}
        )

        self.stock_selector._get_fundamental_data = MagicMock(return_value=mock_fundamental_data)
        self.stock_selector._get_technical_data = MagicMock(return_value=mock_technical_data)
        self.stock_selector._get_event_data = MagicMock(return_value=mock_event_data)

    def test_select_stocks_with_moe(self):
        """
        Test the MoE stock selection logic.
        """
        self._mock_data()

        # Mock gating network output
        # Assign each stock to a different expert
        gating_outputs = [
            torch.tensor([[0.8, 0.1, 0.05, 0.05]]),  # Stock 1 -> stable
            torch.tensor([[0.1, 0.8, 0.05, 0.05]]),  # Stock 2 -> trend
            torch.tensor([[0.05, 0.1, 0.8, 0.05]]),  # Stock 3 -> opportunistic
            torch.tensor([[0.05, 0.05, 0.1, 0.8]]),  # Stock 4 -> explorer
            torch.tensor([[0.7, 0.1, 0.1, 0.1]]),  # Stock 5 -> stable
        ]
        self.stock_selector.gating_network.side_effect = gating_outputs

        # Run the selection
        market_data = pd.DataFrame()  # Not used in MoE path
        selections = self.stock_selector._select_stocks_with_moe(market_data)

        # Check the assignments
        self.assertIn("600000.SH", selections["stable"])
        self.assertIn("600004.SH", selections["stable"])
        self.assertIn("600001.SH", selections["trend"])
        self.assertIn("600002.SH", selections["opportunistic"])
        self.assertIn("600003.SH", selections["explorer"])

        # Check the limits
        self.assertEqual(len(selections["stable"]), 2)
        self.assertEqual(len(selections["trend"]), 1)  # Only one stock was assigned
        self.assertEqual(len(selections["opportunistic"]), 1)
        self.assertEqual(len(selections["explorer"]), 1)


if __name__ == "__main__":
    unittest.main()

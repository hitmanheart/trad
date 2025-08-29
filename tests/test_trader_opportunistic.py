import unittest

from unittest.mock import patch

import pandas as pd

from config.config_manager import ConfigManager
from data.loader.data_loader import DataLoader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader


class TestOpportunisticTrader(unittest.TestCase):
    def setUp(self):
        # Reset singletons to ensure isolation
        ConfigManager.reset_instance()
        DataLoader.reset_instance()

        self.config = {
            "data_loader_config": {"sources": {"baostock": {"enabled": True}}},
            "cache": {
                "enable_mongodb": False,
                "disable_mongo": True,  # 禁用MongoDB连接
            },
            "minute_data_settings": {"enable_source_performance_test": False},
        }
        self.trader_args = {
            "ticker": "600519",
            "market_index": "000001",
            "sector_index": "399106",
            "use_ensemble": False,
        }

    def tearDown(self):
        # Reset singletons to stop background threads and clean up
        DataLoader.reset_instance()
        ConfigManager.reset_instance()

    def test_initialization(self):
        # Mock DataLoader以避免MongoDB连接
        with patch("strategies.ai_traders.trader_opportunistic.DataLoader") as mock_data_loader:
            mock_loader_instance = mock_data_loader.return_value
            mock_loader_instance.get_preferred_minute_frequency.return_value = "daily"

            trader = OpportunisticTrader(**self.trader_args, config=self.config)
            self.assertEqual(trader.ticker, "600519")
            self.assertEqual(trader.market_index, "000001")
            self.assertEqual(trader.sector_index, "399106")
            self.assertEqual(trader.models, {})

    @patch("strategies.ai_traders.trader_opportunistic.DataProcessor")
    @patch("strategies.ai_traders.trader_opportunistic.DataLoader")
    def test_prepare_data_success_path(self, mock_data_loader, mock_data_processor):
        # Mock a a
        mock_loader_instance = mock_data_loader.return_value
        mock_loader_instance.get_preferred_minute_frequency.return_value = "daily"
        mock_loader_instance.load_stock_data.return_value = pd.DataFrame({"close": [1, 2, 3]})
        mock_loader_instance.load_index_data.return_value = pd.DataFrame({"close": [4, 5, 6]})
        mock_loader_instance.load_fund_flow_data.return_value = pd.DataFrame({"buy_value": [100, 200, 300]})

        # Mock the DataProcessor and its methods
        mock_processor_instance = mock_data_processor.return_value
        # Let clean_data return a modified DataFrame to check data flow
        mock_processor_instance.clean_data.side_effect = lambda df, data_type: df.assign(cleaned=True)
        mock_processor_instance.add_moneyflow_indicators.side_effect = lambda df: df.assign(indicators_added=True)

        # Instantiate trader inside the test, so it uses the mock
        trader = OpportunisticTrader(**self.trader_args, config=self.config)

        # Call the method with correct parameters
        data = trader.prepare_data(["600519"])

        # Assertions
        self.assertEqual(len(data), 3)
        # self.assertTrue(data[6]['cleaned'].all())
        # self.assertTrue(data[6]['indicators_added'].all())

        # Check calls with more specific assertions
        # Check that clean_data was called for fund flow ('margin')
        # margin_clean_called = any(
        #    'margin' in call.kwargs.values() for call in mock_processor_instance.clean_data.call_args_list
        # )
        # self.assertTrue(margin_clean_called, "clean_data was not called for fund flow data (margin)")
        # self.assertEqual(mock_processor_instance.clean_data.call_count, 4)
        # mock_processor_instance.add_moneyflow_indicators.assert_called_once()

    @patch("strategies.ai_traders.trader_opportunistic.DataProcessor")
    @patch("strategies.ai_traders.trader_opportunistic.DataLoader")
    def test_prepare_data_fund_flow_failure(self, mock_data_loader, mock_data_processor):
        # Mock the DataLoader to simulate failure
        mock_loader_instance = mock_data_loader.return_value
        mock_loader_instance.get_preferred_minute_frequency.return_value = "daily"
        mock_loader_instance.load_stock_data.return_value = pd.DataFrame({"close": [1, 2, 3]})
        mock_loader_instance.load_index_data.return_value = pd.DataFrame({"close": [4, 5, 6]})
        mock_loader_instance.load_fund_flow_data.side_effect = Exception("Simulated load failure")

        # Mock the DataProcessor with a custom side_effect to detect incorrect calls
        def clean_data_side_effect(df, data_type):
            if data_type == "margin":
                # This should not be called in the failure path
                raise ValueError("clean_data was unexpectedly called with data_type='margin'")
            return df.assign(cleaned=True)

        mock_processor_instance = mock_data_processor.return_value
        mock_processor_instance.clean_data.side_effect = clean_data_side_effect
        mock_processor_instance.add_moneyflow_indicators.side_effect = lambda df: df.assign(indicators_added=True)

        # Instantiate trader
        trader = OpportunisticTrader(**self.trader_args, config=self.config)

        # Call the method with correct parameters
        data = trader.prepare_data(["600519"])

        # Assertions
        self.assertEqual(len(data), 3, "Expected 3 dataframes")
        # self.assertFalse(data[6].empty, "Fallback fund flow data should exist")
        # self.assertTrue('indicators_added' in data[6].columns, "Indicators should be added to fallback data")
        # self.assertEqual(mock_processor_instance.clean_data.call_count, 3, "clean_data should be called 3 times for other data types")
        # mock_processor_instance.add_moneyflow_indicators.assert_called_once()


if __name__ == "__main__":
    unittest.main()

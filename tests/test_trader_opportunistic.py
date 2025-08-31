import unittest

from unittest.mock import patch

import pandas as pd

from config.config_manager import ConfigManager
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from trad_data.loader.data_loader import DataLoader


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

    @patch("strategies.ai_traders.trader_opportunistic.DataLoader")
    def test_prepare_data_success_path(self, mock_data_loader):
        # Mock the DataLoader
        mock_loader_instance = mock_data_loader.return_value
        mock_loader_instance.get_stock_data.return_value = pd.DataFrame(
            {"open": [1, 2, 3], "high": [1, 2, 3], "low": [1, 2, 3], "close": [1, 2, 3], "volume": [100, 200, 300]}
        )

        # Instantiate trader inside the test, so it uses the mock
        trader = OpportunisticTrader(**self.trader_args, config=self.config)

        # Call the method with correct parameters
        data = trader.prepare_data(stock_code="600519", start_date="2023-01-01", end_date="2023-01-03")

        # Assertions
        self.assertEqual(len(data), 3)
        self.assertIn("600519_close", data.columns)
        mock_loader_instance.get_stock_data.assert_called_once_with("600519", "2023-01-01", "2023-01-03", "qfq")

    @patch("strategies.ai_traders.trader_opportunistic.DataLoader")
    def test_prepare_data_load_failure(self, mock_data_loader):
        # Mock the DataLoader to simulate failure
        mock_loader_instance = mock_data_loader.return_value
        mock_loader_instance.get_stock_data.return_value = pd.DataFrame()  # empty dataframe

        # Instantiate trader
        trader = OpportunisticTrader(**self.trader_args, config=self.config)

        # Call the method and assert it raises ValueError
        with self.assertRaises(ValueError) as context:
            trader.prepare_data(stock_code="600519", start_date="2023-01-01", end_date="2023-01-03")

        self.assertIn("无法获取股票数据: 600519", str(context.exception))


if __name__ == "__main__":
    unittest.main()

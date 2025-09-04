import unittest

from unittest.mock import MagicMock, patch

import pandas as pd

from pandas.testing import assert_frame_equal

# Assuming paths, adjust if necessary
from config.config_manager import ConfigManager
from trad_data.loader.data_loader import DataLoader
from trad_data.loader.data_source_manager import DataSourceManager


class TestDataLoader(unittest.TestCase):
    def setUp(self):
        """Set up a clean testing environment before each test."""
        # Reset singletons to ensure test isolation
        ConfigManager.reset_instance()
        DataSourceManager.reset_instance()
        DataLoader.reset_instance()

        # 1. Mock the source loader that DataSourceManager will return
        self.mock_source_loader = MagicMock()
        self.mock_source_loader.load_stock_daily.return_value = pd.DataFrame({"close": [1, 2, 3]})
        self.mock_source_loader.load_index_daily.return_value = pd.DataFrame({"close": [10, 20, 30]})
        self.mock_source_loader.load_minute.return_value = pd.DataFrame({"close": [100, 200, 300]})

        # 2. Mock DataSourceManager
        self.mock_dsm = MagicMock(spec=DataSourceManager)
        self.mock_dsm.get_loader.return_value = self.mock_source_loader
        self.mock_dsm.get_source_priority.return_value = ["test_source"]

        # 3. Patch DataSourceManager.get_instance() to return our mock
        self.dsm_patcher = patch(
            "trad_data.loader.data_source_manager.DataSourceManager.get_instance", return_value=self.mock_dsm
        )
        self.dsm_patcher.start()
        self.addCleanup(self.dsm_patcher.stop)

        # 4. Patch ConfigManager
        self.mock_cm_patcher = patch("config.config_manager.ConfigManager")
        self.mock_cm_instance = self.mock_cm_patcher.start()
        self.addCleanup(self.mock_cm_patcher.stop)

        # Get a fresh instance of DataLoader which will now use the mocks
        self.data_loader = DataLoader.get_instance()

    def test_load_stock_data_delegates_to_source_manager(self):
        """Tests that load_stock_data correctly delegates its call to the source_manager."""
        expected_df = pd.DataFrame({"close": [1, 2, 3]})
        result_df = self.data_loader.load_stock_data(symbol="AAPL", start_date="2023-01-01", end_date="2023-01-03")

        self.mock_dsm.get_loader.assert_any_call("test_source")
        self.mock_source_loader.load_stock_daily.assert_called_once_with(
            symbol="AAPL", start_date="2023-01-01", end_date="2023-01-03", fields=None, limit=None
        )
        assert_frame_equal(result_df, expected_df)

    def test_load_index_data_delegates_to_source_manager(self):
        """Tests that load_index_data correctly delegates its call to the source_manager."""
        expected_df = pd.DataFrame({"close": [10, 20, 30]})
        result_df = self.data_loader.load_index_data(index="SPX", start_date="2023-01-01", end_date="2023-01-03")

        self.mock_dsm.get_loader.assert_any_call("test_source")
        self.mock_source_loader.load_index_daily.assert_called_once_with(
            index="SPX", start_date="2023-01-01", end_date="2023-01-03", fields=None, limit=None
        )
        assert_frame_equal(result_df, expected_df)


if __name__ == "__main__":
    unittest.main()

import unittest

from unittest.mock import MagicMock, patch

import pandas as pd

from pandas.testing import assert_frame_equal

from config.config_manager import ConfigManager
from trad_data.data_cache import DataCache
from trad_data.loader.data_loader import DataLoader
from trad_data.loader.data_source_manager import DataSourceManager


class TestDataLoader(unittest.TestCase):
    def setUp(self):
        """Set up a clean testing environment before each test."""
        ConfigManager.reset_instance()
        DataCache.reset_instance()
        DataSourceManager.reset_instance()
        DataLoader.reset_instance()

        # 1. Mock the loader that DataSourceManager will return
        self.mock_source_loader = MagicMock()
        self.mock_source_loader.load_stock_daily = MagicMock()
        self.mock_source_loader.load_index_daily = MagicMock()
        self.mock_source_loader.load_minute = MagicMock()

        # 2. Mock DataSourceManager
        self.mock_dsm = MagicMock(spec=DataSourceManager)
        self.mock_dsm.get_loader.return_value = self.mock_source_loader
        self.mock_dsm.get_source_priority.return_value = ["test_source"]

        # 3. Patch DataSourceManager.get_instance() to return our mock
        self.dsm_patcher = patch("trad_data.loader.data_source_manager.DataSourceManager.get_instance")
        mock_get_dsm_instance = self.dsm_patcher.start()
        mock_get_dsm_instance.return_value = self.mock_dsm
        self.addCleanup(self.dsm_patcher.stop)

        self.mock_cm_patcher = patch("config.config_manager.ConfigManager")
        self.mock_cm_patcher.start()
        self.addCleanup(self.mock_cm_patcher.stop)

        self.mock_cache_patcher = patch("trad_data.data_cache.DataCache")
        self.mock_cache_patcher.start()
        self.addCleanup(self.mock_cache_patcher.stop)

    def test_load_stock_data_delegates_to_source_manager(self):
        """Tests that load_stock_data correctly delegates its call to the source_manager."""
        loader = DataLoader.get_instance()
        expected_df = pd.DataFrame({"close": [100]})
        self.mock_source_loader.load_stock_daily.return_value = expected_df

        result_df = loader.load_stock_daily(
            stock_code="600519.SH",
            start_date="2023-01-01",
            end_date="2023-01-03",
            adjust="qfq",
        )

        self.mock_dsm.get_loader.assert_called_once_with("test_source")
        self.mock_source_loader.load_stock_daily.assert_called_once_with(
            symbol="600519.SH", start_date="2023-01-01", end_date="2023-01-03", adjust="qfq", frequency="daily"
        )
        assert_frame_equal(result_df, expected_df)

    def test_load_index_data_delegates_to_source_manager(self):
        """Tests that load_index_data correctly delegates its call to the source_manager."""
        loader = DataLoader.get_instance()
        expected_df = pd.DataFrame({"close": [3000]})
        self.mock_source_loader.load_index_daily.return_value = expected_df

        result_df = loader.load_index_daily(
            index_code="000300.SH",
            start_date="2023-01-01",
            end_date="2023-01-03",
        )

        self.mock_dsm.get_loader.assert_called_once_with("test_source")
        self.mock_source_loader.load_index_daily.assert_called_once_with(
            symbol="000300.SH", start_date="2023-01-01", end_date="2023-01-03"
        )
        assert_frame_equal(result_df, expected_df)

    def test_initialize_data_sources_uses_config(self):
        """_initialize_data_sources should honor config and prewarm loaders."""
        loader = DataLoader.get_instance()

        # Prepare a realistic config
        loader.config = {
            "data_sources": {"source_priority": {"stock_daily": ["src_a", "src_b"]}}
        }

        self.mock_dsm.reset_mock()
        self.mock_dsm.get_source_priority.return_value = ["src_a", "src_b"]

        loader._initialize_data_sources()

        self.mock_dsm.get_source_priority.assert_called_once_with("stock_daily")
        self.mock_dsm.get_loader.assert_any_call("src_a")
        self.mock_dsm.get_loader.assert_any_call("src_b")


if __name__ == "__main__":
    unittest.main(verbosity=2)

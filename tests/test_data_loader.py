import unittest

from unittest.mock import MagicMock, PropertyMock, patch

import pandas as pd

from pandas.testing import assert_frame_equal

from config.config_manager import ConfigManager
from data.data_cache import DataCache

# Components to be tested or mocked
from data.loader.data_loader import DataLoader
from data.loader.data_source_manager import DataSourceManager


class TestDataLoader(unittest.TestCase):
    def setUp(self):
        """Set up a clean testing environment before each test."""
        ConfigManager.reset_instance()
        DataCache.reset_instance()
        DataSourceManager.reset_instance()
        DataLoader.reset_instance()

        self.mock_dsm = MagicMock(spec=DataSourceManager)
        self.mock_dsm.load_stock_data = MagicMock()
        self.mock_dsm.load_index_data = MagicMock()

        self.dsm_patcher = patch.object(DataLoader, "source_manager", new_callable=PropertyMock)
        mock_dsm_property = self.dsm_patcher.start()
        mock_dsm_property.return_value = self.mock_dsm
        self.addCleanup(self.dsm_patcher.stop)

        self.mock_cm_patcher = patch("config.config_manager.ConfigManager")
        self.mock_cm_patcher.start()
        self.addCleanup(self.mock_cm_patcher.stop)

        self.mock_cache_patcher = patch("data.data_cache.DataCache")
        self.mock_cache_patcher.start()
        self.addCleanup(self.mock_cache_patcher.stop)

    def test_load_stock_data_delegates_to_source_manager(self):
        """Tests that load_stock_data correctly delegates its call to the source_manager."""
        loader = DataLoader.get_instance()
        expected_df = pd.DataFrame({"close": [100]})
        self.mock_dsm.load_stock_data.return_value = expected_df

        # Corrected: use 'symbol' and 'data_config'
        result_df = loader.load_stock_data(
            symbol="600519.SH",
            start_date="2023-01-01",
            end_date="2023-01-03",
            adjust="qfq",
            data_config={"source": "test_source"},
        )

        # Corrected: assert with 'symbol' and include default 'frequency'
        self.mock_dsm.load_stock_data.assert_called_once_with(
            symbol="600519.SH",
            start_date="2023-01-01",
            end_date="2023-01-03",
            frequency="daily",
            adjust="qfq",
            source="test_source",
        )
        assert_frame_equal(result_df, expected_df)

    def test_load_index_data_delegates_to_source_manager(self):
        """Tests that load_index_data correctly delegates its call to the source_manager."""
        loader = DataLoader.get_instance()
        expected_df = pd.DataFrame({"close": [3000]})
        self.mock_dsm.load_index_data.return_value = expected_df

        result_df = loader.load_index_data(
            index_code="000300.SH", start_date="2023-01-01", end_date="2023-01-03", source="test_source"
        )

        # Corrected: assert includes default 'frequency'
        self.mock_dsm.load_index_data.assert_called_once_with(
            index_code="000300.SH",
            start_date="2023-01-01",
            end_date="2023-01-03",
            frequency="daily",
            source="test_source",
        )
        assert_frame_equal(result_df, expected_df)


if __name__ == "__main__":
    unittest.main(verbosity=2)

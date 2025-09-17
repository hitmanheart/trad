import unittest
from unittest.mock import MagicMock, patch

import pandas as pd
from pandas.testing import assert_frame_equal

# Assuming paths, adjust if necessary
from trad_data.loader.data_loader import DataLoader

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager


class TestDataLoader(unittest.TestCase):
    def setUp(self):
        """Set up a clean testing environment before each test."""
        # Reset singletons to ensure test isolation
        # ConfigManager已废弃，不再重置
        # ConfigManager.reset_instance()
        # DataSourceManager.reset_instance()
        pass  # 统一数据管理器无需重置
        DataLoader.reset_instance()

        # 1. Mock the source loader that DataSourceManager will return
        self.mock_source_loader = MagicMock()
        self.mock_source_loader.load_stock_daily.return_value = pd.DataFrame({"close": [1, 2, 3]})
        self.mock_source_loader.load_index_daily.return_value = pd.DataFrame(
            {"close": [10, 20, 30]}
        )
        self.mock_source_loader.load_index_data.return_value = pd.DataFrame({"close": [10, 20, 30]})
        self.mock_source_loader.load_minute.return_value = pd.DataFrame({"close": [100, 200, 300]})

        # 2. Mock统一数据管理器
        from core.unified_data_manager import EnhancedDataManager

        self.mock_dsm = MagicMock(spec=EnhancedDataManager)
        self.mock_dsm.get_loader.return_value = self.mock_source_loader
        self.mock_dsm.get_source_priority.return_value = ["test_source"]

        # 3. Patch统一数据管理器获取方法
        self.dsm_patcher = patch(
            "core.unified_data_manager.get_unified_data_manager", return_value=self.mock_dsm
        )
        self.dsm_patcher.start()
        self.addCleanup(self.dsm_patcher.stop)

        # 4. ConfigManager已废弃，不再patch
        # self.mock_cm_patcher = patch("config.config_manager.ConfigManager")
        # self.mock_cm_instance = self.mock_cm_patcher.start()
        # self.addCleanup(self.mock_cm_patcher.stop)

        # Get a fresh instance of DataLoader which will now use the mocks
        self.data_loader = DataLoader.get_instance()

    @patch("trad_data.sources.tushare.tushare_loader.TushareLoader.load_stock_data")
    def test_load_stock_data_delegates_to_unified_manager(self, mock_load_stock_data):
        """Tests that load_stock_data correctly delegates its call to the TushareLoader."""
        expected_df = pd.DataFrame({"close": [1, 2, 3]})
        mock_load_stock_data.return_value = expected_df

        result_df = self.data_loader.load_stock_data(
            symbol="AAPL", start_date="2023-01-01", end_date="2023-01-03"
        )

        # 验证TushareLoader的load_stock_data方法被调用
        mock_load_stock_data.assert_called_once_with(
            symbol="AAPL", start_date="2023-01-01", end_date="2023-01-03", with_indicators=False
        )
        assert_frame_equal(result_df, expected_df)

    @patch("trad_data.sources.tushare.tushare_loader.TushareLoader.load_index_data")
    def test_load_index_data_delegates_to_source_loader(self, mock_load_index_data):
        """Tests that load_index_data correctly delegates its call to the TushareLoader."""
        expected_df = pd.DataFrame({"close": [10, 20, 30]})

        # Mock TushareLoader的load_index_data方法
        mock_load_index_data.return_value = expected_df

        result_df = self.data_loader.load_index_data(
            index="SPX", start_date="2023-01-01", end_date="2023-01-03"
        )

        # 验证TushareLoader的load_index_data方法被调用
        mock_load_index_data.assert_called_once_with(
            index_code="SPX", start_date="2023-01-01", end_date="2023-01-03", frequency="daily"
        )
        assert_frame_equal(result_df, expected_df)


if __name__ == "__main__":
    unittest.main()

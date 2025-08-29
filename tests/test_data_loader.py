import unittest

from unittest.mock import ANY, MagicMock, patch

import pandas as pd

from config.config_manager import ConfigManager
from data.data_cache import DataCache
from data.data_loader import DataLoader
from data.data_source_manager import DataSourceManager

# 预先重置单例，确保测试环境干净
DataLoader._instances = {}
DataSourceManager._instances = {}


@patch("data.data_loader.DataLoader._start_incremental_update", MagicMock())
class TestDataLoader(unittest.TestCase):
    def setUp(self):
        # 每个测试前重置单例，确保隔离性
        DataLoader.reset_instance()
        DataSourceManager.reset_instance()
        ConfigManager.reset_instance()
        DataCache.reset_instance()

    def tearDown(self):
        # 再次重置，确保清理干净
        DataLoader.reset_instance()
        DataSourceManager.reset_instance()
        ConfigManager.reset_instance()
        DataCache.reset_instance()

    @patch("data.data_loader.DataLoader._start_incremental_update", MagicMock())
    @patch("data.data_loader.DataLoader._load_baostock_daily_data")
    @patch("data.data_loader.DataLoader._load_tushare_daily_data")
    def test_data_loading_priority_and_fallback(self, mock_load_tushare, mock_load_baostock):
        """
        一个集成的测试，验证以下行为:
        1. 数据加载的优先级（缓存 -> 数据源）
        2. 数据源的失败回退机制（隐式回退）
        3. 成功获取数据后的缓存写入
        """
        # 1. 配置模拟对象
        mock_cm = ConfigManager.get_instance()
        mock_cm.config = {
            "data_sources": {
                "priority": ["tushare", "baostock"],
                "tushare": {"enabled": True},
                "baostock": {"enabled": True},
            },
            "cache": {"enabled": True},
            "tushare_token": "mock_token",
        }

        mock_dsm_inst = MagicMock(spec=DataSourceManager)
        # 注意：这里的优先级需要与 load_stock_data 内部的隐式回退顺序一致
        mock_dsm_inst.source_priority = ["tushare", "baostock"]

        mock_cache_inst = MagicMock(spec=DataCache)
        mock_cache_inst.get_business_cache.return_value = None  # 缓存未命中
        mock_cache_inst.save_business_cache = MagicMock()

        # 配置底层数据加载方法的行为
        mock_load_tushare.side_effect = Exception("Tushare failed")
        mock_load_baostock.return_value = pd.DataFrame({"close": [10, 11]})

        # 2. 初始化被测对象
        with patch.object(ConfigManager, "get_instance", return_value=mock_cm), patch.object(
            DataSourceManager, "get_instance", return_value=mock_dsm_inst
        ), patch.object(DataCache, "get_instance", return_value=mock_cache_inst):
            loader = DataLoader.get_instance()
            loader._source_manager = mock_dsm_inst
            loader._data_cache = mock_cache_inst

            # 3. 执行测试
            # 直接调用 load_stock_data，让其内部的缓存和回退逻辑执行
            data = loader.load_stock_data("000001.SZ", "2023-01-01", "2023-01-02", data_config=None)

            # 4. 断言
            self.assertIsNotNone(data)
            self.assertEqual(len(data), 2)

            # 验证缓存读取
            mock_cache_inst.get_business_cache.assert_called_once()

            # 验证数据源调用情况
            mock_load_tushare.assert_called_once_with("000001.SZ", "2023-01-01", "2023-01-02", "qfq")
            mock_load_baostock.assert_called_once_with("000001.SZ", "2023-01-01", "2023-01-02", "qfq")

            # 验证缓存写入
            # ANY 用于匹配 data, cache_key
            mock_cache_inst.save_business_cache.assert_called_once_with(ANY, ANY)


if __name__ == "__main__":
    unittest.main(testRunner=unittest.TextTestRunner(verbosity=2))

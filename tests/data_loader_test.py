import unittest

from unittest.mock import patch

import pandas as pd

from config import get_config
from trad_data.loader.data_loader import DataLoader

# DataSourceManager已废弃，使用统一数据管理器
# from trad_data.loader.data_source_manager import DataSourceManager


class TestDataLoaderIntegration(unittest.TestCase):
    """测试数据加载器的集成场景"""

    def setUp(self):
        """测试前的准备工作"""
        self.config = get_config()
        # self.data_source_manager = DataSourceManager.get_instance(self.config_manager)
        # 使用统一数据管理器替代
        from core.unified_data_manager import get_enhanced_data_manager

        self.data_manager = get_enhanced_data_manager()
        self.data_loader = DataLoader(config_manager=self.config)

    def tearDown(self):
        """清理测试环境"""
        # DataSourceManager.reset_instance()
        pass  # 统一数据管理器无需重置

    @patch("trad_data.sources.tushare.tushare_loader.TushareLoader.load_stock_daily")
    @patch("trad_data.sources.akshare.akshare_loader.AkshareLoader.load_stock_daily")
    def test_load_stock_daily_tushare_priority(self, mock_akshare_load, mock_tushare_load):
        """测试加载日线数据时，Tushare是否被优先调用"""
        print("\n=== 测试 Tushare 优先级 ===")
        # 模拟Tushare成功返回数据
        mock_tushare_load.return_value = pd.DataFrame({"trade_date": ["20240101"], "close": [10]})
        # 模拟Akshare的加载方法（不应该被调用）
        mock_akshare_load.return_value = None

        # 执行加载
        data = self.data_loader.load_stock_daily("000001.SZ", "20240101", "20240101")

        # 断言Tushare的方法被调用了
        mock_tushare_load.assert_called_once()
        print("  ✓ Tushare loader's load_stock_daily was called.")

        # 断言Akshare的方法没有被调用
        mock_akshare_load.assert_not_called()
        print("  ✓ Akshare loader's load_stock_daily was NOT called.")

        # 断言返回了Tushare的数据
        self.assertIsNotNone(data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data["close"].iloc[0], 10)
        print("  ✓ Correct data was returned.")

    @patch("trad_data.sources.tushare.tushare_loader.TushareLoader.load_stock_daily")
    @patch("trad_data.sources.akshare.akshare_loader.AkshareLoader.load_stock_daily")
    def test_load_stock_daily_akshare_fallback(self, mock_akshare_load, mock_tushare_load):
        """测试当Tushare失败时，是否回退到Akshare"""
        print("\n=== 测试 Akshare 回退机制 ===")
        # 模拟Tushare加载失败
        mock_tushare_load.return_value = None
        # 模拟Akshare成功返回数据
        mock_akshare_load.return_value = pd.DataFrame({"trade_date": ["20240102"], "close": [11]})

        # 执行加载
        data = self.data_loader.load_stock_daily("000001.SZ", "20240102", "20240102")

        # 断言Tushare的方法被调用了
        mock_tushare_load.assert_called_once()
        print("  ✓ Tushare loader's load_stock_daily was called.")

        # 断言Akshare的方法也被调用了（作为回退）
        mock_akshare_load.assert_called_once()
        print("  ✓ Akshare loader's load_stock_daily was called for fallback.")

        # 断言返回了Akshare的数据
        self.assertIsNotNone(data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data["close"].iloc[0], 11)
        print("  ✓ Correct data was returned from Akshare.")

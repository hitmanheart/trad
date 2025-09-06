import unittest

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from config.unified_config import UnifiedConfigManager
from trad_data.stock_pool_manager import StockPoolManager


class TestStockPoolManager(unittest.TestCase):
    @pytest.fixture(autouse=True)
    def _setup_mocks(self):
        """自动为所有测试用例注入Mocks。"""
        self.mock_cm = MagicMock(spec=UnifiedConfigManager)
        self.mock_data_loader = MagicMock()
        self.mock_cache = MagicMock()

        # 配置ConfigManager的模拟返回值
        self.mock_cm.get_config.return_value = {
            "st_threshold": True,
            "loss_threshold": 2,
            "float_cap_threshold": 10,
            "avg_volume_threshold": 5000,
            "price_threshold": 1,
            "delisting_risk": True,
            "update_frequency": 30,
        }

        # 模拟数据加载器的返回
        self.mock_data_loader.get_stock_basic.return_value = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "600000.SH", "300001.SZ", "000002.SZ"],
                "name": ["平安银行", "浦发银行", "特锐德", "万科A"],
                "is_st": [0, 0, 0, 1],  # 模拟ST股
                "delist_date": [None, None, None, "2025-01-01"],  # 模拟退市风险
            }
        )
        self.mock_data_loader.get_market_cap.return_value = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "600000.SH", "300001.SZ"],
                "circ_mv": [2000000, 3000000, 80000],  # 市值，单位万元
            }
        )
        self.mock_data_loader.get_latest_prices.return_value = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "600000.SH", "300001.SZ"],
                "close": [15.0, 10.0, 0.5],  # 模拟低价股
            }
        )
        self.mock_data_loader.get_daily_data.return_value = pd.DataFrame({"amount": [6000, 7000, 8000]})

        def mock_get_financial_reports(symbol, years):
            if symbol == "600000.SH":
                return [{"net_profit": -100}, {"net_profit": -200}]
            return [{"net_profit": 100}, {"net_profit": 200}]

        self.mock_data_loader.get_financial_reports.side_effect = mock_get_financial_reports

    def test_build_stock_pool_integration(self):
        """
        集成测试：验证从获取原始股列表到构建最终股票池的完整流程。
        """
        # 1. 初始化
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            # 2. 执行构建
            stock_pool = manager.build_stock_pool()

            # 3. 验证
            # 初始4只股票:
            # - 000002.SZ (is_st=1) 被过滤
            # - 300001.SZ (price < 1) 被过滤
            # - 假设 600000.SH 连续亏损被过滤
            # - 最终应只剩下 000001.SZ
            self.assertEqual(len(stock_pool), 1)
            self.assertEqual(stock_pool.iloc[0]["symbol"], "000001.SZ")

            # 验证调用
            self.mock_data_loader.get_stock_basic.assert_called_once()
            # 使用标准接口替代兼容接口
            self.mock_cache.set.assert_called_with("stock_pool", stock_pool)

    def test_get_stock_pool_from_cache(self):
        """
        测试：当缓存中存在有效的股票池时，应从缓存加载。
        """
        cached_pool = pd.DataFrame({"symbol": ["688001.SH"], "name": ["缓存股票"]})
        # 使用标准接口替代兼容接口
        self.mock_cache.get.return_value = cached_pool

        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            # 首次获取，应从缓存加载并触发更新（因无上次更新日期）
            stock_pool = manager.get_stock_pool()

            # 验证
            # 使用标准接口替代兼容接口
            self.mock_cache.get.assert_called_with("stock_pool")
            # 验证触发了更新流程
            self.mock_data_loader.get_stock_basic.assert_called_once()
            self.assertFalse(stock_pool.empty)

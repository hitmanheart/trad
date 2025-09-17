import unittest
from datetime import datetime, timedelta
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
        self.mock_data_loader.get_daily_data.return_value = pd.DataFrame(
            {"amount": [6000, 7000, 8000]}
        )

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

            # 2. 执行构建（轻量级模式）
            stock_pool = manager.build_stock_pool()

            # 3. 验证
            # 初始4只股票:
            # - 000002.SZ (is_st=1) 被过滤
            # - 轻量级模式跳过价格筛选，所以300001.SZ保留
            # - 轻量级模式跳过财务筛选，所以600000.SH保留
            # - 最终应有3只股票：000001.SZ, 600000.SH, 300001.SZ
            self.assertEqual(len(stock_pool), 3)
            expected_symbols = {"000001.SZ", "600000.SH", "300001.SZ"}
            actual_symbols = set(stock_pool["symbol"].tolist())
            self.assertEqual(actual_symbols, expected_symbols)

            # 验证调用
            self.mock_data_loader.get_stock_basic.assert_called_once()
            # 轻量级模式使用不同的缓存键
            self.mock_cache.set.assert_called_with("stock_pool_lightweight", stock_pool)

    def test_get_stock_pool_from_cache(self):
        """
        测试：当缓存中存在有效的股票池时，应从缓存加载。
        """
        cached_pool = pd.DataFrame({"symbol": ["688001.SH"], "name": ["缓存股票"]})
        # 轻量级模式使用不同的缓存键
        self.mock_cache.get.return_value = cached_pool

        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            # 首次获取，应从缓存加载并触发更新（因无上次更新日期）
            stock_pool = manager.get_stock_pool()

            # 验证
            # 轻量级模式使用不同的缓存键
            self.mock_cache.get.assert_called_with("stock_pool_lightweight")
            # 验证触发了更新流程
            self.mock_data_loader.get_stock_basic.assert_called_once()
            self.assertFalse(stock_pool.empty)

    def test_get_all_stocks_success(self):
        """测试成功获取所有股票"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            result = manager.get_all_stocks()

            self.assertIsInstance(result, pd.DataFrame)
            self.assertEqual(len(result), 4)
            self.assertIn("symbol", result.columns)
            self.mock_data_loader.get_stock_basic.assert_called_once()

    def test_get_all_stocks_no_loader(self):
        """测试没有数据加载器时获取股票"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            result = manager.get_all_stocks()

            self.assertIsInstance(result, pd.DataFrame)
            self.assertEqual(len(result), 0)

    def test_get_all_stocks_exception(self):
        """测试获取股票时发生异常"""
        self.mock_data_loader.get_stock_basic.side_effect = Exception("数据源错误")

        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            result = manager.get_all_stocks()

            self.assertIsInstance(result, pd.DataFrame)
            self.assertEqual(len(result), 0)

    def test_filter_junk_stocks_empty_input(self):
        """测试空数据筛选"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            empty_df = pd.DataFrame()
            result = manager.filter_junk_stocks(empty_df)

            self.assertIsInstance(result, pd.DataFrame)
            self.assertEqual(len(result), 0)

    def test_filter_junk_stocks_st_filter_by_name(self):
        """测试基于名称的ST股票筛选"""
        stocks = pd.DataFrame(
            {"symbol": ["000001", "000002", "000003"], "name": ["平安银行", "*ST万科", "ST国农"]}
        )

        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            result = manager.filter_junk_stocks(stocks)

            self.assertEqual(len(result), 1)
            self.assertEqual(result.iloc[0]["symbol"], "000001")

    def test_filter_junk_stocks_no_st_info(self):
        """测试没有ST信息时的筛选"""
        stocks = pd.DataFrame({"symbol": ["000001", "000002", "000003"]})

        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            result = manager.filter_junk_stocks(stocks)

            # 没有ST信息时应该跳过ST筛选
            self.assertEqual(len(result), 3)

    def test_get_all_stocks_full(self):
        """测试获取全量股票数据"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            result = manager.get_all_stocks_full()

            self.assertIsInstance(result, pd.DataFrame)
            self.assertEqual(len(result), 4)

    def test_apply_junk_filter(self):
        """测试应用垃圾股过滤"""
        stocks = pd.DataFrame(
            {"symbol": ["000001", "000002"], "name": ["平安银行", "*ST万科"], "is_st": [0, 1]}
        )

        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            result = manager.apply_junk_filter(stocks)

            self.assertEqual(len(result), 1)
            self.assertEqual(result.iloc[0]["symbol"], "000001")

    def test_update_stock_pool_no_update_needed(self):
        """测试不需要更新股票池"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            # 设置最近更新日期
            manager.last_update_date = datetime.now().strftime("%Y-%m-%d")
            manager.stock_pool = pd.DataFrame({"symbol": ["000001"]})

            result = manager.update_stock_pool()

            # 应该返回现有股票池
            self.assertEqual(len(result), 1)
            self.assertEqual(result.iloc[0]["symbol"], "000001")

    def test_update_stock_pool_needs_update(self):
        """测试需要更新股票池"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            # 设置过期的更新日期
            old_date = (datetime.now() - timedelta(days=35)).strftime("%Y-%m-%d")
            manager.last_update_date = old_date

            result = manager.update_stock_pool()

            self.assertGreater(len(result), 0)

    def test_load_all_stocks_data_with_filter(self):
        """测试加载过滤后的股票数据"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            # 设置股票池
            manager.stock_pool = pd.DataFrame(
                {"symbol": ["000001", "000002"], "name": ["平安银行", "万科A"]}
            )

            mock_daily_data = pd.DataFrame(
                {"date": ["20230101", "20230102"], "close": [10.0, 10.5]}
            )
            self.mock_data_loader.get_daily_data.return_value = mock_daily_data

            result = manager.load_all_stocks_data("20230101", "20230131", apply_filter=True)

            self.assertIsInstance(result, dict)
            # 实际返回的键可能包含后缀，如'000001.SZ'
            self.assertGreater(len(result), 0)
            # 检查是否包含预期的股票代码（可能有后缀）
            result_symbols = list(result.keys())
            self.assertTrue(any("000001" in symbol for symbol in result_symbols))

    def test_load_all_stocks_data_without_filter(self):
        """测试加载全量股票数据"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            mock_daily_data = pd.DataFrame({"date": ["20230101"], "close": [10.0]})
            self.mock_data_loader.get_daily_data.return_value = mock_daily_data

            result = manager.load_all_stocks_data("20230101", "20230131", apply_filter=False)

            self.assertIsInstance(result, dict)
            self.assertGreater(len(result), 0)

    def test_load_all_stocks_data_no_loader(self):
        """测试没有数据加载器时加载数据"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            result = manager.load_all_stocks_data("20230101", "20230131")

            self.assertIsInstance(result, dict)
            self.assertEqual(len(result), 0)

    def test_load_stock_pool_data(self):
        """测试加载股票池数据"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)
            manager.set_data_loader(self.mock_data_loader)

            # 设置股票池（包含3只股票，与轻量级模式的实际输出一致）
            manager.stock_pool = pd.DataFrame(
                {
                    "symbol": ["000001.SZ", "600000.SH", "300001.SZ"],
                    "name": ["平安银行", "浦发银行", "特锐德"],
                }
            )

            mock_daily_data = pd.DataFrame({"date": ["20230101"], "close": [10.0]})
            self.mock_data_loader.get_daily_data.return_value = mock_daily_data

            result = manager.load_stock_pool_data("20230101", "20230131")

            self.assertIsInstance(result, dict)
            self.assertEqual(len(result), 3)
            # 检查是否包含预期的股票代码
            expected_symbols = {"000001.SZ", "600000.SH", "300001.SZ"}
            actual_symbols = set(result.keys())
            self.assertEqual(actual_symbols, expected_symbols)

    def test_load_data_with_exception(self):
        """测试加载数据时发生异常"""
        with patch("trad_data.data_cache.DataCache.get_instance") as mock_get_cache:
            mock_get_cache.return_value = self.mock_cache
            manager = StockPoolManager(config_manager=self.mock_cm)

            # 设置会抛异常的数据加载器
            mock_data_loader = MagicMock()
            mock_data_loader.get_daily_data.side_effect = Exception("数据加载失败")
            manager.set_data_loader(mock_data_loader)

            manager.stock_pool = pd.DataFrame({"symbol": ["000001"], "name": ["平安银行"]})

            result = manager.load_stock_pool_data("20230101", "20230131")

            # 异常时应该返回空字典
            self.assertIsInstance(result, dict)
            self.assertEqual(len(result), 0)

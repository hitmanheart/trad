#!/usr/bin/env python3
"""
资产解析器测�?
测试覆盖:
1. AssetType枚举
2. AssetInfo数据�?3. UniverseResolver资产解析�?4. 股票和指数获取功�?5. 缓存机制
"""

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from zservices.services.asset_universe_service import (
    AssetInfo,
    AssetType,
    UniverseResolver,
)


class TestAssetType(unittest.TestCase):
    """测试资产类型枚举"""

    def test_asset_type_values(self):
        """测试资产类型枚举�?""
        self.assertEqual(AssetType.STOCK.value, "stock")
        self.assertEqual(AssetType.INDEX.value, "index")

    def test_asset_type_membership(self):
        """测试资产类型成员检�?""
        all_types = list(AssetType)
        self.assertEqual(len(all_types), 2)
        self.assertIn(AssetType.STOCK, all_types)
        self.assertIn(AssetType.INDEX, all_types)


class TestAssetInfo(unittest.TestCase):
    """测试资产信息数据�?""

    def test_asset_info_creation(self):
        """测试资产信息创建"""
        asset = AssetInfo(
            symbol="000001.SZ",
            name="平安银行",
            asset_type=AssetType.STOCK,
            exchange="深交所",
            list_date="1991-04-03",
            delist_date=None,
            metadata={"pe_ratio": 5.2, "pb_ratio": 0.8},
        )

        self.assertEqual(asset.symbol, "000001.SZ")
        self.assertEqual(asset.name, "平安银行")
        self.assertEqual(asset.asset_type, AssetType.STOCK)
        self.assertEqual(asset.exchange, "深交所")
        self.assertEqual(asset.list_date, "1991-04-03")
        self.assertIsNone(asset.delist_date)
        self.assertEqual(asset.metadata["pe_ratio"], 5.2)

    def test_asset_info_defaults(self):
        """测试资产信息默认�?""
        asset = AssetInfo(
            symbol="000002.SZ", name="万科A", asset_type=AssetType.STOCK, exchange="深交所"
        )

        self.assertEqual(asset.symbol, "000002.SZ")
        self.assertEqual(asset.name, "万科A")
        self.assertEqual(asset.asset_type, AssetType.STOCK)
        self.assertEqual(asset.exchange, "深交所")
        self.assertIsNone(asset.list_date)
        self.assertIsNone(asset.delist_date)
        self.assertEqual(asset.metadata, {})

    def test_asset_info_post_init(self):
        """测试资产信息后初始化"""
        asset = AssetInfo(
            symbol="000001.SH", name="上证指数", asset_type=AssetType.INDEX, exchange="上交所"
        )

        # 验证metadata默认初始�?        self.assertIsInstance(asset.metadata, dict)
        self.assertEqual(len(asset.metadata), 0)


class TestUniverseResolver(unittest.TestCase):
    """测试资产解析�?""

    def setUp(self):
        """设置测试数据"""
        self.resolver = UniverseResolver()

        # 模拟股票数据
        self.mock_stock_data = pd.DataFrame(
            {
                "code": ["000001.SZ", "000002.SZ", "600000.SH"],
                "name": ["平安银行", "万科A", "浦发银行"],
                "list_date": ["19910403", "19910129", "19991110"],
                "delist_date": ["", "", ""],
                "board": ["主板", "主板", "主板"],
                "industry": ["银行", "房地�?, "银行"],
                "market_cap": [500000000000, 300000000000, 200000000000],
            }
        )

    @patch("zservices.services.universe_resolver.UniverseResolver._init_stock_pool_manager")
    def test_resolver_initialization(self, mock_init):
        """测试解析器初始化"""
        resolver = UniverseResolver()
        self.assertIsNotNone(resolver)
        mock_init.assert_called_once()

    def test_get_major_indices(self):
        """测试获取大盘指数"""
        indices = self.resolver.get_major_indices()

        self.assertIsInstance(indices, list)
        self.assertGreater(len(indices), 0)

        # 检查第一个指�?        first_index = indices[0]
        self.assertIsInstance(first_index, AssetInfo)
        self.assertEqual(first_index.asset_type, AssetType.INDEX)
        self.assertIn(first_index.symbol, self.resolver.MAJOR_INDICES)

    def test_major_indices_constants(self):
        """测试大盘指数常量定义"""
        self.assertIn("000001.SH", self.resolver.MAJOR_INDICES)
        self.assertIn("399001.SZ", self.resolver.MAJOR_INDICES)
        self.assertIn("000300.SH", self.resolver.MAJOR_INDICES)

        # 检查指数信息结�?        sh_index = self.resolver.MAJOR_INDICES["000001.SH"]
        self.assertIn("name", sh_index)
        self.assertIn("exchange", sh_index)
        self.assertEqual(sh_index["name"], "上证指数")

    def test_get_all_stocks_success(self):
        """测试成功获取股票列表"""
        # 直接设置mock对象
        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = self.mock_stock_data
        self.resolver.stock_pool_manager = mock_stock_pool

        stocks = self.resolver.get_all_stocks()

        self.assertIsInstance(stocks, list)
        self.assertEqual(len(stocks), 3)

        # 检查第一只股�?        first_stock = stocks[0]
        self.assertIsInstance(first_stock, AssetInfo)
        self.assertEqual(first_stock.asset_type, AssetType.STOCK)
        self.assertEqual(first_stock.symbol, "000001.SZ")
        self.assertEqual(first_stock.name, "平安银行")

    def test_get_all_stocks_no_manager(self):
        """测试股票池管理器未初始化的情�?""
        self.resolver.stock_pool_manager = None

        stocks = self.resolver.get_all_stocks()

        self.assertEqual(stocks, [])

    def test_get_all_stocks_empty_data(self):
        """测试获取空股票数�?""
        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = pd.DataFrame()
        self.resolver.stock_pool_manager = mock_stock_pool

        stocks = self.resolver.get_all_stocks()

        self.assertEqual(stocks, [])

    def test_get_symbols_by_type_stock(self):
        """测试按类型获取股票代�?""
        with patch.object(self.resolver, "get_all_stocks") as mock_get_stocks:
            mock_assets = [
                AssetInfo("000001.SZ", "平安银行", AssetType.STOCK, "深交所"),
                AssetInfo("000002.SZ", "万科A", AssetType.STOCK, "深交所"),
            ]
            mock_get_stocks.return_value = mock_assets

            symbols = self.resolver.get_symbols_by_type(AssetType.STOCK)

            self.assertEqual(symbols, ["000001.SZ", "000002.SZ"])

    def test_get_symbols_by_type_index(self):
        """测试按类型获取指数代�?""
        symbols = self.resolver.get_symbols_by_type(AssetType.INDEX)

        self.assertIsInstance(symbols, list)
        self.assertIn("000001.SH", symbols)
        self.assertIn("399001.SZ", symbols)

    def test_get_symbols_by_type_empty_stocks(self):
        """测试获取空股票列表时的行�?""
        # 直接设置mock对象返回空列�?        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = pd.DataFrame()
        self.resolver.stock_pool_manager = mock_stock_pool

        # error_handler装饰器会捕获异常并返回None，而不是抛出异�?        result = self.resolver.get_symbols_by_type(AssetType.STOCK)

        # 验证返回None（由error_handler处理异常后的默认返回值）
        self.assertIsNone(result)

    def test_clip_time_window_by_asset_lifecycle(self):
        """测试根据资产生命周期裁剪时间窗口"""
        with patch.object(self.resolver, "_get_asset_info") as mock_get_asset:
            # 模拟有上市日期和退市日期的资产
            mock_asset = AssetInfo(
                symbol="000001.SZ",
                name="测试股票",
                asset_type=AssetType.STOCK,
                exchange="深交所",
                list_date="2000-01-01",
                delist_date="2020-12-31",
            )
            mock_get_asset.return_value = mock_asset

            start, end = self.resolver.clip_time_window_by_asset_lifecycle(
                "000001.SZ", "1990-01-01", "2030-12-31"
            )

            self.assertEqual(start, "2000-01-01")
            self.assertEqual(end, "2020-12-31")

    def test_clip_time_window_no_asset_info(self):
        """测试找不到资产信息时返回原始窗口"""
        with patch.object(self.resolver, "_get_asset_info") as mock_get_asset:
            mock_get_asset.return_value = None

            start, end = self.resolver.clip_time_window_by_asset_lifecycle(
                "999999.SZ", "2020-01-01", "2020-12-31"
            )

            self.assertEqual(start, "2020-01-01")
            self.assertEqual(end, "2020-12-31")

    def test_format_date(self):
        """测试日期格式�?""
        # 测试YYYYMMDD格式
        result = self.resolver._format_date("20200101")
        self.assertEqual(result, "2020-01-01")

        # 测试YYYY-MM-DD格式
        result = self.resolver._format_date("2020-01-01")
        self.assertEqual(result, "2020-01-01")

        # 测试空�?        result = self.resolver._format_date("")
        self.assertIsNone(result)

        result = self.resolver._format_date(None)
        self.assertIsNone(result)

    def test_get_asset_count_summary(self):
        """测试获取资产数量汇�?""
        with (
            patch.object(self.resolver, "get_all_stocks") as mock_get_stocks,
            patch.object(self.resolver, "get_major_indices") as mock_get_indices,
        ):
            mock_stocks = [
                AssetInfo("000001.SZ", "平安银行", AssetType.STOCK, "深交所"),
                AssetInfo("000002.SZ", "*ST万科", AssetType.STOCK, "深交所"),
                AssetInfo(
                    "000003.SZ", "退市股", AssetType.STOCK, "深交所", delist_date="2020-01-01"
                ),
            ]
            mock_indices = [AssetInfo("000001.SH", "上证指数", AssetType.INDEX, "上交所")]

            mock_get_stocks.return_value = mock_stocks
            mock_get_indices.return_value = mock_indices

            summary = self.resolver.get_asset_count_summary()

            self.assertEqual(summary["total_stocks"], 3)
            self.assertEqual(summary["st_stocks"], 1)
            self.assertEqual(summary["delisted_stocks"], 1)
            self.assertEqual(summary["normal_stocks"], 1)
            self.assertEqual(summary["major_indices"], 1)
            self.assertEqual(summary["total_assets"], 4)


if __name__ == "__main__":
    unittest.main()

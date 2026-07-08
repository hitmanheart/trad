#!/usr/bin/env python3
"""
Universe Resolver Test Module
Test coverage:
1. AssetType enumeration
2. AssetInfo data class
3. UniverseResolver asset resolver
4. Stock and index retrieval functionality
5. Cache mechanism
"""

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from zservices.trading.universe_resolver import (
    AssetInfo,
    AssetType,
    UniverseResolver,
)


class TestAssetType(unittest.TestCase):
    """Test AssetType enumeration"""

    def test_asset_type_values(self):
        """Test asset type enumeration values"""
        self.assertEqual(AssetType.STOCK.value, "stock")
        self.assertEqual(AssetType.INDEX.value, "index")
        self.assertEqual(AssetType.FUND.value, "fund")

    def test_asset_type_membership(self):
        """Test asset type membership check"""
        all_types = list(AssetType)
        self.assertEqual(len(all_types), 3)
        self.assertIn(AssetType.STOCK, all_types)
        self.assertIn(AssetType.INDEX, all_types)
        self.assertIn(AssetType.FUND, all_types)


class TestAssetInfo(unittest.TestCase):
    """Test AssetInfo data class"""

    def test_asset_info_creation(self):
        """Test AssetInfo creation"""
        asset = AssetInfo(
            symbol="000001.SZ",
            name="Ping An Bank",
            asset_type=AssetType.STOCK,
            exchange="SZSE",
            list_date="1991-04-03",
            delist_date=None,
            metadata={"pe_ratio": 5.2, "pb_ratio": 0.8},
        )

        self.assertEqual(asset.symbol, "000001.SZ")
        self.assertEqual(asset.name, "Ping An Bank")
        self.assertEqual(asset.asset_type, AssetType.STOCK)
        self.assertEqual(asset.exchange, "SZSE")
        self.assertEqual(asset.list_date, "1991-04-03")
        self.assertIsNone(asset.delist_date)
        self.assertEqual(asset.metadata["pe_ratio"], 5.2)

    def test_asset_info_defaults(self):
        """Test AssetInfo default values"""
        asset = AssetInfo(
            symbol="000002.SZ", name="Vanke A", asset_type=AssetType.STOCK, exchange="SZSE"
        )

        self.assertEqual(asset.symbol, "000002.SZ")
        self.assertEqual(asset.name, "Vanke A")
        self.assertEqual(asset.asset_type, AssetType.STOCK)
        self.assertEqual(asset.exchange, "SZSE")
        self.assertIsNone(asset.list_date)
        self.assertIsNone(asset.delist_date)
        self.assertEqual(asset.metadata, {})

    def test_asset_info_post_init(self):
        """Test AssetInfo post-initialization"""
        asset = AssetInfo(
            symbol="000001.SH",
            name="SSE Composite Index",
            asset_type=AssetType.INDEX,
            exchange="SSE",
        )

        # Verify metadata default initialization
        self.assertIsInstance(asset.metadata, dict)
        self.assertEqual(len(asset.metadata), 0)


class TestUniverseResolver(unittest.TestCase):
    """Test Universe Resolver"""

    def setUp(self):
        """Set up test data"""
        self.resolver = UniverseResolver()

        # Mock stock data
        self.mock_stock_data = pd.DataFrame(
            {
                "code": ["000001.SZ", "000002.SZ", "600000.SH"],
                "name": ["Ping An Bank", "Vanke A", "Shanghai Pudong Development Bank"],
                "list_date": ["19910403", "19910129", "19991110"],
                "delist_date": ["", "", ""],
                "board": ["Main Board", "Main Board", "Main Board"],
                "industry": ["Banking", "Real Estate", "Banking"],
                "market_cap": [500000000000, 300000000000, 200000000000],
            }
        )

    @patch("zservices.trading.universe_resolver.UniverseResolver._init_stock_pool_manager")
    def test_resolver_initialization(self, mock_init):
        """Test resolver initialization"""
        resolver = UniverseResolver()
        self.assertIsNotNone(resolver)
        mock_init.assert_called_once()

    def test_injected_stock_pool_manager_skips_global_factory_lookup(self):
        """Injected stock pool manager avoids the legacy global factory path."""
        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = self.mock_stock_data

        with patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter:
            resolver = UniverseResolver(stock_pool_manager=mock_stock_pool)

        stocks = resolver.get_all_stocks()

        global_getter.assert_not_called()
        self.assertEqual([stock.symbol for stock in stocks], ["000001.SZ", "000002.SZ", "600000.SH"])

    def test_get_major_indices(self):
        """Test getting major indices"""
        indices = self.resolver.get_major_indices()

        self.assertIsInstance(indices, list)
        self.assertGreater(len(indices), 0)

        # Check first index
        first_index = indices[0]
        self.assertIsInstance(first_index, AssetInfo)
        self.assertEqual(first_index.asset_type, AssetType.INDEX)
        self.assertIn(first_index.symbol, self.resolver.MAJOR_INDICES)

    def test_major_indices_constants(self):
        """Test major indices constant definitions"""
        self.assertIn("000001.SH", self.resolver.MAJOR_INDICES)
        self.assertIn("399001.SZ", self.resolver.MAJOR_INDICES)
        self.assertIn("000300.SH", self.resolver.MAJOR_INDICES)

        # Check index information structure
        sh_index = self.resolver.MAJOR_INDICES["000001.SH"]
        self.assertIn("name", sh_index)
        self.assertIn("exchange", sh_index)
        self.assertEqual(sh_index["name"], "SSE Composite Index")

    def test_get_all_stocks_success(self):
        """Test successful stock list retrieval"""
        # Directly set mock object
        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = self.mock_stock_data
        self.resolver.stock_pool_manager = mock_stock_pool

        stocks = self.resolver.get_all_stocks()

        self.assertIsInstance(stocks, list)
        self.assertEqual(len(stocks), 3)

        # Check first stock
        first_stock = stocks[0]
        self.assertIsInstance(first_stock, AssetInfo)
        self.assertEqual(first_stock.asset_type, AssetType.STOCK)
        self.assertEqual(first_stock.symbol, "000001.SZ")
        self.assertEqual(first_stock.name, "Ping An Bank")

    def test_get_all_stocks_no_manager(self):
        """Test case when stock pool manager is not initialized"""
        self.resolver.stock_pool_manager = None

        stocks = self.resolver.get_all_stocks()

        self.assertEqual(stocks, [])

    def test_get_all_stocks_empty_data(self):
        """Test retrieving empty stock data"""
        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = pd.DataFrame()
        self.resolver.stock_pool_manager = mock_stock_pool

        stocks = self.resolver.get_all_stocks()

        self.assertEqual(stocks, [])

    def test_get_symbols_by_type_stock(self):
        """Test getting stock symbols by type"""
        with patch.object(self.resolver, "get_all_stocks") as mock_get_stocks:
            mock_assets = [
                AssetInfo("000001.SZ", "Ping An Bank", AssetType.STOCK, "SZSE"),
                AssetInfo("000002.SZ", "Vanke A", AssetType.STOCK, "SZSE"),
            ]
            mock_get_stocks.return_value = mock_assets

            symbols = self.resolver.get_symbols_by_type(AssetType.STOCK)

            self.assertEqual(symbols, ["000001.SZ", "000002.SZ"])

    def test_get_symbols_by_type_index(self):
        """Test getting index symbols by type"""
        symbols = self.resolver.get_symbols_by_type(AssetType.INDEX)

        self.assertIsInstance(symbols, list)
        self.assertIn("000001.SH", symbols)
        self.assertIn("399001.SZ", symbols)

    def test_get_symbols_by_type_empty_stocks(self):
        """Test behavior when retrieving empty stock list"""
        # Directly set mock object to return empty list
        mock_stock_pool = Mock()
        mock_stock_pool.get_all_stocks_full.return_value = pd.DataFrame()
        self.resolver.stock_pool_manager = mock_stock_pool

        result = self.resolver.get_symbols_by_type(AssetType.STOCK)

        self.assertEqual(result, [])

    def test_clip_time_window_by_asset_lifecycle(self):
        """Test clipping time window by asset lifecycle"""
        with patch.object(self.resolver, "_get_asset_info") as mock_get_asset:
            # Mock asset with listing date and delisting date
            mock_asset = AssetInfo(
                symbol="000001.SZ",
                name="Test Stock",
                asset_type=AssetType.STOCK,
                exchange="SZSE",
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
        """Test returning original window when asset info not found"""
        with patch.object(self.resolver, "_get_asset_info") as mock_get_asset:
            mock_get_asset.return_value = None

            start, end = self.resolver.clip_time_window_by_asset_lifecycle(
                "999999.SZ", "2020-01-01", "2020-12-31"
            )

            self.assertEqual(start, "2020-01-01")
            self.assertEqual(end, "2020-12-31")

    def test_format_date(self):
        """Test date formatting"""
        # Test YYYYMMDD format
        result = self.resolver._format_date("20200101")
        self.assertEqual(result, "2020-01-01")

        # Test YYYY-MM-DD format
        result = self.resolver._format_date("2020-01-01")
        self.assertEqual(result, "2020-01-01")

        # Test empty value
        result = self.resolver._format_date("")
        self.assertIsNone(result)

        result = self.resolver._format_date(None)
        self.assertIsNone(result)

    def test_get_asset_count_summary(self):
        """Test getting asset count summary"""
        with (
            patch.object(self.resolver, "get_all_stocks") as mock_get_stocks,
            patch.object(self.resolver, "get_major_indices") as mock_get_indices,
        ):
            mock_stocks = [
                AssetInfo("000001.SZ", "Ping An Bank", AssetType.STOCK, "SZSE"),
                AssetInfo("000002.SZ", "*ST Vanke", AssetType.STOCK, "SZSE"),
                AssetInfo(
                    "000003.SZ", "Delisted Stock", AssetType.STOCK, "SZSE", delist_date="2020-01-01"
                ),
            ]
            mock_indices = [AssetInfo("000001.SH", "SSE Composite Index", AssetType.INDEX, "SSE")]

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

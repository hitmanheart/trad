#!/usr/bin/env python3
"""
Phase 1: Data source layer unified tests
Test unified functionality of TushareLoader and BaostockLoader interfaces
"""

from unittest.mock import Mock, patch

import pandas as pd
import pytest

from trad_data.sources.baostock.baostock_loader import BaostockLoader
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader


class TestDataSourceUnified:
    """Test data source layer interface unification"""

    def setup_method(self):
        """Test setup"""
        self.test_symbol = "000001"
        self.test_start_date = "20240101"
        self.test_end_date = "20240131"

    @pytest.fixture
    def mock_tushare_loader(self):
        """Mock TushareLoader"""
        with patch("tushare.pro_api") as mock_pro:
            mock_api = Mock()
            mock_pro.return_value = mock_api

            # Create TushareConfig
            config = TushareConfig(token="test_token")
            loader = TushareLoader(config)
            # 单测要验证接口映射/异常处理：应走 mock API 路径，而不是被本地缓存/自动离线模式短路
            loader.offline_mode = False
            loader.pro = mock_api
            loader.pro_api = mock_api
            yield loader, mock_api

    @pytest.fixture
    def mock_baostock_loader(self):
        """Mock BaostockLoader - use precise module-level mock path"""
        # Mock entire baostock module to ensure all calls are intercepted
        with patch("trad_data.sources.baostock.baostock_loader.bs") as mock_bs:
            # Set login method return value
            mock_bs.login.return_value = Mock(error_code="0")

            # Set query_history_k_data_plus return value
            mock_result = Mock()
            mock_result.error_code = "0"
            mock_result.get_data.return_value = pd.DataFrame(
                {
                    "date": ["2024-01-01", "2024-01-02"],
                    "open": ["10.0", "10.5"],
                    "high": ["11.0", "11.5"],
                    "low": ["9.0", "9.5"],
                    "close": ["10.5", "11.0"],
                    "volume": ["1000", "1200"],
                    "amount": ["10500", "13200"],
                }
            )
            mock_bs.query_history_k_data_plus.return_value = mock_result

            # Create loader instance
            loader = BaostockLoader()
            loader.bs_connected = True

            # Return loader and mock object for verification
            yield loader, mock_bs.query_history_k_data_plus

    def test_tushare_load_stock_daily_interface(self, mock_tushare_loader):
        """Test TushareLoader.load_stock_daily interface unification"""
        loader, mock_api = mock_tushare_loader

        # Mock return data
        mock_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ"],
                "trade_date": ["20240101"],
                "open": [10.0],
                "high": [11.0],
                "low": [9.0],
                "close": [10.5],
                "vol": [1000],
                "amount": [10500],
            }
        )
        mock_api.daily.return_value = mock_df

        # Call unified interface
        result = loader.load_stock_daily(
            symbol=self.test_symbol,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            prefer_local=False,
        )

        # Verify interface call
        assert result is not None
        assert "symbol" in result.columns
        assert "date" in result.columns
        assert (
            result["symbol"].iloc[0] == "000001.SZ"
        )  # TushareLoader returns full stock code format

    def test_baostock_load_stock_daily_interface(self, mock_baostock_loader):
        """Test BaostockLoader.load_stock_daily interface unification"""
        loader, mock_query = mock_baostock_loader

        # Call unified interface
        result = loader.load_stock_daily(
            symbol=self.test_symbol, start_date=self.test_start_date, end_date=self.test_end_date
        )

        # Verify mock call
        mock_query.assert_called_once()
        call_args = mock_query.call_args
        assert call_args[0][0] == f"sz.{self.test_symbol}"  # Verify converted symbol
        assert call_args[1]["start_date"] == self.test_start_date
        assert call_args[1]["end_date"] == self.test_end_date

        # Verify interface call result
        assert result is not None, "BaostockLoader returned None"
        assert "symbol" in result.columns, "BaostockLoader result missing symbol field"
        assert "date" in result.columns, "BaostockLoader result missing date field"
        assert result["symbol"].iloc[0] == "000001.SZ", (
            f"symbol field format error: {result['symbol'].iloc[0]}"
        )
        assert result["symbol"].iloc[1] == "000001.SZ", (
            f"symbol field format error: {result['symbol'].iloc[1]}"
        )

    def test_tushare_load_stock_minute_interface(self, mock_tushare_loader):
        """Test TushareLoader.load_stock_minute interface unification"""
        loader, mock_api = mock_tushare_loader

        # Mock ts.pro_bar return data - note need to mock ts.pro_bar instead of mock_api.stk_mins
        mock_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ"],
                "trade_time": ["2024-01-01 09:30:00"],
                "open": [10.0],
                "high": [11.0],
                "low": [9.0],
                "close": [10.5],
                "vol": [100],
                "amount": [1050],
            }
        )

        # Mock ts.pro_bar function
        with patch("tushare.pro_bar", return_value=mock_df):
            # Call unified interface
            result = loader.load_stock_minute(
                symbol=self.test_symbol,
                start_date=self.test_start_date,
                end_date=self.test_end_date,
                freq="5min",
                prefer_local=False,
            )

            # Verify interface call
            assert result is not None
            assert "symbol" in result.columns
            assert "trade_time" in result.columns
            assert (
                result["symbol"].iloc[0] == "000001.SZ"
            )  # TushareLoader returns full stock code format

    def test_baostock_load_stock_minute_interface(self, mock_baostock_loader):
        """Test BaostockLoader.load_stock_minute interface unification"""
        loader, mock_query = mock_baostock_loader

        # Call unified interface (currently returns None, not implemented)
        result = loader.load_stock_minute(
            symbol=self.test_symbol,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            freq="5min",
        )

        # Verify interface call (currently should return None)
        assert result is None

    def test_tushare_load_stock_basic_interface(self, mock_tushare_loader):
        """Test TushareLoader.load_stock_basic interface unification"""
        loader, mock_api = mock_tushare_loader

        # Mock return data
        mock_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "600000.SH"],
                "name": ["Ping An Bank", "Shanghai Pudong Development Bank"],
                "industry": ["Banking", "Banking"],
                "area": ["Shenzhen", "Shanghai"],
                "market": ["Main Board", "Main Board"],
                "exchange": ["SZSE", "SSE"],
                "list_date": ["19910403", "19991110"],
            }
        )
        # production path will fetch multiple list_status (L/P/D); unit test uses deterministic side_effect
        mock_api.stock_basic.side_effect = [mock_df, pd.DataFrame(), pd.DataFrame()]

        # Call unified interface
        result = loader.load_stock_basic(prefer_local=False)

        # Verify interface call
        assert result is not None
        assert "symbol" in result.columns
        assert "name" in result.columns
        assert len(result) == 2
        # load_stock_basic method now preserves full ts_code format
        assert result["symbol"].iloc[0] == "000001.SZ"

    def test_baostock_load_stock_basic_interface(self, mock_baostock_loader):
        """Test BaostockLoader.load_stock_basic interface unification"""
        loader, _ = mock_baostock_loader

        # Set query_stock_basic through already mocked bs module in fixture
        with patch("trad_data.sources.baostock.baostock_loader.bs.query_stock_basic") as mock_basic:
            mock_result = Mock()
            mock_result.error_code = "0"
            mock_result.get_data.return_value = pd.DataFrame(
                {
                    "code": ["sh.600000", "sz.000001"],
                    "code_name": ["Shanghai Pudong Development Bank", "Ping An Bank"],
                    "ipoDate": ["1999-11-10", "1991-04-03"],
                    "outDate": ["", ""],
                    "type": ["1", "1"],
                    "status": ["1", "1"],
                }
            )
            mock_basic.return_value = mock_result

            # Call unified interface
            result = loader.load_stock_basic()

            # Verify interface call
            assert result is not None
            assert "symbol" in result.columns
            assert "name" in result.columns
            assert len(result) == 2
            # Verify symbol field has prefix cleaned
            assert all(not symbol.startswith(("sh.", "sz.")) for symbol in result["symbol"])
            # Verify symbol format is full format (with exchange suffix)
            assert result["symbol"].iloc[0] == "600000.SH", (
                f"symbol field format error: {result['symbol'].iloc[0]}"
            )
            assert result["symbol"].iloc[1] == "000001.SZ", (
                f"symbol field format error: {result['symbol'].iloc[1]}"
            )

    def test_interface_consistency(self):
        """Test interface consistency between two data sources"""
        # Verify method signature consistency
        tushare_methods = ["load_stock_daily", "load_stock_minute", "load_stock_basic"]
        baostock_methods = ["load_stock_daily", "load_stock_minute", "load_stock_basic"]

        assert set(tushare_methods) == set(baostock_methods)

        # Verify load_stock_daily parameter consistency
        import inspect

        tushare_sig = inspect.signature(TushareLoader.load_stock_daily)
        baostock_sig = inspect.signature(BaostockLoader.load_stock_daily)

        # Verify parameter names consistent (ignore kwargs differences)
        tushare_params = [p for p in tushare_sig.parameters.keys() if p != "kwargs"]
        baostock_params = [p for p in baostock_sig.parameters.keys() if p != "kwargs"]
        assert tushare_params == baostock_params

        # Verify first parameter is symbol
        assert tushare_params[1] == "symbol"  # First is self
        assert baostock_params[1] == "symbol"

    def test_symbol_conversion_consistency(self):
        """Test symbol conversion logic consistency"""
        # Test TushareLoader _to_ts_symbol method
        ts_symbol = TushareLoader._to_ts_symbol("000001")
        assert ts_symbol == "000001.SZ"

        ts_symbol = TushareLoader._to_ts_symbol("600000")
        assert ts_symbol == "600000.SH"

        # Test BaostockLoader _convert_to_baostock_symbol method
        with patch.object(BaostockLoader, "_load_from_source", return_value=pd.DataFrame()):
            baostock_loader = BaostockLoader()
            bs_symbol = baostock_loader._convert_to_baostock_symbol("000001")
            assert bs_symbol == "sz.000001"

            bs_symbol = baostock_loader._convert_to_baostock_symbol("600000")
            assert bs_symbol == "sh.600000"

    def test_error_handling_consistency(self, mock_tushare_loader, mock_baostock_loader):
        """Test error handling consistency"""
        tushare_loader, tushare_api = mock_tushare_loader
        baostock_loader, baostock_query = mock_baostock_loader

        # Test TushareLoader error handling
        tushare_api.daily.side_effect = Exception("API Error")
        result = tushare_loader.load_stock_daily("000001", "20240101", "20240131", prefer_local=False)
        assert result is None

        # Test BaostockLoader error handling
        baostock_query.side_effect = Exception("Query Error")
        result = baostock_loader.load_stock_daily("000001", "20240101", "20240131")
        assert result is None

    def test_baostock_shared_facade_ignores_tushare_indicator_flag(self):
        loader = BaostockLoader()
        loader._load_from_source = Mock(return_value=pd.DataFrame({"close": [10.0]}))

        result = loader.load_stock_data(
            "000001.SZ",
            "20240101",
            "20240131",
            with_indicators=False,
        )

        assert not result.empty
        loader._load_from_source.assert_called_once_with("000001.SZ", "20240101", "20240131")

    def test_baostock_shared_facade_fails_closed_for_unimplemented_minute_data(self):
        loader = BaostockLoader()
        loader._load_from_source = Mock()

        result = loader.load_stock_data(
            "000001.SZ",
            "20240101",
            "20240131",
            frequency="5min",
        )

        assert result.empty
        loader._load_from_source.assert_not_called()

    def test_return_format_consistency(self, mock_tushare_loader, mock_baostock_loader):
        """Test return format consistency"""
        tushare_loader, tushare_api = mock_tushare_loader
        baostock_loader, baostock_query = mock_baostock_loader

        # Mock TushareLoader return data
        mock_tushare_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ"],
                "trade_date": ["20240101"],
                "open": [10.0],
                "high": [11.0],
                "low": [9.0],
                "close": [10.5],
                "vol": [1000],
                "amount": [10500],
            }
        )
        tushare_api.daily.return_value = mock_tushare_df

        # Mock BaostockLoader return data
        mock_baostock_result = Mock()
        mock_baostock_result.error_code = "0"
        mock_baostock_result.get_data.return_value = pd.DataFrame(
            {
                "date": ["2024-01-01"],
                "open": ["10.0"],
                "high": ["11.0"],
                "low": ["9.0"],
                "close": ["10.5"],
                "volume": ["1000"],
                "amount": ["10500"],
            }
        )
        baostock_query.return_value = mock_baostock_result

        # Get results from both data sources
        tushare_result = tushare_loader.load_stock_daily(
            "000001",
            "20240101",
            "20240131",
            prefer_local=False,
        )
        baostock_result = baostock_loader.load_stock_daily("000001", "20240101", "20240131")

        # Verify return format consistency (column names consistent)
        assert set(tushare_result.columns) == set(baostock_result.columns)
        # Note: TushareLoader returns full ts_code format (e.g., 000001.SZ),
        # BaostockLoader returns 6-digit format (e.g., 000001)
        # Verify both symbol fields non-empty and format consistent (both contain exchange suffix)
        assert len(tushare_result["symbol"].iloc[0]) > 0  # TushareLoader symbol non-empty
        assert len(baostock_result["symbol"].iloc[0]) > 0  # BaostockLoader symbol non-empty
        assert (
            "." in tushare_result["symbol"].iloc[0]
        )  # TushareLoader symbol contains exchange suffix
        assert (
            "." in baostock_result["symbol"].iloc[0]
        )  # BaostockLoader symbol contains exchange suffix
        assert tushare_result["date"].iloc[0] == baostock_result["date"].iloc[0]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

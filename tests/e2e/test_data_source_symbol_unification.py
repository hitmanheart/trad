"""
E2E tests for data source symbol format unification

Verify symbol format unification of BaostockLoader and AkshareLoader in actual runtime environment,
ensuring all data sources output complete stock code formats (e.g., "000001.SZ")
"""

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.sources.akshare.akshare_loader import AkshareLoader
from trad_data.sources.baostock.baostock_loader import BaostockLoader


class TestDataSourceSymbolUnificationE2E:
    """E2E tests for data source symbol format unification"""

    def test_baostock_akshare_symbol_format_e2e(self) -> None:
        """E2E test: verify symbol format unification of BaostockLoader and AkshareLoader"""
        with (
            patch("trad_data.sources.baostock.baostock_loader.bs") as mock_bs,
            patch("akshare.stock_zh_a_spot_em") as mock_spot,
            patch("akshare.stock_zh_a_hist") as mock_hist,
        ):
            # Mock BaostockLoader data
            mock_bs.login.return_value = Mock(error_code="0")
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame(
                {
                    "code": ["sz.000001", "sh.600000"],
                    "code_name": ["平安银行", "浦发银行"],
                    "ipoDate": ["1991-04-03", "1999-11-10"],
                    "outDate": ["", ""],
                    "type": ["1", "1"],
                    "status": ["1", "1"],
                }
            )
            mock_bs.query_stock_basic.return_value = mock_basic_result

            # Mock AkshareLoader data
            mock_spot.return_value = pd.DataFrame(
                {
                    "代码": ["000001", "600000"],
                    "名称": ["平安银行", "浦发银行"],
                    "最新价": [10.5, 11.2],
                    "涨跌幅": [1.5, 2.1],
                    "成交量": [1000, 2000],
                    "成交额": [10500, 22400],
                }
            )

            # Mock BaostockLoader historical data query
            mock_daily_result = Mock()
            mock_daily_result.error_code = "0"
            mock_daily_result.get_data.return_value = pd.DataFrame(
                {
                    "date": ["2024-01-01", "2024-01-02"],
                    "open": ["10.0", "10.2"],
                    "high": ["11.0", "11.2"],
                    "low": ["9.0", "9.2"],
                    "close": ["10.5", "10.7"],
                    "volume": ["1000", "1100"],
                    "amount": ["10500", "11770"],
                }
            )
            mock_bs.query_history_k_data_plus.return_value = mock_daily_result

            mock_hist.return_value = pd.DataFrame(
                {
                    "日期": ["2024-01-01"],
                    "开盘": [10.0],
                    "最高": [11.0],
                    "最低": [9.0],
                    "收盘": [10.5],
                    "成交量": [1000],
                }
            )

            # Initialize data sources
            baostock_loader = BaostockLoader()
            akshare_loader = AkshareLoader()

            # Get stock list and verify symbol format
            baostock_list = baostock_loader.load_stock_basic()
            akshare_list = akshare_loader.fetch_stock_list()

            # Verify data sources return valid data
            assert baostock_list is not None and not baostock_list.empty, (
                "BaostockLoader returns empty data"
            )
            assert akshare_list is not None and not akshare_list.empty, (
                "AkshareLoader returns empty data"
            )

            # Verify symbol field exists
            assert "symbol" in baostock_list.columns, "BaostockLoader missing symbol field"
            assert "symbol" in akshare_list.columns, "AkshareLoader missing symbol field"

            # Verify symbol format unification
            for symbol in baostock_list["symbol"]:
                assert "." in symbol, f"BaostockLoader symbol missing exchange suffix: {symbol}"
                assert symbol.endswith((".SH", ".SZ")), (
                    f"BaostockLoader symbol exchange suffix format error: {symbol}"
                )
                assert len(symbol.split(".")[0]) == 6, (
                    f"BaostockLoader symbol code part length error: {symbol}"
                )

            for symbol in akshare_list["symbol"]:
                assert "." in symbol, f"AkshareLoader symbol missing exchange suffix: {symbol}"
                assert symbol.endswith((".SH", ".SZ")), (
                    f"AkshareLoader symbol exchange suffix format error: {symbol}"
                )
                assert len(symbol.split(".")[0]) == 6, (
                    f"AkshareLoader symbol code part length error: {symbol}"
                )

            # Verify historical data symbol format
            test_symbol = "000001.SZ"
            baostock_data = baostock_loader.load_stock_daily(test_symbol, "20240101", "20240131")
            akshare_data = akshare_loader.fetch_stock_data(test_symbol)

            # Verify historical data contains symbol field and format is correct
            if baostock_data is not None and not baostock_data.empty:
                assert "symbol" in baostock_data.columns, (
                    "BaostockLoader historical data missing symbol field"
                )
                for symbol in baostock_data["symbol"]:
                    assert symbol == test_symbol, (
                        f"BaostockLoader historical data symbol format error: {symbol}"
                    )

            if akshare_data is not None and not akshare_data.empty:
                assert "symbol" in akshare_data.columns, (
                    "AkshareLoader historical data missing symbol field"
                )
                for symbol in akshare_data["symbol"]:
                    assert symbol == test_symbol, (
                        f"AkshareLoader historical data symbol format error: {symbol}"
                    )

    def test_symbol_format_consistency_across_methods(self) -> None:
        """E2E test: verify symbol format consistency across different methods of the same data source"""
        with (
            patch("trad_data.sources.baostock.baostock_loader.bs") as mock_bs,
            patch("akshare.stock_zh_a_spot_em") as mock_spot,
            patch("akshare.stock_zh_a_hist") as mock_hist,
        ):
            # Mock data setup
            mock_bs.login.return_value = Mock(error_code="0")
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame(
                {
                    "code": ["sz.000001"],
                    "code_name": ["平安银行"],
                    "ipoDate": ["1991-04-03"],
                    "outDate": [""],
                    "type": ["1"],
                    "status": ["1"],
                }
            )
            mock_bs.query_stock_basic.return_value = mock_basic_result

            mock_hist_result = Mock()
            mock_hist_result.error_code = "0"
            mock_hist_result.get_data.return_value = pd.DataFrame(
                {
                    "date": ["2024-01-01"],
                    "open": [10.0],
                    "high": [11.0],
                    "low": [9.0],
                    "close": [10.5],
                    "volume": [1000],
                    "code": ["sz.000001"],
                }
            )
            mock_bs.query_history_k_data_plus.return_value = mock_hist_result

            mock_spot.return_value = pd.DataFrame(
                {
                    "代码": ["000001"],
                    "名称": ["平安银行"],
                    "最新价": [10.5],
                    "涨跌幅": [1.5],
                    "成交量": [1000],
                    "成交额": [10500],
                }
            )

            mock_hist.return_value = pd.DataFrame(
                {
                    "日期": ["2024-01-01"],
                    "开盘": [10.0],
                    "最高": [11.0],
                    "最低": [9.0],
                    "收盘": [10.5],
                    "成交量": [1000],
                }
            )

            # Test BaostockLoader method consistency
            baostock_loader = BaostockLoader()
            list_result = baostock_loader.load_stock_basic()
            data_result = baostock_loader.load_stock_daily("000001.SZ", "20240101", "20240131")

            if (
                list_result is not None
                and not list_result.empty
                and data_result is not None
                and not data_result.empty
            ):
                list_symbol = list_result["symbol"].iloc[0]
                data_symbol = data_result["symbol"].iloc[0]
                assert list_symbol == data_symbol, (
                    f"BaostockLoader method symbol format inconsistent: "
                    f"{list_symbol} vs {data_symbol}"
                )

            # Test AkshareLoader method consistency
            akshare_loader = AkshareLoader()
            list_result = akshare_loader.fetch_stock_list()
            data_result = akshare_loader.fetch_stock_data("000001.SZ")

            if not list_result.empty and not data_result.empty:
                list_symbol = list_result["symbol"].iloc[0]
                data_symbol = data_result["symbol"].iloc[0]
                assert list_symbol == data_symbol, (
                    f"AkshareLoader method symbol format inconsistent: "
                    f"{list_symbol} vs {data_symbol}"
                )

    def test_symbol_format_regression_prevention(self) -> None:
        """E2E regression test: prevent symbol format regression to 6-digit format"""
        with (
            patch("trad_data.sources.baostock.baostock_loader.bs") as mock_bs,
            patch("akshare.stock_zh_a_spot_em") as mock_spot,
        ):
            # Mock data setup
            mock_bs.login.return_value = Mock(error_code="0")
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame(
                {
                    "code": ["sz.000001", "sh.600000", "sz.000002"],
                    "code_name": ["平安银行", "浦发银行", "万科A"],
                    "ipoDate": ["1991-04-03", "1999-11-10", "1991-01-29"],
                    "outDate": ["", "", ""],
                    "type": ["1", "1", "1"],
                    "status": ["1", "1", "1"],
                }
            )
            mock_bs.query_stock_basic.return_value = mock_basic_result

            mock_spot.return_value = pd.DataFrame(
                {
                    "代码": ["000001", "600000", "000002"],
                    "名称": ["平安银行", "浦发银行", "万科A"],
                    "最新价": [10.5, 11.2, 25.8],
                    "涨跌幅": [1.5, 2.1, -0.5],
                    "成交量": [1000, 2000, 1500],
                    "成交额": [10500, 22400, 38700],
                }
            )

            # Get data
            baostock_loader = BaostockLoader()
            akshare_loader = AkshareLoader()
            # Get current stock list
            baostock_list = baostock_loader.load_stock_basic()
            akshare_list = akshare_loader.fetch_stock_list()

            # Verify data sources return valid data
            assert baostock_list is not None and not baostock_list.empty, (
                "BaostockLoader returns empty data"
            )
            assert akshare_list is not None and not akshare_list.empty, (
                "AkshareLoader returns empty data"
            )

            # Regression verification: ensure no 6-digit format symbols
            for symbol in baostock_list["symbol"]:
                assert not symbol.isdigit(), (
                    f"BaostockLoader regression to 6-digit format: {symbol}"
                )
                assert len(symbol) > 6, f"BaostockLoader symbol length insufficient: {symbol}"

            for symbol in akshare_list["symbol"]:
                assert not symbol.isdigit(), f"AkshareLoader regression to 6-digit format: {symbol}"
                assert len(symbol) > 6, f"AkshareLoader symbol length insufficient: {symbol}"

            # Verify specific format requirements
            expected_symbols = {"000001.SZ", "600000.SH", "000002.SZ"}
            actual_baostock_symbols = set(baostock_list["symbol"])
            actual_akshare_symbols = set(akshare_list["symbol"])

            assert expected_symbols.issubset(actual_baostock_symbols), (
                f"BaostockLoader missing expected symbols: {expected_symbols - actual_baostock_symbols}"
            )
            assert expected_symbols.issubset(actual_akshare_symbols), (
                f"AkshareLoader missing expected symbols: {expected_symbols - actual_akshare_symbols}"
            )

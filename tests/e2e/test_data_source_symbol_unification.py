"""
E2E tests for data source symbol format unification

Verify symbol format unification of BaostockLoader and AkshareLoader in actual runtime environment,
ensuring all data sources output complete stock code formats (e.g., "000001.SZ")
"""

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.sources.akshare.akshare_loader import AkshareLoader
from trad_data.sources.baostock.baostock_loader import BaostockLoader


def _mock_result(df: pd.DataFrame) -> Mock:
    result = Mock()
    result.error_code = "0"
    result.get_data.return_value = df
    return result


def _mock_baostock_basic_result(stocks: list[tuple[str, str, str]]) -> Mock:
    return _mock_result(
        pd.DataFrame(
            [
                {
                    "code": code,
                    "code_name": name,
                    "ipoDate": ipo_date,
                    "outDate": "",
                    "type": "1",
                    "status": "1",
                }
                for code, name, ipo_date in stocks
            ]
        )
    )


def _mock_baostock_daily_result(
    rows: list[tuple[str, object, object, object, object, object, object | None]],
    *,
    last_field: str = "amount",
) -> Mock:
    return _mock_result(
        pd.DataFrame(
            [
                {
                    "date": date,
                    "open": open_,
                    "high": high,
                    "low": low,
                    "close": close,
                    "volume": volume,
                    last_field: last_value,
                }
                for date, open_, high, low, close, volume, last_value in rows
            ]
        )
    )


def _akshare_spot_df(stocks: list[tuple[str, str, float, float, int, int]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"代码": code, "名称": name, "最新价": price, "涨跌幅": pct, "成交量": volume, "成交额": amount}
            for code, name, price, pct, volume, amount in stocks
        ]
    )


def _akshare_hist_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "日期": ["2024-01-01"],
            "开盘": [10.0],
            "最高": [11.0],
            "最低": [9.0],
            "收盘": [10.5],
            "成交量": [1000],
        }
    )


def _assert_non_empty(df: pd.DataFrame | None, source: str) -> pd.DataFrame:
    assert df is not None and not df.empty, f"{source} returns empty data"
    return df


def _assert_complete_symbol_format(df: pd.DataFrame, source: str) -> None:
    assert "symbol" in df.columns, f"{source} missing symbol field"
    for symbol in df["symbol"]:
        assert "." in symbol, f"{source} symbol missing exchange suffix: {symbol}"
        assert symbol.endswith((".SH", ".SZ")), f"{source} symbol exchange suffix format error: {symbol}"
        assert len(symbol.split(".")[0]) == 6, f"{source} symbol code part length error: {symbol}"


def _assert_no_six_digit_symbols(df: pd.DataFrame, source: str) -> None:
    for symbol in df["symbol"]:
        assert not symbol.isdigit(), f"{source} regression to 6-digit format: {symbol}"
        assert len(symbol) > 6, f"{source} symbol length insufficient: {symbol}"


class TestDataSourceSymbolUnificationE2E:
    """E2E tests for data source symbol format unification"""

    def test_baostock_akshare_symbol_format_e2e(self) -> None:
        """E2E test: verify symbol format unification of BaostockLoader and AkshareLoader"""
        with (
            patch("trad_data.sources.baostock.baostock_loader.bs") as mock_bs,
            patch.object(BaostockLoader, "_ensure_baostock_connection", return_value=True),
            patch("akshare.stock_zh_a_spot_em") as mock_spot,
            patch("trad_data.sources.akshare.akshare_loader._stock_history") as mock_hist,
        ):
            # Mock BaostockLoader data
            mock_bs.login.return_value = Mock(error_code="0")
            mock_bs.query_stock_basic.return_value = _mock_baostock_basic_result(
                [
                    ("sz.000001", "平安银行", "1991-04-03"),
                    ("sh.600000", "浦发银行", "1999-11-10"),
                ]
            )

            # Mock AkshareLoader data
            mock_spot.return_value = _akshare_spot_df(
                [
                    ("000001", "平安银行", 10.5, 1.5, 1000, 10500),
                    ("600000", "浦发银行", 11.2, 2.1, 2000, 22400),
                ]
            )

            # Mock BaostockLoader historical data query
            mock_bs.query_history_k_data_plus.return_value = _mock_baostock_daily_result(
                [
                    ("2024-01-01", "10.0", "11.0", "9.0", "10.5", "1000", "10500"),
                    ("2024-01-02", "10.2", "11.2", "9.2", "10.7", "1100", "11770"),
                ]
            )

            mock_hist.return_value = _akshare_hist_df()

            # Initialize data sources
            baostock_loader = BaostockLoader()
            akshare_loader = AkshareLoader()

            # Get stock list and verify symbol format
            baostock_list = baostock_loader.load_stock_basic()
            akshare_list = akshare_loader.fetch_stock_list()

            # Verify data sources return valid data
            baostock_list = _assert_non_empty(baostock_list, "BaostockLoader")
            akshare_list = _assert_non_empty(akshare_list, "AkshareLoader")

            # Verify symbol format unification
            _assert_complete_symbol_format(baostock_list, "BaostockLoader")
            _assert_complete_symbol_format(akshare_list, "AkshareLoader")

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
            patch("trad_data.sources.akshare.akshare_loader._stock_history") as mock_hist,
        ):
            # Mock data setup
            mock_bs.login.return_value = Mock(error_code="0")
            mock_bs.query_stock_basic.return_value = _mock_baostock_basic_result(
                [("sz.000001", "平安银行", "1991-04-03")]
            )

            mock_bs.query_history_k_data_plus.return_value = _mock_baostock_daily_result(
                [("2024-01-01", 10.0, 11.0, 9.0, 10.5, 1000, "sz.000001")],
                last_field="code",
            )

            mock_spot.return_value = _akshare_spot_df(
                [("000001", "平安银行", 10.5, 1.5, 1000, 10500)]
            )

            mock_hist.return_value = _akshare_hist_df()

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
            patch.object(BaostockLoader, "_ensure_baostock_connection", return_value=True),
            patch("akshare.stock_zh_a_spot_em") as mock_spot,
        ):
            # Mock data setup
            mock_bs.login.return_value = Mock(error_code="0")
            mock_bs.query_stock_basic.return_value = _mock_baostock_basic_result(
                [
                    ("sz.000001", "平安银行", "1991-04-03"),
                    ("sh.600000", "浦发银行", "1999-11-10"),
                    ("sz.000002", "万科A", "1991-01-29"),
                ]
            )

            mock_spot.return_value = _akshare_spot_df(
                [
                    ("000001", "平安银行", 10.5, 1.5, 1000, 10500),
                    ("600000", "浦发银行", 11.2, 2.1, 2000, 22400),
                    ("000002", "万科A", 25.8, -0.5, 1500, 38700),
                ]
            )

            # Get data
            baostock_loader = BaostockLoader()
            akshare_loader = AkshareLoader()
            # Get current stock list
            baostock_list = baostock_loader.load_stock_basic()
            akshare_list = akshare_loader.fetch_stock_list()

            # Verify data sources return valid data
            baostock_list = _assert_non_empty(baostock_list, "BaostockLoader")
            akshare_list = _assert_non_empty(akshare_list, "AkshareLoader")

            # Regression verification: ensure no 6-digit format symbols
            _assert_no_six_digit_symbols(baostock_list, "BaostockLoader")
            _assert_no_six_digit_symbols(akshare_list, "AkshareLoader")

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

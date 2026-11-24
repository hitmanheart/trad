"""
数据源symbol格式契约测试

验证BaostockLoader和AkshareLoader输出的symbol字段格式统一性，确保所有数据源都输出完整的股票代码格式（如"000001.SZ"）。
"""

from typing import Any, cast
from unittest.mock import Mock, patch

import pandas as pd

from trad_data.sources.akshare.akshare_loader import AkshareLoader
from trad_data.sources.baostock.baostock_loader import BaostockLoader


class TestSymbolFormatContract:
    """数据源symbol格式契约测试"""

    def test_baostock_symbol_format_contract(self) -> None:
        """测试BaostockLoader的symbol格式契约"""
        with patch("trad_data.sources.baostock.baostock_loader.bs") as raw_mock_bs:
            mock_bs = cast(Any, raw_mock_bs)
            # Mock login
            mock_bs.login.return_value = Mock(error_code="0")

            # Mock load_stock_daily
            mock_result = Mock()
            mock_result.error_code = "0"
            mock_result.get_data.return_value = pd.DataFrame(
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
            mock_bs.query_history_k_data_plus.return_value = mock_result

            # Mock load_stock_basic
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame(
                {
                    "code": ["sh.600000", "sz.000001"],
                    "code_name": ["浦发银行", "平安银行"],
                    "ipoDate": ["1999-11-10", "1991-04-03"],
                    "outDate": ["", ""],
                    "type": ["1", "1"],
                    "status": ["1", "1"],
                }
            )
            mock_bs.query_stock_basic.return_value = mock_basic_result

            loader = BaostockLoader()
            loader.bs_connected = True

            # 测试load_stock_daily的symbol格式
            daily_result = loader.load_stock_daily("000001.SZ", "20240101", "20240131")
            assert daily_result is not None, "load_stock_daily返回None"
            assert "symbol" in daily_result.columns, "缺少symbol字段"

            # 契约验证：symbol必须包含交易所后缀
            symbol = daily_result["symbol"].iloc[0]
            assert "." in symbol, f"symbol缺少交易所后缀: {symbol}"
            assert symbol.endswith((".SH", ".SZ")), f"symbol交易所后缀格式错误: {symbol}"
            assert len(symbol.split(".")[0]) == 6, f"symbol代码部分长度错误: {symbol}"

            # 测试load_stock_basic的symbol格式
            basic_result = loader.load_stock_basic()
            assert basic_result is not None, "load_stock_basic返回None"
            assert "symbol" in basic_result.columns, "缺少symbol字段"

            # 契约验证：所有symbol都必须包含交易所后缀
            for symbol in basic_result["symbol"]:
                assert "." in symbol, f"symbol缺少交易所后缀: {symbol}"
                assert symbol.endswith((".SH", ".SZ")), f"symbol交易所后缀格式错误: {symbol}"
                assert len(symbol.split(".")[0]) == 6, f"symbol代码部分长度错误: {symbol}"

    def test_akshare_symbol_format_contract(self) -> None:
        """测试AkshareLoader的symbol格式契约"""
        with (
            patch("akshare.stock_zh_a_spot_em") as raw_mock_spot,
            patch("trad_data.sources.akshare.akshare_loader._stock_history") as raw_mock_hist,
        ):
            mock_spot = cast(Any, raw_mock_spot)
            mock_hist = cast(Any, raw_mock_hist)
            # Mock fetch_stock_list - 添加所有必需的列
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

            # Mock fetch_stock_data
            mock_hist.return_value = pd.DataFrame(
                {
                    "日期": ["2024-01-01"],
                    "开盘": [10.0],
                    "最高": [11.0],
                    "最低": [9.0],
                    "收盘": [10.5],
                    "成交量": [1000],
                    "成交额": [10500],
                }
            )

            loader = AkshareLoader()

            # 测试fetch_stock_list的symbol格式
            list_result = loader.fetch_stock_list()
            assert list_result is not None, "fetch_stock_list返回None"
            assert "symbol" in list_result.columns, "缺少symbol字段"

            # 契约验证：所有symbol都必须包含交易所后缀
            for symbol in list_result["symbol"]:
                assert "." in symbol, f"symbol缺少交易所后缀: {symbol}"
                assert symbol.endswith((".SH", ".SZ")), f"symbol交易所后缀格式错误: {symbol}"
                assert len(symbol.split(".")[0]) == 6, f"symbol代码部分长度错误: {symbol}"

            # 测试fetch_stock_data的symbol格式
            data_result = loader.fetch_stock_data("000001.SZ")
            assert data_result is not None, "fetch_stock_data返回None"
            assert "symbol" in data_result.columns, "缺少symbol字段"

            # 契约验证：symbol必须包含交易所后缀
            symbol = data_result["symbol"].iloc[0]
            assert "." in symbol, f"symbol缺少交易所后缀: {symbol}"
            assert symbol.endswith((".SH", ".SZ")), f"symbol交易所后缀格式错误: {symbol}"
            assert len(symbol.split(".")[0]) == 6, f"symbol代码部分长度错误: {symbol}"

    def test_cross_loader_symbol_consistency(self) -> None:
        """测试跨数据源symbol格式一致性契约"""
        with (
            patch("trad_data.sources.baostock.baostock_loader.bs") as raw_mock_bs,
            patch("akshare.stock_zh_a_spot_em") as raw_mock_spot,
        ):
            mock_bs = cast(Any, raw_mock_bs)
            mock_spot = cast(Any, raw_mock_spot)
            # Mock BaostockLoader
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

            # Mock AkshareLoader - 添加所有必需的列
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

            baostock_loader = BaostockLoader()
            baostock_loader.bs_connected = True
            akshare_loader = AkshareLoader()

            # 获取两个数据源的结果
            baostock_result = baostock_loader.load_stock_basic()
            akshare_result = akshare_loader.fetch_stock_list()
            assert baostock_result is not None, "load_stock_basic返回None"

            # 契约验证：两个数据源的symbol格式必须一致
            baostock_symbol = baostock_result["symbol"].iloc[0]
            akshare_symbol = akshare_result["symbol"].iloc[0]

            # 验证格式一致
            assert baostock_symbol == akshare_symbol, (
                f"数据源symbol格式不一致 {baostock_symbol} vs {akshare_symbol}"
            )

            # 验证都符合统一格式规范
            for symbol in [baostock_symbol, akshare_symbol]:
                assert "." in symbol, f"symbol缺少交易所后缀: {symbol}"
                assert symbol.endswith((".SH", ".SZ")), f"symbol交易所后缀格式错误: {symbol}"
                assert len(symbol.split(".")[0]) == 6, f"symbol代码部分长度错误: {symbol}"

    def test_symbol_format_regression(self) -> None:
        """测试symbol格式回归契约 - 确保不会退回到6位数字格式"""
        with patch("trad_data.sources.baostock.baostock_loader.bs") as raw_mock_bs:
            mock_bs = cast(Any, raw_mock_bs)
            mock_bs.login.return_value = Mock(error_code="0")
            mock_result = Mock()
            mock_result.error_code = "0"
            mock_result.get_data.return_value = pd.DataFrame(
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
            mock_bs.query_history_k_data_plus.return_value = mock_result

            loader = BaostockLoader()
            loader.bs_connected = True

            result = loader.load_stock_daily("000001.SZ", "20240101", "20240131")
            assert result is not None and not result.empty, "load_stock_daily返回空数据"
            symbol = result["symbol"].iloc[0]

            # 回归测试：确保不是6位数字格式
            assert not (len(symbol) == 6 and symbol.isdigit()), f"symbol退回到6位数字格式 {symbol}"

            # 确保是完整格式
            assert "." in symbol and symbol.endswith((".SH", ".SZ")), (
                f"symbol不是完整格式: {symbol}"
            )

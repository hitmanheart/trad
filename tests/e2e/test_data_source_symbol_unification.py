"""
数据源symbol格式统一性端到端测试

验证BaostockLoader和AkshareLoader在实际运行环境中的symbol格式统一性，
确保所有数据源都输出完整的股票代码格式（如"000001.SZ"）。
"""

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.sources.akshare.akshare_loader import AkshareLoader
from trad_data.sources.baostock.baostock_loader import BaostockLoader


class TestDataSourceSymbolUnificationE2E:
    """数据源symbol格式统一性端到端测试"""

    def test_baostock_akshare_symbol_format_e2e(self) -> None:
        """端到端测试：验证BaostockLoader和AkshareLoader的symbol格式统一性"""
        with patch('trad_data.sources.baostock.baostock_loader.bs') as mock_bs, \
             patch('akshare.stock_zh_a_spot_em') as mock_spot, \
             patch('akshare.stock_zh_a_hist') as mock_hist:

            # Mock BaostockLoader数据
            mock_bs.login.return_value = Mock(error_code="0")
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame({
                'code': ['sz.000001', 'sh.600000'],
                'code_name': ['平安银行', '浦发银行'],
                'ipoDate': ['1991-04-03', '1999-11-10'],
                'outDate': ['', ''],
                'type': ['1', '1'],
                'status': ['1', '1']
            })
            mock_bs.query_stock_basic.return_value = mock_basic_result

            # Mock AkshareLoader数据
            mock_spot.return_value = pd.DataFrame({
                '代码': ['000001', '600000'],
                '名称': ['平安银行', '浦发银行'],
                '最新价': [10.5, 11.2],
                '涨跌幅': [1.5, 2.1],
                '成交量': [1000, 2000],
                '成交额': [10500, 22400]
            })

            # Mock BaostockLoader历史数据查询
            mock_daily_result = Mock()
            mock_daily_result.error_code = "0"
            mock_daily_result.get_data.return_value = pd.DataFrame({
                'date': ['2024-01-01', '2024-01-02'],
                'open': ['10.0', '10.2'],
                'high': ['11.0', '11.2'],
                'low': ['9.0', '9.2'],
                'close': ['10.5', '10.7'],
                'volume': ['1000', '1100'],
                'amount': ['10500', '11770']
            })
            mock_bs.query_history_k_data_plus.return_value = mock_daily_result

            mock_hist.return_value = pd.DataFrame({
                '日期': ['2024-01-01'],
                '开盘': [10.0],
                '最高': [11.0],
                '最低': [9.0],
                '收盘': [10.5],
                '成交量': [1000]
            })

            # 初始化数据源
            baostock_loader = BaostockLoader()
            akshare_loader = AkshareLoader()

            # 获取股票列表并验证symbol格式
            baostock_list = baostock_loader.load_stock_basic()
            akshare_list = akshare_loader.fetch_stock_list()

            # 验证数据源返回有效数据
            assert baostock_list is not None and not baostock_list.empty, "BaostockLoader返回空数据"
            assert akshare_list is not None and not akshare_list.empty, "AkshareLoader返回空数据"

            # 验证symbol字段存在
            assert 'symbol' in baostock_list.columns, "BaostockLoader缺少symbol字段"
            assert 'symbol' in akshare_list.columns, "AkshareLoader缺少symbol字段"

            # 验证symbol格式统一性
            for symbol in baostock_list['symbol']:
                assert '.' in symbol, f"BaostockLoader symbol缺少交易所后缀: {symbol}"
                assert symbol.endswith(('.SH', '.SZ')), (
                    f"BaostockLoader symbol交易所后缀格式错误: {symbol}"
                )
                assert len(symbol.split('.')[0]) == 6, (
                    f"BaostockLoader symbol代码部分长度错误: {symbol}"
                )

            for symbol in akshare_list['symbol']:
                assert '.' in symbol, f"AkshareLoader symbol缺少交易所后缀: {symbol}"
                assert symbol.endswith(('.SH', '.SZ')), (
                    f"AkshareLoader symbol交易所后缀格式错误: {symbol}"
                )
                assert len(symbol.split('.')[0]) == 6, (
                    f"AkshareLoader symbol代码部分长度错误: {symbol}"
                )

            # 验证历史数据的symbol格式
            test_symbol = "000001.SZ"
            baostock_data = baostock_loader.load_stock_daily(test_symbol, "20240101", "20240131")
            akshare_data = akshare_loader.fetch_stock_data(test_symbol)

            # 验证历史数据包含symbol字段且格式正确
            if baostock_data is not None and not baostock_data.empty:
                assert 'symbol' in baostock_data.columns, "BaostockLoader历史数据缺少symbol字段"
                for symbol in baostock_data['symbol']:
                    assert symbol == test_symbol, f"BaostockLoader历史数据symbol格式错误: {symbol}"

            if akshare_data is not None and not akshare_data.empty:
                assert 'symbol' in akshare_data.columns, "AkshareLoader历史数据缺少symbol字段"
                for symbol in akshare_data['symbol']:
                    assert symbol == test_symbol, f"AkshareLoader历史数据symbol格式错误: {symbol}"

    def test_symbol_format_consistency_across_methods(self) -> None:
        """端到端测试：验证同一数据源不同方法间的symbol格式一致性"""
        with patch('trad_data.sources.baostock.baostock_loader.bs') as mock_bs, \
             patch('akshare.stock_zh_a_spot_em') as mock_spot, \
             patch('akshare.stock_zh_a_hist') as mock_hist:

            # Mock数据设置
            mock_bs.login.return_value = Mock(error_code="0")
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame({
                'code': ['sz.000001'],
                'code_name': ['平安银行'],
                'ipoDate': ['1991-04-03'],
                'outDate': [''],
                'type': ['1'],
                'status': ['1']
            })
            mock_bs.query_stock_basic.return_value = mock_basic_result

            mock_hist_result = Mock()
            mock_hist_result.error_code = "0"
            mock_hist_result.get_data.return_value = pd.DataFrame({
                'date': ['2024-01-01'],
                'open': [10.0],
                'high': [11.0],
                'low': [9.0],
                'close': [10.5],
                'volume': [1000],
                'code': ['sz.000001']
            })
            mock_bs.query_history_k_data_plus.return_value = mock_hist_result

            mock_spot.return_value = pd.DataFrame({
                '代码': ['000001'],
                '名称': ['平安银行'],
                '最新价': [10.5],
                '涨跌幅': [1.5],
                '成交量': [1000],
                '成交额': [10500]
            })

            mock_hist.return_value = pd.DataFrame({
                '日期': ['2024-01-01'],
                '开盘': [10.0],
                '最高': [11.0],
                '最低': [9.0],
                '收盘': [10.5],
                '成交量': [1000]
            })

            # 测试BaostockLoader方法间一致性
            baostock_loader = BaostockLoader()
            list_result = baostock_loader.load_stock_basic()
            data_result = baostock_loader.load_stock_daily("000001.SZ", "20240101", "20240131")

            if (
                list_result is not None and not list_result.empty and
                data_result is not None and not data_result.empty
            ):
                list_symbol = list_result['symbol'].iloc[0]
                data_symbol = data_result['symbol'].iloc[0]
                assert list_symbol == data_symbol, (
                    f"BaostockLoader方法间symbol格式不一致: "
                    f"{list_symbol} vs {data_symbol}"
                )

            # 测试AkshareLoader方法间一致性
            akshare_loader = AkshareLoader()
            list_result = akshare_loader.fetch_stock_list()
            data_result = akshare_loader.fetch_stock_data("000001.SZ")

            if not list_result.empty and not data_result.empty:
                list_symbol = list_result['symbol'].iloc[0]
                data_symbol = data_result['symbol'].iloc[0]
                assert list_symbol == data_symbol, (
                    f"AkshareLoader方法间symbol格式不一致: "
                    f"{list_symbol} vs {data_symbol}"
                )

    def test_symbol_format_regression_prevention(self) -> None:
        """端到端回归测试：防止symbol格式回退到6位数字格式"""
        with patch('trad_data.sources.baostock.baostock_loader.bs') as mock_bs, \
             patch('akshare.stock_zh_a_spot_em') as mock_spot:

            # Mock数据设置
            mock_bs.login.return_value = Mock(error_code="0")
            mock_basic_result = Mock()
            mock_basic_result.error_code = "0"
            mock_basic_result.get_data.return_value = pd.DataFrame({
                'code': ['sz.000001', 'sh.600000', 'sz.000002'],
                'code_name': ['平安银行', '浦发银行', '万科A'],
                'ipoDate': ['1991-04-03', '1999-11-10', '1991-01-29'],
                'outDate': ['', '', ''],
                'type': ['1', '1', '1'],
                'status': ['1', '1', '1']
            })
            mock_bs.query_stock_basic.return_value = mock_basic_result

            mock_spot.return_value = pd.DataFrame({
                '代码': ['000001', '600000', '000002'],
                '名称': ['平安银行', '浦发银行', '万科A'],
                '最新价': [10.5, 11.2, 25.8],
                '涨跌幅': [1.5, 2.1, -0.5],
                '成交量': [1000, 2000, 1500],
                '成交额': [10500, 22400, 38700]
            })

            # 获取数据
            baostock_loader = BaostockLoader()
            akshare_loader = AkshareLoader()
            # 获取当前股票列表
            baostock_list = baostock_loader.load_stock_basic()
            akshare_list = akshare_loader.fetch_stock_list()

            # 验证数据源返回有效数据
            assert baostock_list is not None and not baostock_list.empty, "BaostockLoader返回空数据"
            assert akshare_list is not None and not akshare_list.empty, "AkshareLoader返回空数据"

            # 回归验证：确保没有6位数字格式的symbol
            for symbol in baostock_list['symbol']:
                assert not symbol.isdigit(), f"BaostockLoader回退到6位数字格式: {symbol}"
                assert len(symbol) > 6, f"BaostockLoader symbol长度不足: {symbol}"

            for symbol in akshare_list['symbol']:
                assert not symbol.isdigit(), f"AkshareLoader回退到6位数字格式: {symbol}"
                assert len(symbol) > 6, f"AkshareLoader symbol长度不足: {symbol}"

            # 验证特定格式要求
            expected_symbols = {'000001.SZ', '600000.SH', '000002.SZ'}
            actual_baostock_symbols = set(baostock_list['symbol'])
            actual_akshare_symbols = set(akshare_list['symbol'])

            assert expected_symbols.issubset(actual_baostock_symbols), \
                f"BaostockLoader缺少预期symbol: {expected_symbols - actual_baostock_symbols}"
            assert expected_symbols.issubset(actual_akshare_symbols), \
                f"AkshareLoader缺少预期symbol: {expected_symbols - actual_akshare_symbols}"

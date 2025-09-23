"""
阶段1：数据源层统一测试
测试TushareLoader和BaostockLoader接口统一后的功能
"""
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from trad_data.sources.baostock.baostock_loader import BaostockLoader
from trad_data.sources.tushare.tushare_config import TushareConfig
from trad_data.sources.tushare.tushare_loader import TushareLoader


class TestDataSourceUnified:
    """测试数据源层接口统一"""

    def setup_method(self):
        """测试前准备"""
        self.test_symbol = "000001"
        self.test_start_date = "20240101"
        self.test_end_date = "20240131"

    @pytest.fixture
    def mock_tushare_loader(self):
        """Mock TushareLoader"""
        with patch('tushare.pro_api') as mock_pro:
            mock_api = Mock()
            mock_pro.return_value = mock_api

            # 创建TushareConfig
            config = TushareConfig(token="test_token")
            loader = TushareLoader(config)
            loader.pro = mock_api
            yield loader, mock_api

    @pytest.fixture
    def mock_baostock_loader(self):
        """Mock BaostockLoader - 使用精确的模块级Mock路径"""
        # 直接Mock整个baostock模块，确保所有调用都被拦截
        with patch('trad_data.sources.baostock.baostock_loader.bs') as mock_bs:
            # 设置login方法的返回值
            mock_bs.login.return_value = Mock(error_code="0")

            # 设置query_history_k_data_plus的返回值
            mock_result = Mock()
            mock_result.error_code = "0"
            mock_result.get_data.return_value = pd.DataFrame({
                'date': ['2024-01-01', '2024-01-02'],
                'open': ['10.0', '10.5'],
                'high': ['11.0', '11.5'],
                'low': ['9.0', '9.5'],
                'close': ['10.5', '11.0'],
                'volume': ['1000', '1200'],
                'amount': ['10500', '13200']
            })
            mock_bs.query_history_k_data_plus.return_value = mock_result

            # 创建loader实例
            loader = BaostockLoader()
            loader.bs_connected = True

            # 返回loader和mock对象用于验证
            yield loader, mock_bs.query_history_k_data_plus

    def test_tushare_load_stock_daily_interface(self, mock_tushare_loader):
        """测试TushareLoader.load_stock_daily接口统一"""
        loader, mock_api = mock_tushare_loader

        # Mock返回数据
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ'],
            'trade_date': ['20240101'],
            'open': [10.0],
            'high': [11.0],
            'low': [9.0],
            'close': [10.5],
            'vol': [1000],
            'amount': [10500]
        })
        mock_api.daily.return_value = mock_df

        # 调用统一接口
        result = loader.load_stock_daily(
            symbol=self.test_symbol,
            start_date=self.test_start_date,
            end_date=self.test_end_date
        )

        # 验证接口调用
        assert result is not None
        assert 'symbol' in result.columns
        assert 'date' in result.columns
        assert result['symbol'].iloc[0] == "000001.SZ"  # TushareLoader返回完整的股票代码格式

    def test_baostock_load_stock_daily_interface(self, mock_baostock_loader):
        """测试BaostockLoader.load_stock_daily接口统一"""
        loader, mock_query = mock_baostock_loader

        # 调用统一接口
        result = loader.load_stock_daily(
            symbol=self.test_symbol,
            start_date=self.test_start_date,
            end_date=self.test_end_date
        )

        # 验证Mock调用
        mock_query.assert_called_once()
        call_args = mock_query.call_args
        assert call_args[0][0] == f"sz.{self.test_symbol}"  # 验证转换后的symbol
        assert call_args[1]['start_date'] == self.test_start_date
        assert call_args[1]['end_date'] == self.test_end_date

        # 验证接口调用结果
        assert result is not None, "BaostockLoader返回None"
        assert 'symbol' in result.columns, "BaostockLoader结果缺少symbol字段"
        assert 'date' in result.columns, "BaostockLoader结果缺少date字段"
        assert result['symbol'].iloc[0] == "000001.SZ", (
            f"symbol字段格式错误: {result['symbol'].iloc[0]}"
        )
        assert result['symbol'].iloc[1] == "000001.SZ", (
            f"symbol字段格式错误: {result['symbol'].iloc[1]}"
        )

    def test_tushare_load_stock_minute_interface(self, mock_tushare_loader):
        """测试TushareLoader.load_stock_minute接口统一"""
        loader, mock_api = mock_tushare_loader

        # Mock ts.pro_bar返回数据 - 注意这里需要mock ts.pro_bar而不是mock_api.stk_mins
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ'],
            'trade_time': ['2024-01-01 09:30:00'],
            'open': [10.0],
            'high': [11.0],
            'low': [9.0],
            'close': [10.5],
            'vol': [100],
            'amount': [1050]
        })
        
        # Mock ts.pro_bar函数
        with patch('tushare.pro_bar', return_value=mock_df):
            # 调用统一接口
            result = loader.load_stock_minute(
                symbol=self.test_symbol,
                start_date=self.test_start_date,
                end_date=self.test_end_date,
                freq="5min"
            )

            # 验证接口调用
            assert result is not None
            assert 'symbol' in result.columns
            assert 'trade_time' in result.columns
            assert result['symbol'].iloc[0] == "000001.SZ"  # TushareLoader返回完整的股票代码格式

    def test_baostock_load_stock_minute_interface(self, mock_baostock_loader):
        """测试BaostockLoader.load_stock_minute接口统一"""
        loader, mock_query = mock_baostock_loader

        # 调用统一接口（当前返回None，因为未实现）
        result = loader.load_stock_minute(
            symbol=self.test_symbol,
            start_date=self.test_start_date,
            end_date=self.test_end_date,
            freq="5min"
        )

        # 验证接口调用（当前应该返回None）
        assert result is None

    def test_tushare_load_stock_basic_interface(self, mock_tushare_loader):
        """测试TushareLoader.load_stock_basic接口统一"""
        loader, mock_api = mock_tushare_loader

        # Mock返回数据
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ', '600000.SH'],
            'name': ['平安银行', '浦发银行'],
            'industry': ['银行', '银行'],
            'area': ['深圳', '上海'],
            'market': ['主板', '主板'],
            'exchange': ['SZSE', 'SSE'],
            'list_date': ['19910403', '19991110']
        })
        mock_api.stock_basic.return_value = mock_df

        # 调用统一接口
        result = loader.load_stock_basic()

        # 验证接口调用
        assert result is not None
        assert 'symbol' in result.columns
        assert 'name' in result.columns
        assert len(result) == 2
        # load_stock_basic方法现在保留完整ts_code格式
        assert result['symbol'].iloc[0] == "000001.SZ"

    def test_baostock_load_stock_basic_interface(self, mock_baostock_loader):
        """测试BaostockLoader.load_stock_basic接口统一"""
        loader, _ = mock_baostock_loader

        # 通过fixture中已经mock的bs模块设置query_stock_basic
        with patch('trad_data.sources.baostock.baostock_loader.bs.query_stock_basic') as mock_basic:
            mock_result = Mock()
            mock_result.error_code = "0"
            mock_result.get_data.return_value = pd.DataFrame({
                'code': ['sh.600000', 'sz.000001'],
                'code_name': ['浦发银行', '平安银行'],
                'ipoDate': ['1999-11-10', '1991-04-03'],
                'outDate': ['', ''],
                'type': ['1', '1'],
                'status': ['1', '1']
            })
            mock_basic.return_value = mock_result

            # 调用统一接口
            result = loader.load_stock_basic()

            # 验证接口调用
            assert result is not None
            assert 'symbol' in result.columns
            assert 'name' in result.columns
            assert len(result) == 2
            # 验证symbol字段已清理前缀
            assert all(not symbol.startswith(('sh.', 'sz.')) for symbol in result['symbol'])
            # 验证symbol格式为完整格式（包含交易所后缀）
            assert result['symbol'].iloc[0] == "600000.SH", (
                f"symbol字段格式错误: {result['symbol'].iloc[0]}"
            )
            assert result['symbol'].iloc[1] == "000001.SZ", (
                f"symbol字段格式错误: {result['symbol'].iloc[1]}"
            )

    def test_interface_consistency(self):
        """测试两个数据源接口一致性"""
        # 验证方法签名一致性
        tushare_methods = [
            'load_stock_daily',
            'load_stock_minute',
            'load_stock_basic'
        ]
        baostock_methods = [
            'load_stock_daily',
            'load_stock_minute',
            'load_stock_basic'
        ]

        assert set(tushare_methods) == set(baostock_methods)

        # 验证load_stock_daily参数一致性
        import inspect
        tushare_sig = inspect.signature(TushareLoader.load_stock_daily)
        baostock_sig = inspect.signature(BaostockLoader.load_stock_daily)

        # 验证参数名一致（忽略kwargs的差异）
        tushare_params = [p for p in tushare_sig.parameters.keys() if p != 'kwargs']
        baostock_params = [p for p in baostock_sig.parameters.keys() if p != 'kwargs']
        assert tushare_params == baostock_params

        # 验证第一个参数都是symbol
        assert tushare_params[1] == 'symbol'  # 第0个是self
        assert baostock_params[1] == 'symbol'

    def test_symbol_conversion_consistency(self):
        """测试symbol转换逻辑一致性"""
        # 测试TushareLoader的_to_ts_symbol方法
        ts_symbol = TushareLoader._to_ts_symbol("000001")
        assert ts_symbol == "000001.SZ"

        ts_symbol = TushareLoader._to_ts_symbol("600000")
        assert ts_symbol == "600000.SH"

        # 测试BaostockLoader的_convert_to_baostock_symbol方法
        with patch.object(BaostockLoader, '_load_from_source', return_value=pd.DataFrame()):
            baostock_loader = BaostockLoader()
            bs_symbol = baostock_loader._convert_to_baostock_symbol("000001")
            assert bs_symbol == "sz.000001"

            bs_symbol = baostock_loader._convert_to_baostock_symbol("600000")
            assert bs_symbol == "sh.600000"

    def test_error_handling_consistency(self, mock_tushare_loader, mock_baostock_loader):
        """测试错误处理一致性"""
        tushare_loader, tushare_api = mock_tushare_loader
        baostock_loader, baostock_query = mock_baostock_loader

        # 测试TushareLoader错误处理
        tushare_api.daily.side_effect = Exception("API Error")
        result = tushare_loader.load_stock_daily("000001", "20240101", "20240131")
        assert result is None

        # 测试BaostockLoader错误处理
        baostock_query.side_effect = Exception("Query Error")
        result = baostock_loader.load_stock_daily("000001", "20240101", "20240131")
        assert result is None

    def test_return_format_consistency(self, mock_tushare_loader, mock_baostock_loader):
        """测试返回格式一致性"""
        tushare_loader, tushare_api = mock_tushare_loader
        baostock_loader, baostock_query = mock_baostock_loader

        # Mock TushareLoader返回数据
        mock_tushare_df = pd.DataFrame({
            'ts_code': ['000001.SZ'],
            'trade_date': ['20240101'],
            'open': [10.0],
            'high': [11.0],
            'low': [9.0],
            'close': [10.5],
            'vol': [1000],
            'amount': [10500]
        })
        tushare_api.daily.return_value = mock_tushare_df

        # Mock BaostockLoader返回数据
        mock_baostock_result = Mock()
        mock_baostock_result.error_code = "0"
        mock_baostock_result.get_data.return_value = pd.DataFrame({
            'date': ['2024-01-01'],
            'open': ['10.0'],
            'high': ['11.0'],
            'low': ['9.0'],
            'close': ['10.5'],
            'volume': ['1000'],
            'amount': ['10500']
        })
        baostock_query.return_value = mock_baostock_result

        # 获取两个数据源的结果
        tushare_result = tushare_loader.load_stock_daily("000001", "20240101", "20240131")
        baostock_result = baostock_loader.load_stock_daily("000001", "20240101", "20240131")

        # 验证返回格式一致性（列名一致）
        assert set(tushare_result.columns) == set(baostock_result.columns)
        # 注意：TushareLoader返回完整ts_code格式（如000001.SZ），
        # BaostockLoader返回6位数字格式（如000001）
        # 验证两者symbol字段非空且格式一致（都包含交易所后缀）
        assert len(tushare_result['symbol'].iloc[0]) > 0  # TushareLoader symbol非空
        assert len(baostock_result['symbol'].iloc[0]) > 0  # BaostockLoader symbol非空
        assert '.' in tushare_result['symbol'].iloc[0]  # TushareLoader symbol包含交易所后缀
        assert '.' in baostock_result['symbol'].iloc[0]  # BaostockLoader symbol包含交易所后缀
        assert tushare_result['date'].iloc[0] == baostock_result['date'].iloc[0]

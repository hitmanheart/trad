"""
Tushare股票日线数据加载器子模块单元测试
测试主脚本模式重构后的load_stock_daily功能
"""
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from trad_data.sources.tushare.tushare_loader_stock import (
    DataProcessor,
    FallbackDataHandler,
    StockDataFetcher,
    load_stock_daily_impl,
)


class TestStockDataFetcher:
    """股票数据获取器测�?""
    
    def setup_method(self):
        """测试前置设置"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.fetcher = StockDataFetcher(self.pro_api, self.rate_limiter, max_attempts=2)
    
    def test_fetch_daily_data_success(self):
        """测试成功获取数据"""
        # 模拟API返回数据
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ', '000001.SZ'],
            'trade_date': ['20240101', '20240102'],
            'open': [10.0, 11.0],
            'close': [10.5, 11.5]
        })
        self.pro_api.daily.return_value = mock_df
        
        result = self.fetcher.fetch_daily_data("000001.SZ", "20240101", "20240102")
        
        # 验证结果
        assert result is not None
        assert len(result) == 2
        
        # 验证API调用
        self.pro_api.daily.assert_called_once_with(
            ts_code="000001.SZ", start_date="20240101", end_date="20240102"
        )
        self.rate_limiter.assert_called_once()
    
    def test_fetch_daily_data_empty(self):
        """测试空数据返�?""
        self.pro_api.daily.return_value = pd.DataFrame()
        
        result = self.fetcher.fetch_daily_data("000001.SZ", "20240101", "20240102")
        
        assert result is None
    
    def test_fetch_daily_data_with_retry(self):
        """测试重试机制"""
        # 第一次调用失败，第二次成�?        mock_df = pd.DataFrame({'ts_code': ['000001.SZ'], 'trade_date': ['20240101']})
        self.pro_api.daily.side_effect = [
            Exception("频率限制错误"),
            mock_df
        ]
        
        result = self.fetcher.fetch_daily_data("000001.SZ", "20240101", "20240102")
        
        # 验证重试成功
        assert result is not None
        assert self.pro_api.daily.call_count == 2
        assert self.rate_limiter.call_count == 2
    
    def test_should_retry_rate_limit(self):
        """测试频率限制重试判断"""
        # 频率限制错误应该重试
        assert self.fetcher._should_retry(0, "频率限制错误")
        assert self.fetcher._should_retry(0, "rate limit exceeded")
        assert self.fetcher._should_retry(0, "too many requests")
        
        # 其他错误不重�?        assert not self.fetcher._should_retry(0, "network error")
        
        # 达到最大重试次数不重试
        assert not self.fetcher._should_retry(1, "频率限制错误")


class TestFallbackDataHandler:
    """回退数据处理器测�?""
    
    def setup_method(self):
        self.fetcher = Mock()
        self.handler = FallbackDataHandler(self.fetcher)
    
    def test_try_recent_data_found(self):
        """测试找到最近数�?""
        mock_df = pd.DataFrame({'ts_code': ['000001.SZ'], 'trade_date': ['20240101']})
        self.fetcher.fetch_daily_data.return_value = mock_df
        
        result = self.handler.try_recent_data("000001.SZ")
        
        assert result is True
        # 验证调用了最�?0天的数据
        call_args = self.fetcher.fetch_daily_data.call_args[0]
        assert call_args[0] == "000001.SZ"
        # 验证日期格式
        assert len(call_args[1]) == 8  # YYYYMMDD格式
        assert len(call_args[2]) == 8
    
    def test_try_recent_data_not_found(self):
        """测试未找到最近数�?""
        self.fetcher.fetch_daily_data.return_value = None
        
        result = self.handler.try_recent_data("000001.SZ")
        
        assert result is False


class TestDataProcessor:
    """数据处理器测�?""
    
    def setup_method(self):
        self.mapper = Mock()
        self.schema_validator = Mock()
        self.processor = DataProcessor(self.mapper, self.schema_validator)
    
    def test_process_data_success(self):
        """测试成功处理数据"""
        # 输入数据
        input_df = pd.DataFrame({
            'ts_code': ['000001.SZ', '000001.SZ'],
            'trade_date': ['20240102', '20240101'],  # 故意乱序
            'open': [10.0, 11.0]
        })
        
        # 映射后数�?        mapped_df = pd.DataFrame({
            'symbol': ['000001', '000001'],
            'date': ['20240102', '20240101'],
            'open': [10.0, 11.0]
        })
        self.mapper.map_general_fields.return_value = mapped_df
        self.schema_validator.validate_standard_schema.return_value = True
        
        result = self.processor.process_data(input_df, "000001.SZ")
        
        # 验证结果
        assert result is not None
        assert len(result) == 2
        # 验证日期排序（应该是升序�?        assert result.iloc[0]['date'] == '20240101'
        assert result.iloc[1]['date'] == '20240102'
        
        # 验证调用
        self.mapper.map_general_fields.assert_called_once_with(input_df, "tushare")
        # 注意：这里传入的是排序后的DataFrame，所以需要用ANY匹配
        self.schema_validator.validate_standard_schema.assert_called_once()
    
    def test_process_data_empty(self):
        """测试空数据处�?""
        result = self.processor.process_data(pd.DataFrame(), "000001.SZ")
        assert result is None
    
    def test_process_data_schema_fail(self):
        """测试Schema验证失败"""
        input_df = pd.DataFrame({'ts_code': ['000001.SZ']})
        self.mapper.map_general_fields.return_value = input_df
        self.schema_validator.validate_standard_schema.return_value = False
        
        result = self.processor.process_data(input_df, "000001.SZ")
        
        # 应该返回空DataFrame
        assert result is not None
        assert result.empty


class TestLoadStockDailyImpl:
    """load_stock_daily_impl集成测试"""
    
    def setup_method(self):
        """测试前置设置"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.mapper = Mock()
        self.schema_validator = Mock()
        self.symbol_converter = Mock()
        
        # 设置默认返回�?        self.symbol_converter.return_value = "000001.SZ"
        self.schema_validator.validate_standard_schema.return_value = True
    
    def test_load_stock_daily_impl_success(self):
        """测试成功加载数据"""
        # 模拟API返回数据
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ', '000001.SZ'],
            'trade_date': ['20240101', '20240102'],
            'open': [10.0, 11.0],
            'close': [10.5, 11.5]
        })
        self.pro_api.daily.return_value = mock_df
        
        # 模拟映射后数�?        mapped_df = pd.DataFrame({
            'symbol': ['000001', '000001'],
            'date': ['20240101', '20240102'],
            'open': [10.0, 11.0],
            'close': [10.5, 11.5]
        })
        self.mapper.map_general_fields.return_value = mapped_df
        
        result = load_stock_daily_impl(
            symbol="000001",
            start_date="2024-01-01",
            end_date="2024-01-02",
            adjust="qfq",
            pro_api=self.pro_api,
            rate_limiter=self.rate_limiter,
            mapper=self.mapper,
            schema_validator=self.schema_validator,
            symbol_converter=self.symbol_converter,
            rate_limit_retry_count=3
        )
        
        # 验证结果
        assert result is not None
        assert len(result) == 2
        
        # 验证调用
        self.symbol_converter.assert_called_once_with("000001")
        self.pro_api.daily.assert_called_once_with(
            ts_code="000001.SZ", start_date="20240101", end_date="20240102"
        )
    
    def test_load_stock_daily_impl_empty_data(self):
        """测试空数据处�?""
        # 第一次调用返回空数据
        self.pro_api.daily.side_effect = [
            pd.DataFrame(),  # 原始请求返回�?            pd.DataFrame()   # 最�?0天也返回�?        ]
        
        result = load_stock_daily_impl(
            symbol="000001",
            start_date="20240101",
            end_date="20240102",
            adjust="qfq",
            pro_api=self.pro_api,
            rate_limiter=self.rate_limiter,
            mapper=self.mapper,
            schema_validator=self.schema_validator,
            symbol_converter=self.symbol_converter,
            rate_limit_retry_count=3
        )
        
        # 应该返回None
        assert result is None
        
        # 验证调用了两次API（原始请�?+ 最�?0天检查）
        assert self.pro_api.daily.call_count == 2
    
    def test_load_stock_daily_impl_date_format(self):
        """测试日期格式处理"""
        mock_df = pd.DataFrame({'ts_code': ['000001.SZ'], 'trade_date': ['20240101']})
        self.pro_api.daily.return_value = mock_df
        self.mapper.map_general_fields.return_value = mock_df
        
        # 测试带连字符的日期格�?        load_stock_daily_impl(
            symbol="000001",
            start_date="2024-01-01",  # 带连字符
            end_date="2024-01-02",    # 带连字符
            adjust="qfq",
            pro_api=self.pro_api,
            rate_limiter=self.rate_limiter,
            mapper=self.mapper,
            schema_validator=self.schema_validator,
            symbol_converter=self.symbol_converter,
            rate_limit_retry_count=3
        )
        
        # 验证API调用时日期格式已转换
        self.pro_api.daily.assert_called_once_with(
            ts_code="000001.SZ", start_date="20240101", end_date="20240102"
        )


class TestTushareLoaderIntegration:
    """TushareLoader集成测试"""
    
    @patch('trad_data.sources.tushare.tushare_loader_stock.load_stock_daily_impl')
    def test_tushare_loader_load_stock_daily(self, mock_impl):
        """测试TushareLoader.load_stock_daily集成"""
        from trad_data.sources.tushare.tushare_config import TushareConfig
        
        # 模拟子模块返�?        mock_df = pd.DataFrame({'symbol': ['000001'], 'date': ['20240101']})
        mock_impl.return_value = mock_df
        
        # 创建配置和模拟的loader组件
        config = TushareConfig()
        
        # 创建一个简化的loader类用于测�?        class MockTushareLoader:
            def __init__(self, config):
                self.config = config
                self.pro = Mock()
                self.mapper = Mock()
                self.rate_limit_retry_count = 3
            
            def _wait_rate_limit(self):
                pass
            
            def _to_ts_symbol(self, symbol):
                return f"{symbol}.SZ"
            
            def load_stock_daily(self, symbol: str, start_date: str, end_date: str, adjust: str = "qfq", **kwargs):
                """主脚本模式：调用子模块实�?""
                from trad_data.data_interface import StandardDataFormat
                from trad_data.sources.tushare.tushare_loader_stock import load_stock_daily_impl
                
                return load_stock_daily_impl(
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    adjust=adjust,
                    pro_api=self.pro,
                    rate_limiter=self._wait_rate_limit,
                    mapper=self.mapper,
                    schema_validator=StandardDataFormat,
                    symbol_converter=self._to_ts_symbol,
                    rate_limit_retry_count=self.rate_limit_retry_count,
                    **kwargs
                )
        
        loader = MockTushareLoader(config)
        
        # 调用方法
        result = loader.load_stock_daily("000001", "20240101", "20240102")
        
        # 验证结果
        assert result is not None
        assert len(result) == 1
        
        # 验证子模块调�?        mock_impl.assert_called_once()
        call_kwargs = mock_impl.call_args[1]
        assert call_kwargs['symbol'] == "000001"
        assert call_kwargs['start_date'] == "20240101"
        assert call_kwargs['end_date'] == "20240102"
        assert call_kwargs['adjust'] == "qfq"
        assert call_kwargs['pro_api'] == loader.pro
        assert call_kwargs['mapper'] == loader.mapper


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

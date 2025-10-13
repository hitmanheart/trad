"""
资金数据处理器单元测�?测试重构后的get_fund_data函数及其处理�?"""
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from trad_data.sources.tushare.fund_data_processors import (
    BlockTradeDataProcessor,
    FundDataProcessorFactory,
    HSGTFlowDataProcessor,
    MarginDataProcessor,
    MoneyFlowDataProcessor,
    RateLimiter,
)


class TestBaseFundDataProcessor:
    """基础处理器测�?""
    
    def test_rate_limiter(self):
        """测试频率限制�?""
        wait_method = Mock()
        rate_limiter = RateLimiter(wait_method)
        
        rate_limiter.wait()
        wait_method.assert_called_once()


class TestMarginDataProcessor:
    """融资融券数据处理器测�?""
    
    def setup_method(self):
        """测试前置设置"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = MarginDataProcessor(self.pro_api, self.rate_limiter, max_attempts=2)
    
    def test_get_config(self):
        """测试配置获取"""
        config = self.processor.get_config()
        
        assert config.data_type == "融资融券"
        assert config.api_method == "margin"
        assert "trade_date" in config.column_mapping
        assert "date" in config.default_columns
    
    def test_process_success(self):
        """测试成功处理数据"""
        # 模拟API返回数据
        mock_df = pd.DataFrame({
            'trade_date': ['20240101', '20240102'],
            'ts_code': ['000001.SZ', '000002.SZ'],
            'rzye': [1000.0, 2000.0],
            'rqye': [100.0, 200.0],
            'rzmre': [50.0, 60.0],
            'rqmcl': [10.0, 20.0]
        })
        self.pro_api.margin.return_value = mock_df
        
        result = self.processor.process("20240101", "20240102")
        
        # 验证结果
        assert not result.empty
        assert len(result) == 2
        assert 'date' in result.columns
        assert 'symbol' in result.columns
        assert 'margin_balance' in result.columns
        
        # 验证API调用
        self.pro_api.margin.assert_called_once_with(start_date="20240101", end_date="20240102")
        self.rate_limiter.wait.assert_called_once()
    
    def test_process_empty_data(self):
        """测试空数据处�?""
        self.pro_api.margin.return_value = pd.DataFrame()
        
        result = self.processor.process("20240101", "20240102")
        
        # 验证返回空DataFrame但包含必要列
        assert result.empty
        assert 'date' in result.columns
        assert 'margin_balance' in result.columns
    
    def test_process_with_error_retry(self):
        """测试错误重试机制"""
        # 第一次调用失败，第二次成�?        self.pro_api.margin.side_effect = [
            Exception("频率限制错误"),
            pd.DataFrame({'trade_date': ['20240101'], 'ts_code': ['000001.SZ'], 'rzye': [1000.0], 'rqye': [100.0], 'rzmre': [50.0], 'rqmcl': [10.0]})
        ]
        
        result = self.processor.process("20240101", "20240102")
        
        # 验证重试成功
        assert not result.empty
        assert self.pro_api.margin.call_count == 2
        assert self.rate_limiter.wait.call_count == 2


class TestBlockTradeDataProcessor:
    """大宗交易数据处理器测�?""
    
    def setup_method(self):
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = BlockTradeDataProcessor(self.pro_api, self.rate_limiter)
    
    def test_get_config(self):
        """测试配置获取"""
        config = self.processor.get_config()
        
        assert config.data_type == "大宗交易"
        assert config.api_method == "block_trade"
        assert "price" in config.column_mapping
        assert "block_price" in config.column_mapping["price"]


class TestMoneyFlowDataProcessor:
    """资金流向数据处理器测�?""
    
    def setup_method(self):
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = MoneyFlowDataProcessor(self.pro_api, self.rate_limiter)
    
    def test_get_config(self):
        """测试配置获取"""
        config = self.processor.get_config()
        
        assert config.data_type == "资金流向"
        assert config.api_method == "moneyflow"
        assert len(config.default_columns) == 10  # 包含所有资金流向字�?

class TestHSGTFlowDataProcessor:
    """沪深港通资金流向数据处理器测试"""
    
    def setup_method(self):
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = HSGTFlowDataProcessor(self.pro_api, self.rate_limiter)
    
    def test_get_config(self):
        """测试配置获取"""
        config = self.processor.get_config()
        
        assert config.data_type == "沪深港通资金流�?
        assert config.api_method == "hsgt_top10"
        assert "net_amount" in config.column_mapping


class TestFundDataProcessorFactory:
    """资金数据处理器工厂测�?""
    
    def test_create_processor_success(self):
        """测试成功创建处理�?""
        pro_api = Mock()
        rate_limiter = Mock()
        
        processor = FundDataProcessorFactory.create_processor(
            "margin", pro_api, rate_limiter
        )
        
        assert isinstance(processor, MarginDataProcessor)
        assert processor.pro_api == pro_api
        assert processor.rate_limiter == rate_limiter
    
    def test_create_processor_invalid_type(self):
        """测试创建无效类型处理�?""
        with pytest.raises(ValueError, match="不支持的数据类型"):
            FundDataProcessorFactory.create_processor(
                "invalid_type", Mock(), Mock()
            )
    
    def test_get_supported_types(self):
        """测试获取支持的数据类�?""
        types = FundDataProcessorFactory.get_supported_types()
        
        assert "margin" in types
        assert "block_trade" in types
        assert "moneyflow" in types
        assert "hsgt_flow" in types
        assert len(types) == 4


class TestTushareLoaderIntegration:
    """TushareLoader集成测试"""
    
    @patch('trad_data.sources.tushare.tushare_loader.FundDataProcessorFactory')
    @patch('trad_data.sources.tushare.tushare_loader.RateLimiter')
    def test_get_fund_data_integration(self, mock_rate_limiter_class, mock_factory):
        """测试get_fund_data集成"""
        from trad_data.sources.tushare.tushare_config import TushareConfig
        from trad_data.sources.tushare.tushare_loader import TushareLoader
        
        # 创建TushareLoader实例
        config = TushareConfig()
        loader = TushareLoader(config)
        
        # 模拟工厂和处理器
        mock_processor = Mock()
        mock_processor.process.return_value = pd.DataFrame({'date': ['20240101'], 'symbol': ['000001.SZ']})
        mock_factory.create_processor.return_value = mock_processor
        mock_factory.get_supported_types.return_value = ['margin', 'block_trade']
        
        mock_rate_limiter = Mock()
        mock_rate_limiter_class.return_value = mock_rate_limiter
        
        # 调用方法
        result = loader.get_fund_data("20240101", "20240102", ["margin"])
        
        # 验证结果
        assert "margin" in result
        assert not result["margin"].empty
        
        # 验证调用
        mock_factory.create_processor.assert_called_once_with(
            "margin", loader.pro, mock_rate_limiter, loader.rate_limit_retry_count
        )
        mock_processor.process.assert_called_once_with("20240101", "20240102")
    
    @patch('trad_data.sources.tushare.tushare_loader.FundDataProcessorFactory')
    def test_get_fund_data_invalid_types(self, mock_factory):
        """测试无效数据类型处理"""
        from trad_data.sources.tushare.tushare_config import TushareConfig
        from trad_data.sources.tushare.tushare_loader import TushareLoader
        
        config = TushareConfig()
        loader = TushareLoader(config)
        
        mock_factory.get_supported_types.return_value = ['margin', 'block_trade']
        
        # 测试包含无效类型的情�?        _result = loader.get_fund_data("20240101", "20240102", ["margin", "invalid_type"])
        
        # 应该只处理有效类�?        mock_factory.create_processor.assert_called_once()
        args = mock_factory.create_processor.call_args[0]
        assert args[0] == "margin"  # 只处理有效的margin类型
    
    @patch('trad_data.sources.tushare.tushare_loader.FundDataProcessorFactory')
    def test_get_fund_data_no_valid_types(self, mock_factory):
        """测试没有有效数据类型的情�?""
        from trad_data.sources.tushare.tushare_config import TushareConfig
        from trad_data.sources.tushare.tushare_loader import TushareLoader
        
        config = TushareConfig()
        loader = TushareLoader(config)
        
        mock_factory.get_supported_types.return_value = ['margin', 'block_trade']
        
        # 测试全部为无效类型的情况
        result = loader.get_fund_data("20240101", "20240102", ["invalid1", "invalid2"])
        
        # 应该返回空字�?        assert result == {}
        mock_factory.create_processor.assert_not_called()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

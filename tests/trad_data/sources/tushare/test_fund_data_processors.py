#!/usr/bin/env python3
"""
Fund data processor unit tests
Test refactored get_fund_data function and its processors
"""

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
    """Base processor test class"""

    def test_rate_limiter(self):
        """Test rate limiter functionality"""
        wait_method = Mock()
        rate_limiter = RateLimiter(wait_method)

        rate_limiter.wait()
        wait_method.assert_called_once()


class TestMarginDataProcessor:
    """Margin trading data processor test class"""

    def setup_method(self):
        """Test setup"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = MarginDataProcessor(self.pro_api, self.rate_limiter, max_attempts=2)

    def test_get_config(self):
        """Test configuration retrieval"""
        config = self.processor.get_config()

        assert config.data_type == "融资融券"
        assert config.api_method == "margin"
        assert "trade_date" in config.column_mapping
        assert "date" in config.default_columns

    def test_process_success(self):
        """Test successful data processing"""
        # Mock API return data
        mock_df = pd.DataFrame(
            {
                "trade_date": ["20240101", "20240102"],
                "ts_code": ["000001.SZ", "000002.SZ"],
                "rzye": [1000.0, 2000.0],
                "rqye": [100.0, 200.0],
                "rzmre": [50.0, 60.0],
                "rqmcl": [10.0, 20.0],
            }
        )
        self.pro_api.margin.return_value = mock_df

        result = self.processor.process("20240101", "20240102")

        # Verify results
        assert not result.empty
        assert len(result) == 2
        assert "date" in result.columns
        assert "symbol" in result.columns
        assert "margin_balance" in result.columns

        # Verify API calls
        self.pro_api.margin.assert_called_once_with(start_date="20240101", end_date="20240102")
        self.rate_limiter.wait.assert_called_once()

    def test_process_empty_data(self):
        """Test empty data processing"""
        self.pro_api.margin.return_value = pd.DataFrame()

        result = self.processor.process("20240101", "20240102")

        # Verify returns empty DataFrame with necessary columns
        assert result.empty
        assert "date" in result.columns
        assert "margin_balance" in result.columns

    def test_process_with_error_retry(self):
        """Test error retry mechanism"""
        # First call fails, second call succeeds
        self.pro_api.margin.side_effect = [
            Exception("Rate limit error"),
            pd.DataFrame(
                {
                    "trade_date": ["20240101"],
                    "ts_code": ["000001.SZ"],
                    "rzye": [1000.0],
                    "rqye": [100.0],
                    "rzmre": [50.0],
                    "rqmcl": [10.0],
                }
            ),
        ]

        result = self.processor.process("20240101", "20240102")

        # Verify retry success
        assert not result.empty
        assert self.pro_api.margin.call_count == 2
        assert self.rate_limiter.wait.call_count == 2


class TestBlockTradeDataProcessor:
    """Block trade data processor test class"""

    def setup_method(self):
        """Test setup"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = BlockTradeDataProcessor(self.pro_api, self.rate_limiter)

    def test_get_config(self):
        """Test configuration retrieval"""
        config = self.processor.get_config()

        assert config.data_type == "大宗交易"
        assert config.api_method == "block_trade"
        assert "price" in config.column_mapping
        assert "block_price" in config.column_mapping["price"]


class TestMoneyFlowDataProcessor:
    """Money flow data processor test class"""

    def setup_method(self):
        """Test setup"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = MoneyFlowDataProcessor(self.pro_api, self.rate_limiter)

    def test_get_config(self):
        """Test configuration retrieval"""
        config = self.processor.get_config()

        assert config.data_type == "资金流向"
        assert config.api_method == "moneyflow"
        assert len(config.default_columns) == 10  # Contains all money flow fields


class TestHSGTFlowDataProcessor:
    """HSGT flow data processor test class"""

    def setup_method(self):
        """Test setup"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.processor = HSGTFlowDataProcessor(self.pro_api, self.rate_limiter)

    def test_get_config(self):
        """Test configuration retrieval"""
        config = self.processor.get_config()

        assert config.data_type == "沪深港通资金流向"
        assert config.api_method == "hsgt_top10"
        assert "net_amount" in config.column_mapping


class TestFundDataProcessorFactory:
    """Fund data processor factory test class"""

    def test_create_processor_success(self):
        """Test successful processor creation"""
        pro_api = Mock()
        rate_limiter = Mock()

        processor = FundDataProcessorFactory.create_processor("margin", pro_api, rate_limiter)

        assert isinstance(processor, MarginDataProcessor)
        assert processor.pro_api == pro_api
        assert processor.rate_limiter == rate_limiter

    def test_create_processor_invalid_type(self):
        """Test invalid type processor creation"""
        with pytest.raises(ValueError, match="Unsupported data type"):
            FundDataProcessorFactory.create_processor("invalid_type", Mock(), Mock())

    def test_get_supported_types(self):
        """Test supported data types retrieval"""
        types = FundDataProcessorFactory.get_supported_types()

        required = {"margin", "block_trade", "moneyflow", "hsgt_flow"}
        assert required.issubset(set(types))
        assert len(types) == len(set(types))  # 无重复键


class TestTushareLoaderIntegration:
    """TushareLoader integration test class"""

    @patch("trad_data.sources.tushare.tushare_loader_heavy_mixin.FundDataProcessorFactory")
    @patch("trad_data.sources.tushare.tushare_loader_heavy_mixin.RateLimiter")
    def test_get_fund_data_integration(self, mock_rate_limiter_class, mock_factory):
        """Test get_fund_data integration"""
        from trad_data.sources.tushare.tushare_config import TushareConfig
        from trad_data.sources.tushare.tushare_loader import TushareLoader

        # Create TushareLoader instance
        config = TushareConfig()
        loader = TushareLoader(config)

        # Mock factory and processor
        mock_processor = Mock()
        mock_factory.create_processor.return_value = mock_processor
        mock_factory.get_supported_types.return_value = ["margin"]
        mock_rate_limiter = Mock()
        mock_rate_limiter_class.return_value = mock_rate_limiter

        # Mock processor return data
        mock_df = pd.DataFrame(
            {
                "date": ["2024-01-01", "2024-01-02"],
                "symbol": ["000001.SZ", "000002.SZ"],
                "margin_balance": [1000.0, 2000.0],
            }
        )
        mock_processor.process.return_value = mock_df

        # Execute test
        result = loader.get_fund_data(
            start_date="20240101",
            end_date="20240102",
            data_types=["margin"],
        )

        # Verify results
        assert isinstance(result, dict)
        assert "margin" in result
        margin_df = result["margin"]
        assert not margin_df.empty
        assert len(margin_df) == 2
        assert "date" in margin_df.columns
        assert "symbol" in margin_df.columns
        assert "margin_balance" in margin_df.columns

        # Verify factory and processor calls
        mock_factory.create_processor.assert_called_once_with(
            "margin",
            loader.pro_api,
            mock_rate_limiter,
            loader.rate_limit_retry_count,
        )
        mock_processor.process.assert_called_once_with("20240101", "20240102")

    @patch("trad_data.sources.tushare.tushare_loader_heavy_mixin.FundDataProcessorFactory")
    @patch("trad_data.sources.tushare.tushare_loader_heavy_mixin.RateLimiter")
    def test_get_fund_data_error_handling(self, mock_rate_limiter_class, mock_factory):
        """Test get_fund_data error handling"""
        from trad_data.sources.tushare.tushare_config import TushareConfig
        from trad_data.sources.tushare.tushare_loader import TushareLoader

        # Create TushareLoader instance
        config = TushareConfig()
        loader = TushareLoader(config)

        # Mock factory to raise exception
        mock_factory.create_processor.side_effect = ValueError("Unsupported data type")
        mock_factory.get_supported_types.return_value = ["margin"]

        # Execute test with error
        result = loader.get_fund_data(
            start_date="20240101",
            end_date="20240102",
            data_types=["invalid_type"],
        )

        # Verify error handling
        assert result == {}

    def test_processor_configuration_consistency(self):
        """Test processor configuration consistency"""
        pro_api = Mock()
        rate_limiter = Mock()

        # Test all processor types
        processor_types = ["margin", "block_trade", "moneyflow", "hsgt_flow"]

        for processor_type in processor_types:
            processor = FundDataProcessorFactory.create_processor(
                processor_type, pro_api, rate_limiter
            )

            config = processor.get_config()

            # Verify configuration consistency
            assert config.data_type is not None
            assert config.api_method is not None
            assert config.column_mapping is not None
            assert config.default_columns is not None

    def test_data_validation_in_processors(self):
        """Test data validation in processors"""
        pro_api = Mock()
        rate_limiter = Mock()

        # Test margin processor with invalid date format
        processor = MarginDataProcessor(pro_api, rate_limiter)

        # Test with invalid date format
        result = processor.process("invalid_date", "20240102")

        # Should handle invalid dates gracefully
        assert result.empty
        assert "date" in result.columns

    def test_edge_cases_in_data_processing(self):
        """Test edge cases in data processing"""
        pro_api = Mock()
        rate_limiter = Mock()
        processor = MarginDataProcessor(pro_api, rate_limiter)

        # Test with same start and end date
        mock_df = pd.DataFrame(
            {
                "trade_date": ["20240101"],
                "ts_code": ["000001.SZ"],
                "rzye": [1000.0],
                "rqye": [100.0],
                "rzmre": [50.0],
                "rqmcl": [10.0],
            }
        )
        pro_api.margin.return_value = mock_df

        result = processor.process("20240101", "20240101")

        # Should handle single date correctly
        assert not result.empty
        assert len(result) == 1

    def test_performance_with_large_datasets(self):
        """Test performance with large datasets"""
        pro_api = Mock()
        rate_limiter = Mock()
        processor = MarginDataProcessor(pro_api, rate_limiter)

        # Create large dataset
        large_data = []
        for i in range(1000):
            large_data.append(
                {
                    "trade_date": f"2024{str(i + 1).zfill(2)}01",
                    "ts_code": f"{str(i + 1).zfill(6)}.SZ",
                    "rzye": 1000.0 + i,
                    "rqye": 100.0 + i,
                    "rzmre": 50.0 + i,
                    "rqmcl": 10.0 + i,
                }
            )

        mock_df = pd.DataFrame(large_data)
        pro_api.margin.return_value = mock_df

        result = processor.process("20240101", "20241231")

        # Should handle large datasets efficiently
        assert not result.empty
        assert len(result) == 1000


if __name__ == "__main__":
    pytest.main([__file__])

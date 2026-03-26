#!/usr/bin/env python3
"""
Tushare stock daily data loader submodule unit tests
Test load_stock_daily functionality after main script mode refactoring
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
    """Stock data fetcher tests"""

    def setup_method(self):
        """Test setup"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.fetcher = StockDataFetcher(self.pro_api, self.rate_limiter, max_attempts=2)

    def test_fetch_daily_data_success(self):
        """Test successful data fetching"""
        # Mock API return data
        mock_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000001.SZ"],
                "trade_date": ["20240101", "20240102"],
                "open": [10.0, 11.0],
                "close": [10.5, 11.5],
            }
        )
        self.pro_api.daily.return_value = mock_df

        result = self.fetcher.fetch_daily_data("000001.SZ", "20240101", "20240102")

        # Verify results
        assert result is not None
        assert len(result) == 2

        # Verify API calls
        self.pro_api.daily.assert_called_once_with(
            ts_code="000001.SZ", start_date="20240101", end_date="20240102"
        )
        self.rate_limiter.assert_called_once()

    def test_fetch_daily_data_empty(self):
        """Test empty data return"""
        self.pro_api.daily.return_value = pd.DataFrame()

        result = self.fetcher.fetch_daily_data("000001.SZ", "20240101", "20240102")

        assert result is None

    def test_fetch_daily_data_with_retry(self):
        """Test retry mechanism"""
        # First call fails, second call succeeds
        mock_df = pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": ["20240101"]})
        self.pro_api.daily.side_effect = [Exception("Rate limit error"), mock_df]

        result = self.fetcher.fetch_daily_data("000001.SZ", "20240101", "20240102")

        # Verify retry success
        assert result is not None
        assert self.pro_api.daily.call_count == 2
        assert self.rate_limiter.call_count == 2

    def test_should_retry_rate_limit(self):
        """Test rate limit retry judgment"""
        # Rate limit errors should retry
        assert self.fetcher._should_retry(0, "Rate limit error")
        assert self.fetcher._should_retry(0, "rate limit exceeded")
        assert self.fetcher._should_retry(0, "too many requests")

        # Timeout/connection errors should also retry
        assert self.fetcher._should_retry(0, "Read timed out. (read timeout=30)")
        assert self.fetcher._should_retry(0, "ConnectionError: connection reset by peer")

        # Other errors should not retry
        assert not self.fetcher._should_retry(0, "network error")

        # Should not retry when max attempts reached
        assert not self.fetcher._should_retry(1, "Rate limit error")


class TestFallbackDataHandler:
    """Fallback data handler tests"""

    def setup_method(self):
        self.fetcher = Mock()
        self.handler = FallbackDataHandler(self.fetcher)

    def test_try_recent_data_found(self):
        """Test finding recent data"""
        mock_df = pd.DataFrame({"ts_code": ["000001.SZ"], "trade_date": ["20240101"]})
        self.fetcher.fetch_daily_data.return_value = mock_df

        result = self.handler.try_recent_data("000001.SZ")

        assert result is True
        # Verify last 30 days data was called
        call_args = self.fetcher.fetch_daily_data.call_args[0]
        assert call_args[0] == "000001.SZ"
        # Verify date format
        assert len(call_args[1]) == 8  # YYYYMMDD format
        assert len(call_args[2]) == 8

    def test_try_recent_data_not_found(self):
        """Test not finding recent data"""
        self.fetcher.fetch_daily_data.return_value = None

        result = self.handler.try_recent_data("000001.SZ")

        assert result is False


class TestDataProcessor:
    """Data processor tests"""

    def setup_method(self):
        self.mapper = Mock()
        self.schema_validator = Mock()
        self.processor = DataProcessor(self.mapper, self.schema_validator)

    def test_process_data_success(self):
        """Test successful data processing"""
        # Input data
        input_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000001.SZ"],
                "trade_date": ["20240102", "20240101"],  # Intentionally out of order
                "open": [10.0, 11.0],
            }
        )

        # Mapped data
        mapped_df = pd.DataFrame(
            {"symbol": ["000001", "000001"], "date": ["20240102", "20240101"], "open": [10.0, 11.0]}
        )
        self.mapper.map_general_fields.return_value = mapped_df
        self.schema_validator.validate_standard_schema.return_value = True

        result = self.processor.process_data(input_df, "000001.SZ")

        # Verify results
        assert result is not None
        assert len(result) == 2
        # Verify date sorting (should be ascending)
        assert result.iloc[0]["date"] == "20240101"
        assert result.iloc[1]["date"] == "20240102"

        # Verify calls
        self.mapper.map_general_fields.assert_called_once_with(input_df, "tushare")
        # Note: Passed sorted DataFrame, so use ANY matching
        self.schema_validator.validate_standard_schema.assert_called_once()

    def test_process_data_empty(self):
        """Test empty data processing"""
        result = self.processor.process_data(pd.DataFrame(), "000001.SZ")
        assert result is None

    def test_process_data_schema_fail(self):
        """Test schema validation failure"""
        input_df = pd.DataFrame({"ts_code": ["000001.SZ"]})
        self.mapper.map_general_fields.return_value = input_df
        self.schema_validator.validate_standard_schema.return_value = False

        result = self.processor.process_data(input_df, "000001.SZ")

        # Should return empty DataFrame
        assert result is not None
        assert result.empty


class TestLoadStockDailyImpl:
    """load_stock_daily_impl integration tests"""

    def setup_method(self):
        """Test setup"""
        self.pro_api = Mock()
        self.rate_limiter = Mock()
        self.mapper = Mock()
        self.schema_validator = Mock()
        self.symbol_converter = Mock()

        # Set default return values
        self.symbol_converter.return_value = "000001.SZ"
        self.schema_validator.validate_standard_schema.return_value = True

    def test_load_stock_daily_impl_success(self):
        """Test successful data loading"""
        # Mock API return data
        mock_df = pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000001.SZ"],
                "trade_date": ["20240101", "20240102"],
                "open": [10.0, 11.0],
                "close": [10.5, 11.5],
            }
        )
        self.pro_api.daily.return_value = mock_df

        # Mock mapped data
        mapped_df = pd.DataFrame(
            {
                "symbol": ["000001", "000001"],
                "date": ["20240101", "20240102"],
                "open": [10.0, 11.0],
                "close": [10.5, 11.5],
            }
        )
        self.mapper.map_general_fields.return_value = mapped_df

        result = load_stock_daily_impl(
            self.pro_api,
            self.rate_limiter,
            self.mapper,
            self.schema_validator,
            self.symbol_converter,
            "000001",
            "20240101",
            "20240102",
        )

        # Verify results
        assert result is not None
        assert len(result) == 2
        assert result.iloc[0]["symbol"] == "000001"

        # Verify API call
        self.pro_api.daily.assert_called_once_with(
            ts_code="000001.SZ", start_date="20240101", end_date="20240102"
        )

    def test_load_stock_daily_impl_empty_data(self):
        """Test empty data loading"""
        self.pro_api.daily.return_value = pd.DataFrame()

        result = load_stock_daily_impl(
            self.pro_api,
            self.rate_limiter,
            self.mapper,
            self.schema_validator,
            self.symbol_converter,
            "000001",
            "20240101",
            "20240102",
        )

        # Should return empty DataFrame
        assert result is not None
        assert result.empty

    def test_load_stock_daily_impl_fallback_success(self):
        """Test fallback mechanism success"""
        # First call returns empty, fallback finds data
        self.pro_api.daily.return_value = pd.DataFrame()

        # Mock fallback data
        fallback_df = pd.DataFrame(
            {"ts_code": ["000001.SZ"], "trade_date": ["20240101"], "open": [10.0], "close": [10.5]}
        )

        # Mock mapped data
        mapped_df = pd.DataFrame(
            {"symbol": ["000001"], "date": ["20240101"], "open": [10.0], "close": [10.5]}
        )

        # Mock fallback handler to return True and set fallback data
        with patch(
            "trad_data.sources.tushare.tushare_loader_stock.FallbackDataHandler"
        ) as MockFallback:
            mock_handler = Mock()
            mock_handler.try_recent_data.return_value = True
            MockFallback.return_value = mock_handler

            # Mock the fetcher to return fallback data
            with patch(
                "trad_data.sources.tushare.tushare_loader_stock.StockDataFetcher"
            ) as MockFetcher:
                mock_fetcher = Mock()
                mock_fetcher.fetch_daily_data.return_value = fallback_df
                MockFetcher.return_value = mock_fetcher

                self.mapper.map_general_fields.return_value = mapped_df

                result = load_stock_daily_impl(
                    self.pro_api,
                    self.rate_limiter,
                    self.mapper,
                    self.schema_validator,
                    self.symbol_converter,
                    "000001",
                    "20240101",
                    "20240102",
                )

        # Should return fallback data
        assert result is not None
        assert len(result) == 1

    def test_load_stock_daily_impl_symbol_conversion_fail(self):
        """Test symbol conversion failure"""
        self.symbol_converter.return_value = None

        result = load_stock_daily_impl(
            self.pro_api,
            self.rate_limiter,
            self.mapper,
            self.schema_validator,
            self.symbol_converter,
            "INVALID",
            "20240101",
            "20240102",
        )

        # Should return empty DataFrame
        assert result is not None
        assert result.empty

    def test_load_stock_daily_impl_schema_validation_fail(self):
        """Test schema validation failure"""
        mock_df = pd.DataFrame(
            {"ts_code": ["000001.SZ"], "trade_date": ["20240101"], "open": [10.0], "close": [10.5]}
        )
        self.pro_api.daily.return_value = mock_df

        # Mock mapped data
        mapped_df = pd.DataFrame(
            {"symbol": ["000001"], "date": ["20240101"], "open": [10.0], "close": [10.5]}
        )
        self.mapper.map_general_fields.return_value = mapped_df

        # Schema validation fails
        self.schema_validator.validate_standard_schema.return_value = False

        result = load_stock_daily_impl(
            self.pro_api,
            self.rate_limiter,
            self.mapper,
            self.schema_validator,
            self.symbol_converter,
            "000001",
            "20240101",
            "20240102",
        )

        # Should return empty DataFrame
        assert result is not None
        assert result.empty


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

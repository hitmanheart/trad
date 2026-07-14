#!/usr/bin/env python3
"""
End-to-End Integration Tests - Complete Business Process Validation
Test complete chain from data acquisition to strategy execution
"""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from indicators.manager import IndicatorManager
from strategies.base_trader import BaseTrader
from zinfra.persistence import DataLoaderImpl

from ..fixtures.test_fixtures import MockDataService, TestDataValidator


class TestEndToEndWorkflow:
    """End-to-end business process integration tests"""

    @pytest.fixture
    def mock_data_source(self):
        """Mock data source"""
        # Create mock data service
        mock_data_service = MockDataService()
        test_data = pd.DataFrame(
            {
                "open": [100, 101, 102],
                "high": [102, 103, 104],
                "low": [99, 100, 101],
                "close": [101, 102, 103],
                "volume": [1000, 1100, 1200],
            }
        )
        # Keep symbol consistent with the symbols used by the integration tests below.
        mock_data_service.save_market_data("000001.SZ", test_data.to_dict("records"))
        return mock_data_service

    @pytest.fixture
    def data_loader(self, mock_data_source):
        """Data loader"""
        loader = DataLoaderImpl()
        loader._data_source = mock_data_source
        return loader

    @pytest.fixture
    def indicator_manager(self):
        """Technical indicator manager"""
        return IndicatorManager()

    @pytest.fixture
    def mock_trader(self):
        """Mock trading strategy"""
        trader = Mock(spec=BaseTrader)
        trader.generate_signals.return_value = {
            "000001.SZ": 0.3,
            "000002.SZ": -0.2,
            "600000.SH": 0.1,
        }
        return trader

    def test_indicator_calculation_workflow(self, indicator_manager):
        """Test indicator calculation on the canonical DataFrame input."""
        # Create test data
        test_data = pd.DataFrame(
            {
                "open": [100, 101, 102],
                "high": [102, 103, 104],
                "low": [99, 100, 101],
                "close": [101, 102, 103],
                "volume": [1000, 1100, 1200],
            }
        )

        indicators = indicator_manager.calculate_indicators(
            test_data, indicators=["sma_20", "rsi_14", "macd", "bb_20"]
        )

        assert "sma_20" in indicators
        assert "rsi_14" in indicators
        assert "macd" in indicators
        assert "bb_20" in indicators

        for indicator_name, values in indicators.items():
            assert isinstance(values, pd.Series)
            assert len(values) > 0
            if indicator_name == "rsi_14":
                valid_rsi = values.dropna()
                assert all(0 <= val <= 100 for val in valid_rsi)

    def test_strategy_execution_workflow(self, data_loader, mock_trader):
        """Test strategy execution workflow"""
        # 1. Prepare market data
        symbols = ["000001.SZ", "000002.SZ", "600000.SH"]
        market_data = {}

        for symbol in symbols:
            data = data_loader.load_stock_data(
                symbol=symbol,
                start_date=datetime.now() - timedelta(days=10),
                end_date=datetime.now(),
            )
            market_data[symbol] = data

        # 2. Strategy signal generation
        with patch.object(mock_trader, "prepare_data") as mock_prepare:
            mock_prepare.return_value = market_data

            signals = mock_trader.generate_signals(market_data)

            # Verify signal generation
            assert isinstance(signals, dict)
            assert len(signals) == len(symbols)

            # Verify signal range
            for symbol, signal in signals.items():
                assert -1 <= signal <= 1
                assert symbol in symbols

        # 3. Risk control verification
        risk_adjusted_signals = {}
        risk_threshold = 0.5

        for symbol, signal in signals.items():
            # Simple risk control logic
            if abs(signal) > risk_threshold:
                adjusted_signal = signal * 0.5  # Reduce position
            else:
                adjusted_signal = signal
            risk_adjusted_signals[symbol] = adjusted_signal

        # Verify risk-adjusted signals
        for symbol, signal in risk_adjusted_signals.items():
            assert abs(signal) <= abs(signals[symbol])

    def test_data_quality_and_validation(self, data_loader):
        """Test data quality and validation flow"""
        validator = TestDataValidator()

        # Get test data
        test_data = data_loader.load_stock_data(
            symbol="000001.SZ",
            start_date=datetime.now() - timedelta(days=20),
            end_date=datetime.now(),
        )

        # Data quality validation
        validation_result = validator.validate_test_data(test_data)
        assert validation_result is True

        # Data completeness check
        required_columns = ["open", "high", "low", "close", "volume"]
        for col in required_columns:
            assert col in test_data.columns
            assert not test_data[col].isna().all()

        # Data logic check
        for _idx, row in test_data.iterrows():
            # Highest price should >= open price, close price
            assert row["high"] >= row["open"]
            assert row["high"] >= row["close"]
            # Lowest price should <= open price, close price
            assert row["low"] <= row["open"]
            assert row["low"] <= row["close"]
            # Volume should be non-negative
            assert row["volume"] >= 0

    def test_data_loader_error_handling_and_recovery(self, data_loader):
        """Test error handling and recovery mechanism"""
        # 1. Test data source exception handling
        with patch.object(
            data_loader, "_fetch_from_source", side_effect=Exception("Network timeout")
        ):
            # Should have graceful error handling
            result = data_loader.load_stock_data(
                symbol="INVALID.SZ",
                start_date=datetime.now() - timedelta(days=5),
                end_date=datetime.now(),
            )
            # Depending on implementation, may return empty DataFrame or None
            assert result is None or len(result) == 0

    def test_performance_and_scalability(self, data_loader, indicator_manager):
        """Test performance and scalability"""
        import time

        # Test batch data processing performance
        symbols = [f"00000{i}.SZ" for i in range(1, 6)]  # 5 stocks
        start_time = time.time()

        # Batch data acquisition
        all_data = {}
        for symbol in symbols:
            data = data_loader.load_stock_data(
                symbol=symbol,
                start_date=datetime.now() - timedelta(days=30),
                end_date=datetime.now(),
            )
            all_data[symbol] = data

        data_load_time = time.time() - start_time

        # Batch indicator calculation
        start_time = time.time()

        for _symbol, data in all_data.items():
            indicators = indicator_manager.calculate_indicators(
                data, indicators=["sma_5", "sma_20", "rsi_14"]
            )
            assert len(indicators) == 3

        indicator_calc_time = time.time() - start_time

        # Performance assertions (adjust thresholds based on actual situation)
        assert data_load_time < 10.0  # Data loading should complete within 10 seconds
        assert indicator_calc_time < 5.0  # Indicator calculation should complete within 5 seconds

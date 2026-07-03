"""IIndicatorCalculator interface tests

Test technical indicator calculation interface definition and contract validation.
"""

from abc import ABC
from collections.abc import Callable, Mapping
from typing import TypeAlias

import numpy as np
import pandas as pd
import pytest

from zcore.kernel.interfaces.indicator_calculator import IIndicatorCalculator

IndicatorFrame: TypeAlias = pd.DataFrame
IndicatorParams: TypeAlias = dict[str, int | float | str]
IndicatorConfig: TypeAlias = dict[str, IndicatorParams]
IndicatorInfo: TypeAlias = dict[str, str | IndicatorParams | Callable[..., IndicatorFrame]]


def _int_param(params: Mapping[str, int | float | str], name: str, default: int) -> int:
    value = params.get(name, default)
    if not isinstance(value, int):
        raise TypeError(f"{name} must be int")
    return value


class TestIIndicatorCalculatorInterface:
    """Test IIndicatorCalculator interface definition"""

    def test_interface_is_abstract(self) -> None:
        """Test interface is abstract class"""
        assert issubclass(IIndicatorCalculator, ABC)

        # Verify the interface remains abstract without instantiating it.
        assert IIndicatorCalculator.__abstractmethods__

    def test_interface_has_required_methods(self) -> None:
        """Test interface contains required abstract methods"""
        required_methods = [
            "calculate_indicator",
            "calculate_indicators",
            "get_available_indicators",
            "get_indicator_info",
            "register_indicator",
            "validate_indicator_params",
            "clear_cache",
            "get_cache_stats",
        ]

        for method_name in required_methods:
            assert hasattr(IIndicatorCalculator, method_name)
            method = getattr(IIndicatorCalculator, method_name)
            assert getattr(method, "__isabstractmethod__", False), (
                f"{method_name} should be abstract"
            )


class MockIndicatorCalculator(IIndicatorCalculator):
    """Mock implementation of IIndicatorCalculator for testing"""

    def __init__(self) -> None:
        self._indicators: dict[str, IndicatorInfo] = {
            "SMA": {"description": "Simple Moving Average", "default_params": {"period": 20}},
            "EMA": {"description": "Exponential Moving Average", "default_params": {"period": 12}},
            "RSI": {"description": "Relative Strength Index", "default_params": {"period": 14}},
            "MACD": {
                "description": "MACD",
                "default_params": {"fast": 12, "slow": 26, "signal": 9},
            },
        }
        self._custom_indicators: dict[str, IndicatorInfo] = {}
        self._cache: dict[str, IndicatorFrame] = {}
        self._cache_stats: dict[str, int] = {"hits": 0, "misses": 0, "size": 0}

    def calculate_indicator(
        self,
        data: IndicatorFrame,
        indicator_name: str,
        **params: int | float | str,
    ) -> IndicatorFrame:
        # Mock calculate single indicator

        if indicator_name not in self._indicators and indicator_name not in self._custom_indicators:
            raise ValueError(f"Unknown indicator: {indicator_name}")

        # Simplified indicator calculation logic
        result = data.copy()

        if indicator_name == "SMA":
            period = _int_param(params, "period", 20)
            result[f"SMA_{period}"] = data["close"].rolling(window=period).mean()
        elif indicator_name == "EMA":
            period = _int_param(params, "period", 12)
            result[f"EMA_{period}"] = data["close"].ewm(span=period).mean()
        elif indicator_name == "RSI":
            period = _int_param(params, "period", 14)
            delta = data["close"].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
            rs = gain / loss
            result[f"RSI_{period}"] = 100 - (100 / (1 + rs))
        elif indicator_name == "MACD":
            fast = _int_param(params, "fast", 12)
            slow = _int_param(params, "slow", 26)
            signal = _int_param(params, "signal", 9)
            ema_fast = data["close"].ewm(span=fast).mean()
            ema_slow = data["close"].ewm(span=slow).mean()
            macd_line = ema_fast - ema_slow
            signal_line = macd_line.ewm(span=signal).mean()
            result["MACD"] = macd_line
            result["MACD_Signal"] = signal_line
            result["MACD_Histogram"] = macd_line - signal_line
        elif indicator_name in self._custom_indicators:
            # Handle custom indicators
            custom_func = self._custom_indicators[indicator_name]["calculator_func"]
            assert callable(custom_func)
            custom_result = custom_func(data, **params)
            # Merge custom indicator results
            for col in custom_result.columns:
                if col not in result.columns:
                    result[col] = custom_result[col]

        return result

    def calculate_indicators(
        self,
        data: IndicatorFrame,
        indicators: IndicatorConfig,
    ) -> IndicatorFrame:
        # Batch calculate multiple indicators
        result = data.copy()

        for indicator_name, params in indicators.items():
            indicator_result = self.calculate_indicator(data, indicator_name, **params)
            # Merge results, keep only new indicator columns
            for col in indicator_result.columns:
                if col not in result.columns:
                    result[col] = indicator_result[col]

        return result

    def get_available_indicators(self) -> list[str]:
        return list(self._indicators.keys()) + list(self._custom_indicators.keys())

    def get_indicator_info(self, indicator_name: str) -> IndicatorInfo:
        if indicator_name in self._indicators:
            return self._indicators[indicator_name].copy()
        if indicator_name in self._custom_indicators:
            return self._custom_indicators[indicator_name].copy()
        raise ValueError(f"Unknown indicator: {indicator_name}")

    def register_indicator(
        self,
        name: str,
        calculator_func: Callable[..., IndicatorFrame],
        description: str = "",
        default_params: IndicatorParams | None = None,
    ) -> bool:
        if default_params is None:
            default_params = {}

        self._custom_indicators[name] = {
            "description": description,
            "default_params": default_params,
            "calculator_func": calculator_func,
        }
        return True

    def validate_indicator_params(self, indicator_name: str, params: IndicatorParams) -> bool:
        try:
            info = self.get_indicator_info(indicator_name)
            default_params = info.get("default_params", {})
            if not isinstance(default_params, dict):
                return False

            # Simple validation: check parameter types
            for key, value in params.items():
                if key in default_params:
                    expected_type = type(default_params[key])
                    if not isinstance(value, expected_type):
                        return False

            return True
        except ValueError:
            return False

    def clear_cache(self, symbol: str | None = None, indicator: str | None = None) -> bool:
        if symbol is None and indicator is None:
            self._cache.clear()
            self._cache_stats["size"] = 0
        else:
            # Simplified cache clearing logic
            keys_to_remove: list[str] = []
            for key in self._cache:
                if (symbol is None or symbol in key) and (indicator is None or indicator in key):
                    keys_to_remove.append(key)

            for key in keys_to_remove:
                del self._cache[key]

            self._cache_stats["size"] = len(self._cache)

        return True

    def get_cache_stats(self) -> dict[str, int]:
        return self._cache_stats.copy()

    def _calculate_sma(
        self,
        data: IndicatorFrame,
        period: int = 20,
        column: str = "close",
    ) -> IndicatorFrame:
        """Calculate Simple Moving Average"""
        result = data.copy()
        result[f"sma_{period}"] = data[column].rolling(window=period).mean()
        return result

    def _calculate_ema(
        self,
        data: IndicatorFrame,
        period: int = 20,
        column: str = "close",
    ) -> IndicatorFrame:
        """Calculate Exponential Moving Average"""
        result = data.copy()
        result[f"ema_{period}"] = data[column].ewm(span=period).mean()
        return result

    def _calculate_rsi(
        self,
        data: IndicatorFrame,
        period: int = 14,
        column: str = "close",
    ) -> IndicatorFrame:
        """Calculate RSI"""
        result = data.copy()
        delta = data[column].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        result[f"rsi_{period}"] = 100 - (100 / (1 + rs))
        return result

    def _calculate_macd(
        self,
        data: IndicatorFrame,
        fast: int = 12,
        slow: int = 26,
        signal: int = 9,
        column: str = "close",
    ) -> IndicatorFrame:
        """Calculate MACD"""
        result = data.copy()
        ema_fast = data[column].ewm(span=fast).mean()
        ema_slow = data[column].ewm(span=slow).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal).mean()
        histogram = macd_line - signal_line

        result["MACD"] = macd_line
        result["MACD_Signal"] = signal_line
        result["MACD_Histogram"] = histogram
        return result

    def _calculate_bollinger(
        self,
        data: IndicatorFrame,
        period: int = 20,
        std_dev: int | float = 2,
        column: str = "close",
    ) -> IndicatorFrame:
        """Calculate Bollinger Bands"""
        result = data.copy()
        sma = data[column].rolling(window=period).mean()
        std = data[column].rolling(window=period).std()

        result["bb_upper"] = sma + (std * std_dev)
        result["bb_middle"] = sma
        result["bb_lower"] = sma - (std * std_dev)
        return result


class TestIIndicatorCalculatorContract:
    """Test IIndicatorCalculator interface contract"""

    @pytest.fixture
    def sample_data(self) -> IndicatorFrame:
        """Provide sample data"""
        dates = pd.date_range("2023-01-01", periods=100, freq="D")
        np.random.seed(42)  # Ensure reproducible results
        # Generate mock stock price data
        close_prices = 100 + np.cumsum(np.random.randn(100) * 0.5)
        high_prices = close_prices + np.random.rand(100) * 2
        low_prices = close_prices - np.random.rand(100) * 2
        open_prices = close_prices + np.random.randn(100) * 0.3
        volumes = np.random.randint(1000000, 5000000, 100)

        return pd.DataFrame(
            {
                "open": open_prices,
                "high": high_prices,
                "low": low_prices,
                "close": close_prices,
                "volume": volumes,
            },
            index=dates,
        )

    @pytest.fixture
    def calculator(self) -> MockIndicatorCalculator:
        """Provide indicator calculator instance"""
        return MockIndicatorCalculator()

    def test_calculate_indicator_contract(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test single indicator calculation contract"""
        # Test SMA calculation
        result = calculator.calculate_indicator(sample_data, "SMA", period=20)

        assert isinstance(result, pd.DataFrame)
        assert "SMA_20" in result.columns
        assert len(result) == len(sample_data)
        assert result.index.equals(sample_data.index)

        # Test different parameters
        result_10 = calculator.calculate_indicator(sample_data, "SMA", period=10)
        assert "SMA_10" in result_10.columns

        # Test EMA calculation
        result = calculator.calculate_indicator(sample_data, "EMA", period=12)
        assert "EMA_12" in result.columns

        # Test RSI calculation
        result = calculator.calculate_indicator(sample_data, "RSI", period=14)
        assert "RSI_14" in result.columns

        # Test MACD calculation
        result = calculator.calculate_indicator(sample_data, "MACD", fast=12, slow=26, signal=9)
        assert "MACD" in result.columns
        assert "MACD_Signal" in result.columns
        assert "MACD_Histogram" in result.columns

        # Test non-existent indicator
        with pytest.raises(ValueError, match="Unknown indicator"):
            calculator.calculate_indicator(sample_data, "nonexistent")

    def test_calculate_indicators_batch(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test batch indicator calculation"""
        indicators_config: IndicatorConfig = {
            "SMA": {"period": 20},
            "EMA": {"period": 12},
            "RSI": {"period": 14},
        }

        result = calculator.calculate_indicators(sample_data, indicators_config)

        assert isinstance(result, pd.DataFrame)
        assert "SMA_20" in result.columns
        assert "EMA_12" in result.columns
        assert "RSI_14" in result.columns
        assert len(result) == len(sample_data)

        # Verify original data columns still exist
        for col in sample_data.columns:
            assert col in result.columns

    def test_get_available_indicators(self, calculator: MockIndicatorCalculator) -> None:
        """Test get available indicators list"""
        indicators = calculator.get_available_indicators()

        assert isinstance(indicators, list)
        assert len(indicators) > 0
        assert "SMA" in indicators
        assert "EMA" in indicators
        assert "RSI" in indicators
        assert "MACD" in indicators

    def test_register_custom_indicator(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test register custom indicator"""

        def custom_indicator(
            data: IndicatorFrame,
            multiplier: int = 2,
            column: str = "close",
        ) -> IndicatorFrame:
            result = data.copy()
            result["custom"] = data[column] * multiplier
            return result

        # Register custom indicator
        assert calculator.register_indicator("custom", custom_indicator) is True

        # Verify indicator is registered
        indicators = calculator.get_available_indicators()
        assert "custom" in indicators

        # Test using custom indicator
        result = calculator.calculate_indicator(sample_data, "custom", multiplier=3)
        assert "custom" in result.columns
        assert (result["custom"] == sample_data["close"] * 3).all()

    def test_cache_functionality(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test cache functionality"""
        # First calculation
        result1 = calculator.calculate_indicator(sample_data, "SMA", period=20)

        # Second calculation of same indicator (should use cache)
        result2 = calculator.calculate_indicator(sample_data, "SMA", period=20)

        # Results should be identical
        pd.testing.assert_frame_equal(result1, result2)

        # Clear cache
        assert calculator.clear_cache() is True

        # Clear specific indicator cache
        calculator.calculate_indicator(sample_data, "SMA", period=20)
        calculator.calculate_indicator(sample_data, "EMA", period=12)
        assert calculator.clear_cache("SMA") is True

    def test_complex_indicators(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test complex indicator calculation"""
        # Test MACD
        result = calculator.calculate_indicator(sample_data, "MACD")
        assert "MACD" in result.columns
        assert "MACD_Signal" in result.columns
        assert "MACD_Histogram" in result.columns

        # Verify MACD data validity
        valid_data = result.dropna()
        assert len(valid_data) > 0

    def test_parameter_validation(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test parameter validation"""
        _ = sample_data
        # Test valid parameters
        assert calculator.validate_indicator_params("SMA", {"period": 20})
        assert calculator.validate_indicator_params("EMA", {"period": 12})
        assert calculator.validate_indicator_params("RSI", {"period": 14})

        # Test invalid parameter types
        assert not calculator.validate_indicator_params("SMA", {"period": "invalid"})

        # Test non-existent indicator
        assert not calculator.validate_indicator_params("NONEXISTENT", {"period": 20})

    def test_data_integrity(
        self,
        calculator: MockIndicatorCalculator,
        sample_data: IndicatorFrame,
    ) -> None:
        """Test data integrity"""
        result = calculator.calculate_indicator(sample_data, "SMA", period=20)

        # Verify index remains consistent
        assert result.index.equals(sample_data.index)

        # Verify original data is not modified
        for col in sample_data.columns:
            assert col in result.columns
            pd.testing.assert_series_equal(result[col], sample_data[col])

        # Verify new column data types
        assert pd.api.types.is_numeric_dtype(result["SMA_20"])

    def test_edge_cases(self, calculator: MockIndicatorCalculator) -> None:
        """Test edge cases"""
        # Test empty data
        empty_data = pd.DataFrame()
        with pytest.raises((ValueError, KeyError)):
            calculator.calculate_indicator(empty_data, "SMA", period=20)

        # Test data length smaller than period
        short_data = pd.DataFrame({"close": [100, 101, 102]})
        result = calculator.calculate_indicator(short_data, "SMA", period=20)
        # Should return result but indicator values are NaN
        assert "SMA_20" in result.columns
        assert result["SMA_20"].isna().all()

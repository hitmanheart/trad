"""IIndicatorCalculator接口测试

测试技术指标计算接口的定义和契约验�?
"""

from abc import ABC

import numpy as np
import pandas as pd
import pytest

from zcore.interfaces.i_indicator_calculator import IIndicatorCalculator


class TestIIndicatorCalculatorInterface:
    """测试IIndicatorCalculator接口定义"""

    def test_interface_is_abstract(self):
        """测试接口是抽象类"""
        assert issubclass(IIndicatorCalculator, ABC)

        # 验证不能直接实例�?        with pytest.raises(TypeError):
            IIndicatorCalculator()

    def test_interface_has_required_methods(self):
        """测试接口包含必需的抽象方�?""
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
    """IIndicatorCalculator的模拟实现，用于测试"""

    def __init__(self):
        self._indicators = {
            "SMA": {"description": "Simple Moving Average", "default_params": {"period": 20}},
            "EMA": {"description": "Exponential Moving Average", "default_params": {"period": 12}},
            "RSI": {"description": "Relative Strength Index", "default_params": {"period": 14}},
            "MACD": {
                "description": "MACD",
                "default_params": {"fast": 12, "slow": 26, "signal": 9},
            },
        }
        self._custom_indicators = {}
        self._cache = {}
        self._cache_stats = {"hits": 0, "misses": 0, "size": 0}

    def calculate_indicator(self, data, indicator_name, **params):
        # 模拟计算单个指标

        if indicator_name not in self._indicators and indicator_name not in self._custom_indicators:
            raise ValueError(f"Unknown indicator: {indicator_name}")

        # 简化的指标计算逻辑
        result = data.copy()

        if indicator_name == "SMA":
            period = params.get("period", 20)
            result[f"SMA_{period}"] = data["close"].rolling(window=period).mean()
        elif indicator_name == "EMA":
            period = params.get("period", 12)
            result[f"EMA_{period}"] = data["close"].ewm(span=period).mean()
        elif indicator_name == "RSI":
            period = params.get("period", 14)
            delta = data["close"].diff()
            gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
            rs = gain / loss
            result[f"RSI_{period}"] = 100 - (100 / (1 + rs))
        elif indicator_name == "MACD":
            fast = params.get("fast", 12)
            slow = params.get("slow", 26)
            signal = params.get("signal", 9)
            ema_fast = data["close"].ewm(span=fast).mean()
            ema_slow = data["close"].ewm(span=slow).mean()
            macd_line = ema_fast - ema_slow
            signal_line = macd_line.ewm(span=signal).mean()
            result["MACD"] = macd_line
            result["MACD_Signal"] = signal_line
            result["MACD_Histogram"] = macd_line - signal_line
        elif indicator_name in self._custom_indicators:
            # 处理自定义指�?            custom_func = self._custom_indicators[indicator_name]["calculator_func"]
            custom_result = custom_func(data, **params)
            # 合并自定义指标结�?            for col in custom_result.columns:
                if col not in result.columns:
                    result[col] = custom_result[col]

        return result

    def calculate_indicators(self, data, indicators):
        # 批量计算多个指标
        result = data.copy()

        for indicator_name, params in indicators.items():
            indicator_result = self.calculate_indicator(data, indicator_name, **params)
            # 合并结果，只保留新增的指标列
            for col in indicator_result.columns:
                if col not in result.columns:
                    result[col] = indicator_result[col]

        return result

    def get_available_indicators(self):
        return list(self._indicators.keys()) + list(self._custom_indicators.keys())

    def get_indicator_info(self, indicator_name):
        if indicator_name in self._indicators:
            return self._indicators[indicator_name].copy()
        elif indicator_name in self._custom_indicators:
            return self._custom_indicators[indicator_name].copy()
        else:
            raise ValueError(f"Unknown indicator: {indicator_name}")

    def register_indicator(self, name, calculator_func, description="", default_params=None):
        if default_params is None:
            default_params = {}

        self._custom_indicators[name] = {
            "description": description,
            "default_params": default_params,
            "calculator_func": calculator_func,
        }
        return True

    def validate_indicator_params(self, indicator_name, params):
        try:
            info = self.get_indicator_info(indicator_name)
            default_params = info.get("default_params", {})

            # 简单验证：检查参数类�?            for key, value in params.items():
                if key in default_params:
                    expected_type = type(default_params[key])
                    if not isinstance(value, expected_type):
                        return False

            return True
        except ValueError:
            return False

    def clear_cache(self, symbol=None, indicator=None):
        if symbol is None and indicator is None:
            self._cache.clear()
            self._cache_stats["size"] = 0
        else:
            # 简化的缓存清理逻辑
            keys_to_remove = []
            for key in self._cache.keys():
                if (symbol is None or symbol in key) and (indicator is None or indicator in key):
                    keys_to_remove.append(key)

            for key in keys_to_remove:
                del self._cache[key]

            self._cache_stats["size"] = len(self._cache)

        return True

    def get_cache_stats(self):
        return self._cache_stats.copy()

    def _calculate_sma(self, data, period=20, column="close"):
        """计算简单移动平�?""
        result = data.copy()
        result[f"sma_{period}"] = data[column].rolling(window=period).mean()
        return result

    def _calculate_ema(self, data, period=20, column="close"):
        """计算指数移动平均"""
        result = data.copy()
        result[f"ema_{period}"] = data[column].ewm(span=period).mean()
        return result

    def _calculate_rsi(self, data, period=14, column="close"):
        """计算RSI"""
        result = data.copy()
        delta = data[column].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        result[f"rsi_{period}"] = 100 - (100 / (1 + rs))
        return result

    def _calculate_macd(self, data, fast=12, slow=26, signal=9, column="close"):
        """计算MACD"""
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

    def _calculate_bollinger(self, data, period=20, std_dev=2, column="close"):
        """计算布林�?""
        result = data.copy()
        sma = data[column].rolling(window=period).mean()
        std = data[column].rolling(window=period).std()

        result["bb_upper"] = sma + (std * std_dev)
        result["bb_middle"] = sma
        result["bb_lower"] = sma - (std * std_dev)
        return result


class TestIIndicatorCalculatorContract:
    """测试IIndicatorCalculator接口契约"""

    @pytest.fixture
    def sample_data(self):
        """提供样本数据"""
        dates = pd.date_range("2023-01-01", periods=100, freq="D")
        np.random.seed(42)  # 确保可重现�?
        # 生成模拟股价数据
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
    def calculator(self):
        """提供指标计算器实�?""
        return MockIndicatorCalculator()

    def test_calculate_indicator_contract(self, calculator, sample_data):
        """测试单一指标计算的契�?""
        # 测试SMA计算
        result = calculator.calculate_indicator(sample_data, "SMA", period=20)

        assert isinstance(result, pd.DataFrame)
        assert "SMA_20" in result.columns
        assert len(result) == len(sample_data)
        assert result.index.equals(sample_data.index)

        # 测试不同参数
        result_10 = calculator.calculate_indicator(sample_data, "SMA", period=10)
        assert "SMA_10" in result_10.columns

        # 测试EMA计算
        result = calculator.calculate_indicator(sample_data, "EMA", period=12)
        assert "EMA_12" in result.columns

        # 测试RSI计算
        result = calculator.calculate_indicator(sample_data, "RSI", period=14)
        assert "RSI_14" in result.columns

        # 测试MACD计算
        result = calculator.calculate_indicator(sample_data, "MACD", fast=12, slow=26, signal=9)
        assert "MACD" in result.columns
        assert "MACD_Signal" in result.columns
        assert "MACD_Histogram" in result.columns

        # 测试不存在的指标
        with pytest.raises(ValueError, match="Unknown indicator"):
            calculator.calculate_indicator(sample_data, "nonexistent")

    def test_calculate_indicators_batch(self, calculator, sample_data):
        """测试批量指标计算"""
        indicators_config = {"SMA": {"period": 20}, "EMA": {"period": 12}, "RSI": {"period": 14}}

        result = calculator.calculate_indicators(sample_data, indicators_config)

        assert isinstance(result, pd.DataFrame)
        assert "SMA_20" in result.columns
        assert "EMA_12" in result.columns
        assert "RSI_14" in result.columns
        assert len(result) == len(sample_data)

        # 验证原始数据列仍然存�?        for col in sample_data.columns:
            assert col in result.columns

    def test_get_available_indicators(self, calculator):
        """测试获取可用指标列表"""
        indicators = calculator.get_available_indicators()

        assert isinstance(indicators, list)
        assert len(indicators) > 0
        assert "SMA" in indicators
        assert "EMA" in indicators
        assert "RSI" in indicators
        assert "MACD" in indicators

    def test_register_custom_indicator(self, calculator, sample_data):
        """测试注册自定义指�?""

        def custom_indicator(data, multiplier=2, column="close"):
            result = data.copy()
            result["custom"] = data[column] * multiplier
            return result

        # 注册自定义指�?        assert calculator.register_indicator("custom", custom_indicator) is True

        # 验证指标已注�?        indicators = calculator.get_available_indicators()
        assert "custom" in indicators

        # 测试使用自定义指�?        result = calculator.calculate_indicator(sample_data, "custom", multiplier=3)
        assert "custom" in result.columns
        assert (result["custom"] == sample_data["close"] * 3).all()

    def test_cache_functionality(self, calculator, sample_data):
        """测试缓存功能"""
        # 第一次计�?        result1 = calculator.calculate_indicator(sample_data, "SMA", period=20)

        # 第二次计算相同指标（应该使用缓存�?        result2 = calculator.calculate_indicator(sample_data, "SMA", period=20)

        # 结果应该相同
        pd.testing.assert_frame_equal(result1, result2)

        # 清空缓存
        assert calculator.clear_cache() is True

        # 清空特定指标缓存
        calculator.calculate_indicator(sample_data, "SMA", period=20)
        calculator.calculate_indicator(sample_data, "EMA", period=12)
        assert calculator.clear_cache("SMA") is True

    def test_complex_indicators(self, calculator, sample_data):
        """测试复杂指标计算"""
        # 测试MACD
        result = calculator.calculate_indicator(sample_data, "MACD")
        assert "MACD" in result.columns
        assert "MACD_Signal" in result.columns
        assert "MACD_Histogram" in result.columns

        # 验证MACD数据的有效�?        valid_data = result.dropna()
        assert len(valid_data) > 0

    def test_parameter_validation(self, calculator, sample_data):
        """测试参数验证"""
        # 测试有效参数
        assert calculator.validate_indicator_params("SMA", {"period": 20})
        assert calculator.validate_indicator_params("EMA", {"period": 12})
        assert calculator.validate_indicator_params("RSI", {"period": 14})

        # 测试无效参数类型
        assert not calculator.validate_indicator_params("SMA", {"period": "invalid"})

        # 测试不存在的指标
        assert not calculator.validate_indicator_params("NONEXISTENT", {"period": 20})

    def test_data_integrity(self, calculator, sample_data):
        """测试数据完整�?""
        result = calculator.calculate_indicator(sample_data, "SMA", period=20)

        # 验证索引保持一�?        assert result.index.equals(sample_data.index)

        # 验证原始数据未被修改
        for col in sample_data.columns:
            assert col in result.columns
            pd.testing.assert_series_equal(result[col], sample_data[col])

        # 验证新增列的数据类型
        assert pd.api.types.is_numeric_dtype(result["SMA_20"])

    def test_edge_cases(self, calculator):
        """测试边界情况"""
        # 测试空数�?        empty_data = pd.DataFrame()
        with pytest.raises((ValueError, KeyError)):
            calculator.calculate_indicator(empty_data, "SMA", period=20)

        # 测试数据长度小于周期
        short_data = pd.DataFrame({"close": [100, 101, 102]})
        result = calculator.calculate_indicator(short_data, "SMA", period=20)
        # 应该返回结果，但指标值为NaN
        assert "SMA_20" in result.columns
        assert result["SMA_20"].isna().all()

"""
文件路径：tests/indicators/test_training_adapter_pandas_compat.py
文件名：test_training_adapter_pandas_compat.py
文件职责：保护 training_adapter 技术指标在新版 pandas 下不因旧 fillna(method=...) 写法降级。
"""

from __future__ import annotations

import pandas as pd

from indicators.training_adapter import (
    IndicatorConfig,
    IndicatorType,
    JsonDict,
    TechnicalIndicators,
    get_calculation_fallback_counts,
    reset_calculation_fallback_counts,
)


def test_core_indicators_do_not_fallback_on_series_with_missing_values() -> None:
    reset_calculation_fallback_counts()
    prices = pd.Series(
        [10.0, None, 10.5, 10.2, 10.8, 11.1, None, 11.4, 11.0, 11.8] * 4
    )

    rsi = TechnicalIndicators.calculate_rsi(prices)
    macd, signal, histogram = TechnicalIndicators.calculate_macd(prices)
    upper, middle, lower = TechnicalIndicators.calculate_bollinger_bands(prices)

    assert len(rsi) == len(prices)
    assert len(macd) == len(prices)
    assert len(signal) == len(prices)
    assert len(histogram) == len(prices)
    assert len(upper) == len(prices)
    assert len(middle) == len(prices)
    assert len(lower) == len(prices)
    assert get_calculation_fallback_counts() == {}


def test_training_adapter_public_config_annotations_are_not_open_any() -> None:
    assert IndicatorConfig.__annotations__["parameters"] == JsonDict
    assert TechnicalIndicators._to_series.__annotations__["prices"] is object
    config = IndicatorConfig(
        name="rsi",
        indicator_type=IndicatorType.MOMENTUM,
        parameters={"period": 14},
        required_columns=["close"],
    )
    assert config.parameters["period"] == 14

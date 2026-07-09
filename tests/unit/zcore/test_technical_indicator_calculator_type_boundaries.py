"""
文件路径：tests/unit/zcore/test_technical_indicator_calculator_type_boundaries.py
文件名：test_technical_indicator_calculator_type_boundaries.py
主要功能/职责：约束 TechnicalIndicatorCalculator 配置与自定义指标注册的 object payload 类型边界。
"""

from __future__ import annotations

import inspect

import pandas as pd

from zcore.indicators.technical_indicator_calculator import TechnicalIndicatorCalculator


def test_technical_indicator_calculator_public_helpers_use_object_boundaries() -> None:
    calculate_signature = inspect.signature(TechnicalIndicatorCalculator.calculate_indicator)
    validate_config_signature = inspect.signature(
        TechnicalIndicatorCalculator.validate_indicator_config
    )
    register_signature = inspect.signature(TechnicalIndicatorCalculator.register_indicator)
    validate_params_signature = inspect.signature(
        TechnicalIndicatorCalculator.validate_indicator_params
    )

    assert calculate_signature.parameters["params"].annotation is object
    assert validate_config_signature.parameters["config"].annotation != dict[str, object]
    assert register_signature.parameters["calculator_func"].annotation is not object
    assert register_signature.parameters["default_params"].annotation == dict[str, object] | None
    assert validate_params_signature.parameters["params"].annotation == dict[str, object]


def test_register_indicator_keeps_dataframe_and_scalar_result_paths() -> None:
    calculator = TechnicalIndicatorCalculator(enable_cache=False)
    data = pd.DataFrame({"open": [1.0], "high": [2.0], "low": [0.5], "close": [1.5]})

    def scalar_indicator(frame: pd.DataFrame, multiplier: object = 2.0) -> object:
        if not isinstance(multiplier, int | float):
            raise TypeError("multiplier must be numeric")
        return frame["close"] * float(multiplier)

    assert calculator.register_indicator(
        "custom_scalar",
        scalar_indicator,
        default_params={"multiplier": 3.0},
    )

    out = calculator.calculate_indicator(data, "custom_scalar")

    assert "custom_scalar" in out.columns
    assert out["custom_scalar"].tolist() == [4.5]

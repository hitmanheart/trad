"""
文件路径：tests/unit/trad_data/test_feature_calculator_logging.py
文件名：test_feature_calculator_logging.py
文件职责：验证 trad_data.feature_calculator 在失败与缺失路径使用参数化日志。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd

from trad_data.feature_calculator import FeatureCalculator


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [1.0, 2.0],
            "high": [2.0, 3.0],
            "low": [0.5, 1.5],
            "close": [1.5, 2.5],
            "volume": [100, 200],
        }
    )


def test_calculate_logs_warning_when_indicator_calculation_fails() -> None:
    calculator = FeatureCalculator(_sample_df())
    calculator.logger = Mock()
    error = RuntimeError("bad indicator")

    with patch.object(calculator, "_calculate_ma", side_effect=error):
        out = calculator.calculate(indicators={"ma": {"window": 5}})

    assert list(out.columns) == list(_sample_df().columns)
    calculator.logger.warning.assert_called_once_with("计算指标失败 %s: %s", "ma", error)


def test_calculate_logs_warning_when_indicator_method_missing() -> None:
    calculator = FeatureCalculator(_sample_df())
    calculator.logger = Mock()

    out = calculator.calculate(indicators={"unknown": {}})

    assert list(out.columns) == list(_sample_df().columns)
    calculator.logger.warning.assert_called_once_with("未找到指标的计算方法: %s", "unknown")


def test_calculate_features_logs_warning_when_feature_calculation_fails() -> None:
    calculator = FeatureCalculator(_sample_df())
    calculator.logger = Mock()
    error = ValueError("bad feature")

    with patch.object(calculator, "_calculate_rsi", side_effect=error):
        out = calculator.calculate_features(["rsi"])

    assert list(out.columns) == list(_sample_df().columns)
    calculator.logger.warning.assert_called_once_with("计算特征失败 %s: %s", "rsi", error)


def test_calculate_features_logs_warning_when_feature_method_missing() -> None:
    calculator = FeatureCalculator(_sample_df())
    calculator.logger = Mock()

    out = calculator.calculate_features(["unknown"])

    assert list(out.columns) == list(_sample_df().columns)
    calculator.logger.warning.assert_called_once_with("未找到特征的计算方法: %s", "unknown")

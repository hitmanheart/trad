"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_transform_contract.py
文件名：test_unified_data_manager_transform_contract.py
文件职责：验证 UnifiedDataManagerTransformMixin 的 preprocess_data 类型契约和既有行为。
"""

from __future__ import annotations

import inspect
from typing import get_type_hints
from unittest.mock import Mock

import pandas as pd

from zinfra.persistence.unified_data_manager_transform_mixin import (
    JsonDict,
    UnifiedDataManagerTransformMixin,
)


class _TransformHarness(UnifiedDataManagerTransformMixin):
    """最小转换测试桩。"""

    def __init__(self, indicator_calculator: object | None = None) -> None:
        self.logger = Mock()
        self._indicator_calculator = indicator_calculator

    def _get_default_config(self) -> JsonDict:
        return {"source": "unit"}

    def _get_indicator_calculator(self) -> object | None:
        return self._indicator_calculator


class _FakeIndicatorCalculator:
    def get_available_indicators(self) -> list[str]:
        return ["type_sma", "type_rsi"]


class _EmptyIndicatorCalculator:
    def get_available_indicators(self) -> list[str]:
        return []


def test_preprocess_data_exposes_dataframe_or_none_contract() -> None:
    sig = inspect.signature(UnifiedDataManagerTransformMixin.preprocess_data)

    assert sig.parameters["data"].annotation == pd.DataFrame | None
    assert sig.parameters["operations"].annotation == list[str] | None
    assert sig.return_annotation == pd.DataFrame | None
    for method_name in ("_fill_missing_values", "_remove_outliers", "_normalize_columns"):
        helper_sig = inspect.signature(getattr(UnifiedDataManagerTransformMixin, method_name))
        assert helper_sig.parameters["data"].annotation is pd.DataFrame
        assert helper_sig.return_annotation is pd.DataFrame

    assert get_type_hints(UnifiedDataManagerTransformMixin.get_default_config)["return"] == JsonDict


def test_preprocess_data_keeps_default_transform_behavior() -> None:
    harness = _TransformHarness()
    data = pd.DataFrame(
        {
            "date": ["2026-01-01", "2026-01-02"],
            "close": [None, 2.0],
        },
    )

    out = harness.preprocess_data(data)

    assert out is not None
    assert out.index.name == "date"
    assert pd.isna(out["close"].iloc[0])
    assert out["close"].iloc[1] == 2.0
    logger = harness.logger
    assert isinstance(logger, Mock)
    logger.error.assert_not_called()


def test_preprocess_data_keeps_none_passthrough() -> None:
    assert _TransformHarness().preprocess_data(None) is None


def test_get_available_indicators_prefers_injected_calculator() -> None:
    out = _TransformHarness(_FakeIndicatorCalculator()).get_available_indicators()

    assert out == ["type_sma", "type_rsi"]


def test_get_available_indicators_returns_default_without_injected_calculator() -> None:
    out = _TransformHarness().get_available_indicators()

    assert out == ["sma", "ema", "rsi", "macd", "bollinger_bands"]


def test_get_available_indicators_returns_default_for_empty_injected_list() -> None:
    out = _TransformHarness(_EmptyIndicatorCalculator()).get_available_indicators()

    assert out == ["sma", "ema", "rsi", "macd", "bollinger_bands"]


def test_get_available_indicators_returns_default_for_unsupported_injected_object() -> None:
    out = _TransformHarness(object()).get_available_indicators()

    assert out == ["sma", "ema", "rsi", "macd", "bollinger_bands"]

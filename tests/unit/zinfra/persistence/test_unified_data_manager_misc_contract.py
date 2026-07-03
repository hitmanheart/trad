"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_misc_contract.py
文件名：test_unified_data_manager_misc_contract.py
文件职责：验证 UnifiedDataManagerMiscMixin 的 object 契约收窄不改变辅助行为。
"""

from __future__ import annotations

import inspect
from unittest.mock import Mock

import pandas as pd

from zinfra.persistence.unified_data_manager_misc_mixin import UnifiedDataManagerMiscMixin


class _MiscHarness(UnifiedDataManagerMiscMixin):
    """misc mixin 测试桩。"""

    def __init__(self) -> None:
        self.logger = Mock()
        self._config: dict[str, object] = {"answer": 42}
        self._custom_indicators = {}
        self.data_loader = object()

    def get_config_value(self, key: str, default: object = None) -> object:
        return self._config.get(key, default)

    def _ensure_series(self, data: pd.DataFrame | pd.Series, column: str = "close") -> pd.Series:
        if isinstance(data, pd.Series):
            return data
        return data[column] if column in data.columns else data.iloc[:, 0]


def test_misc_methods_expose_object_contract() -> None:
    assert inspect.signature(UnifiedDataManagerMiscMixin.get_loader).return_annotation is object
    assert inspect.signature(UnifiedDataManagerMiscMixin.get_config).parameters[
        "default"
    ].annotation is object
    assert inspect.signature(UnifiedDataManagerMiscMixin.get_config).return_annotation is object
    assert inspect.signature(UnifiedDataManagerMiscMixin.set_config).parameters[
        "value"
    ].annotation is object
    assert inspect.signature(UnifiedDataManagerMiscMixin.calculate_custom_indicator).parameters[
        "kwargs"
    ].annotation is object


def test_misc_config_and_loader_behavior_are_preserved() -> None:
    harness = _MiscHarness()
    fallback = {"missing": True}

    assert harness.get_loader() is harness.data_loader
    assert harness.get_config("answer") == 42
    assert harness.get_config("missing", fallback) is fallback

    payload = {"enabled": True}
    harness.set_config("payload", payload)

    assert harness.get_config("payload") is payload


def test_misc_custom_indicator_accepts_object_kwargs() -> None:
    harness = _MiscHarness()

    def custom(data: pd.DataFrame | pd.Series, *, multiplier: object) -> pd.Series:
        factor = multiplier if isinstance(multiplier, int) else 1
        series = data if isinstance(data, pd.Series) else data["value"]
        return series * factor

    harness.register_custom_indicator("scaled", custom)

    result = harness.calculate_custom_indicator(
        "scaled", pd.DataFrame({"value": [1, 2]}), multiplier=3
    )

    assert result.tolist() == [3, 6]

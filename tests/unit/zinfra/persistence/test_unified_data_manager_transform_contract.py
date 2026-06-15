"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_transform_contract.py
文件名：test_unified_data_manager_transform_contract.py
文件职责：验证 UnifiedDataManagerTransformMixin 的 preprocess_data 类型契约和既有行为。
"""

from __future__ import annotations

import inspect
from unittest.mock import Mock

import pandas as pd

from zinfra.persistence.unified_data_manager_transform_mixin import UnifiedDataManagerTransformMixin


class _TransformHarness(UnifiedDataManagerTransformMixin):
    """最小转换测试桩。"""

    def __init__(self) -> None:
        self.logger = Mock()


def test_preprocess_data_exposes_dataframe_or_none_contract() -> None:
    sig = inspect.signature(UnifiedDataManagerTransformMixin.preprocess_data)

    assert sig.parameters["data"].annotation == pd.DataFrame | None
    assert sig.parameters["operations"].annotation == list[str] | None
    assert sig.return_annotation == pd.DataFrame | None
    for method_name in ("_fill_missing_values", "_remove_outliers", "_normalize_columns"):
        helper_sig = inspect.signature(getattr(UnifiedDataManagerTransformMixin, method_name))
        assert helper_sig.parameters["data"].annotation is pd.DataFrame
        assert helper_sig.return_annotation is pd.DataFrame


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
    harness.logger.error.assert_not_called()


def test_preprocess_data_keeps_none_passthrough() -> None:
    assert _TransformHarness().preprocess_data(None) is None

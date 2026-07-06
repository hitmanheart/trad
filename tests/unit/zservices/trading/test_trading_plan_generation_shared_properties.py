"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_shared_properties.py
文件名：test_trading_plan_generation_shared_properties.py
文件职责：验证交易计划共享纯 helper 的关键边界性质，避免异常输入破坏 readout 契约。
"""

from __future__ import annotations

import pytest

from zservices.trading.trading_plan_generation_shared import (
    clamp01_or_none,
    safe_int,
    select_dominant_counter_key,
    try_float_or_none,
)


@pytest.mark.parametrize("value", [None, "", "0.4", -1, 0, 0.5, 2, 10.0])
def test_clamp01_or_none_always_returns_none_or_unit_interval(value: object) -> None:
    out = clamp01_or_none(value)
    assert out is None or 0.0 <= out <= 1.0


@pytest.mark.parametrize("value", [-10**9, -1, 0, 1, 10**9])
def test_safe_int_preserves_integer_inputs(value: int) -> None:
    assert safe_int(value, default=7) == value


@pytest.mark.parametrize("value", [None, [], [1, 2], {}, {"a": 1}])
def test_try_float_or_none_rejects_non_scalar_containers(value: object) -> None:
    if isinstance(value, dict | list) or value is None:
        assert try_float_or_none(value) is None


@pytest.mark.parametrize(
    "bucket",
    [
        {"schema_v1": 1},
        {"feature_a": 2, "bucket_0": 1},
        {"feature_a": 2, "bucket_0": 2},
        {"ignored_blank": 1, "": 100},
    ],
)
def test_select_dominant_counter_key_returns_one_of_max_count_keys(bucket: dict[str, int]) -> None:
    out = select_dominant_counter_key(bucket)
    assert out is not None
    max_count = max(value for key, value in bucket.items() if key.strip())
    assert bucket[out] == max_count

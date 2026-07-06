"""
文件路径：tests/unit/zservices/trading/test_trading_plan_generation_shared_properties.py
文件名：test_trading_plan_generation_shared_properties.py
文件职责：用 hypothesis 保护交易计划共享纯 helper 的边界性质，避免示例测试漏掉异常输入。
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from zservices.trading.trading_plan_generation_shared import (
    clamp01_or_none,
    safe_int,
    select_dominant_counter_key,
    try_float_or_none,
)


@given(st.one_of(st.none(), st.text(), st.integers(), st.floats(allow_nan=False, allow_infinity=False)))
def test_clamp01_or_none_always_returns_none_or_unit_interval(value: object) -> None:
    out = clamp01_or_none(value)
    assert out is None or 0.0 <= out <= 1.0


@given(st.integers(min_value=-10**9, max_value=10**9))
def test_safe_int_preserves_integer_inputs(value: int) -> None:
    assert safe_int(value, default=7) == value


@given(st.one_of(st.none(), st.lists(st.integers()), st.dictionaries(st.text(), st.integers())))
def test_try_float_or_none_rejects_non_scalar_containers(value: object) -> None:
    if isinstance(value, dict | list) or value is None:
        assert try_float_or_none(value) is None


@given(
    st.dictionaries(
        keys=st.text(min_size=1, max_size=8),
        values=st.integers(min_value=1, max_value=1000),
        min_size=1,
        max_size=20,
    )
)
def test_select_dominant_counter_key_returns_one_of_max_count_keys(bucket: dict[str, int]) -> None:
    out = select_dominant_counter_key(bucket)
    assert out is not None
    max_count = max(bucket.values())
    assert bucket[out] == max_count

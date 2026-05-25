"""
文件路径：tests/core/test_share_normalize_data_type_contract.py
文件名：test_share_normalize_data_type_contract.py
主要功能/职责：
- Contract test: share.types.normalize_data_type 的兼容输入与 fail-fast 语义。
- 目的：避免 DataTypeEnum / 字符串别名在迁移期造成“口径漂移”或静默成功的假能力。
"""

from __future__ import annotations

import pytest

from share.types import DataType, normalize_data_type


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (DataType.STOCK, DataType.STOCK),
        ("stock", DataType.STOCK),
        ("fund", DataType.FUND_DATA),
        ("fund_data", DataType.FUND_DATA),
        ("index", DataType.INDEX_DAILY),
        ("index_daily", DataType.INDEX_DAILY),
        ("index_minute_30m", DataType.INDEX_MINUTE_30M),
        ("ths_index", DataType.THS_INDEX),
        ("ths_member", DataType.THS_MEMBER),
        ("ths_daily", DataType.THS_DAILY),
        ("news", DataType.NEWS),
        ("policy", DataType.POLICY),
        ("financial", DataType.STOCK_FUNDAMENTAL),
        ("STOCK_FUNDAMENTAL", DataType.STOCK_FUNDAMENTAL),
    ],
)
def test_normalize_data_type_accepts_common_inputs(raw: object, expected: DataType) -> None:
    assert normalize_data_type(raw) == expected


def test_normalize_data_type_accepts_legacy_enum_by_name() -> None:
    Legacy = type("DataTypeEnum", (), {})
    x = Legacy()
    x.name = "INDEX"
    assert normalize_data_type(x) == DataType.INDEX_DAILY


def test_normalize_data_type_accepts_legacy_enum_by_value() -> None:
    Legacy = type("DataTypeEnum", (), {})
    x = Legacy()
    x.value = "fund"
    assert normalize_data_type(x) == DataType.FUND_DATA


def test_normalize_data_type_unknown_fails_fast() -> None:
    with pytest.raises(ValueError):
        normalize_data_type("not_a_real_data_type")

"""
文件路径：tests/unit/trad_data/test_standard_data_format_ssot.py
文件名：test_standard_data_format_ssot.py
文件职责：锁定标准市场数据格式的唯一实现、行为契约与消费者导入边界。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pandas as pd

import trad_data
from trad_data.standard_data_format import StandardDataFormat
from trad_data.standard_fields import StandardFieldsPool

REPOSITORY_ROOT = Path(__file__).parents[3]
CANONICAL_CONSUMERS = (
    "trad_data/sources/baostock/baostock_loader.py",
    "trad_data/sources/tushare/tushare_loader.py",
    "trad_data/sources/tushare/tushare_loader_heavy_mixin.py",
)


def _module_tree(relative_path: str) -> ast.Module:
    return ast.parse((REPOSITORY_ROOT / relative_path).read_text(encoding="utf-8"))


def _imports_standard_data_format(tree: ast.Module, module_name: str) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == module_name
        and any(alias.name == "StandardDataFormat" for alias in node.names)
        for node in ast.walk(tree)
    )


def test_field_lists_delegate_to_standard_fields_pool() -> None:
    assert StandardDataFormat.get_stock_fields_mapping() == StandardFieldsPool.get_stock_data_fields()
    assert StandardDataFormat.get_index_fields_mapping() == StandardFieldsPool.get_index_data_fields()
    assert StandardDataFormat.get_financial_fields_mapping() == StandardFieldsPool.get_financial_data_fields()


def test_mapping_renames_known_columns_without_dropping_raw_columns() -> None:
    raw = pd.DataFrame(
        {
            "raw_symbol": ["000001.SZ"],
            "date": ["2026-07-10"],
            "vendor_extension": [42],
        }
    )

    result = StandardDataFormat.standardize_data(raw, {"raw_symbol": "symbol"})

    assert list(result.columns) == ["symbol", "date", "vendor_extension"]
    assert pd.api.types.is_datetime64_any_dtype(result["date"])
    assert result.loc[0, "vendor_extension"] == 42


def test_list_field_spec_selects_only_explicitly_available_columns() -> None:
    raw = pd.DataFrame({"symbol": ["000001.SZ"], "date": ["2026-07-10"], "vendor_extension": [42]})

    result = StandardDataFormat.standardize_data(raw, ["symbol", "date", "missing"])

    assert list(result.columns) == ["symbol", "date"]


def test_minimal_schema_validation_preserves_loader_contract() -> None:
    valid = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000001.SZ"],
            "date": pd.to_datetime(["2026-07-09", "2026-07-10"]),
        }
    )
    duplicate = pd.concat([valid.iloc[[0]], valid.iloc[[0]]], ignore_index=True)
    unsorted = valid.iloc[::-1].reset_index(drop=True)
    invalid_date_type = valid.assign(date=["2026-07-09", "2026-07-10"])

    assert StandardDataFormat.validate_standard_schema(valid, "stock") is True
    assert StandardDataFormat.validate_standard_schema(duplicate, "stock") is False
    assert StandardDataFormat.validate_standard_schema(unsorted, "stock") is False
    assert StandardDataFormat.validate_standard_schema(invalid_date_type, "stock") is False


def test_empty_optional_mappings_are_explicit_identity_mappings() -> None:
    raw = pd.DataFrame({"vendor_field": [1]})

    assert StandardDataFormat.DRAGON_TIGER_LIST == {}
    assert StandardDataFormat.ENHANCED_MONEY_FLOW == {}
    assert StandardDataFormat.standardize_data(raw, StandardDataFormat.DRAGON_TIGER_LIST).equals(raw)
    assert StandardDataFormat.standardize_data(raw, StandardDataFormat.ENHANCED_MONEY_FLOW).equals(raw)


def test_data_interface_has_no_duplicate_standard_format_and_consumers_use_canonical_module() -> None:
    interface_tree = _module_tree("trad_data/data_interface.py")
    package_tree = _module_tree("trad_data/__init__.py")

    assert not any(
        isinstance(node, ast.ClassDef) and node.name == "StandardDataFormat" for node in ast.walk(interface_tree)
    )
    assert trad_data.StandardDataFormat is StandardDataFormat
    assert _imports_standard_data_format(package_tree, "standard_data_format")
    assert all(
        _imports_standard_data_format(_module_tree(path), "trad_data.standard_data_format")
        for path in CANONICAL_CONSUMERS
    )

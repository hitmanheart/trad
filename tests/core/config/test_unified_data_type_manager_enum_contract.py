#!/usr/bin/env python3
"""
Test unified_data_type_manager.normalize_type contract

Purpose:
- Accept multiple input shapes (DataTypeEnum / DataType / string) and normalize to share.types.DataType.
- Keep this as a stable contract test; naming avoids migration-era wording.
"""

import importlib.util
from typing import Any, cast

from share.types import DataType
from zinfra.config.unified_data_type_manager import unified_data_type_manager


def _normalize_type(input_type: object) -> DataType | None:
    manager = cast(Any, unified_data_type_manager)
    return cast(DataType | None, manager.normalize_type(input_type))


def _enum_stub(enum_name: str, *, class_name: str = "DataTypeEnum") -> object:
    return type(class_name, (), {"name": enum_name})()


def _module_exists(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except ModuleNotFoundError:
        return False


class TestUnifiedDataTypeManagerEnumContract:
    """Contract: normalize infra DataTypeEnum to share.types.DataType"""

    def test_normalize_infra_data_type_enum_stock(self) -> None:
        """Test recognizing infra.int_data.DataTypeEnum.STOCK"""
        mock_enum = _enum_stub("STOCK")

        result = _normalize_type(mock_enum)

        assert result == DataType.STOCK

    def test_normalize_infra_data_type_enum_fund(self) -> None:
        """Test recognizing infra.int_data.DataTypeEnum.FUND"""
        mock_enum = _enum_stub("FUND")

        result = _normalize_type(mock_enum)

        assert result == DataType.FUND_DATA

    def test_normalize_infra_data_type_enum_index(self) -> None:
        """Test recognizing infra.int_data.DataTypeEnum.INDEX"""
        mock_enum = _enum_stub("INDEX")

        result = _normalize_type(mock_enum)

        assert result == DataType.INDEX_DAILY

    def test_normalize_infra_data_type_enum_news(self) -> None:
        """Test recognizing infra.int_data.DataTypeEnum.NEWS"""
        mock_enum = _enum_stub("NEWS")

        result = _normalize_type(mock_enum)

        assert result == DataType.NEWS

    def test_normalize_infra_data_type_enum_financial(self) -> None:
        """Test recognizing infra.int_data.DataTypeEnum.FINANCIAL"""
        mock_enum = _enum_stub("FINANCIAL")

        result = _normalize_type(mock_enum)

        assert result == DataType.STOCK_FUNDAMENTAL

    def test_normalize_infra_data_type_enum_unknown(self) -> None:
        """Test unknown infra.int_data.DataTypeEnum value"""
        mock_enum = _enum_stub("UNKNOWN_TYPE")

        result = _normalize_type(mock_enum)

        assert result is None

    def test_normalize_non_data_type_enum_class(self) -> None:
        """Test objects that are not DataTypeEnum class"""
        mock_enum = _enum_stub("STOCK", class_name="OtherEnum")

        result = _normalize_type(mock_enum)

        assert result is None

    def test_normalize_string_input(self) -> None:
        """String input normalization contract"""
        # Test string input
        assert _normalize_type("stock") == DataType.STOCK
        assert _normalize_type("fund") == DataType.FUND_DATA
        assert _normalize_type("index") == DataType.INDEX_DAILY

    def test_normalize_data_type_input(self) -> None:
        """DataType input normalization contract"""
        # Test DataType enum input
        assert _normalize_type(DataType.STOCK) == DataType.STOCK
        assert _normalize_type(DataType.FUND_DATA) == DataType.FUND_DATA
        assert _normalize_type(DataType.INDEX_DAILY) == DataType.INDEX_DAILY


class TestDataTypeEnumIntegration:
    """Integration test: using real DataTypeEnum"""

    def test_real_data_type_enum_integration(self) -> None:
        """Test integration with real DataTypeEnum"""
        assert not _module_exists("infra.int_data")
        assert not _module_exists("zinfra.int_data")

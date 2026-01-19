#!/usr/bin/env python3
"""
Test unified_data_type_manager.normalize_type contract

Purpose:
- Accept multiple input shapes (DataTypeEnum / DataType / string) and normalize to share.types.DataType.
- Keep this as a stable contract test; naming avoids migration-era wording.
"""

from unittest.mock import Mock

import pytest

from share.types import DataType
from zinfra.config.unified_data_type_manager import unified_data_type_manager


class TestUnifiedDataTypeManagerEnumContract:
    """Contract: normalize infra DataTypeEnum to share.types.DataType"""

    def test_normalize_infra_data_type_enum_stock(self):
        """Test recognizing infra.int_data.DataTypeEnum.STOCK"""
        # Mock DataTypeEnum.STOCK
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'STOCK'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result == DataType.STOCK

    def test_normalize_infra_data_type_enum_fund(self):
        """Test recognizing infra.int_data.DataTypeEnum.FUND"""
        # Mock DataTypeEnum.FUND
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'FUND'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result == DataType.FUND_DATA

    def test_normalize_infra_data_type_enum_index(self):
        """Test recognizing infra.int_data.DataTypeEnum.INDEX"""
        # Mock DataTypeEnum.INDEX
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'INDEX'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result == DataType.INDEX_DAILY

    def test_normalize_infra_data_type_enum_news(self):
        """Test recognizing infra.int_data.DataTypeEnum.NEWS"""
        # Mock DataTypeEnum.NEWS
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'NEWS'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result == DataType.NEWS

    def test_normalize_infra_data_type_enum_financial(self):
        """Test recognizing infra.int_data.DataTypeEnum.FINANCIAL"""
        # Mock DataTypeEnum.FINANCIAL
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'FINANCIAL'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result == DataType.STOCK_FUNDAMENTAL

    def test_normalize_infra_data_type_enum_unknown(self):
        """Test unknown infra.int_data.DataTypeEnum value"""
        # Mock unknown DataTypeEnum
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'UNKNOWN_TYPE'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result is None

    def test_normalize_non_data_type_enum_class(self):
        """Test objects that are not DataTypeEnum class"""
        # Mock enum from other class
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'OtherEnum'
        mock_enum.name = 'STOCK'

        result = unified_data_type_manager.normalize_type(mock_enum)

        assert result is None

    def test_normalize_string_input(self):
        """String input normalization contract"""
        # Test string input
        assert unified_data_type_manager.normalize_type("stock") == DataType.STOCK
        assert unified_data_type_manager.normalize_type("fund") == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type("index") == DataType.INDEX_DAILY

    def test_normalize_data_type_input(self):
        """DataType input normalization contract"""
        # Test DataType enum input
        assert unified_data_type_manager.normalize_type(DataType.STOCK) == DataType.STOCK
        assert unified_data_type_manager.normalize_type(DataType.FUND_DATA) == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type(DataType.INDEX_DAILY) == DataType.INDEX_DAILY


class TestDataTypeEnumIntegration:
    """Integration test: using real DataTypeEnum"""

    def test_real_data_type_enum_integration(self):
        """Test integration with real DataTypeEnum"""
        try:
            from zinfra.interfaces.i_data_download_service import DataTypeEnum

            # Test real DataTypeEnum enum
            assert unified_data_type_manager.normalize_type(DataTypeEnum.STOCK) == DataType.STOCK
            assert unified_data_type_manager.normalize_type(DataTypeEnum.FUND) == DataType.FUND_DATA
            assert unified_data_type_manager.normalize_type(DataTypeEnum.INDEX) == DataType.INDEX_DAILY
            assert unified_data_type_manager.normalize_type(DataTypeEnum.NEWS) == DataType.NEWS

        except ImportError:
            pytest.skip("infra.int_data.i_data_download_service module not available")

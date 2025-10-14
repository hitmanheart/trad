#!/usr/bin/env python3
"""
Test unified data type manager enum compatibility
Specialized testing for infra.int_data.DataTypeEnum support
"""

from unittest.mock import Mock

import pytest

from share.types.data_types import DataType
from zinfra.config.unified_data_type_manager import unified_data_type_manager


class TestUnifiedDataTypeManagerEnumCompatibility:
    """Test unified data type manager enum compatibility"""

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

    def test_normalize_backward_compatibility_string(self):
        """Test backward compatible string input still works"""
        # Test string input
        assert unified_data_type_manager.normalize_type("stock") == DataType.STOCK
        assert unified_data_type_manager.normalize_type("fund") == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type("index") == DataType.INDEX_DAILY

    def test_normalize_backward_compatibility_data_type(self):
        """Test backward compatible DataType input still works"""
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

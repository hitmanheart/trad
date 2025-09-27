#!/usr/bin/env python3
"""
测试统一数据类型管理器的枚举兼容性

专门测试对 infra.int_data.DataTypeEnum 的支持
"""

from unittest.mock import Mock

import pytest

from core.config.unified_data_type_manager import unified_data_type_manager
from trad_data.data_type_definitions import DataType


class TestUnifiedDataTypeManagerEnumCompatibility:
    """测试统一数据类型管理器的枚举兼容性"""

    def test_normalize_infra_data_type_enum_stock(self):
        """测试识别 infra.int_data.DataTypeEnum.STOCK"""
        # 模拟 DataTypeEnum.STOCK
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'STOCK'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result == DataType.STOCK
        
    def test_normalize_infra_data_type_enum_fund(self):
        """测试识别 infra.int_data.DataTypeEnum.FUND"""
        # 模拟 DataTypeEnum.FUND
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'FUND'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result == DataType.FUND_DATA
        
    def test_normalize_infra_data_type_enum_index(self):
        """测试识别 infra.int_data.DataTypeEnum.INDEX"""
        # 模拟 DataTypeEnum.INDEX
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'INDEX'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result == DataType.INDEX_DAILY
        
    def test_normalize_infra_data_type_enum_news(self):
        """测试识别 infra.int_data.DataTypeEnum.NEWS"""
        # 模拟 DataTypeEnum.NEWS
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'NEWS'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result == DataType.NEWS
        
    def test_normalize_infra_data_type_enum_financial(self):
        """测试识别 infra.int_data.DataTypeEnum.FINANCIAL"""
        # 模拟 DataTypeEnum.FINANCIAL
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'FINANCIAL'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result == DataType.STOCK_FUNDAMENTAL
        
    def test_normalize_infra_data_type_enum_unknown(self):
        """测试未知的 infra.int_data.DataTypeEnum 值"""
        # 模拟未知的 DataTypeEnum
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'DataTypeEnum'
        mock_enum.name = 'UNKNOWN_TYPE'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result is None
        
    def test_normalize_non_data_type_enum_class(self):
        """测试非 DataTypeEnum 类的对象"""
        # 模拟其他类的枚举
        mock_enum = Mock()
        mock_enum.__class__.__name__ = 'OtherEnum'
        mock_enum.name = 'STOCK'
        
        result = unified_data_type_manager.normalize_type(mock_enum)
        
        assert result is None
        
    def test_normalize_backward_compatibility_string(self):
        """测试向后兼容的字符串输入仍然工作"""
        # 测试字符串输入
        assert unified_data_type_manager.normalize_type("stock") == DataType.STOCK
        assert unified_data_type_manager.normalize_type("fund") == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type("index") == DataType.INDEX_DAILY
        
    def test_normalize_backward_compatibility_data_type(self):
        """测试向后兼容的 DataType 输入仍然工作"""
        # 测试 DataType 枚举输入
        assert unified_data_type_manager.normalize_type(DataType.STOCK) == DataType.STOCK
        assert unified_data_type_manager.normalize_type(DataType.FUND_DATA) == DataType.FUND_DATA
        assert unified_data_type_manager.normalize_type(DataType.INDEX_DAILY) == DataType.INDEX_DAILY


class TestDataTypeEnumIntegration:
    """集成测试：使用真实的 DataTypeEnum"""
    
    def test_real_data_type_enum_integration(self):
        """测试与真实 DataTypeEnum 的集成"""
        try:
            from infra.int_data.i_data_download_service import DataTypeEnum
            
            # 测试真实的 DataTypeEnum 枚举
            assert unified_data_type_manager.normalize_type(DataTypeEnum.STOCK) == DataType.STOCK
            assert unified_data_type_manager.normalize_type(DataTypeEnum.FUND) == DataType.FUND_DATA
            assert unified_data_type_manager.normalize_type(DataTypeEnum.INDEX) == DataType.INDEX_DAILY
            assert unified_data_type_manager.normalize_type(DataTypeEnum.NEWS) == DataType.NEWS
            
        except ImportError:
            pytest.skip("infra.int_data.i_data_download_service 模块不可用")
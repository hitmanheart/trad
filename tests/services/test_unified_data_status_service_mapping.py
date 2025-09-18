#!/usr/bin/env python3
"""测试UnifiedDataStatusService的数据类型映射功能"""

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest

from core.exceptions import UnknownGapDataTypeError
from services.unified_data_status_service import (
    DataStatusInfo,
    DataStatusLevel,
    UnifiedDataStatusService,
)


class TestUnifiedDataStatusServiceMapping:
    """测试数据类型映射功能"""

    @pytest.fixture
    def service(self):
        """创建服务实例"""
        with patch("services.unified_data_status_service.get_gap_analysis_service"):
            with patch("services.unified_data_status_service.cache_strategy_manager"):
                return UnifiedDataStatusService()

    def test_known_type_mapping(self, service):
        """测试已知类型的映射"""
        # 测试基本映射
        assert service._map_data_type_to_gap_type("fund_data") == "FUND_DATA"
        assert service._map_data_type_to_gap_type("stock_daily") == "STOCK_DAILY"
        assert service._map_data_type_to_gap_type("stock_minute") == "STOCK_MINUTE"

    def test_unknown_type_skip_strategy(self, service):
        """测试未知类型的跳过策略"""
        # 设置跳过策略
        service.enable_skip_strategy = True
        service.allow_unknown_fallback = True

        result = service._map_data_type_to_gap_type("unknown_type")
        assert result == "SKIP"

    def test_unknown_type_exception_strategy(self, service):
        """测试未知类型的异常策略"""
        # 设置严格模式
        service.strict_mapping = True
        service.allow_unknown_fallback = False

        with pytest.raises(UnknownGapDataTypeError) as exc_info:
            service._map_data_type_to_gap_type("unknown_type")

        assert exc_info.value.data_type == "unknown_type"
        assert "fund_data" in exc_info.value.available_types

    def test_feature_flag_control(self, service):
        """测试feature flag控制"""
        # 测试严格模式
        service.strict_mapping = True
        result = service._map_data_type_to_gap_type("fund_data")
        assert result == "FUND_DATA"

    def test_create_skip_item(self, service):
        """测试跳过项创建"""
        skip_item = service._create_skip_item(
            data_type="unknown_type", reason="未知数据类型", trace_id="test-trace-123"
        )

        assert skip_item.data_type == "unknown_type"
        assert skip_item.reason == "未知数据类型"
        assert skip_item.trace_id == "test-trace-123"
        assert isinstance(skip_item.timestamp, datetime)

    @patch("services.unified_data_status_service.audit_logger")
    def test_analyze_data_status_and_gaps_integration(self, mock_audit_logger, service):
        """测试analyze_data_status_and_gaps方法集成"""
        # 模拟audit_logger.log方法
        mock_audit_logger.log = Mock()

        # 模拟缺口分析服务
        mock_gap_service = Mock()
        mock_result = Mock()
        mock_result.gaps = []
        mock_result.status_info = DataStatusInfo(
            status_level=DataStatusLevel.GOOD, message="数据完整"
        )
        mock_gap_service.analyze_gaps.return_value = mock_result

        service.gap_analysis_service = mock_gap_service
        service.cache_manager = Mock()
        service.cache_manager.get.return_value = None

        result = service.analyze_data_status_and_gaps(
            symbols=["000001"],
            data_type="fund_data",
            window_start="2024-01-01",
            window_end="2024-01-31",
            caller="test_caller",
            storage_key="test_key",
        )

        # 验证结果
        assert result is not None
        assert hasattr(result, "status_info")

    @patch("services.unified_data_status_service.audit_logger")
    def test_get_quick_status_integration(self, mock_audit_logger, service):
        """测试get_quick_status方法集成"""
        # 模拟audit_logger.log方法
        mock_audit_logger.log = Mock()

        # 模拟缓存管理器
        service.cache_manager = Mock()
        service.cache_manager.get.return_value = None

        result = service.get_quick_status(
            symbols=["000001"], data_type="fund_data", caller="test_caller", storage_key="test_key"
        )

        # 验证结果
        assert isinstance(result, DataStatusInfo)

    def test_load_feature_flags(self, service):
        """测试feature flags加载"""
        config_data = {
            "data_processing": {"ALLOW_UNKNOWN_DATA_TYPE_FALLBACK": True},
            "gap_analysis": {
                "STRICT_DATA_TYPE_MAPPING": False,
                "ENABLE_SKIP_STRATEGY": True,
                "ENABLE_AUDIT_LOGGING": False,
            },
        }

        # 测试加载
        with patch.object(Path, "exists", return_value=True):
            with patch("builtins.open", mock_open(read_data=json.dumps(config_data))):
                service._load_feature_flags()
                assert service.allow_unknown_fallback is True
                assert service.strict_mapping is False
                assert service.enable_skip_strategy is True
                assert service.enable_audit_logging is False

    def test_load_configurable_mappings(self, service):
        """测试配置化映射加载"""
        mapping_data = {"gap_data_type_mapping": {"custom_type": "CUSTOM_GAP_TYPE"}}

        # 测试加载
        with patch.object(Path, "exists", return_value=True):
            with patch("builtins.open", mock_open(read_data=json.dumps(mapping_data))):
                service._load_configurable_mappings()
                assert "custom_type" in service.DATA_TYPE_MAPPING
                assert service.DATA_TYPE_MAPPING["custom_type"] == "CUSTOM_GAP_TYPE"

    def test_case_insensitive_mapping(self, service):
        """测试大小写不敏感的映射"""
        assert service._map_data_type_to_gap_type("FUND_DATA") == "FUND_DATA"
        assert service._map_data_type_to_gap_type("Fund_Data") == "FUND_DATA"
        assert service._map_data_type_to_gap_type("fund_data") == "FUND_DATA"

    def test_whitespace_handling(self, service):
        """测试空白字符处理"""
        assert service._map_data_type_to_gap_type(" fund_data ") == "FUND_DATA"
        assert service._map_data_type_to_gap_type("\tfund_data\n") == "FUND_DATA"

    @patch("services.unified_data_status_service.audit_logger")
    def test_error_handling_and_audit_logging(self, mock_audit_logger, service):
        """测试错误处理和审计日志记录"""
        # 模拟audit_logger.log方法
        mock_audit_logger.log = Mock()

        # 设置严格模式
        service.strict_mapping = True
        service.allow_unknown_fallback = False

        # 测试异常情况
        with pytest.raises(UnknownGapDataTypeError):
            service._map_data_type_to_gap_type("invalid_type")


def mock_open(read_data=""):
    """模拟文件打开操作"""
    mock_file = MagicMock()
    mock_file.read.return_value = read_data
    mock_file.__enter__.return_value = mock_file
    return MagicMock(return_value=mock_file)

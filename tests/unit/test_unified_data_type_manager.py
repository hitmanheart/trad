#!/usr/bin/env python3
"""
统一数据类型管理器单元测试

测试统一数据类型管理器的核心功能，包括审计日志记录
"""

import unittest
from unittest.mock import patch

import pytest

from core.audit import audit_logger, generate_trace_id
from core.config.unified_data_type_manager import unified_data_type_manager
from trad_data.data_type_definitions import DataType


class TestUnifiedDataTypeManager(unittest.TestCase):
    """统一数据类型管理器测试类"""

    def test_normalize_type_with_audit(self):
        """测试类型标准化功能的审计日志记录"""
        trace_id = generate_trace_id()

        # 测试DataType枚举输入
        with patch.object(audit_logger, "log") as mock_audit:
            result = unified_data_type_manager.normalize_type(DataType.STOCK, trace_id=trace_id)

            # 验证返回结果
            self.assertEqual(result, DataType.STOCK)

            # 验证审计日志调用
            mock_audit.assert_called_once()
            call_args = mock_audit.call_args[1]
            self.assertEqual(call_args["stage"], "type_conversion")
            self.assertEqual(call_args["event"], "normalize_type")
            self.assertEqual(call_args["trace_id"], trace_id)
            self.assertIn("input_type", call_args["data"])
            self.assertIn("success", call_args["data"])

    def test_get_catalog_string(self):
        """测试获取catalog字符串"""
        result = unified_data_type_manager.get_catalog_string(DataType.STOCK)

        # 验证返回结果
        self.assertIsNotNone(result)
        self.assertEqual(result, DataType.STOCK.value)

        # 测试其他数据类型
        self.assertEqual(
            unified_data_type_manager.get_catalog_string(DataType.FUND_DATA),
            DataType.FUND_DATA.value,
        )

    def test_from_catalog_string(self):
        """测试从catalog字符串转换为DataType"""
        # 测试有效的catalog字符串
        result = unified_data_type_manager.from_catalog_string("stock")
        self.assertEqual(result, DataType.STOCK)

        result = unified_data_type_manager.from_catalog_string("fund_data")
        self.assertEqual(result, DataType.FUND_DATA)

        # 测试无效的字符串
        result = unified_data_type_manager.from_catalog_string("invalid_type")
        self.assertIsNone(result)

    def test_audit_trace_id_generation(self):
        """测试审计追踪ID的自动生成"""
        # 测试不传入trace_id时的自动生成
        with patch.object(audit_logger, "log") as mock_audit:
            result = unified_data_type_manager.normalize_type(DataType.FUND_DATA)

            # 验证审计日志调用
            mock_audit.assert_called_once()
            call_args = mock_audit.call_args[1]
            self.assertIsNotNone(call_args["trace_id"])
            self.assertTrue(len(call_args["trace_id"]) > 0)

    def test_audit_details_structure(self):
        """测试审计日志详情结构"""
        trace_id = generate_trace_id()

        with patch.object(audit_logger, "log") as mock_audit:
            unified_data_type_manager.normalize_type(DataType.NEWS, trace_id=trace_id)

            # 验证审计日志结构
            call_args = mock_audit.call_args[1]
            data = call_args["data"]

            # 验证必要字段
            self.assertIn("input_type", data)
            self.assertIn("result_type", data)
            self.assertIn("success", data)
            self.assertIn("conversion_method", data)

    def test_multiple_operations_same_trace(self):
        """测试同一trace_id下的多个操作"""
        trace_id = generate_trace_id()

        with patch.object(audit_logger, "log") as mock_audit:
            # 执行多个操作
            unified_data_type_manager.normalize_type(DataType.STOCK, trace_id=trace_id)
            unified_data_type_manager.get_catalog_string(DataType.STOCK)

            # 验证audit调用次数（只有normalize_type会记录审计日志）
            self.assertEqual(mock_audit.call_count, 1)

            # 验证调用使用了正确的trace_id
            call_args = mock_audit.call_args[1]
            self.assertEqual(call_args["trace_id"], trace_id)

    def test_error_handling_with_audit(self):
        """测试错误处理时的审计日志记录"""
        trace_id = generate_trace_id()

        with patch.object(audit_logger, "log") as mock_audit:
            # 测试无效输入
            result = unified_data_type_manager.normalize_type("invalid_type", trace_id=trace_id)

            # 验证返回None
            self.assertIsNone(result)

            # 验证审计日志记录了错误
            mock_audit.assert_called_once()
            call_args = mock_audit.call_args[1]
            data = call_args["data"]
            self.assertFalse(data["success"])

    def test_performance_impact(self):
        """测试审计日志功能的基本性能"""
        import time

        # 测试带审计的基本性能
        start_time = time.time()
        for _ in range(100):
            trace_id = generate_trace_id()
            unified_data_type_manager.normalize_type(DataType.STOCK, trace_id=trace_id)
        with_audit_time = time.time() - start_time

        # 审计功能应该在合理时间内完成（不超过1秒）
        self.assertLess(with_audit_time, 1.0)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

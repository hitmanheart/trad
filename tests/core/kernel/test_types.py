#!/usr/bin/env python3
"""核心内核类型定义测试模块

测试共享内核的类型定义，包括：
1. 基础数据类型测试
2. 枚举类型测试
3. 数据类和结构体测试
4. 类型验证和转换测试
5. 序列化和反序列化测试
6. 边界条件和类型安全测试"""

import dataclasses

import pytest

from share.types.data_types import DataType
from zcore.kernel.types import (
    CacheStrategy,
    DataStatus,
    # 基础枚举类型
    HealthStatus,
    OperationType,
    ServiceStatus,
    TaskStatus,
    # 数据结构
    ValidationIssue,
    ValidationLevel,
    ValidationReport,
    ValidationResultEnum,
)


class TestDataType:
    """测试数据类型枚举"""

    def test_data_type_values(self):
        """测试数据类型枚举值"""
        assert DataType.STOCK.value == "stock"
        assert DataType.STOCK_DAILY.value == "stock_daily"
        assert DataType.FUND_DATA.value == "fund_data"
        assert DataType.INDEX_DAILY.value == "index_daily"
        assert DataType.NEWS.value == "news"

    def test_data_type_str_representation(self):
        """测试数据类型字符串表示"""
        assert str(DataType.STOCK) == "stock"
        assert str(DataType.STOCK_DAILY) == "stock_daily"
        assert str(DataType.FUND_DATA) == "fund_data"

    def test_get_all_types(self):
        """测试获取所有数据类型"""
        all_types = DataType.get_all_types()
        assert isinstance(all_types, list)
        assert "stock" in all_types
        assert "fund_data" in all_types
        assert "news" in all_types

    def test_data_type_iteration(self):
        """测试数据类型枚举迭代"""
        data_types = list(DataType)
        assert len(data_types) > 0
        assert DataType.STOCK in data_types
        assert DataType.FUND_DATA in data_types


class TestDataStatus:
    """测试数据状态枚举"""

    def test_data_status_values(self):
        """测试数据状态枚举值"""
        assert DataStatus.COMPLETE.value == "complete"
        assert DataStatus.PARTIAL.value == "partial"
        assert DataStatus.MISSING.value == "missing"
        assert DataStatus.ERROR.value == "error"
        assert DataStatus.UNKNOWN.value == "unknown"

    def test_data_status_str_representation(self):
        """测试数据状态字符串表示"""
        assert str(DataStatus.COMPLETE) == "complete"
        assert str(DataStatus.ERROR) == "error"
        assert str(DataStatus.UNKNOWN) == "unknown"


class TestHealthStatus:
    """测试健康状态枚举"""

    def test_health_status_values(self):
        """测试健康状态枚举值"""
        assert HealthStatus.HEALTHY.value == "healthy"
        assert HealthStatus.WARNING.value == "warning"
        assert HealthStatus.ERROR.value == "error"
        assert HealthStatus.UNKNOWN.value == "unknown"

    def test_health_status_str_representation(self):
        """测试健康状态字符串表示"""
        assert str(HealthStatus.HEALTHY) == "healthy"
        assert str(HealthStatus.WARNING) == "warning"


class TestServiceStatus:
    """测试服务状态枚举"""

    def test_service_status_values(self):
        """测试服务状态枚举值"""
        assert ServiceStatus.STARTING.value == "starting"
        assert ServiceStatus.RUNNING.value == "running"
        assert ServiceStatus.STOPPING.value == "stopping"
        assert ServiceStatus.STOPPED.value == "stopped"
        assert ServiceStatus.ERROR.value == "error"
        assert ServiceStatus.UNKNOWN.value == "unknown"

    def test_service_status_str_representation(self):
        """测试服务状态字符串表示"""
        assert str(ServiceStatus.RUNNING) == "running"
        assert str(ServiceStatus.STOPPED) == "stopped"


class TestTaskStatus:
    """测试任务状态枚举"""

    def test_task_status_values(self):
        """测试任务状态枚举值"""
        assert TaskStatus.PENDING.value == "pending"
        assert TaskStatus.RUNNING.value == "running"
        assert TaskStatus.COMPLETED.value == "completed"
        assert TaskStatus.FAILED.value == "failed"
        assert TaskStatus.CANCELLED.value == "cancelled"

    def test_task_status_str_representation(self):
        """测试任务状态字符串表示"""
        assert str(TaskStatus.PENDING) == "pending"
        assert str(TaskStatus.COMPLETED) == "completed"


class TestOperationType:
    """测试操作类型枚举"""

    def test_operation_type_values(self):
        """测试操作类型枚举值"""
        assert OperationType.CREATE.value == "create"
        assert OperationType.READ.value == "read"
        assert OperationType.UPDATE.value == "update"
        assert OperationType.DELETE.value == "delete"
        assert OperationType.VALIDATE.value == "validate"
        assert OperationType.SYNC.value == "sync"

    def test_operation_type_str_representation(self):
        """测试操作类型字符串表示"""
        assert str(OperationType.CREATE) == "create"
        assert str(OperationType.UPDATE) == "update"


class TestCacheStrategy:
    """测试缓存策略枚举"""

    def test_cache_strategy_values(self):
        """测试缓存策略枚举值"""
        assert CacheStrategy.MEMORY_ONLY.value == "memory_only"
        assert CacheStrategy.FILE_ONLY.value == "file_only"
        assert CacheStrategy.MEMORY_AND_FILE.value == "memory_and_file"
        assert CacheStrategy.REDIS_ONLY.value == "redis_only"
        assert CacheStrategy.MULTI_LEVEL.value == "multi_level"

    def test_cache_strategy_str_representation(self):
        """测试缓存策略字符串表示"""
        assert str(CacheStrategy.MEMORY_ONLY) == "memory_only"
        assert str(CacheStrategy.MULTI_LEVEL) == "multi_level"


class TestValidationLevel:
    """测试验证级别枚举"""

    def test_validation_level_values(self):
        """测试验证级别枚举值"""
        assert ValidationLevel.BASIC.value == "basic"
        assert ValidationLevel.COMPREHENSIVE.value == "comprehensive"
        assert ValidationLevel.STRICT.value == "strict"
        assert ValidationLevel.NORMAL.value == "normal"
        assert ValidationLevel.LOOSE.value == "loose"

    def test_validation_level_str_representation(self):
        """测试验证级别字符串表示"""
        assert str(ValidationLevel.BASIC) == "ValidationLevel.BASIC"
        assert str(ValidationLevel.STRICT) == "ValidationLevel.STRICT"
        assert str(ValidationLevel.COMPREHENSIVE) == "ValidationLevel.COMPREHENSIVE"


class TestValidationResultEnum:
    """测试验证结果枚举"""

    def test_validation_result_values(self):
        """测试验证结果枚举值"""
        assert ValidationResultEnum.PASS.value == "pass"
        assert ValidationResultEnum.WARNING.value == "warning"
        assert ValidationResultEnum.ERROR.value == "error"

    def test_validation_result_str_representation(self):
        """测试验证结果字符串表示"""
        assert str(ValidationResultEnum.PASS) == "ValidationResultEnum.PASS"
        assert str(ValidationResultEnum.WARNING) == "ValidationResultEnum.WARNING"
        assert str(ValidationResultEnum.ERROR) == "ValidationResultEnum.ERROR"


class TestValidationIssue:
    """测试验证问题数据类"""

    def test_validation_issue_creation(self):
        """测试验证问题创建"""
        issue = ValidationIssue(
            level="error",
            category="data_quality",
            message="Missing required field",
            file_path="/path/to/file.csv",
        )

        assert issue.level == "error"
        assert issue.category == "data_quality"
        assert issue.message == "Missing required field"
        assert issue.file_path == "/path/to/file.csv"
        assert issue.details is None

    def test_validation_issue_with_details(self):
        """测试包含详细信息的验证问题"""
        details = {"field": "price", "expected": "float", "actual": "string"}

        issue = ValidationIssue(
            level="warning",
            category="type_mismatch",
            message="Type validation failed",
            details=details,
        )

        assert issue.level == "warning"
        assert issue.category == "type_mismatch"
        assert issue.details == details
        # 检查details不为None后再访问其属性
        if issue.details is not None:
            assert issue.details["field"] == "price"

    def test_validation_issue_frozen(self):
        """测试验证问题不可变性"""
        issue = ValidationIssue(level="error", category="test", message="Test message")

        # 验证数据类是frozen，尝试修改属性会抛出FrozenInstanceError
        with pytest.raises(dataclasses.FrozenInstanceError):
            object.__setattr__(issue, "level", "warning")


class TestValidationReport:
    """测试验证报告数据类"""

    def test_validation_report_creation(self):
        """测试验证报告创建"""
        issues = [
            ValidationIssue("error", "data_quality", "Missing field"),
            ValidationIssue("warning", "format", "Invalid format"),
        ]

        report = ValidationReport(
            total_files=10,
            passed_files=7,
            warning_files=2,
            error_files=1,
            issues=issues,
            summary={"total_issues": 2},
        )

        assert report.total_files == 10
        assert report.passed_files == 7
        assert report.warning_files == 2
        assert report.error_files == 1
        assert len(report.issues) == 2
        assert report.summary["total_issues"] == 2

    def test_validation_report_auto_properties(self):
        """测试验证报告自动计算属性"""
        report = ValidationReport(
            total_files=10, passed_files=8, warning_files=1, error_files=1, issues=[], summary={}
        )

        # 测试自动计算的属性
        assert report.is_valid is False  # 有错误文件
        assert report.quality_score == 80.0  # 8/10 * 100
        assert report.has_errors is True
        assert report.has_warnings is True

    def test_validation_report_no_errors(self):
        """测试无错误的验证报告"""
        report = ValidationReport(
            total_files=5, passed_files=4, warning_files=1, error_files=0, issues=[], summary={}
        )

        assert report.is_valid is True  # 无错误文件
        assert report.has_errors is False
        assert report.has_warnings is True
        assert report.quality_score == 80.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

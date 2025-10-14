#!/usr/bin/env python3
"""核心内核测试模块

包含对共享内核组件的全面测试?- 异常处理测试 (test_exceptions.py)
- 类型定义测试 (test_types.py)
"""

__version__ = "1.0.0"
__author__ = "Trading System Team"

# 测试模块导入
from .test_exceptions import (
    TestAuthenticationError,
    TestBaseError,
    TestBoundaryConditions,
    TestCacheError,
    TestConfigurationError,
    TestDatabaseError,
    TestExceptionHierarchy,
    TestExceptionSerialization,
    TestNetworkError,
    TestServiceError,
    TestValidationError,
)
from .test_types import (
    TestCacheStrategy,
    TestDataStatus,
    TestDataType,
    TestHealthStatus,
    TestOperationType,
    TestServiceStatus,
    TestTaskStatus,
    TestValidationIssue,
    TestValidationLevel,
    TestValidationReport,
    TestValidationResultEnum,
)

__all__ = [
    # 异常测试?
    "TestBaseError",
    "TestValidationError",
    "TestConfigurationError",
    "TestServiceError",
    # "TestDataError",  # 移除未使用的导入
    "TestCacheError",
    "TestDatabaseError",
    "TestNetworkError",
    "TestAuthenticationError",
    "TestExceptionHierarchy",
    "TestBoundaryConditions",
    "TestExceptionSerialization",
    # 类型测试?
    "TestDataType",
    "TestDataStatus",
    "TestHealthStatus",
    "TestServiceStatus",
    "TestTaskStatus",
    "TestOperationType",
    "TestCacheStrategy",
    "TestValidationLevel",
    "TestValidationResultEnum",
    "TestValidationIssue",
    "TestValidationReport",
]

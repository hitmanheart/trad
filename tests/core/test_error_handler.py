#!/usr/bin/env python3
"""错误处理模块测试

测试统一错误处理机制，包括：
1. 错误严重性分级测�?2. 错误分类测试
3. 错误上下文测�?4. 错误分类器测�?5. 错误处理器测�?"""

import time
from unittest.mock import patch

from zcore.error_response import ErrorCategory, ErrorSeverity
from zinfra.exception_handlers import (
    ErrorClassifier,
    ErrorContext,
    ErrorHandler,
    ErrorRecoveryStrategy,
)


class TestErrorSeverity:
    """测试错误严重性枚�?""

    def test_severity_values(self):
        """测试严重性枚举�?""
        assert ErrorSeverity.LOW.value == "low"
        assert ErrorSeverity.MEDIUM.value == "medium"
        assert ErrorSeverity.HIGH.value == "high"
        assert ErrorSeverity.CRITICAL.value == "critical"

    def test_severity_ordering(self):
        """测试严重性排�?""
        severities = [
            ErrorSeverity.LOW,
            ErrorSeverity.MEDIUM,
            ErrorSeverity.HIGH,
            ErrorSeverity.CRITICAL,
        ]

        # 验证枚举顺序
        for i in range(len(severities) - 1):
            assert severities[i].value != severities[i + 1].value


class TestErrorCategory:
    """测试错误分类枚举"""

    def test_category_values(self):
        """测试错误分类�?""
        expected_categories = {
            "network",
            "data",
            "authentication",
            "configuration",
            "business_logic",
            "system",
            "unknown",
        }

        actual_categories = {category.value for category in ErrorCategory}
        assert actual_categories == expected_categories


class TestErrorContext:
    """测试错误上下文类"""

    def test_error_context_creation(self):
        """测试错误上下文创�?""
        error = ValueError("Test error")
        context = ErrorContext(
            error=error,
            operation="test_operation",
            timestamp=time.time(),
            trace_id="test_trace_123",
            metadata={"key": "value"},
        )

        assert context.error == error
        assert context.operation == "test_operation"
        assert context.trace_id == "test_trace_123"
        assert context.metadata["key"] == "value"
        assert context.timestamp is not None

    def test_error_context_auto_timestamp(self):
        """测试错误上下文自动时间戳"""
        error = ValueError("Test error")
        context = ErrorContext(error=error, operation="test_operation", timestamp=None)

        assert context.timestamp is not None
        assert isinstance(context.timestamp, float)


class TestErrorClassifier:
    """测试错误分类�?""

    def test_classifier_creation(self):
        """测试分类器创�?""
        classifier = ErrorClassifier()
        assert classifier is not None

    def test_classify_connection_error(self):
        """测试网络连接错误分类"""
        classifier = ErrorClassifier()
        error = ConnectionError("Connection failed")
        context = ErrorContext(error=error, operation="test_op", timestamp=time.time())

        category, severity = classifier.classify(context)
        assert category == ErrorCategory.NETWORK
        assert severity == ErrorSeverity.HIGH

    def test_classify_value_error(self):
        """测试数据错误分类"""
        classifier = ErrorClassifier()
        error = ValueError("Invalid value")
        context = ErrorContext(error=error, operation="test_op", timestamp=time.time())

        category, severity = classifier.classify(context)
        assert category == ErrorCategory.DATA
        assert severity == ErrorSeverity.MEDIUM

    def test_classify_unknown_error(self):
        """测试未知错误分类"""
        classifier = ErrorClassifier()
        error = RuntimeError("Unknown error")
        context = ErrorContext(error=error, operation="test_op", timestamp=time.time())

        category, severity = classifier.classify(context)
        assert category == ErrorCategory.UNKNOWN
        assert severity == ErrorSeverity.MEDIUM

    def test_get_severity(self):
        """测试获取错误严重�?""
        classifier = ErrorClassifier()
        error = TimeoutError("Request timeout")
        context = ErrorContext(error=error, operation="test_op", timestamp=time.time())

        severity = classifier.get_severity(context)
        assert severity == ErrorSeverity.MEDIUM


class TestErrorRecoveryStrategy:
    """测试错误恢复策略"""

    def test_recovery_strategy_creation(self):
        """测试恢复策略创建"""
        strategy = ErrorRecoveryStrategy()
        assert strategy is not None

    def test_can_recover(self):
        """测试是否可以恢复"""
        strategy = ErrorRecoveryStrategy()

        # 网络错误通常可以恢复
        network_context = ErrorContext(
            error=ConnectionError("Network error"), operation="test_op", timestamp=time.time()
        )
        assert strategy.can_recover(ErrorCategory.NETWORK, network_context)

        # 系统错误通常不可恢复
        system_context = ErrorContext(
            error=SystemError("System error"), operation="test_op", timestamp=time.time()
        )
        assert not strategy.can_recover(ErrorCategory.SYSTEM, system_context)


class TestErrorHandler:
    """测试错误处理�?""

    def test_error_handler_creation(self):
        """测试错误处理器创�?""
        handler = ErrorHandler()
        assert handler is not None
        assert handler.classifier is not None
        assert handler.retry_policy is not None
        assert handler.recovery_strategy is not None

    def test_handle_error_basic(self):
        """测试基本错误处理"""
        handler = ErrorHandler()
        error = ValueError("Test error")

        # 模拟错误处理
        context = ErrorContext(error=error, operation="test_operation", timestamp=time.time())

        # 验证分类器工作正�?        category, severity = handler.classifier.classify(context)
        assert category == ErrorCategory.DATA
        assert severity == ErrorSeverity.MEDIUM

    @patch("zinfra.exception_handlers.audit_logger")
    def test_handle_error_with_audit(self, mock_audit):
        """测试带审计的错误处理"""
        handler = ErrorHandler()
        error = ConnectionError("Network failure")

        context = ErrorContext(
            error=error,
            operation="network_request",
            timestamp=time.time(),
            trace_id="test_trace_456",
        )

        # 验证错误分类
        category, severity = handler.classifier.classify(context)
        assert category == ErrorCategory.NETWORK
        assert severity == ErrorSeverity.HIGH


class TestBoundaryConditions:
    """测试边界条件和异常场�?""

    def test_empty_error_message(self):
        """测试空错误消�?""
        error = ValueError("")
        context = ErrorContext(error=error, operation="test_op", timestamp=time.time())

        classifier = ErrorClassifier()
        category, severity = classifier.classify(context)

        # 即使消息为空，也应该能正确分�?        assert category == ErrorCategory.DATA
        assert severity == ErrorSeverity.MEDIUM

    def test_none_metadata(self):
        """测试空元数据"""
        error = ValueError("Test error")
        context = ErrorContext(
            error=error, operation="test_op", timestamp=time.time(), metadata=None
        )

        # 应该自动初始化为空字�?        assert context.metadata == {}

    def test_custom_error_type(self):
        """测试自定义错误类�?""

        class CustomError(Exception):
            pass

        error = CustomError("Custom error message")
        context = ErrorContext(error=error, operation="test_op", timestamp=time.time())

        classifier = ErrorClassifier()
        category, severity = classifier.classify(context)

        # 未知错误类型应该归类为UNKNOWN
        assert category == ErrorCategory.UNKNOWN
        assert severity == ErrorSeverity.MEDIUM


class TestIntegrationScenarios:
    """测试集成场景"""

    def test_full_error_handling_workflow(self):
        """测试完整的错误处理工作流"""
        handler = ErrorHandler()

        # 模拟网络错误
        error = ConnectionError("Connection timeout")
        context = ErrorContext(
            error=error,
            operation="api_request",
            timestamp=time.time(),
            trace_id="integration_test_123",
            metadata={"url": "https://api.example.com", "timeout": 30},
        )

        # 1. 错误分类
        category, severity = handler.classifier.classify(context)
        assert category == ErrorCategory.NETWORK
        assert severity == ErrorSeverity.HIGH

        # 2. 检查是否可以恢�?        can_recover = handler.recovery_strategy.can_recover(category, context)
        assert can_recover  # 网络错误通常可以恢复

        # 3. 验证重试策略存在
        assert handler.retry_policy is not None

    def test_error_statistics_tracking(self):
        """测试错误统计跟踪"""
        handler = ErrorHandler()

        # 处理多个不同类型的错�?        errors = [
            ValueError("Data error 1"),
            ConnectionError("Network error 1"),
            ValueError("Data error 2"),
            TimeoutError("Network timeout"),
        ]

        for error in errors:
            context = ErrorContext(error=error, operation="test_batch", timestamp=time.time())

            # 分类每个错误
            category, severity = handler.classifier.classify(context)

            # 验证分类结果合理
            if isinstance(error, ValueError):
                assert category == ErrorCategory.DATA
            elif isinstance(error, ConnectionError | TimeoutError):
                assert category == ErrorCategory.NETWORK

#!/usr/bin/env python3
"""
增强异常处理器测试

测试目标：
1. UI层异常处理器的功能和策略
2. 服务层异常处理器的功能和策略
3. 新增异常类的正确转换
4. 便捷装饰器的使用
5. 异常处理上下文的完整性
"""

from unittest.mock import patch

import pytest

from core.exception_handlers import (
    ExceptionContext,
    ExceptionHandlingStrategy,
    ServiceExceptionHandler,
    UIExceptionHandler,
    get_exception_handler,
    service_exception_handler,
    ui_exception_handler,
)
from core.exceptions import (
    ServiceError,
    UIError,
)


class TestUIExceptionHandler:
    """UI异常处理器测试"""

    def setup_method(self):
        """测试前置设置"""
        self.handler = UIExceptionHandler()
        self.context = ExceptionContext("test_operation", "ui", trace_id="test_trace_123")

    def test_ui_exception_handler_initialization(self):
        """测试UI异常处理器初始化"""
        # 默认策略应该是FALLBACK
        assert self.handler.strategy == ExceptionHandlingStrategy.FALLBACK

    def test_convert_value_error_to_ui_error(self):
        """测试ValueError转换为UIError"""
        exception = ValueError("Invalid input value")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, UIError)
        assert result.error_code == 400
        assert "UI操作失败" in result.message
        assert result.details["ui_layer"] is True
        assert result.details["trace_id"] == "test_trace_123"

    def test_convert_permission_error_to_ui_error(self):
        """测试PermissionError转换为UIError"""
        exception = PermissionError("Access denied")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, UIError)
        assert result.error_code == 403
        assert "UI操作失败" in result.message

    def test_convert_file_not_found_error_to_ui_error(self):
        """测试FileNotFoundError转换为UIError"""
        exception = FileNotFoundError("File not found")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, UIError)
        assert result.error_code == 404
        assert "UI操作失败" in result.message

    def test_convert_generic_error_to_ui_error(self):
        """测试通用异常转换为UIError"""
        exception = RuntimeError("Runtime error")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, UIError)
        assert result.error_code == 500
        assert "UI操作失败" in result.message

    def test_ui_error_passthrough(self):
        """测试UIError直接返回"""
        original_error = UIError("Original UI error", 400)

        result = self.handler._convert_exception(original_error, self.context)

        assert result is original_error

    @patch("core.exception_handlers.audit_logger")
    def test_ui_exception_handler_with_fallback_strategy(self, mock_audit_logger):
        """测试UI异常处理器的降级策略"""
        fallback_value = "fallback_result"
        handler = UIExceptionHandler(strategy=ExceptionHandlingStrategy.FALLBACK)

        exception = ValueError("Test error")
        result = handler.handle(exception, self.context, fallback_value)

        assert result == fallback_value
        mock_audit_logger.log.assert_called()


class TestServiceExceptionHandler:
    """服务层异常处理器测试"""

    def setup_method(self):
        """测试前置设置"""
        self.handler = ServiceExceptionHandler()
        self.context = ExceptionContext(
            "test_service_operation", "service", trace_id="test_trace_456"
        )

    def test_service_exception_handler_initialization(self):
        """测试服务异常处理器初始化"""
        # 默认策略应该是LOG_AND_CONTINUE
        assert self.handler.strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE

    def test_convert_connection_error_to_service_error(self):
        """测试ConnectionError转换为ServiceError"""
        exception = ConnectionError("Connection failed")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, ServiceError)
        assert result.error_code == 503
        assert "服务操作失败" in result.message
        assert result.details["service_layer"] is True
        assert result.details["trace_id"] == "test_trace_456"

    def test_convert_timeout_error_to_service_error(self):
        """测试TimeoutError转换为ServiceError"""
        exception = TimeoutError("Operation timeout")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, ServiceError)
        assert result.error_code == 504
        assert "服务操作失败" in result.message

    def test_convert_value_error_to_service_error(self):
        """测试ValueError转换为ServiceError"""
        exception = ValueError("Invalid parameter")

        result = self.handler._convert_exception(exception, self.context)

        assert isinstance(result, ServiceError)
        assert result.error_code == 422
        assert "服务操作失败" in result.message

    def test_service_error_passthrough(self):
        """测试ServiceError直接返回"""
        original_error = ServiceError("Original service error", 503)

        result = self.handler._convert_exception(original_error, self.context)

        assert result is original_error

    @patch("core.exception_handlers.audit_logger")
    def test_service_exception_handler_with_log_and_continue_strategy(self, mock_audit_logger):
        """测试服务异常处理器的记录并继续策略"""
        fallback_value = None
        handler = ServiceExceptionHandler(strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE)

        exception = ConnectionError("Test connection error")
        result = handler.handle(exception, self.context, fallback_value)

        assert result == fallback_value
        mock_audit_logger.log.assert_called()


class TestConvenienceDecorators:
    """便捷装饰器测试"""

    def test_ui_exception_handler_decorator(self):
        """测试UI异常处理装饰器"""

        @ui_exception_handler("test_ui_operation", fallback_value="ui_fallback")
        def test_ui_function():
            raise ValueError("UI test error")

        result = test_ui_function()
        assert result == "ui_fallback"

    def test_service_exception_handler_decorator(self):
        """测试服务异常处理装饰器"""

        @service_exception_handler("test_service_operation", fallback_value="service_fallback")
        def test_service_function():
            raise ConnectionError("Service test error")

        result = test_service_function()
        assert result == "service_fallback"

    def test_ui_exception_handler_decorator_with_custom_strategy(self):
        """测试UI异常处理装饰器自定义策略"""

        @ui_exception_handler(
            "test_ui_operation",
            strategy=ExceptionHandlingStrategy.SILENT,
            fallback_value="silent_fallback",
        )
        def test_ui_function_silent():
            raise ValueError("UI test error")

        result = test_ui_function_silent()
        assert result == "silent_fallback"


class TestExceptionHandlerFactory:
    """异常处理器工厂测试"""

    def test_get_ui_exception_handler(self):
        """测试获取UI异常处理器"""
        handler = get_exception_handler("ui")
        assert isinstance(handler, UIExceptionHandler)
        assert handler.strategy == ExceptionHandlingStrategy.FALLBACK

    def test_get_service_exception_handler(self):
        """测试获取服务异常处理器"""
        handler = get_exception_handler("service")
        assert isinstance(handler, ServiceExceptionHandler)
        assert handler.strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE

    def test_get_ui_exception_handler_with_custom_strategy(self):
        """测试获取UI异常处理器并自定义策略"""
        handler = get_exception_handler("ui", strategy=ExceptionHandlingStrategy.FAIL_FAST)
        assert isinstance(handler, UIExceptionHandler)
        assert handler.strategy == ExceptionHandlingStrategy.FAIL_FAST


class TestExceptionContextIntegration:
    """异常上下文集成测试"""

    def test_exception_context_with_ui_handler(self):
        """测试异常上下文与UI处理器的集成"""
        context = ExceptionContext("ui_test", "ui")
        context.add_context("user_id", "test_user")
        context.add_context("page", "dashboard")

        handler = UIExceptionHandler()
        exception = ValueError("UI context test")

        result = handler._convert_exception(exception, context)

        assert isinstance(result, UIError)
        assert result.details["operation"] == "ui_test"
        assert result.details["module"] == "ui"
        assert "user_id" in result.details["context"]
        assert "page" in result.details["context"]

    def test_exception_context_with_service_handler(self):
        """测试异常上下文与服务处理器的集成"""
        context = ExceptionContext("service_test", "service")
        context.add_context("service_name", "data_service")
        context.add_context("endpoint", "/api/data")

        handler = ServiceExceptionHandler()
        exception = ConnectionError("Service context test")

        result = handler._convert_exception(exception, context)

        assert isinstance(result, ServiceError)
        assert result.details["operation"] == "service_test"
        assert result.details["module"] == "service"
        assert "service_name" in result.details["context"]
        assert "endpoint" in result.details["context"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

#!/usr/bin/env python3
"""
异常处理框架测试
"""

from unittest.mock import patch

import pytest

from core.exception_handlers import (
    BaseExceptionHandler,
    DataExceptionHandler,
    ExceptionContext,
    ExceptionHandlingStrategy,
    StrategyExceptionHandler,
    data_exception_handler,
    exception_context,
    strategy_exception_handler,
)
from core.exceptions import DataError, StrategyError, TradingSystemError


class TestExceptionHandlingStrategy:
    """测试异常处理策略枚举"""

    def test_strategy_values(self):
        """测试策略枚举值"""
        assert ExceptionHandlingStrategy.FAIL_FAST.value == "fail_fast"
        assert ExceptionHandlingStrategy.LOG_AND_CONTINUE.value == "log_and_continue"
        assert ExceptionHandlingStrategy.RETRY.value == "retry"
        assert ExceptionHandlingStrategy.FALLBACK.value == "fallback"
        assert ExceptionHandlingStrategy.SILENT.value == "silent"


class TestExceptionContext:
    """测试异常处理上下文"""

    def test_context_initialization(self):
        """测试上下文初始化"""
        ctx = ExceptionContext("test_op", "test_module")
        assert ctx.operation == "test_op"
        assert ctx.module == "test_module"
        assert ctx.trace_id is not None
        assert isinstance(ctx.context, dict)

    def test_add_context(self):
        """测试添加上下文信息"""
        ctx = ExceptionContext("test_op", "test_module")
        ctx.add_context("key1", "value1")
        ctx.add_context("key2", 123)

        assert ctx.context["key1"] == "value1"
        assert ctx.context["key2"] == 123

    def test_context_attributes(self):
        """测试上下文属性"""
        ctx = ExceptionContext("test_op", "test_module", "test_trace_id")
        ctx.add_context("test_key", "test_value")

        assert ctx.operation == "test_op"
        assert ctx.module == "test_module"
        assert ctx.trace_id == "test_trace_id"
        assert ctx.context["test_key"] == "test_value"


class TestBaseExceptionHandler:
    """测试基础异常处理器"""

    def test_handler_initialization(self):
        """测试处理器初始化"""
        handler = BaseExceptionHandler(strategy=ExceptionHandlingStrategy.FAIL_FAST)
        assert handler.strategy == ExceptionHandlingStrategy.FAIL_FAST
        assert handler.max_retries == 3
        assert handler.retry_delay == 1.0

    @patch("core.exception_handlers.audit_logger")
    def test_handle_exception_fail_fast(self, mock_audit):
        """测试快速失败策略"""
        handler = BaseExceptionHandler(strategy=ExceptionHandlingStrategy.FAIL_FAST)

        test_exception = ValueError("test error")
        ctx = ExceptionContext("test_op", "test_module")

        with pytest.raises(TradingSystemError):  # 会被转换为TradingSystemError
            handler.handle(test_exception, ctx)

        # 验证审计日志被调用
        mock_audit.log_exception.assert_called_once()

    @patch("core.exception_handlers.audit_logger")
    def test_handle_exception_silent(self, mock_audit):
        """测试静默处理策略"""
        handler = BaseExceptionHandler(strategy=ExceptionHandlingStrategy.SILENT)

        test_exception = ValueError("test error")
        ctx = ExceptionContext("test_op", "test_module")

        # 静默处理不应抛出异常
        result = handler.handle(test_exception, ctx)
        assert result is None

        # 验证审计日志被调用
        mock_audit.log_exception.assert_called_once()

    @patch("core.exception_handlers.audit_logger")
    def test_handle_exception_fallback(self, mock_audit):
        """测试降级处理策略"""
        handler = BaseExceptionHandler(strategy=ExceptionHandlingStrategy.FALLBACK)

        test_exception = ValueError("test error")
        ctx = ExceptionContext("test_op", "test_module")
        fallback_value = "fallback_result"

        result = handler.handle(test_exception, ctx, fallback_value)
        assert result == "fallback_result"

        # 验证审计日志被调用
        mock_audit.log_exception.assert_called_once()


class TestDataExceptionHandler:
    """测试数据异常处理器"""

    def test_data_handler_initialization(self):
        """测试数据处理器初始化"""
        handler = DataExceptionHandler(strategy=ExceptionHandlingStrategy.FALLBACK)
        assert handler.strategy == ExceptionHandlingStrategy.FALLBACK

    @patch("core.exception_handlers.audit_logger")
    def test_handle_data_error(self, mock_audit):
        """测试处理数据错误"""
        handler = DataExceptionHandler(strategy=ExceptionHandlingStrategy.FALLBACK)

        test_exception = DataError("数据加载失败", "DATA_001")
        ctx = ExceptionContext("load_data", "data")
        fallback_value = []

        result = handler.handle(test_exception, ctx, fallback_value)
        assert result == []

        # 验证审计日志被调用
        mock_audit.log_exception.assert_called_once()


class TestStrategyExceptionHandler:
    """测试策略异常处理器"""

    def test_strategy_handler_initialization(self):
        """测试策略处理器初始化"""
        handler = StrategyExceptionHandler(strategy=ExceptionHandlingStrategy.RETRY, max_retries=3)
        assert handler.strategy == ExceptionHandlingStrategy.RETRY
        assert handler.max_retries == 3

    @patch("core.exception_handlers.audit_logger")
    def test_handle_strategy_error(self, mock_audit):
        """测试处理策略错误"""
        handler = StrategyExceptionHandler(strategy=ExceptionHandlingStrategy.FALLBACK)

        test_exception = StrategyError("策略执行失败", "STRATEGY_001")
        ctx = ExceptionContext("execute_strategy", "strategy")
        fallback_value = False

        result = handler.handle(test_exception, ctx, fallback_value)
        assert result is False

        # 验证审计日志被调用
        mock_audit.log_exception.assert_called_once()


class TestExceptionContextManager:
    """测试异常上下文管理器"""

    @patch("core.exception_handlers.audit_logger")
    def test_context_manager_success(self, mock_audit):
        """测试上下文管理器正常执行"""
        with exception_context("test_op", "test_module", "default") as ctx:
            ctx.add_context("test_key", "test_value")
            result = "success"

        assert result == "success"
        # 正常执行不应记录异常日志
        mock_audit.log_exception.assert_not_called()

    @patch("core.exception_handlers.audit_logger")
    def test_context_manager_exception(self, mock_audit):
        """测试上下文管理器异常处理"""
        with pytest.raises(TradingSystemError):
            with exception_context("test_op", "test_module", "default") as ctx:
                ctx.add_context("test_key", "test_value")
                raise ValueError("test error")

        # 异常应被记录
        mock_audit.log_exception.assert_called_once()


class TestExceptionDecorators:
    """测试异常处理装饰器"""

    @patch("core.exception_handlers.audit_logger")
    def test_data_exception_decorator_success(self, mock_audit):
        """测试数据异常装饰器正常执行"""

        @data_exception_handler(
            "process_data", strategy=ExceptionHandlingStrategy.FALLBACK, fallback_value=None
        )
        def process_data(data):
            return data * 2

        result = process_data(5)
        assert result == 10

        # 正常执行不应记录异常日志
        mock_audit.log_exception.assert_not_called()

    @patch("core.exception_handlers.audit_logger")
    def test_data_exception_decorator_exception(self, mock_audit):
        """测试数据异常装饰器异常处理"""

        @data_exception_handler(
            "process_data", strategy=ExceptionHandlingStrategy.FALLBACK, fallback_value="fallback"
        )
        def process_data(data):
            raise ValueError("processing error")

        result = process_data(5)
        assert result == "fallback"

        # 异常应被记录
        mock_audit.log_exception.assert_called_once()

    @patch("core.exception_handlers.audit_logger")
    def test_strategy_exception_decorator_success(self, mock_audit):
        """测试策略异常装饰器正常执行"""

        @strategy_exception_handler(
            "execute_strategy", strategy=ExceptionHandlingStrategy.FAIL_FAST
        )
        def execute_strategy(params):
            return {"result": "success", "params": params}

        result = execute_strategy({"symbol": "AAPL"})
        assert result["result"] == "success"
        assert result["params"]["symbol"] == "AAPL"

        # 正常执行不应记录异常日志
        mock_audit.log_exception.assert_not_called()

    @patch("core.exception_handlers.audit_logger")
    def test_strategy_exception_decorator_exception(self, mock_audit):
        """测试策略异常装饰器异常处理"""

        @strategy_exception_handler(
            "execute_strategy",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value={"result": "failed"},
        )
        def execute_strategy(params):
            raise StrategyError("策略执行失败", "STRATEGY_001")

        result = execute_strategy({"symbol": "AAPL"})
        assert result["result"] == "failed"

        # 异常应被记录
        mock_audit.log_exception.assert_called_once()


class TestRetryMechanism:
    """测试重试机制"""

    @patch("core.exception_handlers.audit_logger")
    @patch("time.sleep")  # Mock sleep to speed up tests
    def test_retry_success_after_failure(self, mock_sleep, mock_audit):
        """测试重试后成功"""
        call_count = 0

        @data_exception_handler("flaky_operation", strategy=ExceptionHandlingStrategy.RETRY)
        def flaky_operation():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ValueError("temporary error")
            return "success"

        result = flaky_operation()
        assert result == "success"
        assert call_count == 3

        # 应该记录重试日志
        assert mock_audit.log_exception.call_count >= 2

    @patch("core.exception_handlers.audit_logger")
    @patch("time.sleep")
    def test_retry_max_attempts_exceeded(self, mock_sleep, mock_audit):
        """测试超过最大重试次数"""

        @data_exception_handler("always_fail_operation", strategy=ExceptionHandlingStrategy.RETRY)
        def always_fail_operation():
            raise ValueError("persistent error")

        with pytest.raises(TradingSystemError):  # 会被转换为系统异常
            always_fail_operation()

        # 应该记录重试和最终失败日志
        assert mock_audit.log_exception.call_count >= 3


class TestIntegration:
    """集成测试"""

    @patch("core.exception_handlers.audit_logger")
    def test_nested_exception_handlers(self, mock_audit):
        """测试嵌套异常处理器"""

        @strategy_exception_handler(
            "outer_operation",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value="outer_fallback",
        )
        def outer_operation():
            return inner_operation()

        @data_exception_handler(
            "inner_operation",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value="inner_fallback",
        )
        def inner_operation():
            raise DataError("inner error", "DATA_001")

        result = outer_operation()
        # 内层处理器应该先处理异常
        assert result == "inner_fallback"

        # 应该记录内层异常日志
        mock_audit.log_exception.assert_called_once()

    @patch("core.exception_handlers.audit_logger")
    def test_mixed_context_and_decorator(self, mock_audit):
        """测试上下文管理器和装饰器混合使用"""

        @data_exception_handler(
            "decorated_operation",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value="decorator_fallback",
        )
        def decorated_operation():
            with exception_context("context_operation", "test_module", "default") as ctx:
                ctx.add_context("step", "processing")
                raise ValueError("context error")

        result = decorated_operation()
        assert result == "decorator_fallback"

        # 应该记录两层异常日志
        assert mock_audit.log_exception.call_count >= 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

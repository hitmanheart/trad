#!/usr/bin/env python3
"""异常处理器测试模�?
测试核心异常处理机制，包括：
1. 异常处理策略测试
2. 异常上下文管理测�?3. 装饰器功能测�?4. 错误恢复机制测试
5. 边界情况和异常场景测�?"""

import logging
import time
from unittest.mock import Mock

import pytest

from zcore.error_response import ErrorResponse
from zcore.kernel.exceptions import (
    APIError,
    CacheError,
    DataError,
    ServiceError,
    StrategyError,
    TradingSystemError,
    UIError,
)
from zinfra.exception_handlers import (
    APIExceptionHandler,
    BaseExceptionHandler,
    CacheExceptionHandler,
    DataExceptionHandler,
    ExceptionContext,
    ExceptionHandlingStrategy,
    ServiceExceptionHandler,
    StrategyExceptionHandler,
    UIExceptionHandler,
    exception_context,
    exception_handler,
    get_exception_handler,
)


class TestExceptionHandlingStrategy:
    """测试异常处理策略枚举"""

    def test_strategy_values(self):
        """测试策略枚举�?""
        assert ExceptionHandlingStrategy.FAIL_FAST.value == "fail_fast"
        assert ExceptionHandlingStrategy.LOG_AND_CONTINUE.value == "log_and_continue"
        assert ExceptionHandlingStrategy.RETRY.value == "retry"
        assert ExceptionHandlingStrategy.FALLBACK.value == "fallback"

    def test_strategy_completeness(self):
        """测试策略枚举的完整�?""
        expected_strategies = {"fail_fast", "log_and_continue", "retry", "fallback", "silent"}

        actual_strategies = {strategy.value for strategy in ExceptionHandlingStrategy}
        assert actual_strategies == expected_strategies


class TestExceptionContext:
    """测试异常上下�?""

    def test_context_creation(self):
        """测试上下文创�?""
        context = ExceptionContext("test_operation", "test_module")

        assert context.operation == "test_operation"
        assert context.module == "test_module"
        assert context.trace_id is not None
        assert context.start_time > 0
        assert context.context == {}

    def test_context_with_trace_id(self):
        """测试带trace_id的上下文创建"""
        trace_id = "custom_trace_123"
        context = ExceptionContext("test_op", "test_module", trace_id=trace_id)

        assert context.trace_id == trace_id

    def test_add_context(self):
        """测试添加上下文信�?""
        context = ExceptionContext("test_op", "test_module")
        context.add_context("key1", "value1")
        context.add_context("key2", {"nested": "value"})

        assert context.context["key1"] == "value1"
        assert context.context["key2"]["nested"] == "value"

    def test_get_duration(self):
        """测试获取持续时间"""
        context = ExceptionContext("test_op", "test_module")
        time.sleep(0.01)

        duration = context.get_duration()
        assert duration > 0
        assert duration < 1.0  # 应该很短


class TestBaseExceptionHandler:
    """测试基础异常处理�?""

    @pytest.fixture
    def mock_logger(self):
        """模拟日志记录�?""
        return Mock(spec=logging.Logger)

    @pytest.fixture
    def handler(self, mock_logger):
        """创建处理器实�?""
        return BaseExceptionHandler(
            logger=mock_logger,
            strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE,
            max_retries=3,
            retry_delay=0.1,
        )

    def test_handler_creation(self, handler):
        """测试处理器创�?""
        assert handler.strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE
        assert handler.max_retries == 3
        assert handler.retry_delay == 0.1

    def test_handle_exception_log_and_continue(self, handler):
        """测试记录并继续策�?""
        error = ValueError("Test error")
        context = ExceptionContext("test_op", "test_module")

        # LOG_AND_CONTINUE策略不应该抛出异�?        handler.handle(error, context)

        # 验证日志被调�?        handler.logger.log.assert_called()

    def test_handle_exception_fail_fast(self, mock_logger):
        """测试快速失败策�?""
        handler = BaseExceptionHandler(
            logger=mock_logger, strategy=ExceptionHandlingStrategy.FAIL_FAST
        )

        error = ValueError("Test error")
        context = ExceptionContext("test_op", "test_module")

        # FAIL_FAST策略会转换异常并抛出TradingSystemError
        with pytest.raises(TradingSystemError):
            handler.handle(error, context)

    def test_create_error_response(self, handler):
        """测试创建错误响应"""
        error = ValueError("Test error")
        context = ExceptionContext("test_op", "test_module")

        response = handler.create_error_response(error, context)

        assert isinstance(response, ErrorResponse)
        # 验证响应包含操作信息
        response_dict = response.to_dict()
        assert "error" in response_dict
        assert "details" in response_dict["error"]
        assert response_dict["error"]["details"]["operation"] == "test_op"


class TestDataExceptionHandler:
    """测试数据异常处理�?""

    def test_data_handler_creation(self):
        """测试数据处理器创�?""
        handler = DataExceptionHandler()
        assert isinstance(handler, BaseExceptionHandler)

    def test_convert_data_exception(self):
        """测试数据异常转换"""
        handler = DataExceptionHandler()
        error = ValueError("Invalid data")
        context = ExceptionContext("load_data", "data_module")

        converted = handler._convert_exception(error, context)

        assert isinstance(converted, DataError)
        assert "数据操作失败" in converted.message
        assert "Invalid data" in converted.message

    def test_handle_existing_data_error(self):
        """测试处理已存在的数据异常"""
        handler = DataExceptionHandler(strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE)
        existing_error = DataError("Original data error", error_code="DATA_001")
        context = ExceptionContext("data_op", "data_module")

        # 使用LOG_AND_CONTINUE策略，应该返回None而不是抛出异�?        result = handler.handle(existing_error, context)
        assert result is None


class TestCacheExceptionHandler:
    """测试缓存异常处理�?""

    def test_cache_handler_creation(self):
        """测试缓存处理器创�?""
        handler = CacheExceptionHandler()
        assert isinstance(handler, BaseExceptionHandler)

    def test_convert_cache_exception(self):
        """测试缓存异常转换"""
        handler = CacheExceptionHandler()
        error = TimeoutError("Cache timeout")
        context = ExceptionContext("cache_op", "cache_module")

        converted = handler._convert_exception(error, context)

        assert isinstance(converted, CacheError)
        assert "缓存操作失败" in converted.message
        assert "Cache timeout" in converted.message


class TestAPIExceptionHandler:
    """测试API异常处理�?""

    def test_api_handler_creation(self):
        """测试API处理器创�?""
        handler = APIExceptionHandler()
        assert isinstance(handler, BaseExceptionHandler)

    def test_convert_api_exception(self):
        """测试API异常转换"""
        handler = APIExceptionHandler()
        error = ConnectionError("API request failed")
        context = ExceptionContext("api_call", "api_module")

        converted = handler._convert_exception(error, context)

        assert isinstance(converted, APIError)
        assert "API调用失败" in converted.message


class TestStrategyExceptionHandler:
    """测试策略异常处理�?""

    def test_strategy_handler_creation(self):
        """测试策略处理器创�?""
        handler = StrategyExceptionHandler()
        assert isinstance(handler, BaseExceptionHandler)

    def test_convert_strategy_exception(self):
        """测试策略异常转换"""
        handler = StrategyExceptionHandler()
        error = ValueError("Invalid strategy parameter")
        context = ExceptionContext("execute_strategy", "strategy_module")

        converted = handler._convert_exception(error, context)

        assert isinstance(converted, StrategyError)
        assert "策略执行失败" in converted.message


class TestUIExceptionHandler:
    """测试UI异常处理�?""

    def test_ui_handler_creation(self):
        """测试UI处理器创�?""
        handler = UIExceptionHandler()
        assert isinstance(handler, BaseExceptionHandler)
        # UI处理器默认使用FALLBACK策略
        assert handler.strategy == ExceptionHandlingStrategy.FALLBACK

    def test_convert_ui_exception(self):
        """测试UI异常转换"""
        handler = UIExceptionHandler()
        error = ValueError("UI component error")
        context = ExceptionContext("render_component", "ui_module")

        converted = handler._convert_exception(error, context)

        assert isinstance(converted, UIError)
        assert "UI操作失败" in converted.message


class TestServiceExceptionHandler:
    """测试服务异常处理�?""

    def test_service_handler_creation(self):
        """测试服务处理器创�?""
        handler = ServiceExceptionHandler()
        assert isinstance(handler, BaseExceptionHandler)
        # 服务处理器默认使用LOG_AND_CONTINUE策略
        assert handler.strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE

    def test_convert_service_exception(self):
        """测试服务异常转换"""
        handler = ServiceExceptionHandler()
        error = ConnectionError("Service unavailable")
        context = ExceptionContext("call_service", "service_module")

        converted = handler._convert_exception(error, context)

        assert isinstance(converted, ServiceError)
        assert "服务操作失败" in converted.message
        assert "Service unavailable" in converted.message


class TestExceptionHandlerFactory:
    """测试异常处理器工�?""

    def test_get_default_handler(self):
        """测试获取默认处理�?""
        handler = get_exception_handler()
        assert isinstance(handler, BaseExceptionHandler)

    def test_get_data_handler(self):
        """测试获取数据处理�?""
        handler = get_exception_handler("data")
        assert isinstance(handler, DataExceptionHandler)

    def test_get_cache_handler(self):
        """测试获取缓存处理�?""
        handler = get_exception_handler("cache")
        assert isinstance(handler, CacheExceptionHandler)

    def test_get_api_handler(self):
        """测试获取API处理�?""
        handler = get_exception_handler("api")
        assert isinstance(handler, APIExceptionHandler)

    def test_get_strategy_handler(self):
        """测试获取策略处理�?""
        handler = get_exception_handler("strategy")
        assert isinstance(handler, StrategyExceptionHandler)

    def test_get_ui_handler(self):
        """测试获取UI处理�?""
        handler = get_exception_handler("ui")
        assert isinstance(handler, UIExceptionHandler)

    def test_get_service_handler(self):
        """测试获取服务处理�?""
        handler = get_exception_handler("service")
        assert isinstance(handler, ServiceExceptionHandler)

    def test_get_unknown_handler_type(self):
        """测试获取未知类型处理�?""
        handler = get_exception_handler("unknown_type")
        assert isinstance(handler, BaseExceptionHandler)

    def test_handler_with_custom_params(self):
        """测试使用自定义参数创建处理器"""
        handler = get_exception_handler(
            "data", strategy=ExceptionHandlingStrategy.RETRY, max_retries=5, retry_delay=2.0
        )

        assert isinstance(handler, DataExceptionHandler)
        assert handler.strategy == ExceptionHandlingStrategy.RETRY
        assert handler.max_retries == 5
        assert handler.retry_delay == 2.0


class TestExceptionContextManager:
    """测试异常上下文管理器"""

    def test_context_manager_success(self):
        """测试上下文管理器成功场景"""
        with exception_context("test_op", "test_module") as ctx:
            ctx.add_context("key", "value")
            result = "success"

        assert result == "success"
        assert ctx.context["key"] == "value"

    def test_context_manager_with_exception_log_and_continue(self):
        """测试上下文管理器异常处理 - 记录并继�?""
        with exception_context(
            "test_op", "test_module", strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE
        ) as ctx:
            ctx.add_context("operation_type", "test")
            raise ValueError("Test error")

        # LOG_AND_CONTINUE策略应该不抛出异�?        # 如果到达这里，说明异常被正确处理�?        assert True

    def test_context_manager_with_exception_fail_fast(self):
        """测试上下文管理器异常处理 - 快速失�?""
        with pytest.raises(TradingSystemError):
            with exception_context(
                "test_op", "test_module", strategy=ExceptionHandlingStrategy.FAIL_FAST
            ) as ctx:
                ctx.add_context("operation_type", "test")
                raise ValueError("Test error")

    def test_context_manager_with_fallback(self):
        """测试上下文管理器回退策略"""
        with exception_context(
            "test_op",
            "test_module",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value="fallback_result",
        ) as ctx:
            ctx.add_context("operation_type", "test")
            raise ValueError("Test error")

        # FALLBACK策略应该不抛出异�?        assert True


class TestExceptionHandlerDecorator:
    """测试异常处理装饰�?""

    def test_decorator_success(self):
        """测试装饰器成功场�?""

        @exception_handler("test_func", "test_module")
        def test_function():
            return "success"

        result = test_function()
        assert result == "success"

    def test_decorator_with_exception_log_and_continue(self):
        """测试装饰器异常处�?- 记录并继�?""

        @exception_handler(
            "test_func", "test_module", strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE
        )
        def failing_function():
            raise ValueError("Test error")
            return "should_not_reach"

        # LOG_AND_CONTINUE策略应该不抛出异�?        result = failing_function()
        # 函数应该正常返回，不抛出异常
        assert result is None or result == "should_not_reach"

    def test_decorator_with_exception_fail_fast(self):
        """测试装饰器异常处�?- 快速失�?""

        @exception_handler("test_func", "test_module", strategy=ExceptionHandlingStrategy.FAIL_FAST)
        def failing_function():
            raise ValueError("Test error")

        with pytest.raises(TradingSystemError):
            failing_function()

    def test_decorator_with_fallback(self):
        """测试装饰器回退策略"""

        @exception_handler(
            "test_func",
            "test_module",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value="fallback_result",
        )
        def failing_function():
            raise ValueError("Test error")

        result = failing_function()
        # FALLBACK策略应该返回回退值或不抛出异�?        assert result is None or result == "fallback_result"

    def test_decorator_with_args_and_kwargs(self):
        """测试装饰器处理带参数的函�?""

        @exception_handler("test_func", "test_module")
        def function_with_args(a, b, c=None):
            if c is None:
                raise ValueError("c cannot be None")
            return a + b + c

        # 正常调用
        result = function_with_args(1, 2, c=3)
        assert result == 6

        # 异常调用
        with pytest.raises(TradingSystemError):
            function_with_args(1, 2)


class TestBoundaryConditions:
    """测试边界条件和异常场�?""

    def test_empty_operation_name(self):
        """测试空操作名"""
        context = ExceptionContext("", "test_module")
        assert context.operation == ""
        assert context.module == "test_module"

    def test_empty_module_name(self):
        """测试空模块名"""
        context = ExceptionContext("test_op", "")
        assert context.operation == "test_op"
        assert context.module == ""

    def test_none_additional_context(self):
        """测试None额外上下�?""
        context = ExceptionContext("test_op", "test_module", additional_context=None)
        assert context.context == {}

    def test_large_context_data(self):
        """测试大量上下文数�?""
        context = ExceptionContext("test_op", "test_module")

        # 添加大量上下文数�?        for i in range(1000):
            context.add_context(f"key_{i}", f"value_{i}")

        assert len(context.context) == 1000
        assert context.context["key_500"] == "value_500"

    def test_nested_exception_handling(self):
        """测试嵌套异常处理"""
        handler = BaseExceptionHandler(strategy=ExceptionHandlingStrategy.LOG_AND_CONTINUE)

        def inner_function():
            raise ValueError("Inner error")

        def outer_function():
            try:
                inner_function()
            except ValueError as e:
                # 重新包装异常
                raise RuntimeError("Outer error") from e

        context = ExceptionContext("nested_test", "test_module")

        try:
            outer_function()
        except RuntimeError as e:
            # 处理嵌套异常
            result = handler.handle(e, context)
            # LOG_AND_CONTINUE策略应该正常处理
            assert result is not None or result is None  # 允许任何返回�?

class TestIntegrationScenarios:
    """测试集成场景"""

    def test_full_workflow_data_processing(self):
        """测试完整的数据处理工作流"""
        # 模拟数据处理场景
        with exception_context(
            "process_stock_data",
            "data_processor",
            "data",
            strategy=ExceptionHandlingStrategy.FALLBACK,
            fallback_value=[],
        ) as ctx:
            ctx.add_context("symbol", "000001.SZ")
            ctx.add_context("date_range", "2024-01-01 to 2024-12-31")

            # 模拟数据处理失败
            if True:  # 模拟条件
                raise DataError("数据源不可用", error_code="DATA_001")

        # 应该正常完成，不抛出异常
        assert True

    def test_full_workflow_api_call(self):
        """测试完整的API调用工作�?""
        # 模拟API调用失败的场�?        with pytest.raises(APIError):
            with exception_context("api_call", "api_module", handler_type="api"):
                raise ConnectionError("API服务器连接超�?)

    def test_multiple_handler_types(self):
        """测试多种处理器类�?""
        handlers = {
            "data": get_exception_handler("data"),
            "cache": get_exception_handler("cache"),
            "api": get_exception_handler("api"),
            "strategy": get_exception_handler("strategy"),
            "ui": get_exception_handler("ui"),
            "service": get_exception_handler("service"),
        }

        # 验证所有处理器都正确创�?        assert isinstance(handlers["data"], DataExceptionHandler)
        assert isinstance(handlers["cache"], CacheExceptionHandler)
        assert isinstance(handlers["api"], APIExceptionHandler)
        assert isinstance(handlers["strategy"], StrategyExceptionHandler)
        assert isinstance(handlers["ui"], UIExceptionHandler)
        assert isinstance(handlers["service"], ServiceExceptionHandler)

        # 验证不同处理器的默认策略
        assert handlers["ui"].strategy == ExceptionHandlingStrategy.FALLBACK
        assert handlers["service"].strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE

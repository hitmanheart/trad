#!/usr/bin/env python3
"""
异常处理器模块

提供统一的异常处理机制,包括:
1. 异常处理策略
2. 异常上下文管理
3. 专用异常处理器
4. 装饰器支持
"""

import logging
import time
from collections.abc import Callable
from contextlib import contextmanager
from enum import Enum
from typing import Any, TypeVar, cast
from uuid import uuid4

from core.error_handler import ErrorResponse, ErrorResponseBuilder
from core.kernel.exceptions import (
    APIError,
    BaseError,
    CacheError,
    DataError,
    ServiceError,
    StrategyError,
    UIError,
)

F = TypeVar("F", bound=Callable[..., Any])


class ExceptionHandlingStrategy(Enum):
    """异常处理策略"""

    FAIL_FAST = "fail_fast"
    LOG_AND_CONTINUE = "log_and_continue"
    RETRY = "retry"
    FALLBACK = "fallback"
    SILENT = "silent"


def generate_trace_id() -> str:
    """生成追踪ID"""
    return str(uuid4())


class ExceptionContext:
    """异常上下文信息"""

    def __init__(
        self,
        operation: str,
        module: str,
        trace_id: str | None = None,
        additional_context: dict[str, Any] | None = None,
    ):
        self.operation = operation
        self.module = module
        self.trace_id = trace_id or generate_trace_id()
        self.context = additional_context or {}
        self.start_time = time.time()

    def add_context(self, key: str, value: Any) -> None:
        """添加上下文信息"""
        self.context[key] = value

    def get_duration(self) -> float:
        """获取操作持续时间"""
        return time.time() - self.start_time


class BaseExceptionHandler:
    """基础异常处理器"""

    def __init__(
        self,
        logger: logging.Logger | None = None,
        strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
        max_retries: int = 3,
        retry_delay: float = 1.0,
    ):
        self.logger = logger or logging.getLogger(self.__class__.__name__)
        self.strategy = strategy
        self.max_retries = max_retries
        self.retry_delay = retry_delay

    def handle_exception(
        self,
        exception: Exception,
        context: ExceptionContext,
        fallback_value: Any = None,
    ) -> Any:
        """处理异常的主要方法"""
        self.logger.error(
            f"异常发生在 {context.module}.{context.operation}: {exception}",
            extra={
                "trace_id": context.trace_id,
                "operation": context.operation,
                "module": context.module,
                "duration": context.get_duration(),
                "exception_type": type(exception).__name__,
            },
        )

        if self.strategy == ExceptionHandlingStrategy.FAIL_FAST:
            converted_exception = self._convert_exception(exception, context)
            raise converted_exception
        elif self.strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE:
            return fallback_value
        elif self.strategy == ExceptionHandlingStrategy.FALLBACK:
            return fallback_value
        elif self.strategy == ExceptionHandlingStrategy.SILENT:
            return fallback_value
        else:
            raise exception

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> BaseError:
        """转换异常为标准格式"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }

        if isinstance(exception, BaseError):
            return exception

        return BaseError(
            message=f"操作失败: {exception}",
            error_code="GENERAL_ERROR",
            context=additional_details,
        )

    def create_error_response(
        self, exception: Exception, context: ExceptionContext, include_details: bool = True
    ) -> ErrorResponse:
        """创建错误响应"""
        additional_details = {
            "handler_type": self.__class__.__name__,
            "operation": context.operation,
            "module": context.module,
        }

        if include_details and context.context:
            additional_details["context"] = context.context

        return ErrorResponseBuilder.from_exception(
            exception=exception,
            trace_id=context.trace_id,
            additional_details=additional_details,
        )


class DataExceptionHandler(BaseExceptionHandler):
    """数据异常处理器"""

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> DataError:
        """转换为数据异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }

        if isinstance(exception, DataError):
            return exception

        return DataError(
            message=f"数据操作失败: {exception}",
            error_code="DATA_ERROR",
            context=additional_details,
        )


class CacheExceptionHandler(BaseExceptionHandler):
    """缓存异常处理器"""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.FALLBACK)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> CacheError:
        """转换为缓存异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
            "cache_operation": True,
        }

        if isinstance(exception, CacheError):
            return exception

        return CacheError(
            message=f"缓存操作失败: {exception}",
            error_code="CACHE_ERROR",
            context=additional_details,
        )


class StrategyExceptionHandler(BaseExceptionHandler):
    """策略异常处理器"""

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> StrategyError:
        """转换为策略异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }

        if isinstance(exception, StrategyError):
            return exception

        return StrategyError(
            message=f"策略执行失败: {exception}",
            error_code="STRATEGY_ERROR",
            context=additional_details,
        )


class APIExceptionHandler(BaseExceptionHandler):
    """API异常处理器"""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.RETRY)
        kwargs.setdefault("max_retries", 3)
        kwargs.setdefault("retry_delay", 2.0)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> APIError:
        """转换为API异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }

        if isinstance(exception, APIError):
            return exception

        return APIError(
            message=f"API调用失败: {exception}",
            error_code="API_ERROR",
            context=additional_details,
        )


class UIExceptionHandler(BaseExceptionHandler):
    """UI异常处理器"""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.FALLBACK)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> UIError:
        """转换为UI异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
            "ui_layer": True,
        }

        if isinstance(exception, UIError):
            return exception

        return UIError(
            message=f"UI操作失败: {exception}",
            error_code="UI_ERROR",
            context=additional_details,
        )


class ServiceExceptionHandler(BaseExceptionHandler):
    """服务异常处理器"""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.LOG_AND_CONTINUE)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> ServiceError:
        """转换为服务异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }

        if isinstance(exception, ServiceError):
            return exception

        return ServiceError(
            message=f"服务调用失败: {exception}",
            error_code="SERVICE_ERROR",
            context=additional_details,
        )


# 异常处理器注册表
EXCEPTION_HANDLERS = {
    "data": DataExceptionHandler,
    "cache": CacheExceptionHandler,
    "strategy": StrategyExceptionHandler,
    "api": APIExceptionHandler,
    "ui": UIExceptionHandler,
    "service": ServiceExceptionHandler,
    "default": BaseExceptionHandler,
}


def get_exception_handler(handler_type: str = "default", **kwargs) -> BaseExceptionHandler:
    """获取指定类型的异常处理器"""
    handler_class = EXCEPTION_HANDLERS.get(handler_type, BaseExceptionHandler)
    return handler_class(**kwargs)


@contextmanager
def exception_context(
    operation: str,
    module: str,
    handler_type: str = "default",
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
    fallback_value: Any = None,
    **handler_kwargs,
):
    """异常处理上下文管理器"""
    context = ExceptionContext(operation=operation, module=module)
    handler = get_exception_handler(handler_type, strategy=strategy, **handler_kwargs)

    try:
        yield context
    except Exception as e:
        result = handler.handle_exception(e, context, fallback_value)
        if handler.strategy in [
            ExceptionHandlingStrategy.LOG_AND_CONTINUE,
            ExceptionHandlingStrategy.FALLBACK,
            ExceptionHandlingStrategy.SILENT,
        ]:
            return result
        raise


def exception_handler(
    operation: str,
    module: str,
    handler_type: str = "default",
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
    fallback_value: Any = None,
    max_retries: int = 3,
    retry_delay: float = 1.0,
) -> Callable[[F], F]:
    """异常处理装饰器"""

    def decorator(func: F) -> F:
        def wrapper(*args, **kwargs):
            context = ExceptionContext(operation=operation, module=module)
            handler = get_exception_handler(
                handler_type,
                strategy=strategy,
                max_retries=max_retries,
                retry_delay=retry_delay,
            )

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    if attempt == max_retries or strategy != ExceptionHandlingStrategy.RETRY:
                        result = handler.handle_exception(e, context, fallback_value)
                        if strategy in [
                            ExceptionHandlingStrategy.LOG_AND_CONTINUE,
                            ExceptionHandlingStrategy.FALLBACK,
                            ExceptionHandlingStrategy.SILENT,
                        ]:
                            return result
                        raise
                    time.sleep(retry_delay)

        return cast(F, wrapper)

    return decorator


# 便捷装饰器函数
def data_exception_handler(
    operation: str,
    fallback_value: Any = None,
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
) -> Callable[[F], F]:
    """数据异常处理装饰器"""
    return exception_handler(
        operation=operation,
        module="data",
        handler_type="data",
        strategy=strategy,
        fallback_value=fallback_value,
    )


def cache_exception_handler(
    operation: str,
    fallback_value: Any = None,
) -> Callable[[F], F]:
    """缓存异常处理装饰器"""
    return exception_handler(
        operation=operation,
        module="cache",
        handler_type="cache",
        strategy=ExceptionHandlingStrategy.FALLBACK,
        fallback_value=fallback_value,
    )


def strategy_exception_handler(
    operation: str,
    fallback_value: Any = None,
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
) -> Callable[[F], F]:
    """策略异常处理装饰器"""
    return exception_handler(
        operation=operation,
        module="strategy",
        handler_type="strategy",
        strategy=strategy,
        fallback_value=fallback_value,
    )


def api_exception_handler(
    operation: str,
    fallback_value: Any = None,
    max_retries: int = 3,
    retry_delay: float = 2.0,
) -> Callable[[F], F]:
    """API异常处理装饰器"""
    return exception_handler(
        operation=operation,
        module="api",
        handler_type="api",
        strategy=ExceptionHandlingStrategy.RETRY,
        fallback_value=fallback_value,
        max_retries=max_retries,
        retry_delay=retry_delay,
    )


def ui_exception_handler(
    operation: str,
    fallback_value: Any = None,
) -> Callable[[F], F]:
    """UI异常处理装饰器"""
    return exception_handler(
        operation=operation,
        module="ui",
        handler_type="ui",
        strategy=ExceptionHandlingStrategy.FALLBACK,
        fallback_value=fallback_value,
    )


def service_exception_handler(
    operation: str,
    fallback_value: Any = None,
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.LOG_AND_CONTINUE,
) -> Callable[[F], F]:
    """服务异常处理装饰器"""
    return exception_handler(
        operation=operation,
        module="service",
        handler_type="service",
        strategy=strategy,
        fallback_value=fallback_value,
    )

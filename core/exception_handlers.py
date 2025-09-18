"""分层异常处理机制

基于现有core/exceptions.py和utils/error_handler.py扩展，提供：
1. 场景化异常处理器（数据、缓存、策略、API等）
2. 统一的异常处理上下文管理器
3. 异常处理装饰器工厂
4. 异常恢复策略
"""

from __future__ import annotations

import functools
import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from enum import Enum
from typing import Any, TypeVar, cast

from core.audit import audit_logger, generate_trace_id
from core.error_response import ErrorResponse, ErrorResponseBuilder
from core.exceptions import (
    APIError,
    CacheError,
    DataError,
    ServiceError,
    StrategyError,
    TradingSystemError,
    UIError,
    convert_exception,
)

F = TypeVar("F", bound=Callable[..., Any])


class ExceptionHandlingStrategy(Enum):
    """异常处理策略枚举"""

    FAIL_FAST = "fail_fast"  # 快速失败，直接抛出异常
    LOG_AND_CONTINUE = "log_and_continue"  # 记录异常但继续执行
    RETRY = "retry"  # 重试机制
    FALLBACK = "fallback"  # 降级处理
    SILENT = "silent"  # 静默处理，仅记录日志


class ExceptionContext:
    """异常处理上下文"""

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

    def handle(
        self,
        exception: Exception,
        context: ExceptionContext,
        fallback_value: Any = None,
    ) -> Any:
        """处理异常的核心方法"""
        # 记录异常到审计系统
        self._audit_exception(exception, context)

        # 根据策略处理异常
        if self.strategy == ExceptionHandlingStrategy.FAIL_FAST:
            raise self._convert_exception(exception, context)
        elif self.strategy == ExceptionHandlingStrategy.LOG_AND_CONTINUE:
            self._log_exception(exception, context)
            return fallback_value
        elif self.strategy == ExceptionHandlingStrategy.SILENT:
            self._log_exception(exception, context, level=logging.DEBUG)
            return fallback_value
        elif self.strategy == ExceptionHandlingStrategy.FALLBACK:
            self._log_exception(exception, context, level=logging.WARNING)
            return fallback_value
        elif self.strategy == ExceptionHandlingStrategy.RETRY:
            # 重试策略在装饰器中处理，这里直接抛出异常
            raise self._convert_exception(exception, context)
        else:
            raise self._convert_exception(exception, context)

    def _audit_exception(self, exception: Exception, context: ExceptionContext) -> None:
        """记录异常到审计系统"""
        additional_data = {
            "duration_ms": context.get_duration() * 1000,
            "context": context.context,
            "handler_type": self.__class__.__name__,
            "strategy": self.strategy.value,
        }

        audit_logger.log_exception(
            stage="exception_handling",
            exception=exception,
            operation=context.operation,
            module=context.module,
            trace_id=context.trace_id,
            additional_data=additional_data,
        )

    def create_error_response(
        self, exception: Exception, context: ExceptionContext, include_details: bool = True
    ) -> ErrorResponse:
        """创建标准化错误响应"""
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

    def _log_exception(
        self,
        exception: Exception,
        context: ExceptionContext,
        level: int = logging.ERROR,
    ) -> None:
        """记录异常到日志"""
        # 避免在extra中使用module字段，因为它与logging的内置字段冲突
        self.logger.log(
            level,
            f"异常处理 - 操作: {context.operation}, 模块: {context.module}, "
            f"异常: {type(exception).__name__}: {exception}",
            extra={
                "trace_id": context.trace_id,
                "operation": context.operation,
                "business_module": context.module,
                "exception_context": context.context,
            },
        )

    def _convert_exception(
        self, exception: Exception, context: ExceptionContext
    ) -> TradingSystemError:
        """转换为系统异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }
        return convert_exception(exception, additional_details=additional_details)


class DataExceptionHandler(BaseExceptionHandler):
    """数据相关异常处理器"""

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
            error_code=400,
            details=additional_details,
        )


class CacheExceptionHandler(BaseExceptionHandler):
    """缓存相关异常处理器"""

    def __init__(self, *args, **kwargs):
        # 缓存异常通常使用降级策略
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.FALLBACK)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> CacheError:
        """缓存异常转换为缓存异常"""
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
            error_code=503,  # 服务不可用
            details=additional_details,
        )


class StrategyExceptionHandler(BaseExceptionHandler):
    """策略相关异常处理器"""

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
            error_code=422,  # 不可处理的实体
            details=additional_details,
        )


class APIExceptionHandler(BaseExceptionHandler):
    """API相关异常处理器"""

    def __init__(self, *args, **kwargs):
        # API异常通常需要重试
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
            error_code=502,  # 网关错误
            details=additional_details,
        )


class UIExceptionHandler(BaseExceptionHandler):
    """UI层异常处理器"""

    def __init__(self, *args, **kwargs):
        # UI异常通常使用降级策略，避免影响用户体验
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

        # 根据异常类型选择合适的错误码
        if isinstance(exception, ValueError | TypeError):
            error_code = 400  # 客户端错误
        elif isinstance(exception, PermissionError):
            error_code = 403  # 权限错误
        elif isinstance(exception, FileNotFoundError):
            error_code = 404  # 资源未找到
        else:
            error_code = 500  # 服务器内部错误

        return UIError(
            message=f"UI操作失败: {exception}",
            error_code=error_code,
            details=additional_details,
        )


class ServiceExceptionHandler(BaseExceptionHandler):
    """服务层异常处理器"""

    def __init__(self, *args, **kwargs):
        # 服务层异常根据具体情况选择策略
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.LOG_AND_CONTINUE)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> ServiceError:
        """转换为服务异常"""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
            "service_layer": True,
        }

        if isinstance(exception, ServiceError):
            return exception

        # 根据异常类型和操作选择合适的错误码和处理策略
        if isinstance(exception, ConnectionError):
            error_code = 503  # 服务不可用
        elif isinstance(exception, TimeoutError):
            error_code = 504  # 网关超时
        elif isinstance(exception, ValueError | TypeError):
            error_code = 422  # 不可处理的实体
        else:
            error_code = 500  # 服务器内部错误

        return ServiceError(
            message=f"服务操作失败: {exception}",
            error_code=error_code,
            details=additional_details,
        )


# 异常处理器工厂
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
    """获取异常处理器实例"""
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
) -> Generator[ExceptionContext, None, None]:
    """异常处理上下文管理器

    使用示例:
    with exception_context("load_data", "data_loader", "data") as ctx:
        ctx.add_context("symbol", "000001")
        # 执行可能抛出异常的操作
        data = load_stock_data("000001")
    """
    context = ExceptionContext(operation, module)
    handler = get_exception_handler(handler_type, strategy=strategy, **handler_kwargs)

    try:
        yield context
    except Exception as e:
        handler.handle(e, context, fallback_value)
        if strategy in [
            ExceptionHandlingStrategy.LOG_AND_CONTINUE,
            ExceptionHandlingStrategy.FALLBACK,
            ExceptionHandlingStrategy.SILENT,
        ]:
            # 对于非失败策略，不重新抛出异常，但需要正常结束上下文
            pass
        else:
            raise


def exception_handler(
    operation: str,
    module: str,
    handler_type: str = "default",
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
    fallback_value: Any = None,
    **handler_kwargs,
) -> Callable[[F], F]:
    """异常处理装饰器工厂

    使用示例:
    @exception_handler("load_data", "data_loader", "data",
                      strategy=ExceptionHandlingStrategy.FALLBACK,
                      fallback_value=pd.DataFrame())
    def load_stock_data(symbol: str) -> pd.DataFrame:
        # 可能抛出异常的数据加载逻辑
        pass
    """

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            context = ExceptionContext(operation, module)
            handler = get_exception_handler(handler_type, strategy=strategy, **handler_kwargs)

            # 如果是重试策略，实现重试逻辑
            if strategy == ExceptionHandlingStrategy.RETRY:
                max_retries = handler_kwargs.get("max_retries", handler.max_retries)
                retry_delay = handler_kwargs.get("retry_delay", handler.retry_delay)

                last_exception = None
                for attempt in range(max_retries + 1):
                    try:
                        return func(*args, **kwargs)
                    except Exception as e:
                        last_exception = e
                        # 添加函数调用上下文
                        context.add_context("function", func.__name__)
                        context.add_context("args", str(args)[:200])
                        context.add_context("kwargs", str(kwargs)[:200])
                        context.add_context("attempt", attempt + 1)

                        # 记录重试尝试
                        handler._audit_exception(e, context)

                        if attempt < max_retries:
                            handler._log_exception(e, context, level=logging.WARNING)
                            time.sleep(retry_delay)
                        else:
                            # 最后一次尝试失败，抛出异常
                            raise handler._convert_exception(e, context) from e

                # 不应该到达这里
                if last_exception:
                    raise handler._convert_exception(last_exception, context)
            else:
                # 非重试策略的原有逻辑
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    # 添加函数调用上下文
                    context.add_context("function", func.__name__)
                    context.add_context("args", str(args)[:200])  # 限制长度避免日志过大
                    context.add_context("kwargs", str(kwargs)[:200])

                    result = handler.handle(e, context, fallback_value)
                    if strategy in [
                        ExceptionHandlingStrategy.LOG_AND_CONTINUE,
                        ExceptionHandlingStrategy.FALLBACK,
                        ExceptionHandlingStrategy.SILENT,
                    ]:
                        return result
                    raise

        return cast(F, wrapper)

    return decorator


# 便捷装饰器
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
    """缓存异常处理装饰器（默认降级策略）"""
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
    """API异常处理装饰器（默认重试策略）"""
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
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FALLBACK,
) -> Callable[[F], F]:
    """UI层异常处理装饰器（默认降级策略）"""
    return exception_handler(
        operation=operation,
        module="ui",
        handler_type="ui",
        strategy=strategy,
        fallback_value=fallback_value,
    )


def service_exception_handler(
    operation: str,
    fallback_value: Any = None,
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.LOG_AND_CONTINUE,
) -> Callable[[F], F]:
    """服务层异常处理装饰器（默认记录并继续策略）"""
    return exception_handler(
        operation=operation,
        module="service",
        handler_type="service",
        strategy=strategy,
        fallback_value=fallback_value,
    )

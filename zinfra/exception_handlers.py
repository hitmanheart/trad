"""异常处理器模�?
提供统一的异常处理和错误响应机制�?"""

from __future__ import annotations

import functools
import logging
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from enum import Enum
from typing import Any, TypeVar, cast

# 使用share层的错误类型和跟踪工具，避免循环依赖
from share.exceptions import (
    APIError,
    CacheError,
    DataError,
    ErrorCategory,
    ErrorResponse,
    ErrorSeverity,
    ServiceError,
    StrategyError,
    TradingSystemError,
    UIError,
)
from share.utils import generate_trace_id
from zinfra.base.audit import audit_logger
from zinfra.exceptions import InfraError


def convert_exception(exc: Exception) -> InfraError:
    """转换异常为基础设施层异�?""
    if isinstance(exc, InfraError):
        return exc
    return InfraError(str(exc))

F = TypeVar("F", bound=Callable[..., Any])


class ExceptionHandlingStrategy(Enum):
    """异常处理策略枚举"""

    FAIL_FAST = "fail_fast"  # 快速失�? 直接抛出异常
    LOG_AND_CONTINUE = "log_and_continue"  # 记录异常但继续执�?    RETRY = "retry"  # 重试机制
    FALLBACK = "fallback"  # 降级处理
    SILENT = "silent"  # 静默处理, 仅记录日�?

class ExceptionContext:
    """异常处理上下�?""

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
        """添加上下文信�?""
        self.context[key] = value

    def get_duration(self) -> float:
        """获取操作持续时间"""
        return time.time() - self.start_time


class BaseExceptionHandler:
    """基础异常处理�?""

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
        """处理异常的核心方�?""
        # 记录异常到审计系�?        self._audit_exception(exception, context)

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
            # 重试策略在装饰器中处�? 这里直接抛出异常
            raise self._convert_exception(exception, context)
        else:
            raise self._convert_exception(exception, context)

    def _audit_exception(self, exception: Exception, context: ExceptionContext) -> None:
        """记录异常到审计系�?""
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
        """创建标准化错误响�?""
        additional_details = {
            "handler_type": self.__class__.__name__,
            "operation": context.operation,
            "module": context.module,
        }

        if include_details and context.context:
            additional_details["context"] = context.context

        # 使用share层的ErrorResponseBuilder
        from share.exceptions import ErrorResponseBuilder
        
        return ErrorResponseBuilder.from_exception(
            exception, 
            error_code=None, 
            trace_id=context.trace_id,
            additional_details=additional_details
        )

    def _log_exception(
        self,
        exception: Exception,
        context: ExceptionContext,
        level: int = logging.ERROR,
    ) -> None:
        """记录异常到日�?""
        # 避免在extra中使用module字段, 因为它与logging的内置字段冲�?        self.logger.log(
            level,
            f"异常处理 - 操作: {context.operation}, 模块: {context.module}, "
            f"异常: {type(exception).__name__}: {exception}",
            extra={
                "trace_id": context.trace_id,
                "context": context.context,
            },
        )

    def _convert_exception(
        self, exception: Exception, context: ExceptionContext
    ) -> TradingSystemError:
        """转换为系统异�?""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
        }
        from share.exceptions import convert_exception
        return convert_exception(exception, additional_details=additional_details)


class DataExceptionHandler(BaseExceptionHandler):
    """数据相关异常处理�?""

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> DataError:
        """转换为数据异�?""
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
            data_source=additional_details.get("module", "unknown"),
            context=additional_details,
        )


class CacheExceptionHandler(BaseExceptionHandler):
    """缓存相关异常处理�?""

    def __init__(self, *args, **kwargs):
        # 缓存异常通常使用降级策略
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.FALLBACK)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> CacheError:
        """缓存异常转换为缓存异�?""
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
            cache_type=additional_details.get("module", "unknown"),
            context=additional_details,
        )


class StrategyExceptionHandler(BaseExceptionHandler):
    """策略相关异常处理�?""

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> StrategyError:
        """转换为策略异�?""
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
            strategy_name=additional_details.get("module", "unknown"),
            context=additional_details,
        )


class APIExceptionHandler(BaseExceptionHandler):
    """API相关异常处理�?""

    def __init__(self, *args, **kwargs):
        # API异常通常需要重�?        kwargs.setdefault("strategy", ExceptionHandlingStrategy.RETRY)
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
            api_endpoint=additional_details.get("operation", "unknown"),
            context=additional_details,
        )


class UIExceptionHandler(BaseExceptionHandler):
    """UI层异常处理器"""

    def __init__(self, *args, **kwargs):
        # UI异常通常使用降级策略, 避免影响用户体验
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
            component=additional_details.get("module", "unknown"),
            operation=additional_details.get("operation", "unknown"),
            context=additional_details,
        )


class ServiceExceptionHandler(BaseExceptionHandler):
    """服务层异常处理器"""

    def __init__(self, *args, **kwargs):
        # 服务层异常根据具体情况选择策略
        kwargs.setdefault("strategy", ExceptionHandlingStrategy.LOG_AND_CONTINUE)
        super().__init__(*args, **kwargs)

    def _convert_exception(self, exception: Exception, context: ExceptionContext) -> ServiceError:
        """转换为服务异�?""
        additional_details = {
            "operation": context.operation,
            "module": context.module,
            "trace_id": context.trace_id,
            "context": context.context,
            "service_layer": True,
        }

        if isinstance(exception, ServiceError):
            return exception

        return ServiceError(
            message=f"服务操作失败: {exception}",
            service_name=additional_details.get("module", "unknown"),
            operation=additional_details.get("operation", "unknown"),
            context=additional_details,
        )


# 异常处理器工�?EXCEPTION_HANDLERS = {
    "data": DataExceptionHandler,
    "cache": CacheExceptionHandler,
    "strategy": StrategyExceptionHandler,
    "api": APIExceptionHandler,
    "ui": UIExceptionHandler,
    "service": ServiceExceptionHandler,
    "default": BaseExceptionHandler,
}


def get_exception_handler(handler_type: str = "default", **kwargs) -> BaseExceptionHandler:
    """获取异常处理器实�?""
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
        # 执行可能抛出异常的操�?        data = load_stock_data("000001")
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
            # 对于非失败策�? 不重新抛出异�? 但需要正常结束上下文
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
    """异常处理装饰器工�?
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

            # 如果是重试策�? 实现重试逻辑
            if strategy == ExceptionHandlingStrategy.RETRY:
                max_retries = handler_kwargs.get("max_retries", handler.max_retries)
                retry_delay = handler_kwargs.get("retry_delay", handler.retry_delay)

                last_exception = None
                for attempt in range(max_retries + 1):
                    try:
                        return func(*args, **kwargs)
                    except Exception as e:
                        last_exception = e
                        # 添加函数调用上下�?                        context.add_context("function", func.__name__)
                        context.add_context("args", str(args)[:200])
                        context.add_context("kwargs", str(kwargs)[:200])
                        context.add_context("attempt", attempt + 1)

                        # 记录重试尝试
                        handler._audit_exception(e, context)

                        if attempt < max_retries:
                            handler._log_exception(e, context, level=logging.WARNING)
                            time.sleep(retry_delay)
                        else:
                            # 最后一次尝试失�? 抛出异常
                            raise handler._convert_exception(e, context) from e

                # 不应该到达这�?                if last_exception:
                    raise handler._convert_exception(last_exception, context)
            else:
                # 非重试策略的原有逻辑
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    # 添加函数调用上下�?                    context.add_context("function", func.__name__)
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


# 便捷装饰�?def data_exception_handler(
    operation: str,
    fallback_value: Any = None,
    strategy: ExceptionHandlingStrategy = ExceptionHandlingStrategy.FAIL_FAST,
) -> Callable[[F], F]:
    """数据异常处理装饰�?""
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
    """缓存异常处理装饰器（默认降级策略�?""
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
    """策略异常处理装饰�?""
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
    """API异常处理装饰器（默认重试策略�?""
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
    """服务层异常处理装饰器（默认记录并继续策略�?""
    return exception_handler(
        operation=operation,
        module="service",
        handler_type="service",
        strategy=strategy,
        fallback_value=fallback_value,
    )


# 扩展类定�?- 基于现有基础设施
class ErrorContext:
    """错误上下�?- 封装错误相关信息"""
    
    def __init__(self, message: str = "", metadata: dict = None, error_type: str = "unknown"):
        self.message = message
        self.metadata = metadata or {}
        self.error_type = error_type
        self.timestamp = time.time()
        self.trace_id = generate_trace_id()
    
    def to_dict(self) -> dict:
        """转换为字典格�?""
        return {
            "message": self.message,
            "metadata": self.metadata,
            "error_type": self.error_type,
            "timestamp": self.timestamp,
            "trace_id": self.trace_id
        }


class ErrorClassifier:
    """错误分类�?- 基于现有ErrorCategory和ErrorSeverity"""
    
    @staticmethod
    def classify_by_category(error: Exception) -> ErrorCategory:
        """根据异常类型分类"""
        error_name = type(error).__name__.lower()
        
        if any(keyword in error_name for keyword in ['file', 'io', 'permission']):
            return ErrorCategory.FILE_CORRUPTION
        elif any(keyword in error_name for keyword in ['network', 'connection', 'timeout']):
            return ErrorCategory.NETWORK
        elif any(keyword in error_name for keyword in ['data', 'format', 'parse']):
            return ErrorCategory.DATA
        elif any(keyword in error_name for keyword in ['validation', 'value', 'type']):
            return ErrorCategory.VALIDATION
        elif any(keyword in error_name for keyword in ['business', 'logic']):
            return ErrorCategory.BUSINESS
        else:
            return ErrorCategory.SYSTEM
    
    @staticmethod
    def classify_by_severity(error: Exception) -> ErrorSeverity:
        """根据异常类型确定严重�?""
        error_name = type(error).__name__.lower()
        
        if any(keyword in error_name for keyword in ['critical', 'fatal', 'system']):
            return ErrorSeverity.CRITICAL
        elif any(keyword in error_name for keyword in ['error', 'exception']):
            return ErrorSeverity.HIGH
        elif any(keyword in error_name for keyword in ['warning', 'warn']):
            return ErrorSeverity.MEDIUM
        elif any(keyword in error_name for keyword in ['info', 'notice']):
            return ErrorSeverity.LOW
        else:
            return ErrorSeverity.MEDIUM


class ErrorRecoveryStrategy:
    """错误恢复策略 - 基于现有HandlingStrategy"""
    
    def __init__(self, strategy_type: str = "default"):
        self.strategy_type = strategy_type
    
    def can_recover(self, error: Exception, context: ErrorContext) -> bool:
        """判断是否可以恢复"""
        severity = ErrorClassifier.classify_by_severity(error)
        
        # 严重错误通常不可恢复
        if severity == ErrorSeverity.CRITICAL:
            return False
        
        # 网络错误通常可以重试
        category = ErrorClassifier.classify_by_category(error)
        if category == ErrorCategory.NETWORK:
            return True
        
        # 数据验证错误通常不可恢复
        if category == ErrorCategory.VALIDATION:
            return False
        
        return True
    
    def get_retry_count(self, error: Exception) -> int:
        """获取重试次数"""
        category = ErrorClassifier.classify_by_category(error)
        
        if category == ErrorCategory.NETWORK:
            return 3
        elif category == ErrorCategory.DATA:
            return 1
        else:
            return 0


class ErrorHandler:
    """统一错误处理�?- 整合现有BaseExceptionHandler功能"""
    
    def __init__(self, logger: logging.Logger = None):
        self.logger = logger or logging.getLogger(__name__)
        self.classifier = ErrorClassifier()
        self.recovery_strategy = ErrorRecoveryStrategy()
    
    def handle_error(self, error: Exception, context: ErrorContext = None) -> dict:
        """处理错误 - 返回标准化错误信�?""
        if context is None:
            context = ErrorContext(str(error), error_type=type(error).__name__)
        
        # 分类错误
        category = self.classifier.classify_by_category(error)
        severity = self.classifier.classify_by_severity(error)
        
        # 记录审计日志
        audit_logger.log(
            stage="error_handling",
            event=f"错误处理: {category.value}",
            data={
                "error_category": category.value,
                "error_severity": severity.value,
                "error_type": context.error_type,
                "error_message": str(error),
                "context_data": context.metadata
            },
            trace_id=context.trace_id
        )
        
        # 构建错误响应
        error_response = {
            "error_id": context.trace_id,
            "category": category.value,
            "severity": severity.value,
            "message": context.message,
            "timestamp": context.timestamp,
            "can_recover": self.recovery_strategy.can_recover(error, context),
            "retry_count": self.recovery_strategy.get_retry_count(error)
        }
        
        return error_response

"""异常处理模块

提供统一的异常处理机制，包括异常捕获、日志记录和错误响应生成。
"""

import logging
import traceback
from collections.abc import Callable
from functools import wraps
from typing import Any

from .exceptions import (
    AuthenticationError,
    AuthorizationError,
    BaseException,
    CacheError,
    ConfigurationError,
    DataIntegrityError,
    NetworkError,
    RateLimitError,
    ResourceNotFoundError,
    ServiceUnavailableError,
    TimeoutError,
    ValidationError,
)


class ExceptionHandler:
    """异常处理器类

    提供统一的异常处理机制。
    """

    def __init__(
        self,
        logger: logging.Logger | None = None,
        default_error_code: str = "INTERNAL_ERROR",
        enable_traceback: bool = True,
    ):
        """初始化异常处理器

        Args:
            logger: 日志记录器，如果为None则创建默认记录器
            default_error_code: 默认错误代码
            enable_traceback: 是否启用堆栈跟踪记录
        """
        self.logger = logger or logging.getLogger(__name__)
        self.default_error_code = default_error_code
        self.enable_traceback = enable_traceback

        # 异常类型到错误代码的映射
        self._error_code_mapping = {
            ValidationError: "VALIDATION_ERROR",
            AuthenticationError: "AUTHENTICATION_ERROR",
            AuthorizationError: "AUTHORIZATION_ERROR",
            ResourceNotFoundError: "RESOURCE_NOT_FOUND",
            ServiceUnavailableError: "SERVICE_UNAVAILABLE",
            TimeoutError: "TIMEOUT_ERROR",
            RateLimitError: "RATE_LIMIT_ERROR",
            ConfigurationError: "CONFIGURATION_ERROR",
            DataIntegrityError: "DATA_INTEGRITY_ERROR",
            NetworkError: "NETWORK_ERROR",
            CacheError: "CACHE_ERROR",
        }

        # 异常处理器注册表
        self._handlers: dict[type[Exception], Callable] = {}

        # 注册默认处理器
        self._register_default_handlers()

    def _register_default_handlers(self) -> None:
        """注册默认异常处理器"""
        # 注册基础异常处理器
        self.register_handler(BaseException, self._handle_base_exception)

        # 注册特定异常处理器
        for exc_type in self._error_code_mapping.keys():
            self.register_handler(exc_type, self._handle_specific_exception)

    def register_handler(self, exception_type: type[Exception], handler: Callable) -> None:
        """注册异常处理器

        Args:
            exception_type: 异常类型
            handler: 异常处理函数
        """
        self._handlers[exception_type] = handler

    def unregister_handler(self, exception_type: type[Exception]) -> None:
        """注销异常处理器

        Args:
            exception_type: 异常类型
        """
        if exception_type in self._handlers:
            del self._handlers[exception_type]

    def get_handler(self, exception_type: type[Exception]) -> Callable | None:
        """获取异常处理器

        Args:
            exception_type: 异常类型

        Returns:
            Optional[Callable]: 异常处理函数，如果未注册则返回None
        """
        # 查找精确匹配的处理器
        if exception_type in self._handlers:
            return self._handlers[exception_type]

        # 查找父类处理器
        for exc_class in exception_type.__mro__:
            if exc_class in self._handlers:
                return self._handlers[exc_class]

        return None

    def handle(self, exception: Exception, context: dict[str, Any] | None = None) -> dict[str, Any]:
        """处理异常

        Args:
            exception: 异常实例
            context: 上下文信息

        Returns:
            Dict[str, Any]: 错误响应
        """
        context = context or {}

        # 获取异常处理器
        handler = self.get_handler(type(exception))

        if handler:
            return handler(exception, context)
        else:
            # 使用默认处理器
            return self._handle_unknown_exception(exception, context)

    def _handle_base_exception(
        self, exception: BaseException, context: dict[str, Any]
    ) -> dict[str, Any]:
        """处理基础异常

        Args:
            exception: 异常实例
            context: 上下文信息

        Returns:
            Dict[str, Any]: 错误响应
        """
        error_code = getattr(exception, "error_code", self.default_error_code)
        error_message = str(exception)

        # 记录日志
        self._log_exception(exception, error_code, context)

        return {
            "success": False,
            "error": {
                "code": error_code,
                "message": error_message,
                "details": getattr(exception, "details", None),
                "context": context,
            },
        }

    def _handle_specific_exception(
        self, exception: Exception, context: dict[str, Any]
    ) -> dict[str, Any]:
        """处理特定异常

        Args:
            exception: 异常实例
            context: 上下文信息

        Returns:
            Dict[str, Any]: 错误响应
        """
        error_code = self._error_code_mapping.get(type(exception), self.default_error_code)
        error_message = str(exception)

        # 记录日志
        self._log_exception(exception, error_code, context)

        return {
            "success": False,
            "error": {
                "code": error_code,
                "message": error_message,
                "details": getattr(exception, "details", None),
                "context": context,
            },
        }

    def _handle_unknown_exception(
        self, exception: Exception, context: dict[str, Any]
    ) -> dict[str, Any]:
        """处理未知异常

        Args:
            exception: 异常实例
            context: 上下文信息

        Returns:
            Dict[str, Any]: 错误响应
        """
        error_code = self.default_error_code
        error_message = "内部服务器错误"

        # 记录详细日志
        self.logger.error(
            "未知异常: %s",
            str(exception),
            extra={
                "error_code": error_code,
                "context": context,
                "traceback": traceback.format_exc() if self.enable_traceback else None,
            },
        )

        return {
            "success": False,
            "error": {"code": error_code, "message": error_message, "context": context},
        }

    def _log_exception(
        self, exception: Exception, error_code: str, context: dict[str, Any]
    ) -> None:
        """记录异常日志

        Args:
            exception: 异常实例
            error_code: 错误代码
            context: 上下文信息
        """
        log_level = getattr(exception, "log_level", logging.ERROR)

        extra_info = {
            "error_code": error_code,
            "exception_type": type(exception).__name__,
            "context": context,
        }

        if self.enable_traceback:
            extra_info["traceback"] = traceback.format_exc()

        self.logger.log(
            log_level, "异常处理: %s - %s", error_code, str(exception), extra=extra_info
        )

    def wrap_function(self, func: Callable) -> Callable:
        """包装函数，自动处理异常

        Args:
            func: 要包装的函数

        Returns:
            Callable: 包装后的函数
        """

        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                # 构建上下文信息
                context = {
                    "function": func.__name__,
                    "module": func.__module__,
                    "args": str(args),
                    "kwargs": str(kwargs),
                }

                # 处理异常
                error_response = self.handle(e, context)

                # 如果函数有返回值类型注解，返回错误响应
                # 否则重新抛出异常
                if hasattr(func, "__annotations__") and "return" in func.__annotations__:
                    return error_response
                else:
                    raise

        return wrapper

    def wrap_class_methods(self, cls: type, method_names: list | None = None) -> type:
        """包装类的方法，自动处理异常

        Args:
            cls: 要包装的类
            method_names: 要包装的方法名列表，如果为None则包装所有公共方法

        Returns:
            Type: 包装后的类
        """
        if method_names is None:
            # 包装所有公共方法
            method_names = [
                name
                for name in dir(cls)
                if not name.startswith("_") and callable(getattr(cls, name))
            ]

        for method_name in method_names:
            if hasattr(cls, method_name):
                original_method = getattr(cls, method_name)
                wrapped_method = self.wrap_function(original_method)
                setattr(cls, method_name, wrapped_method)

        return cls

    def create_error_response(
        self,
        error_code: str,
        message: str,
        details: Any | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """创建标准错误响应

        Args:
            error_code: 错误代码
            message: 错误消息
            details: 错误详情
            context: 上下文信息

        Returns:
            Dict[str, Any]: 错误响应
        """
        return {
            "success": False,
            "error": {
                "code": error_code,
                "message": message,
                "details": details,
                "context": context or {},
            },
        }

    def set_error_code_mapping(self, mapping: dict[type[Exception], str]) -> None:
        """设置错误代码映射

        Args:
            mapping: 错误代码映射字典
        """
        self._error_code_mapping.update(mapping)

    def get_error_code_mapping(self) -> dict[type[Exception], str]:
        """获取错误代码映射

        Returns:
            Dict[Type[Exception], str]: 错误代码映射字典
        """
        return self._error_code_mapping.copy()

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 异常处理器的字符串表示
        """
        handler_count = len(self._handlers)
        error_code = self.default_error_code
        return f"ExceptionHandler(handlers={handler_count}, default_error_code={error_code})"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 异常处理器的表示形式
        """
        return f"<ExceptionHandler handlers={len(self._handlers)}>"


# 全局异常处理器实例
_default_handler: ExceptionHandler | None = None


def get_default_handler() -> ExceptionHandler:
    """获取全局默认异常处理器

    Returns:
        ExceptionHandler: 异常处理器实例
    """
    global _default_handler

    if _default_handler is None:
        _default_handler = ExceptionHandler()

    return _default_handler


def set_default_handler(handler: ExceptionHandler) -> None:
    """设置全局默认异常处理器

    Args:
        handler: 异常处理器实例
    """
    global _default_handler
    _default_handler = handler


def handle_exception(exception: Exception, context: dict[str, Any] | None = None) -> dict[str, Any]:
    """使用全局处理器处理异常

    Args:
        exception: 异常实例
        context: 上下文信息

    Returns:
        Dict[str, Any]: 错误响应
    """
    return get_default_handler().handle(exception, context)


def wrap_function(func: Callable) -> Callable:
    """使用全局处理器包装函数

    Args:
        func: 要包装的函数

    Returns:
        Callable: 包装后的函数
    """
    return get_default_handler().wrap_function(func)


def wrap_class_methods(cls: type, method_names: list | None = None) -> type:
    """使用全局处理器包装类的方法

    Args:
        cls: 要包装的类
        method_names: 要包装的方法名列表

    Returns:
        Type: 包装后的类
    """
    return get_default_handler().wrap_class_methods(cls, method_names)


def create_error_response(
    error_code: str, message: str, details: Any | None = None, context: dict[str, Any] | None = None
) -> dict[str, Any]:
    """使用全局处理器创建错误响应

    Args:
        error_code: 错误代码
        message: 错误消息
        details: 错误详情
        context: 上下文信息

    Returns:
        Dict[str, Any]: 错误响应
    """
    return get_default_handler().create_error_response(error_code, message, details, context)

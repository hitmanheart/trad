"""错误处理模块

提供统一的错误处理机制，支持异常捕获、日志记录和错误恢复。
"""

import logging
import traceback
from collections.abc import Callable, Mapping
from functools import wraps
from typing import ParamSpec, TypeVar

# share 层不应反向依赖 zinfra；因此可直接导入，不需要 try/except 的"自救式"降级。
from share.exceptions import DataError, ServiceError
from share.exceptions.core_exceptions import CacheError, ConfigurationError, ValidationError

ERROR_HANDLER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

P = ParamSpec("P")
R = TypeVar("R")
JsonDict = dict[str, object]
RecoveryStrategy = Callable[[Exception, Mapping[str, object] | None, str | None], object]


class ErrorHandler:
    """错误处理器

    负责：
    - 异常捕获和处理
    - 错误日志记录
    - 错误恢复策略
    - 错误统计和监控
    """

    def __init__(self, logger_name: str | None = None) -> None:
        self.logger = logging.getLogger(logger_name or __name__)

        # 错误统计
        self._error_stats: dict[str, int] = {
            "total_errors": 0,
            "validation_errors": 0,
            "configuration_errors": 0,
            "data_errors": 0,
            "cache_errors": 0,
            "service_errors": 0,
            "other_errors": 0,
        }

        # 错误恢复策略
        self._recovery_strategies: dict[type[Exception], RecoveryStrategy] = {}

        # 错误处理配置
        self._config: JsonDict = {
            "enable_logging": True,
            "enable_recovery": True,
            "log_stack_trace": True,
            "max_retry_attempts": 3,
        }

    def handle_error(
        self,
        error: Exception,
        context: Mapping[str, object] | None = None,
        operation: str | None = None,
    ) -> bool:
        """处理错误

        Args:
            error: 异常对象
            context: 错误上下文信息
            operation: 操作名称

        Returns:
            bool: 是否成功处理错误
        """
        try:
            # 更新错误统计
            self._update_error_stats(error)

            # 记录错误日志
            if self._config_bool("enable_logging"):
                self._log_error(error, context, operation)

            # 尝试错误恢复
            if self._config_bool("enable_recovery"):
                return self._attempt_recovery(error, context, operation)

            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("错误处理失败: %s", e)
            return False

    def catch_errors(
        self,
        operation: str | None = None,
        context: Mapping[str, object] | None = None,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """错误捕获装饰器

        Args:
            operation: 操作名称
            context: 错误上下文信息

        Returns:
            Callable: 装饰器函数
        """

        def decorator(func: Callable[P, R]) -> Callable[P, R]:
            @wraps(func)
            def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
                try:
                    return func(*args, **kwargs)
                except ERROR_HANDLER_RECOVERABLE_EXCEPTIONS as e:
                    # 处理错误
                    self.handle_error(e, context, operation or func.__name__)
                    raise  # 重新抛出异常

            return wrapper

        return decorator

    def retry_on_error(
        self,
        max_attempts: int | None = None,
        operation: str | None = None,
        context: Mapping[str, object] | None = None,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """错误重试装饰器

        Args:
            max_attempts: 最大重试次数
            operation: 操作名称
            context: 错误上下文信息

        Returns:
            Callable: 装饰器函数
        """

        def decorator(func: Callable[P, R]) -> Callable[P, R]:
            @wraps(func)
            def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
                attempts = max_attempts or self._max_retry_attempts()

                for attempt in range(attempts):
                    try:
                        return func(*args, **kwargs)
                    except ERROR_HANDLER_RECOVERABLE_EXCEPTIONS as e:
                        # 如果是最后一次尝试，处理错误并抛出
                        if attempt == attempts - 1:
                            self.handle_error(e, context, operation or func.__name__)
                            raise

                        # 记录重试信息
                        self.logger.warning(
                            "操作 %s 第 %s 次重试: %s",
                            operation or func.__name__,
                            attempt + 1,
                            e,
                        )

                # 理论上不会执行到这里
                raise RuntimeError("重试逻辑异常")

            return wrapper

        return decorator

    def register_recovery_strategy(
        self,
        error_type: type[Exception],
        recovery_func: RecoveryStrategy,
    ) -> None:
        """注册错误恢复策略

        Args:
            error_type: 错误类型
            recovery_func: 恢复函数
        """
        self._recovery_strategies[error_type] = recovery_func
        self.logger.debug("注册错误恢复策略: %s", error_type.__name__)

    def configure(self, config: Mapping[str, object]) -> bool:
        """配置错误处理器

        Args:
            config: 配置字典

        Returns:
            bool: 是否配置成功
        """
        try:
            # 验证配置
            self._validate_config(config)

            # 更新配置
            self._config.update(dict(config))

            self.logger.info("错误处理器配置更新成功")
            return True

        except ValidationError as e:
            self.logger.error("错误处理器配置失败: %s", e)
            return False

    def get_error_stats(self) -> dict[str, int]:
        """获取错误统计信息

        Returns:
            Dict[str, int]: 错误统计信息
        """
        return self._error_stats.copy()

    def reset_error_stats(self) -> None:
        """重置错误统计"""
        for key in self._error_stats:
            self._error_stats[key] = 0
        self.logger.info("错误统计已重置")

    def _update_error_stats(self, error: Exception) -> None:
        """更新错误统计

        Args:
            error: 异常对象
        """
        self._error_stats["total_errors"] += 1

        if isinstance(error, ValidationError):
            self._error_stats["validation_errors"] += 1
        elif isinstance(error, ConfigurationError):
            self._error_stats["configuration_errors"] += 1
        elif self._is_data_error(error):
            self._error_stats["data_errors"] += 1
        elif isinstance(error, CacheError):
            self._error_stats["cache_errors"] += 1
        elif self._is_service_error(error):
            self._error_stats["service_errors"] += 1
        else:
            self._error_stats["other_errors"] += 1

    def _is_data_error(self, error: Exception) -> bool:
        """检查是否为数据错误。"""
        return isinstance(error, DataError)

    def _is_service_error(self, error: Exception) -> bool:
        """检查是否为服务错误。"""
        return isinstance(error, ServiceError)

    def _log_error(
        self,
        error: Exception,
        context: Mapping[str, object] | None = None,
        operation: str | None = None,
    ) -> None:
        """记录错误日志

        Args:
            error: 异常对象
            context: 错误上下文信息
            operation: 操作名称
        """
        # 构建日志消息
        message_parts = []

        if operation:
            message_parts.append(f"操作: {operation}")

        message_parts.append(f"错误: {error.__class__.__name__}: {str(error)}")

        if context:
            # 过滤敏感信息
            safe_context: JsonDict = {}
            for key, value in context.items():
                if isinstance(value, str) and len(value) > 100:
                    safe_context[key] = value[:100] + "..."
                else:
                    safe_context[key] = value
            message_parts.append(f"上下文: {safe_context}")

        # 记录错误日志
        self.logger.error(" | ".join(message_parts))

        # 记录堆栈跟踪
        if self._config_bool("log_stack_trace"):
            stack_trace = traceback.format_exc()
            if stack_trace and stack_trace != "NoneType: None\n":
                self.logger.debug("堆栈跟踪:\n%s", stack_trace)

    def _attempt_recovery(
        self,
        error: Exception,
        context: Mapping[str, object] | None = None,
        operation: str | None = None,
    ) -> bool:
        """尝试错误恢复

        Args:
            error: 异常对象
            context: 错误上下文信息
            operation: 操作名称

        Returns:
            bool: 是否成功恢复
        """
        # 查找匹配的恢复策略
        for error_type, recovery_func in self._recovery_strategies.items():
            if isinstance(error, error_type):
                try:
                    self.logger.info("尝试恢复错误: %s", error_type.__name__)

                    # 执行恢复函数
                    result = recovery_func(error, context, operation)

                    if result:
                        self.logger.info("错误恢复成功: %s", error_type.__name__)
                        return True
                    else:
                        self.logger.warning("错误恢复失败: %s", error_type.__name__)
                        return False

                except ERROR_HANDLER_RECOVERABLE_EXCEPTIONS as recovery_error:
                    self.logger.error("恢复策略执行失败: %s", recovery_error)
                    return False

        # 没有找到匹配的恢复策略
        self.logger.debug("未找到匹配的恢复策略: %s", error.__class__.__name__)
        return False

    def _validate_config(self, config: Mapping[str, object]) -> None:
        """验证配置

        Args:
            config: 配置字典

        Raises:
            ValidationError: 配置无效
        """
        # 验证布尔配置
        bool_fields = ["enable_logging", "enable_recovery", "log_stack_trace"]
        for field in bool_fields:
            if field in config:
                if not isinstance(config[field], bool):
                    raise ValidationError(f"{field}必须是布尔值")

        # 验证重试次数
        if "max_retry_attempts" in config:
            if (
                not isinstance(config["max_retry_attempts"], int)
                or config["max_retry_attempts"] < 1
            ):
                raise ValidationError("最大重试次数必须是正整数")

    def _config_bool(self, key: str) -> bool:
        return self._config.get(key) is True

    def _max_retry_attempts(self) -> int:
        value = self._config.get("max_retry_attempts", 3)
        return value if isinstance(value, int) and value >= 1 else 3


# 全局错误处理器实例
_default_error_handler = ErrorHandler()

# 导出的错误处理器实例和装饰器
error_handler = _default_error_handler.catch_errors


def handle_error(
    error: Exception,
    context: Mapping[str, object] | None = None,
    operation: str | None = None,
) -> bool:
    """全局错误处理函数

    Args:
        error: 异常对象
        context: 错误上下文信息
        operation: 操作名称

    Returns:
        bool: 是否成功处理错误
    """
    return _default_error_handler.handle_error(error, context, operation)


def catch_errors(
    operation: str | None = None,
    context: Mapping[str, object] | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """全局错误捕获装饰器

    Args:
        operation: 操作名称
        context: 错误上下文信息

    Returns:
        Callable: 装饰器函数
    """
    return _default_error_handler.catch_errors(operation, context)


def retry_on_error(
    max_attempts: int | None = None,
    operation: str | None = None,
    context: Mapping[str, object] | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """全局错误重试装饰器

    Args:
        max_attempts: 最大重试次数
        operation: 操作名称
        context: 错误上下文信息

    Returns:
        Callable: 装饰器函数
    """
    return _default_error_handler.retry_on_error(max_attempts, operation, context)


def register_recovery_strategy(
    error_type: type[Exception],
    recovery_func: RecoveryStrategy,
) -> None:
    """全局注册错误恢复策略

    Args:
        error_type: 错误类型
        recovery_func: 恢复函数
    """
    _default_error_handler.register_recovery_strategy(error_type, recovery_func)


def configure_error_handler(config: Mapping[str, object]) -> bool:
    """全局配置错误处理器

    Args:
        config: 配置字典

    Returns:
        bool: 是否配置成功
    """
    return _default_error_handler.configure(config)


def get_error_stats() -> dict[str, int]:
    """获取全局错误统计信息

    Returns:
        Dict[str, int]: 错误统计信息
    """
    return _default_error_handler.get_error_stats()


def reset_error_stats() -> None:
    """重置全局错误统计"""
    _default_error_handler.reset_error_stats()

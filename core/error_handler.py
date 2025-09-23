#!/usr/bin/env python3
"""错误处理模块 - 提供统一的错误分类、重试策略和恢复机制"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .audit import audit_logger


class ErrorSeverity(Enum):
    """错误严重性级别"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ErrorCategory(Enum):
    """错误分类"""

    NETWORK = "network"
    DATA = "data"
    AUTHENTICATION = "authentication"
    CONFIGURATION = "configuration"
    BUSINESS_LOGIC = "business_logic"
    SYSTEM = "system"
    UNKNOWN = "unknown"


@dataclass
class ErrorContext:
    """错误上下文信息"""

    error: Exception
    operation: str
    timestamp: float
    trace_id: str | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = time.time()
        if self.metadata is None:
            self.metadata = {}


class ErrorClassifier:
    """错误分类器 - 根据异常类型和上下文进行错误分类"""

    def __init__(self):
        self._classification_rules = {
            "ConnectionError": (ErrorCategory.NETWORK, ErrorSeverity.HIGH),
            "TimeoutError": (ErrorCategory.NETWORK, ErrorSeverity.MEDIUM),
            "AuthenticationError": (ErrorCategory.AUTHENTICATION, ErrorSeverity.HIGH),
            "ConfigurationError": (ErrorCategory.CONFIGURATION, ErrorSeverity.HIGH),
            "ValidationError": (ErrorCategory.DATA, ErrorSeverity.MEDIUM),
            "ValueError": (ErrorCategory.DATA, ErrorSeverity.MEDIUM),
            "KeyError": (ErrorCategory.DATA, ErrorSeverity.LOW),
        }

    def classify(self, context: ErrorContext) -> tuple[ErrorCategory, ErrorSeverity]:
        """分类错误"""
        error_type = type(context.error).__name__

        # 检查具体的异常类型
        if error_type in self._classification_rules:
            return self._classification_rules[error_type]

        # 检查异常消息中的关键词
        error_msg = str(context.error).lower()
        if "timeout" in error_msg or "connection" in error_msg:
            return ErrorCategory.NETWORK, ErrorSeverity.MEDIUM
        elif "auth" in error_msg or "permission" in error_msg:
            return ErrorCategory.AUTHENTICATION, ErrorSeverity.HIGH
        elif "config" in error_msg:
            return ErrorCategory.CONFIGURATION, ErrorSeverity.HIGH

        return ErrorCategory.UNKNOWN, ErrorSeverity.MEDIUM

    def get_severity(self, context: ErrorContext) -> ErrorSeverity:
        """获取错误严重性"""
        _, severity = self.classify(context)
        return severity


class RetryPolicy:
    """重试策略"""

    def __init__(
        self,
        max_attempts: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        backoff_factor: float = 2.0,
    ):
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.backoff_factor = backoff_factor

    def should_retry(self, context: ErrorContext, attempt: int) -> bool:
        """判断是否应该重试"""
        if attempt >= self.max_attempts:
            return False

        # 根据错误类型决定是否重试
        error_type = type(context.error).__name__
        non_retryable_errors = {
            "AuthenticationError",
            "PermissionError",
            "ValueError",
            "ConfigurationError",
            "ValidationError",
        }

        return error_type not in non_retryable_errors

    def get_delay(self, attempt: int) -> float:
        """计算重试延迟时间"""
        delay = self.base_delay * (self.backoff_factor**attempt)
        return min(delay, self.max_delay)


class ErrorRecoveryStrategy:
    """错误恢复策略"""

    def __init__(self):
        self._recovery_handlers: dict[ErrorCategory, Callable] = {
            ErrorCategory.NETWORK: self._recover_network_error,
            ErrorCategory.DATA: self._recover_data_error,
            ErrorCategory.CONFIGURATION: self._recover_config_error,
        }

    def can_recover(self, category: ErrorCategory, context: ErrorContext) -> bool:
        """判断是否可以恢复指定类型的错误"""
        # 网络错误通常可以恢复
        if category == ErrorCategory.NETWORK:
            return True

        # 数据错误和配置错误通常需要人工干预
        if category in (ErrorCategory.DATA, ErrorCategory.CONFIGURATION):
            return False

        # 认证错误不可恢复
        if category == ErrorCategory.AUTHENTICATION:
            return False

        # 系统错误通常不可恢复
        if category == ErrorCategory.SYSTEM:
            return False

        # 业务逻辑错误可能可以恢复
        if category == ErrorCategory.BUSINESS_LOGIC:
            return True

        # 未知错误默认不可恢复
        return False

    def recover(self, context: ErrorContext) -> bool:
        """尝试恢复错误"""
        classifier = ErrorClassifier()
        category, _ = classifier.classify(context)

        handler = self._recovery_handlers.get(category)
        if handler:
            try:
                return handler(context)
            except Exception as e:
                logging.warning(f"Recovery failed for {category}: {e}")
                return False

        return False

    def _recover_network_error(self, context: ErrorContext) -> bool:
        """网络错误恢复"""
        # 简单的网络错误恢复逻辑
        logging.info(f"Attempting network error recovery for: {context.operation}")
        return True  # 假设可以通过重试恢复

    def _recover_data_error(self, context: ErrorContext) -> bool:
        """数据错误恢复"""
        logging.info(f"Attempting data error recovery for: {context.operation}")
        return False  # 数据错误通常需要人工干预

    def _recover_config_error(self, context: ErrorContext) -> bool:
        """配置错误恢复"""
        logging.info(f"Attempting config error recovery for: {context.operation}")
        return False  # 配置错误需要修复配置


class ErrorHandler:
    """统一错误处理器"""

    def __init__(
        self,
        retry_policy: RetryPolicy | None = None,
        recovery_strategy: ErrorRecoveryStrategy | None = None,
    ):
        self.classifier = ErrorClassifier()
        self.retry_policy = retry_policy or RetryPolicy()
        self.recovery_strategy = recovery_strategy or ErrorRecoveryStrategy()
        self._error_stats: dict[str, int] = {}

    def handle_error(
        self,
        error: Exception,
        operation: str,
        trace_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """处理错误, 返回是否成功恢复"""
        context = ErrorContext(
            error=error,
            operation=operation,
            timestamp=time.time(),
            trace_id=trace_id,
            metadata=metadata or {},
        )

        # 分类错误
        category, severity = self.classifier.classify(context)

        # 记录错误统计
        error_key = f"{type(error).__name__}:{operation}"
        self._error_stats[error_key] = self._error_stats.get(error_key, 0) + 1

        # 审计日志
        audit_logger.log_exception(
            error,
            context={
                "operation": operation,
                "category": category.value,
                "severity": severity.value,
                "trace_id": trace_id,
            },
        )

        # 尝试恢复
        if self.recovery_strategy.recover(context):
            logging.info(f"Successfully recovered from error in {operation}")
            return True

        # 记录处理失败
        logging.error(f"Failed to handle error in {operation}: {error}")
        return False

    def execute_with_retry(self, func: Callable, operation: str, *args, **kwargs) -> Any:
        """带重试的函数执行"""
        attempt = 0
        last_error = None

        while attempt < self.retry_policy.max_attempts:
            try:
                return func(*args, **kwargs)
            except Exception as error:
                last_error = error
                context = ErrorContext(error=error, operation=operation, timestamp=time.time())

                if not self.retry_policy.should_retry(context, attempt):
                    break

                delay = self.retry_policy.get_delay(attempt)
                logging.warning(
                    f"Attempt {attempt + 1} failed for {operation}, retrying in {delay}s: {error}"
                )
                time.sleep(delay)
                attempt += 1

        # 所有重试都失败了
        if last_error:
            self.handle_error(last_error, operation)
            raise last_error

    def get_error_stats(self) -> dict[str, int]:
        """获取错误统计信息"""
        return self._error_stats.copy()

    def reset_stats(self):
        """重置错误统计"""
        self._error_stats.clear()


# 全局错误处理器实例
error_handler = ErrorHandler()

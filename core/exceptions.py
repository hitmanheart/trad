#!/usr/bin/env python3
"""Trading system exceptions and error handling."""

import json
import logging
import traceback
from datetime import datetime
from enum import Enum
from typing import Any


class ErrorSeverity(Enum):
    """错误严重性级别"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TradingSystemError(Exception):
    """Base exception for all trading system errors."""

    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        context: dict[str, Any] | None = None,
        original_exception: Exception | None = None,
        trace_id: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.__class__.__name__
        self.context = context or {}
        self.original_exception = original_exception
        self.trace_id = trace_id
        self.details: dict[str, Any] = details or {}
        self.timestamp = datetime.now().isoformat()
        self.traceback_info = traceback.format_exc()

    def to_dict(self) -> dict[str, Any]:
        """Convert exception to dictionary."""
        return {
            "error_type": self.__class__.__name__,
            "message": self.message,
            "error_code": self.error_code,
            "context": self.context,
            "timestamp": self.timestamp,
            "traceback": self.traceback_info,
            "trace_id": self.trace_id,
            "original_exception": str(self.original_exception) if self.original_exception else None,
            "details": self.details,
        }


class DataSourceError(TradingSystemError):
    """数据源相关错误"""

    pass

    def to_json(self) -> str:
        """Convert exception to JSON string."""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @property
    def severity(self) -> ErrorSeverity:
        """Get error severity level."""
        return ErrorSeverity.MEDIUM  # Default severity


# Trading system exception hierarchy
class TradingSystemException(TradingSystemError):
    """Alias for TradingSystemError for backward compatibility."""

    pass


class AuthenticationException(TradingSystemError):
    """Authentication related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.HIGH


class AuthenticationError(AuthenticationException):
    """Alias for AuthenticationException."""

    pass


class ConfigurationException(TradingSystemError):
    """Configuration related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.HIGH


class ConfigurationError(ConfigurationException):
    """Alias for ConfigurationException."""

    pass


class ConfigError(TradingSystemError):
    """配置相关异常"""

    pass


class DataTypeException(TradingSystemError):
    """Data type related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class DataException(TradingSystemError):
    """Data related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class DataIntegrityException(DataException):
    """数据完整性异常"""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.HIGH


class DataSourceException(DataException):
    """数据源异常"""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class DownloadException(TradingSystemError):
    """下载异常"""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class GapAnalysisException(TradingSystemError):
    """缺口分析异常"""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class UnknownGapDataTypeError(GapAnalysisException):
    """未知数据类型错误"""

    def __init__(
        self,
        data_type: str,
        available_types: list[str],
        trace_id: str | None = None,
        context: dict[str, Any] | None = None,
    ):
        available_types_str = ", ".join(available_types)
        message = f"未知的数据类型 '{data_type}'。可用类型: {available_types_str}"

        super().__init__(
            message=message,
            error_code="UNKNOWN_GAP_DATA_TYPE",
            context=context,
            trace_id=trace_id,
        )
        self.data_type = data_type
        self.available_types = available_types

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class NetworkException(TradingSystemError):
    """Network related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.HIGH


class TimeoutException(TradingSystemError):
    """Timeout related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class PermissionException(TradingSystemError):
    """Permission related errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.HIGH


# Dependency injection related exceptions
class CircularDependencyException(TradingSystemError):
    """Circular dependency detected in DI container."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.CRITICAL


class ServiceNotFoundException(TradingSystemError):
    """Service not found in DI container."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.HIGH


class DataError(TradingSystemError):
    """数据相关异常"""

    pass


class StrategyError(TradingSystemError):
    """策略相关异常"""

    pass


class TraderError(StrategyError):
    """交易员相关错误的基类"""

    pass


class DataValidationError(TraderError):
    """当输入数据验证失败时引发"""

    pass


class TraderStatusError(TraderError):
    """当交易员状态转换无效时引发"""

    pass


class TraderConfigError(TraderError):
    """当交易员配置无效时引发"""

    pass


class TraderInitializationError(TraderError):
    """当交易员初始化失败时引发"""

    pass


class DecisionLogicError(TraderError):
    """当交易决策逻辑失败时引发"""

    pass


class InsufficientFundsError(TraderError):
    """当账户资金不足时引发"""

    pass


class InsufficientPositionError(TraderError):
    """当持仓不足时引发"""

    pass


class BacktestError(TradingSystemError):
    """回测相关异常"""

    pass


class ModelError(TradingSystemError):
    """模型相关异常"""

    pass


class APIError(TradingSystemError):
    """API调用相关异常"""

    pass


class RiskError(TradingSystemError):
    """风险控制相关异常"""

    pass


class UIError(TradingSystemError):
    """UI层相关异常"""

    pass


class ServiceError(TradingSystemError):
    """服务相关异常"""

    pass


class ServiceRegistrationError(ServiceError):
    """服务注册异常"""

    pass


class ServiceNotFoundError(ServiceError):
    """服务未找到异常"""

    pass


class ServiceStateError(ServiceError):
    """服务状态异常"""

    pass


class ValidationException(TradingSystemError):
    """Data validation errors."""

    @property
    def severity(self) -> ErrorSeverity:
        return ErrorSeverity.MEDIUM


class ValidationError(ValidationException):
    """数据验证相关异常"""

    pass


class CacheError(TradingSystemError):
    """缓存相关异常"""

    pass


def handle_exception(
    e: Exception,
    logger: logging.Logger | None = None,
    additional_context: dict[str, Any] | None = None,
) -> None:
    """统一异常处理函数

    - 根据异常类型与错误码选择日志级别
    - 追加上下文，方便观测与排障
    """
    if logger is None:
        logger = logging.getLogger("exception")

    ctx: dict[str, Any] = dict(additional_context or {})

    if isinstance(e, TradingSystemError):
        error_info = e.to_dict()
        error_info.update(ctx)
        if e.error_code >= 500:
            logger.error(f"系统异常: {e}", exc_info=True, extra={"error_info": error_info})
        else:
            logger.warning(f"业务异常: {e}", exc_info=True, extra={"error_info": error_info})
    else:
        logger.error(f"未处理的异常: {e!s}", exc_info=True, extra={"additional_context": ctx})


def convert_exception(
    e: Exception,
    error_code: int = 500,
    additional_details: dict[str, Any] | None = None,
) -> TradingSystemError:
    """将普通异常转换为交易系统异常，保持统一的异常结构。"""
    if isinstance(e, TradingSystemError):
        return e

    details: dict[str, Any] = dict(additional_details or {})
    details["original_exception"] = str(e)

    return TradingSystemError(
        message=f"{type(e).__name__}: {e!s}", error_code=error_code, details=details
    )

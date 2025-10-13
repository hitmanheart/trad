"""Share层异常模块

提供零依赖的异常类型定义，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础异常类型。
"""

from .core_exceptions import (
    APIError,
    AuthenticationError,
    AuthorizationError,
    BaseError,
    BusinessLogicError,
    CacheError,
    ConfigurationError,
    DatabaseError,
    DataError,
    DataProcessingError,
    ExternalServiceError,
    GapAnalysisException,
    NetworkError,
    ResourceError,
    ServiceError,
    StrategyError,
    StrategyExecutionError,
    StrategyLoadError,
    StrategyRegistrationError,
    TimeoutError,
    # 向后兼容别名
    TradingSystemError,
    UIError,
    ValidationError,
    convert_exception,
    create_config_error,
    create_service_error,
    create_timeout_error,
    # 异常工厂函数
    create_validation_error,
)
from .error_response import (
    ErrorCode,
    ErrorResponse,
    ErrorResponseBuilder,
    create_error_response,
    create_system_error,
    create_validation_error as create_validation_error_response,
    format_api_error,
)
from .error_types import (
    ErrorCategory,
    ErrorSeverity,
    get_error_category_mapping,
    get_error_severity_mapping,
)

__all__ = [
    # 错误类型和严重性
    "ErrorCategory",
    "ErrorSeverity",
    "get_error_category_mapping",
    "get_error_severity_mapping",

    # 核心异常类
    "BaseError",
    "ValidationError",
    "ConfigurationError",
    "DataError",
    "ServiceError",
    "CacheError",
    "DatabaseError",
    "NetworkError",
    "AuthenticationError",
    "AuthorizationError",
    "TimeoutError",
    "ResourceError",
    "BusinessLogicError",
    "StrategyError",
    "StrategyExecutionError",
    "StrategyLoadError",
    "StrategyRegistrationError",
    "APIError",
    "UIError",
    "GapAnalysisException",

    # 向后兼容别名
    "TradingSystemError",
    "DataProcessingError",
    "ExternalServiceError",

    # 异常工厂函数
    "create_validation_error",
    "create_config_error",
    "create_service_error",
    "create_timeout_error",
    "convert_exception",

    # 错误响应相关
    "ErrorCode",
    "ErrorResponse",
    "ErrorResponseBuilder",
    "create_error_response",
    "create_validation_error_response",
    "create_system_error",
    "format_api_error",
]

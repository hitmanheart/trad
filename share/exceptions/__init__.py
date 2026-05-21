"""Share层异常模块

提供零依赖的异常类型定义，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础异常类型。
"""

from share.types.error_types import (
    ERROR_CATEGORY_MAPPING,
    ERROR_SEVERITY_MAPPING,
    ErrorCategory,
    ErrorSeverity,
    get_error_category,
    get_error_severity,
)

from .core_exceptions import (
    APIError,
    AuthenticationError,
    AuthorizationError,
    BaseError,
    BusinessError,
    BusinessLogicError,
    CacheError,
    ConfigurationError,
    ConflictError,
    DatabaseError,
    DataError,
    GapAnalysisException,
    InsufficientPositionError,
    NetworkError,
    RateLimitError,
    ResourceError,
    ResourceNotFoundError,
    ServiceError,
    ServiceRegistrationError,
    StrategyError,
    StrategyExecutionError,
    StrategyLoadError,
    StrategyRegistrationError,
    TimeoutError,
    TradingSystemError,
    UIError,
    ValidationError,
    convert_exception,
    create_authentication_error,
    create_authorization_error,
    create_business_error,
    create_configuration_error,
    create_conflict_error,
    create_data_error,
    create_rate_limit_error,
    create_resource_not_found_error,
    create_service_error,
    create_timeout_error,
    create_validation_error,
)
from .error_response import ErrorCode, ErrorResponse, ErrorResponseBuilder, create_error_response

__all__ = [
    # 错误类型和严重性
    "ErrorCategory",
    "ErrorSeverity",
    "ERROR_CATEGORY_MAPPING",
    "ERROR_SEVERITY_MAPPING",
    "get_error_category",
    "get_error_severity",
    "ErrorCode",
    "ErrorResponse",
    "ErrorResponseBuilder",
    "create_error_response",
    # 基础异常类
    "BaseError",
    "TradingSystemError",
    "ValidationError",
    "BusinessError",
    "BusinessLogicError",
    "DataError",
    "ServiceError",
    "ConfigurationError",
    "AuthenticationError",
    "AuthorizationError",
    "ResourceNotFoundError",
    "ResourceError",
    "ConflictError",
    "RateLimitError",
    "TimeoutError",
    "CacheError",
    "DatabaseError",
    "NetworkError",
    # 策略相关异常
    "StrategyError",
    "StrategyExecutionError",
    "StrategyLoadError",
    "StrategyRegistrationError",
    # API和UI异常
    "APIError",
    "UIError",
    # 特殊异常
    "GapAnalysisException",
    "InsufficientPositionError",
    # 工厂函数
    "create_validation_error",
    "create_business_error",
    "create_data_error",
    "create_service_error",
    "create_configuration_error",
    "create_authentication_error",
    "create_authorization_error",
    "create_resource_not_found_error",
    "create_conflict_error",
    "create_rate_limit_error",
    "create_timeout_error",
    # 特殊异常
    "ServiceRegistrationError",
    # 异常转换
    "convert_exception",
]

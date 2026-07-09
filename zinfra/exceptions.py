"""异常定义模块

提供统一的异常类定义，包括基础异常和特定领域异常。
"""

class BaseException(Exception):
    """基础异常类

    所有自定义异常的基类，提供统一的异常处理接口。
    """

    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        details: object | None = None,
        log_level: str | None = None,
    ) -> None:
        """初始化基础异常

        Args:
            message: 异常消息
            error_code: 错误代码
            details: 错误详情
            log_level: 日志级别
        """
        super().__init__(message)
        self.message = message
        self.error_code = error_code or "UNKNOWN_ERROR"
        self.details = details
        self.log_level = log_level or "ERROR"

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 异常的字符串表示
        """
        return f"[{self.error_code}] {self.message}"

    def to_dict(self) -> dict[str, object]:
        """转换为字典格式

        Returns:
            dict[str, object]: 异常的字典表示
        """
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": self.details,
            "log_level": self.log_level,
        }


class ValidationError(BaseException):
    """验证错误异常

    当数据验证失败时抛出。
    """

    def __init__(
        self,
        message: str,
        field: str | None = None,
        value: object | None = None,
        validation_rules: dict[str, object] | None = None,
    ) -> None:
        """初始化验证错误异常

        Args:
            message: 异常消息
            field: 验证失败的字段名
            value: 验证失败的值
            validation_rules: 验证规则
        """
        details = {"field": field, "value": value, "validation_rules": validation_rules}
        super().__init__(message, "VALIDATION_ERROR", details, "WARNING")


# Trader specific exceptions
class DataValidationError(ValidationError):
    """数据验证错误异常，用于交易员数据验证失败"""

    pass


class DecisionLogicError(BaseException):
    """决策逻辑错误异常，用于交易决策逻辑错误"""

    def __init__(self, message: str, trader_name: str | None = None) -> None:
        details = {"trader_name": trader_name}
        super().__init__(message, "DECISION_LOGIC_ERROR", details, "ERROR")


class TraderConfigError(BaseException):
    """交易员配置错误异常"""

    def __init__(self, message: str, config_key: str | None = None) -> None:
        details = {"config_key": config_key}
        super().__init__(message, "TRADER_CONFIG_ERROR", details, "ERROR")


class TraderInitializationError(BaseException):
    """交易员初始化错误异常"""

    def __init__(self, message: str, trader_name: str | None = None) -> None:
        details = {"trader_name": trader_name}
        super().__init__(message, "TRADER_INITIALIZATION_ERROR", details, "ERROR")


class TraderStatusError(BaseException):
    """交易员状态错误异常"""

    def __init__(
        self, message: str, current_status: str | None = None, expected_status: str | None = None
    ) -> None:
        details = {"current_status": current_status, "expected_status": expected_status}
        super().__init__(message, "TRADER_STATUS_ERROR", details, "ERROR")


class AuthenticationError(BaseException):
    """认证错误异常

    当用户认证失败时抛出。
    """

    def __init__(self, message: str, user_id: str | None = None, auth_method: str | None = None) -> None:
        """初始化认证错误异常

        Args:
            message: 异常消息
            user_id: 用户ID
            auth_method: 认证方法
        """
        details = {"user_id": user_id, "auth_method": auth_method}
        super().__init__(message, "AUTHENTICATION_ERROR", details, "WARNING")


class AuthorizationError(BaseException):
    """授权错误异常

    当用户权限不足时抛出。
    """

    def __init__(
        self,
        message: str,
        user_id: str | None = None,
        required_permissions: list | None = None,
        resource: str | None = None,
    ) -> None:
        """初始化授权错误异常

        Args:
            message: 异常消息
            user_id: 用户ID
            required_permissions: 所需权限列表
            resource: 资源标识
        """
        details = {
            "user_id": user_id,
            "required_permissions": required_permissions,
            "resource": resource,
        }
        super().__init__(message, "AUTHORIZATION_ERROR", details, "WARNING")


class ResourceNotFoundError(BaseException):
    """资源未找到异常

    当请求的资源不存在时抛出。
    """

    def __init__(
        self, message: str, resource_type: str | None = None, resource_id: str | None = None
    ) -> None:
        """初始化资源未找到异常

        Args:
            message: 异常消息
            resource_type: 资源类型
            resource_id: 资源ID
        """
        details = {"resource_type": resource_type, "resource_id": resource_id}
        super().__init__(message, "RESOURCE_NOT_FOUND", details, "INFO")


class ServiceUnavailableError(BaseException):
    """服务不可用异常

    当依赖的服务不可用时抛出。
    """

    def __init__(
        self,
        message: str,
        service_name: str | None = None,
        endpoint: str | None = None,
        retry_after: int | None = None,
    ) -> None:
        """初始化服务不可用异常

        Args:
            message: 异常消息
            service_name: 服务名称
            endpoint: 服务端点
            retry_after: 重试等待时间（秒）
        """
        details = {"service_name": service_name, "endpoint": endpoint, "retry_after": retry_after}
        super().__init__(message, "SERVICE_UNAVAILABLE", details, "ERROR")


class ServiceRegistrationError(BaseException):
    """Service registration error.

    Raised when registering/unregistering a service fails.
    """

    def __init__(
        self,
        message: str,
        service_name: str | None = None,
        details: object | None = None,
    ) -> None:
        merged_details = {"service_name": service_name, "details": details}
        super().__init__(message, "SERVICE_REGISTRATION_ERROR", merged_details, "ERROR")


class TimeoutError(BaseException):
    """超时异常

    当操作超时时抛出。
    """

    def __init__(
        self, message: str, operation: str | None = None, timeout_duration: float | None = None
    ) -> None:
        """初始化超时异常

        Args:
            message: 异常消息
            operation: 操作名称
            timeout_duration: 超时时长（秒）
        """
        details = {"operation": operation, "timeout_duration": timeout_duration}
        super().__init__(message, "TIMEOUT_ERROR", details, "WARNING")


class RateLimitError(BaseException):
    """速率限制异常

    当请求超过速率限制时抛出。
    """

    def __init__(
        self,
        message: str,
        limit: int | None = None,
        remaining: int | None = None,
        reset_time: int | None = None,
    ) -> None:
        """初始化速率限制异常

        Args:
            message: 异常消息
            limit: 限制数量
            remaining: 剩余数量
            reset_time: 重置时间戳
        """
        details = {"limit": limit, "remaining": remaining, "reset_time": reset_time}
        super().__init__(message, "RATE_LIMIT_ERROR", details, "WARNING")


class ConfigurationError(BaseException):
    """配置错误异常

    当配置无效或缺失时抛出。
    """

    def __init__(
        self, message: str, config_key: str | None = None, config_value: object | None = None
    ) -> None:
        """初始化配置错误异常

        Args:
            message: 异常消息
            config_key: 配置键
            config_value: 配置值
        """
        details = {"config_key": config_key, "config_value": config_value}
        super().__init__(message, "CONFIGURATION_ERROR", details, "ERROR")


class DataIntegrityError(BaseException):
    """数据完整性异常

    当数据完整性被破坏时抛出。
    """

    def __init__(self, message: str, data_source: str | None = None, constraint: str | None = None) -> None:
        """初始化数据完整性异常

        Args:
            message: 异常消息
            data_source: 数据源
            constraint: 约束条件
        """
        details = {"data_source": data_source, "constraint": constraint}
        super().__init__(message, "DATA_INTEGRITY_ERROR", details, "ERROR")


class NetworkError(BaseException):
    """网络错误异常

    当网络操作失败时抛出。
    """

    def __init__(
        self,
        message: str,
        host: str | None = None,
        port: int | None = None,
        protocol: str | None = None,
    ) -> None:
        """初始化网络错误异常

        Args:
            message: 异常消息
            host: 主机地址
            port: 端口号
            protocol: 协议类型
        """
        details = {"host": host, "port": port, "protocol": protocol}
        super().__init__(message, "NETWORK_ERROR", details, "ERROR")


class CacheError(BaseException):
    """缓存错误异常

    当缓存操作失败时抛出。
    """

    def __init__(
        self,
        message: str,
        cache_type: str | None = None,
        operation: str | None = None,
        key: str | None = None,
    ) -> None:
        """初始化缓存错误异常

        Args:
            message: 异常消息
            cache_type: 缓存类型
            operation: 操作类型
            key: 缓存键
        """
        details = {"cache_type": cache_type, "operation": operation, "key": key}
        super().__init__(message, "CACHE_ERROR", details, "WARNING")


class BusinessLogicError(BaseException):
    """业务逻辑异常

    当业务逻辑规则被违反时抛出。
    """

    def __init__(
        self, message: str, business_rule: str | None = None, context: dict[str, object] | None = None
    ) -> None:
        """初始化业务逻辑异常

        Args:
            message: 异常消息
            business_rule: 业务规则
            context: 业务上下文
        """
        details = {"business_rule": business_rule, "context": context}
        super().__init__(message, "BUSINESS_LOGIC_ERROR", details, "ERROR")


class ExternalServiceError(BaseException):
    """外部服务异常

    当调用外部服务失败时抛出。
    """

    def __init__(
        self,
        message: str,
        service_name: str | None = None,
        status_code: int | None = None,
        response_body: str | None = None,
    ) -> None:
        """初始化外部服务异常

        Args:
            message: 异常消息
            service_name: 服务名称
            status_code: 状态码
            response_body: 响应体
        """
        details = {
            "service_name": service_name,
            "status_code": status_code,
            "response_body": response_body,
        }
        super().__init__(message, "EXTERNAL_SERVICE_ERROR", details, "ERROR")


class FileSystemError(BaseException):
    """文件系统异常

    当文件系统操作失败时抛出。
    """

    def __init__(self, message: str, file_path: str | None = None, operation: str | None = None) -> None:
        """初始化文件系统异常

        Args:
            message: 异常消息
            file_path: 文件路径
            operation: 操作类型
        """
        details = {"file_path": file_path, "operation": operation}
        super().__init__(message, "FILE_SYSTEM_ERROR", details, "ERROR")


class DatabaseError(BaseException):
    """数据库异常

    当数据库操作失败时抛出。
    """

    def __init__(
        self,
        message: str,
        database_name: str | None = None,
        query: str | None = None,
        parameters: dict[str, object] | None = None,
    ) -> None:
        """初始化数据库异常

        Args:
            message: 异常消息
            database_name: 数据库名称
            query: 查询语句
            parameters: 查询参数
        """
        details = {"database_name": database_name, "query": query, "parameters": parameters}
        super().__init__(message, "DATABASE_ERROR", details, "ERROR")


class SerializationError(BaseException):
    """序列化异常

    当数据序列化或反序列化失败时抛出。
    """

    def __init__(self, message: str, data_type: str | None = None, format_type: str | None = None) -> None:
        """初始化序列化异常

        Args:
            message: 异常消息
            data_type: 数据类型
            format_type: 格式类型
        """
        details = {"data_type": data_type, "format_type": format_type}
        super().__init__(message, "SERIALIZATION_ERROR", details, "ERROR")


class SecurityError(BaseException):
    """安全异常

    当安全相关操作失败时抛出。
    """

    def __init__(self, message: str, security_context: dict[str, object] | None = None) -> None:
        """初始化安全异常

        Args:
            message: 异常消息
            security_context: 安全上下文
        """
        details = {"security_context": security_context}
        super().__init__(message, "SECURITY_ERROR", details, "ERROR")


class AuditError(BaseException):
    """审计异常

    当审计操作失败时抛出。
    """

    def __init__(
        self,
        message: str,
        audit_action: str | None = None,
        audit_context: dict[str, object] | None = None,
    ) -> None:
        """初始化审计异常

        Args:
            message: 异常消息
            audit_action: 审计操作
            audit_context: 审计上下文
        """
        details = {"audit_action": audit_action, "audit_context": audit_context}
        super().__init__(message, "AUDIT_ERROR", details, "ERROR")


class DataLoaderError(BaseException):
    """数据加载器异常

    当数据加载器操作失败时抛出。
    """

    def __init__(
        self, message: str, loader_name: str | None = None, data_source: str | None = None
    ) -> None:
        """初始化数据加载器异常

        Args:
            message: 异常消息
            loader_name: 加载器名称
            data_source: 数据源
        """
        details = {"loader_name": loader_name, "data_source": data_source}
        super().__init__(message, "DATA_LOADER_ERROR", details, "ERROR")


class FactoryError(BaseException):
    """工厂异常

    当工厂创建对象失败时抛出此异常。
    """

    def __init__(
        self,
        message: str = "Factory operation failed",
        error_code: str = "FACTORY_ERROR",
        details: object | None = None,
    ) -> None:
        super().__init__(message, error_code, details, "ERROR")


class ServiceCreationError(FactoryError):
    """服务创建异常

    当服务创建失败时抛出此异常。
    """

    def __init__(
        self,
        message: str = "Service creation failed",
        error_code: str = "SERVICE_CREATION_ERROR",
        details: object | None = None,
    ) -> None:
        super().__init__(message, error_code, details)


class ConcurrencyError(BaseException):
    """并发异常

    当并发操作冲突时抛出。
    """

    def __init__(self, message: str, resource: str | None = None, conflict_type: str | None = None) -> None:
        """初始化并发异常

        Args:
            message: 异常消息
            resource: 资源标识
            conflict_type: 冲突类型
        """
        details = {"resource": resource, "conflict_type": conflict_type}
        super().__init__(message, "CONCURRENCY_ERROR", details, "WARNING")


class ResourceExhaustedError(BaseException):
    """资源耗尽异常

    当系统资源耗尽时抛出。
    """

    def __init__(
        self,
        message: str,
        resource_type: str | None = None,
        current_usage: float | None = None,
        limit: float | None = None,
    ) -> None:
        """初始化资源耗尽异常

        Args:
            message: 异常消息
            resource_type: 资源类型
            current_usage: 当前使用量
            limit: 限制值
        """
        details = {"resource_type": resource_type, "current_usage": current_usage, "limit": limit}
        super().__init__(message, "RESOURCE_EXHAUSTED_ERROR", details, "ERROR")


class CompatibilityError(BaseException):
    """兼容性异常

    当版本或格式不兼容时抛出。
    """

    def __init__(
        self, message: str, expected_version: str | None = None, actual_version: str | None = None
    ) -> None:
        """初始化兼容性异常

        Args:
            message: 异常消息
            expected_version: 期望版本
            actual_version: 实际版本
        """
        details = {"expected_version": expected_version, "actual_version": actual_version}
        super().__init__(message, "COMPATIBILITY_ERROR", details, "ERROR")


class DeprecationError(BaseException):
    """弃用异常

    当使用已弃用的功能时抛出。
    """

    def __init__(
        self, message: str, deprecated_feature: str | None = None, alternative: str | None = None
    ) -> None:
        """初始化弃用异常

        Args:
            message: 异常消息
            deprecated_feature: 已弃用的功能
            alternative: 替代方案
        """
        details = {"deprecated_feature": deprecated_feature, "alternative": alternative}
        super().__init__(message, "DEPRECATION_ERROR", details, "WARNING")


class ManagerError(BaseException):
    """管理器异常

    当管理器操作失败时抛出。
    """

    def __init__(self, message: str, manager_name: str | None = None, operation: str | None = None) -> None:
        """初始化管理器异常

        Args:
            message: 异常消息
            manager_name: 管理器名称
            operation: 操作类型
        """
        details = {"manager_name": manager_name, "operation": operation}
        super().__init__(message, "MANAGER_ERROR", details, "ERROR")


# 异常类型映射，用于错误代码到异常类的映射
ERROR_CODE_MAPPING = {
    "VALIDATION_ERROR": ValidationError,
    "AUTHENTICATION_ERROR": AuthenticationError,
    "AUTHORIZATION_ERROR": AuthorizationError,
    "RESOURCE_NOT_FOUND": ResourceNotFoundError,
    "SERVICE_UNAVAILABLE": ServiceUnavailableError,
    "TIMEOUT_ERROR": TimeoutError,
    "RATE_LIMIT_ERROR": RateLimitError,
    "CONFIGURATION_ERROR": ConfigurationError,
    "DATA_INTEGRITY_ERROR": DataIntegrityError,
    "NETWORK_ERROR": NetworkError,
    "CACHE_ERROR": CacheError,
    "BUSINESS_LOGIC_ERROR": BusinessLogicError,
    "EXTERNAL_SERVICE_ERROR": ExternalServiceError,
    "FILE_SYSTEM_ERROR": FileSystemError,
    "DATABASE_ERROR": DatabaseError,
    "SERIALIZATION_ERROR": SerializationError,
    "SECURITY_ERROR": SecurityError,
    "AUDIT_ERROR": AuditError,
    "DATA_LOADER_ERROR": DataLoaderError,
    "FACTORY_ERROR": FactoryError,
    "CONCURRENCY_ERROR": ConcurrencyError,
    "RESOURCE_EXHAUSTED_ERROR": ResourceExhaustedError,
    "COMPATIBILITY_ERROR": CompatibilityError,
    "DEPRECATION_ERROR": DeprecationError,
    "MANAGER_ERROR": ManagerError,
}


def create_exception(error_code: str, message: str, **kwargs) -> BaseException:
    """根据错误代码创建异常实例

    Args:
        error_code: 错误代码
        message: 异常消息
        **kwargs: 额外参数

    Returns:
        BaseException: 异常实例
    """
    exception_class = ERROR_CODE_MAPPING.get(error_code, BaseException)
    return exception_class(message, **kwargs)


def is_retryable_error(exception: Exception) -> bool:
    """判断异常是否可重试

    Args:
        exception: 异常实例

    Returns:
        bool: 是否可重试
    """
    retryable_codes = {"NETWORK_ERROR", "SERVICE_UNAVAILABLE", "TIMEOUT_ERROR", "RATE_LIMIT_ERROR"}

    if isinstance(exception, BaseException):
        return exception.error_code in retryable_codes

    # 对于非BaseException异常，根据类型判断
    retryable_types = (TimeoutError, ConnectionError, IOError)

    return isinstance(exception, retryable_types)


def get_error_severity(exception: Exception) -> str:
    """获取异常严重级别

    Args:
        exception: 异常实例

    Returns:
        str: 严重级别
    """
    if isinstance(exception, BaseException):
        return exception.log_level

    # 根据异常类型推断严重级别
    critical_types = (MemoryError, SystemError, RuntimeError)

    warning_types = (UserWarning, DeprecationWarning)

    if isinstance(exception, critical_types):
        return "CRITICAL"
    elif isinstance(exception, warning_types):
        return "WARNING"
    else:
        return "ERROR"

"""Share层核心异常定义

作为系统核心异常的唯一实现入口，避免循环依赖。
遵循新五层架构设计，Share层提供零依赖的共享异常类型。

设计原则:
1. 异常层次化: 建立清晰的异常继承体系
2. 信息完整: 提供详细的错误上下文信息
3. 可追溯性: 支持异常链和错误代码
4. 标准化: 统一的异常格式和处理方式
5. 零依赖: 不依赖其他层的模块
"""

from share.utils.utc_time import utc_now

JsonDict = dict[str, object]


def _pop_base_error_kwargs(
    kwargs: dict[str, object],
) -> tuple[JsonDict, str | None, Exception | None]:
    context_raw = kwargs.pop("context", None)
    error_code_raw = kwargs.pop("error_code", None)
    cause_raw = kwargs.pop("cause", None)
    context: JsonDict = dict(context_raw) if isinstance(context_raw, dict) else {}
    error_code = str(error_code_raw) if error_code_raw is not None else None
    cause = cause_raw if isinstance(cause_raw, Exception) else None
    return context, error_code, cause


class BaseError(Exception):
    """基础异常类

    所有自定义异常的基类, 提供统一的异常处理接口.
    """

    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        context: JsonDict | None = None,
        cause: Exception | None = None,
        **metadata: object,
    ):
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.__class__.__name__
        self.context = context or {}
        if metadata:
            # Backward/forward compatible: allow callers to attach structured metadata
            # without forcing every subclass to model every possible field explicitly.
            self.context.update(metadata)
        self.cause = cause
        self.timestamp = utc_now()

    def __str__(self) -> str:
        """字符串表示"""
        parts = [f"{self.error_code}: {self.message}"]

        if self.context:
            context_str = ", ".join(f"{k}={v}" for k, v in self.context.items())
            parts.append(f"Context: {context_str}")

        if self.cause:
            parts.append(f"Caused by: {self.cause}")

        return " | ".join(parts)

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        return {
            "error_type": self.__class__.__name__,
            "error_code": self.error_code,
            "message": self.message,
            "context": self.context,
            "cause": str(self.cause) if self.cause else None,
            "timestamp": self.timestamp.isoformat(),
        }


class ValidationError(BaseError):
    """验证错误

    数据验证失败时抛出的异常.
    """

    def __init__(
        self,
        message: str,
        field_name: str | None = None,
        field_value: object = None,
        validation_rule: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if field_name:
            context["field_name"] = field_name
        # 总是添加field_value到context，即使为None
        context["field_value"] = field_value
        if validation_rule:
            context["validation_rule"] = validation_rule

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class ConfigurationError(BaseError):
    """配置错误

    系统配置相关的错误.
    """

    def __init__(
        self,
        message: str,
        config_key: str | None = None,
        config_value: object = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if config_key:
            context["config_key"] = config_key
        if config_value is not None:
            context["config_value"] = config_value

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class DataError(BaseError):
    """数据错误

    数据处理相关的错误.
    """

    def __init__(
        self,
        message: str,
        data_type: str | None = None,
        data_source: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if data_type:
            context["data_type"] = data_type
        if data_source:
            context["data_source"] = data_source

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class ServiceError(BaseError):
    """服务错误

    服务调用相关的错误.
    """

    def __init__(
        self,
        message: str,
        service_name: str | None = None,
        operation: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if service_name:
            context["service_name"] = service_name
        if operation:
            context["operation"] = operation

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class CacheError(BaseError):
    """缓存错误

    缓存操作相关的错误.
    """

    def __init__(
        self,
        message: str,
        cache_key: str | None = None,
        cache_type: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if cache_key:
            context["cache_key"] = cache_key
        if cache_type:
            context["cache_type"] = cache_type

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class DatabaseError(BaseError):
    """数据库错误

    数据库操作相关的错误.
    """

    def __init__(
        self,
        message: str,
        table_name: str | None = None,
        operation: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if table_name:
            context["table_name"] = table_name
        if operation:
            context["operation"] = operation

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class NetworkError(BaseError):
    """网络错误

    网络通信相关的错误.
    """

    def __init__(
        self,
        message: str,
        url: str | None = None,
        status_code: int | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if url:
            context["url"] = url
        if status_code:
            context["status_code"] = status_code

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class AuthenticationError(BaseError):
    """认证错误

    用户认证相关的错误.
    """

    def __init__(
        self,
        message: str,
        user_id: str | None = None,
        auth_method: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if user_id:
            context["user_id"] = user_id
        if auth_method:
            context["auth_method"] = auth_method

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class AuthorizationError(BaseError):
    """授权错误

    用户权限相关的错误.
    """

    def __init__(
        self,
        message: str,
        user_id: str | None = None,
        resource: str | None = None,
        action: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if user_id:
            context["user_id"] = user_id
        if resource:
            context["resource"] = resource
        if action:
            context["action"] = action

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class TimeoutError(BaseError):
    """超时错误

    操作超时相关的错误.
    """

    def __init__(
        self,
        message: str,
        timeout_seconds: float | None = None,
        operation: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if timeout_seconds:
            context["timeout_seconds"] = timeout_seconds
        if operation:
            context["operation"] = operation

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class ResourceError(BaseError):
    """资源错误

    系统资源相关的错误.
    """

    def __init__(
        self,
        message: str,
        resource_type: str | None = None,
        resource_id: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if resource_type:
            context["resource_type"] = resource_type
        if resource_id:
            context["resource_id"] = resource_id

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class BusinessLogicError(BaseError):
    """业务逻辑错误

    业务规则违反相关的错误.
    """

    def __init__(
        self,
        message: str,
        business_rule: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if business_rule:
            context["business_rule"] = business_rule
        if entity_type:
            context["entity_type"] = entity_type
        if entity_id:
            context["entity_id"] = entity_id

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class StrategyError(BaseError):
    """策略错误

    策略执行相关的错误.
    """

    def __init__(
        self,
        message: str,
        strategy_name: str | None = None,
        operation: str | None = None,
        strategy_id: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if strategy_name:
            context["strategy_name"] = strategy_name
        if operation:
            context["operation"] = operation
        if strategy_id:
            context["strategy_id"] = strategy_id

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class StrategyExecutionError(StrategyError):
    """策略执行错误

    策略执行过程中的错误.
    """


class StrategyLoadError(StrategyError):
    """策略加载错误

    策略加载过程中的错误.
    """


class StrategyRegistrationError(StrategyError):
    """策略注册错误

    策略注册过程中的错误.
    """

    def __init__(
        self,
        message: str,
        strategy_name: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if strategy_name:
            context["strategy_name"] = strategy_name
        context.update(kwargs)

        super().__init__(message, error_code=error_code, context=context, cause=cause)


class ServiceRegistrationError(ServiceError):
    """服务注册错误

    服务注册过程中发生的错误，如重复注册、依赖缺失等。
    """

    def __init__(
        self,
        message: str,
        service_name: str | None = None,
        service_type: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if service_name:
            context["service_name"] = service_name
        if service_type:
            context["service_type"] = service_type
        context.update(kwargs)

        super().__init__(message, error_code=error_code, context=context, cause=cause)


class APIError(BaseError):
    """API错误

    API调用相关的错误.
    """

    def __init__(
        self,
        message: str,
        api_endpoint: str | None = None,
        status_code: int | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if api_endpoint:
            context["api_endpoint"] = api_endpoint
        if status_code:
            context["status_code"] = status_code

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class UIError(BaseError):
    """UI错误

    用户界面相关的错误.
    """

    def __init__(
        self,
        message: str,
        component: str | None = None,
        operation: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if component:
            context["component"] = component
        if operation:
            context["operation"] = operation

        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


# 向后兼容的异常别名
class TradingSystemError(BaseError):
    """交易系统错误（向后兼容）"""


# 业务异常基类
class BusinessError(BaseError):
    """业务异常基类

    所有业务相关错误的基类。
    """

    def __init__(
        self,
        message: str,
        business_code: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if business_code:
            context["business_code"] = business_code
        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


# 持仓/风控相关异常（零依赖，可跨层使用）
class InsufficientPositionError(BusinessError):
    """持仓不足异常。

    说明：
    - 用于"需要卖出/减仓/平仓，但当前持仓不足"的场景；
    - 该异常保持零依赖，供 zinfra/zcore/zservices 统一复用，避免同名重复定义漂移。
    """

    def __init__(
        self,
        message: str,
        symbol: str | None = None,
        current_position: float | int | None = None,
        required_position: float | int | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if symbol:
            context["symbol"] = symbol
        if current_position is not None:
            context["current_position"] = current_position
        if required_position is not None:
            context["required_position"] = required_position
        context.update(kwargs)
        super().__init__(message, error_code=error_code, context=context, cause=cause)


# 资源未找到异常
class ResourceNotFoundError(ResourceError):
    """资源未找到错误

    请求的资源不存在时抛出。
    """

    def __init__(
        self,
        message: str,
        resource_id: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if resource_id:
            context["resource_id"] = resource_id
        context.update(kwargs)
        super().__init__(message, error_code=error_code, context=context, cause=cause)


# 冲突异常
class ConflictError(BaseError):
    """冲突错误

    资源冲突或状态冲突时抛出。
    """

    def __init__(
        self,
        message: str,
        conflict_type: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if conflict_type:
            context["conflict_type"] = conflict_type
        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


# 限流异常
class RateLimitError(BaseError):
    """限流错误

    请求频率超过限制时抛出。
    """

    def __init__(
        self,
        message: str,
        limit_type: str | None = None,
        retry_after: int | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if limit_type:
            context["limit_type"] = limit_type
        if retry_after:
            context["retry_after"] = retry_after
        super().__init__(message, error_code=error_code, context=context, cause=cause, **kwargs)


class GapAnalysisException(DataError):
    """缺口分析异常

    数据缺口分析相关的错误.
    """

    def __init__(
        self,
        message: str,
        symbol: str | None = None,
        date_range: str | None = None,
        **kwargs: object,
    ):
        context, error_code, cause = _pop_base_error_kwargs(kwargs)
        if symbol:
            context["symbol"] = symbol
        if date_range:
            context["date_range"] = date_range
        context.update(kwargs)

        super().__init__(message, error_code=error_code, context=context, cause=cause)


# 异常工厂函数
def create_validation_error(
    message: str,
    field_name: str,
    field_value: object = None,
) -> ValidationError:
    """创建验证错误"""
    return ValidationError(message=message, field_name=field_name, field_value=field_value)


def create_business_error(
    message: str,
    business_code: str | None = None,
) -> BusinessError:
    """创建业务错误"""
    return BusinessError(message=message, business_code=business_code)


def create_data_error(
    message: str,
    data_source: str | None = None,
    operation: str | None = None,
) -> DataError:
    """创建数据错误"""
    return DataError(message=message, data_source=data_source, operation=operation)


def create_service_error(message: str, service_name: str, operation: str | None = None) -> ServiceError:
    """创建服务错误"""
    return ServiceError(message=message, service_name=service_name, operation=operation)


def create_configuration_error(
    message: str,
    config_key: str,
    config_value: object = None,
) -> ConfigurationError:
    """创建配置错误"""
    return ConfigurationError(message=message, config_key=config_key, config_value=config_value)


def create_authentication_error(
    message: str,
    user_id: str | None = None,
    auth_method: str | None = None,
) -> AuthenticationError:
    """创建认证错误"""
    return AuthenticationError(message=message, user_id=user_id, auth_method=auth_method)


def create_authorization_error(
    message: str,
    user_id: str | None = None,
    resource: str | None = None,
    action: str | None = None,
) -> AuthorizationError:
    """创建授权错误"""
    return AuthorizationError(message=message, user_id=user_id, resource=resource, action=action)


def create_resource_not_found_error(
    message: str,
    resource_id: str | None = None,
) -> ResourceNotFoundError:
    """创建资源未找到错误"""
    return ResourceNotFoundError(message=message, resource_id=resource_id)


def create_conflict_error(
    message: str,
    conflict_type: str | None = None,
) -> ConflictError:
    """创建冲突错误"""
    return ConflictError(message=message, conflict_type=conflict_type)


def create_rate_limit_error(
    message: str,
    limit_type: str | None = None,
    retry_after: int | None = None,
) -> RateLimitError:
    """创建限流错误"""
    return RateLimitError(message=message, limit_type=limit_type, retry_after=retry_after)


def create_timeout_error(
    message: str,
    timeout_seconds: float,
    operation: str | None = None,
) -> TimeoutError:
    """创建超时错误"""
    return TimeoutError(message=message, timeout_seconds=timeout_seconds, operation=operation)


def convert_exception(
    e: Exception,
    error_code: str | None = None,
    additional_details: JsonDict | None = None,
) -> TradingSystemError:
    """将普通异常转换为交易系统异常, 保持统一的异常结构."""
    if isinstance(e, TradingSystemError):
        return e

    context: JsonDict = dict(additional_details or {})
    context["original_exception"] = str(e)

    return TradingSystemError(
        message=f"{type(e).__name__}: {e!s}",
        error_code=error_code or "SYSTEM_ERROR",
        context=context,
    )


class DataValidationError(ValidationError):
    """交易数据验证失败。"""


class InfrastructureError(BaseError):
    """基础设施兼容异常的共享基类。

    该类只保留旧 ``details`` / ``log_level`` 读取面；所有异常仍统一
    继承 ``BaseError``，避免重新形成第二棵异常树。
    """

    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        details: object | None = None,
        log_level: str | None = None,
        **metadata: object,
    ) -> None:
        context = dict(metadata)
        if isinstance(details, dict):
            context.update(details)
        elif details is not None:
            context["details"] = details
        super().__init__(message, error_code=error_code, context=context)
        self.details = details if details is not None else dict(metadata)
        self.log_level = log_level or "ERROR"


class DecisionLogicError(InfrastructureError):
    """交易决策逻辑失败。"""

    def __init__(self, message: str, trader_name: str | None = None) -> None:
        super().__init__(
            message,
            error_code="DECISION_LOGIC_ERROR",
            details={"trader_name": trader_name},
        )


class TraderConfigError(InfrastructureError):
    """交易员配置失败。"""


class TraderInitializationError(InfrastructureError):
    """交易员初始化失败。"""


class TraderStatusError(InfrastructureError):
    """交易员状态不符合预期。"""


class ServiceUnavailableError(InfrastructureError):
    """依赖服务不可用。"""


class DataIntegrityError(InfrastructureError):
    """数据完整性失败。"""


class ExternalServiceError(InfrastructureError):
    """外部服务调用失败。"""


class FileSystemError(InfrastructureError):
    """文件系统操作失败。"""


class SerializationError(InfrastructureError):
    """序列化或反序列化失败。"""


class SecurityError(InfrastructureError):
    """安全操作失败。"""


class AuditError(InfrastructureError):
    """审计操作失败。"""


class DataLoaderError(InfrastructureError):
    """数据加载失败。"""


class FactoryError(InfrastructureError):
    """工厂创建失败。"""


class ServiceCreationError(FactoryError):
    """服务创建失败。"""


class ConcurrencyError(InfrastructureError):
    """并发冲突。"""


class ResourceExhaustedError(InfrastructureError):
    """资源耗尽。"""


class CompatibilityError(InfrastructureError):
    """兼容性失败。"""


class DeprecationError(InfrastructureError):
    """已弃用能力被调用。"""


class ManagerError(InfrastructureError):
    """管理器操作失败。"""

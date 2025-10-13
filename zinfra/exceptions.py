"""基础设施层统一异常定义

提供zinfra层所需的所有异常类型，避免对其他层的直接依赖�?遵循项目异常设计原则：层次化、信息完整、可追溯性、标准化�?
异常层次结构�?- InfraError (基类)
  ├── ValidationError (验证异常)
  ├── ConfigurationError (配置异常)  
  ├── ServiceError (服务异常)
  �?  ├── ServiceRegistrationError
  �?  ├── ServiceNotFoundException
  �?  └── CircularDependencyError
  ├── DataError (数据异常)
  �?  ├── DataAccessError
  �?  ├── DataValidationError
  �?  ├── InsufficientPositionError
  �?  └── GapAnalysisException
  ├── PersistenceError (持久化异�?
  �?  ├── ModelPersistenceError
  �?  ├── ModelNotFoundError
  �?  ├── ModelVersionConflictError
  �?  └── ModelValidationError
  ├── DecisionLogicError (决策逻辑异常)
  ├── TraderStatusError (交易状态异�?
  └── DependencyResolutionError (依赖解析异常)
"""

import uuid
from datetime import datetime
from typing import Any


class InfraError(Exception):
    """基础设施层异常基�?    
    提供统一的异常处理接口，支持trace_id和context�?    """
    
    def __init__(
        self,
        message: str,
        error_code: str | None = None,
        context: dict[str, Any] | None = None,
        cause: Exception | None = None,
        trace_id: str | None = None
    ):
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.__class__.__name__
        self.context = context or {}
        self.cause = cause
        self.trace_id = trace_id or str(uuid.uuid4())
        self.timestamp = datetime.utcnow()
    
    def __str__(self) -> str:
        """字符串表�?""
        parts = [f"{self.error_code}: {self.message}"]
        
        if self.trace_id:
            parts.append(f"trace_id={self.trace_id}")
            
        if self.context:
            context_str = ", ".join(f"{k}={v}" for k, v in self.context.items())
            parts.append(f"context: {context_str}")
            
        if self.cause:
            parts.append(f"caused_by: {self.cause}")
            
        return " | ".join(parts)
    
    def to_dict(self) -> dict[str, Any]:
        """转换为字典格�?""
        return {
            "error_code": self.error_code,
            "message": self.message,
            "context": self.context,
            "trace_id": self.trace_id,
            "timestamp": self.timestamp.isoformat(),
            "cause": str(self.cause) if self.cause else None
        }


# 验证相关异常
class ValidationError(InfraError):
    """验证异常"""
    pass


class ConfigurationError(InfraError):
    """配置异常"""
    pass


# 服务相关异常
class ServiceError(InfraError):
    """服务异常基类"""
    pass


class ServiceRegistrationError(ServiceError):
    """服务注册异常"""
    pass


class ServiceNotFoundException(ServiceError):
    """服务未找到异�?""
    pass


class CircularDependencyError(ServiceError):
    """循环依赖异常"""
    pass


# 数据相关异常
class DataError(InfraError):
    """数据异常基类"""
    pass


class DataAccessError(DataError):
    """数据访问异常"""
    pass


class DataValidationError(DataError):
    """数据验证异常"""
    pass


class InsufficientPositionError(DataError):
    """持仓不足异常"""
    pass


class GapAnalysisException(DataError):
    """缺口分析异常"""
    pass


# 持久化相关异�?class PersistenceError(InfraError):
    """持久化异常基�?""
    pass


class ModelPersistenceError(PersistenceError):
    """模型持久化异�?""
    pass


class ModelNotFoundError(ModelPersistenceError):
    """模型未找到异�?""
    pass


class ModelVersionConflictError(ModelPersistenceError):
    """模型版本冲突异常"""
    pass


class ModelValidationError(ModelPersistenceError):
    """模型验证异常"""
    pass


# 业务逻辑相关异常
class DecisionLogicError(InfraError):
    """决策逻辑异常"""
    pass


class TraderStatusError(InfraError):
    """交易状态异�?""
    pass


# 依赖注入相关异常
class DependencyResolutionError(InfraError):
    """依赖解析异常"""
    pass


class DICircularDependencyError(DependencyResolutionError):
    """DI循环依赖异常"""
    pass


# 工厂相关异常
class FactoryError(InfraError):
    """工厂异常基类"""
    pass


class InstanceCreationError(FactoryError):
    """实例创建异常"""
    pass


# 缓存相关异常
class CacheError(InfraError):
    """缓存异常"""
    pass


# API相关异常
class APIError(InfraError):
    """API异常"""
    pass


# 策略相关异常
class StrategyError(InfraError):
    """策略异常"""
    pass


# 交易系统相关异常
class TradingSystemError(InfraError):
    """交易系统异常"""
    pass


class TraderConfigError(InfraError):
    """交易员配置异�?""
    pass


class TraderInitializationError(InfraError):
    """交易员初始化异常"""
    pass


# UI相关异常
class UIError(InfraError):
    """UI异常"""
    pass


# 异常工厂函数
def create_validation_error(
    message: str,
    field_name: str | None = None,
    field_value: Any = None,
    trace_id: str | None = None
) -> ValidationError:
    """创建验证异常"""
    context = {}
    if field_name:
        context["field_name"] = field_name
    if field_value is not None:
        context["field_value"] = field_value
    
    return ValidationError(
        message=message,
        context=context,
        trace_id=trace_id
    )


def create_service_error(
    message: str,
    service_name: str | None = None,
    operation: str | None = None,
    trace_id: str | None = None
) -> ServiceError:
    """创建服务异常"""
    context = {}
    if service_name:
        context["service_name"] = service_name
    if operation:
        context["operation"] = operation
    
    return ServiceError(
        message=message,
        context=context,
        trace_id=trace_id
    )


def create_data_error(
    message: str,
    data_source: str | None = None,
    record_id: str | None = None,
    trace_id: str | None = None
) -> DataError:
    """创建数据异常"""
    context = {}
    if data_source:
        context["data_source"] = data_source
    if record_id:
        context["record_id"] = record_id
    
    return DataError(
        message=message,
        context=context,
        trace_id=trace_id
    )

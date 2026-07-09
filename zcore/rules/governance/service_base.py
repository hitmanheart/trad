#!/usr/bin/env python3
"""服务治理基类

提供统一的服务配置和审计记录接口,确保服务遵循标准化的治理机制。
核心功能:
1. 统一配置获取接口
2. 标准审计日志功能
3. 服务健康检查基础设施
4. 错误处理和重试机制
5. 监控指标链路
"""

import logging
import os
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from datetime import datetime
from functools import wraps
from typing import Protocol, cast

from config.unified_config_v2 import _unified_config_manager
from share.interfaces import AuditLevel, IAuditService
from share.types import ServiceHealthStatus
from zinfra.di.bootstrap import get_container

SERVICE_LIFECYCLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]


class _NullAuditService:
    """测试/降级审计实现（仅用于避免在 pytest 环境下因审计组件缺失导致导入/初始化失败）"""

    def generate_trace_id(self) -> str:
        return "null-trace-id"

    def log(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object],
        trace_id: str | None = None,
        level: AuditLevel | str | None = None,
    ) -> str:
        return trace_id or self.generate_trace_id()

    def log_exception(
        self,
        stage: str,
        exception: Exception,
        operation: str,
        module: str,
        trace_id: str | None = None,
        additional_data: Mapping[str, object] | None = None,
    ) -> str:
        return trace_id or self.generate_trace_id()


class _ConfigManagerLike(Protocol):
    def get_config(self, key: str, default: object | None = None) -> object: ...


class _AuditServiceLike(Protocol):
    def generate_trace_id(self) -> str: ...

    def log(
        self,
        stage: str,
        event: str,
        data: Mapping[str, object],
        trace_id: str | None = None,
        level: AuditLevel | str | None = None,
    ) -> str: ...

    def log_exception(
        self,
        stage: str,
        exception: Exception,
        operation: str,
        module: str,
        trace_id: str | None = None,
        additional_data: Mapping[str, object] | None = None,
    ) -> str: ...


def _resolve_audit_service() -> _AuditServiceLike:
    """运行时解析审计服务。

    - 主路径：从 DI 容器解析 IAuditService（SSOT: zinfra.di.container.Container）
    - 降级：缺失时使用 _NullAuditService（避免在开发/测试阶段因审计组件缺失阻断核心业务链路）
    """
    audit = get_container().try_resolve(IAuditService)
    if audit is not None and all(
        hasattr(audit, name) for name in ("generate_trace_id", "log", "log_exception")
    ):
        return cast(_AuditServiceLike, audit)

    logger = logging.getLogger(__name__)
    if os.getenv("PYTEST_CURRENT_TEST"):
        logger.warning("IAuditService 不可用，pytest 环境下使用 _NullAuditService 以避免初始化失败")
    else:
        logger.warning("IAuditService 未注册或不兼容，使用 _NullAuditService（审计将被降级）")
    return _NullAuditService()


class ServiceGovernanceBase(ABC):
    """服务治理基类

    每个服务都应继承此基类,以获得统一的配置和审计能力。
    """

    def __init__(
        self,
        service_name: str,
        config_manager: _ConfigManagerLike | None = None,
    ) -> None:
        """初始化服务基类

        Args:
            service_name: 服务名称,用于审计标识
            config_manager: 配置管理实例,支持依赖注入

        """
        self.service_name = service_name
        self.config_manager = config_manager or _unified_config_manager
        self.logger = logging.getLogger(f"{service_name}")
        self._health_status = ServiceHealthStatus.UNKNOWN
        self._last_health_check: datetime | None = None
        self._service_start_time = datetime.now()
        self._audit_service = _resolve_audit_service()
        # 初始化审计
        self._init_trace_id = self._audit_service.generate_trace_id()
        self._initialized = False
        self._audit_service_lifecycle(
            "service_initialized",
            {"service_name": service_name, "start_time": self._service_start_time.isoformat()},
        )

    def get_config_value(self, key_path: str, default: object | None = None) -> object:
        """统一配置获取接口

        Args:
            key_path: 配置键路径,支持点分格式
            default: 默认值

        Returns:
            配置值或默认值

        """
        try:
            # 优先查找服务专用配置
            service_key = f"{self.service_name}.{key_path}"
            value = self.config_manager.get_config(service_key)
            if value is not None:
                return value
            # 回退通用配置
            return self.config_manager.get_config(key_path, default)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.warning("获取配置失败 %s: %s, 使用默认值 %s", key_path, e, default)
            return default

    def get_config(self, key_path: str, default: object | None = None) -> object:
        """兼容入口：历史代码使用 get_config，统一委托到 get_config_value。"""
        return self.get_config_value(key_path, default)

    def audit_operation(
        self,
        operation: str,
        result: str = "success",
        data: Mapping[str, object] | None = None,
        trace_id: str | None = None,
        level: AuditLevel | str = AuditLevel.INFO,
    ) -> str:
        """记录操作审计日志

        Args:
            operation: 操作名称
            result: 操作结果 (success/failure/warning)
            data: 额外数据
            trace_id: 追踪ID
            level: 日志级别

        Returns:
            trace_id: 追踪ID

        """
        audit_data: JsonDict = {"service_name": self.service_name, "operation": operation, "result": result}
        if data:
            audit_data.update(data)
        return self._audit_service.log(
            stage=f"{self.service_name}_operation",
            event="operation_completed",
            data=audit_data,
            trace_id=trace_id,
            level=level,
        )

    def audit_exception(
        self,
        operation: str,
        exception: Exception,
        trace_id: str | None = None,
        additional_data: Mapping[str, object] | None = None,
    ) -> str:
        """记录异常审计日志

        Args:
            operation: 操作名称
            exception: 异常对象
            trace_id: 追踪ID
            additional_data: 额外数据

        Returns:
            trace_id: 追踪ID

        """
        exception_data: JsonDict = {"service_name": self.service_name, "operation": operation}
        if additional_data:
            exception_data.update(additional_data)
        return self._audit_service.log_exception(
            stage=f"{self.service_name}_exception",
            exception=exception,
            operation=operation,
            module=self.service_name,
            trace_id=trace_id,
            additional_data=exception_data,
        )

    def _audit_service_lifecycle(self, event: str, data: Mapping[str, object] | None = None) -> str:
        """记录服务生命周期审计日志

        Args:
            event: 生命周期事件
            data: 事件数据

        Returns:
            trace_id: 追踪ID

        """
        lifecycle_data: JsonDict = {"service_name": self.service_name, "event": event}
        if data:
            lifecycle_data.update(data)
        return self._audit_service.log(
            stage="service_lifecycle",
            event=event,
            data=lifecycle_data,
            trace_id=self._init_trace_id,
            level=AuditLevel.INFO,
        )

    def with_monitoring(
        self,
        operation_name: str | None = None,
    ) -> Callable[[Callable[..., object]], Callable[..., object]]:
        """装饰器:为方法添加监控和审计

        Args:
            operation_name: 操作名称,默认使用方法名

        """

        def decorator(func: Callable[..., object]) -> Callable[..., object]:
            @wraps(func)
            def wrapper(*args: object, **kwargs: object) -> object:
                op_name = operation_name or func.__name__
                trace_id = self._audit_service.generate_trace_id()
                start_time = time.time()
                try:
                    # 记录操作开始
                    self.audit_operation(
                        operation=f"{op_name}_start",
                        result="started",
                        data={"args_count": len(args), "kwargs_keys": list(kwargs.keys())},
                        trace_id=trace_id,
                    )
                    # 执行操作
                    result = func(*args, **kwargs)
                    # 记录操作成功
                    duration_ms = (time.time() - start_time) * 1000
                    self.audit_operation(
                        operation=op_name,
                        result="success",
                        data={"duration_ms": duration_ms},
                        trace_id=trace_id,
                    )
                    return result
                except SERVICE_LIFECYCLE_EXCEPTIONS as e:
                    # 记录操作失败
                    duration_ms = (time.time() - start_time) * 1000
                    self.audit_exception(
                        operation=op_name,
                        exception=e,
                        trace_id=trace_id,
                        additional_data={"duration_ms": duration_ms},
                    )
                    raise

            return wrapper

        return decorator

    def check_health(self) -> JsonDict:
        """检查服务健康状态

        Returns:
            健康状态信息

        """
        try:
            # 执行具体健康检查
            health_info = self._perform_health_check()
            # 更新健康状态
            self._health_status = cast(
                ServiceHealthStatus,
                health_info.get("status", ServiceHealthStatus.UNKNOWN),
            )
            self._last_health_check = datetime.now()
            # 记录健康检查结果
            self.audit_operation(operation="health_check", result="completed", data=health_info)
            return health_info
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self._health_status = ServiceHealthStatus.UNHEALTHY
            self._last_health_check = datetime.now()
            error_info = {
                "status": ServiceHealthStatus.UNHEALTHY,
                "error": str(e),
                "check_time": self._last_health_check.isoformat(),
            }
            self.audit_exception(operation="health_check", exception=e, additional_data=error_info)
            return error_info

    @abstractmethod
    def _perform_health_check(self) -> JsonDict:
        """具体健康检查逻辑

        子类必须实现此方法来定义具体健康检查逻辑

        Returns:
            健康状态信息字典,必须包含 'status' 字段

        """

    def get_service_info(self) -> JsonDict:
        """获取服务基本信息

        Returns:
            服务信息字典

        """
        uptime = datetime.now() - self._service_start_time
        return {
            "service_name": self.service_name,
            "health_status": self._health_status,
            "last_health_check": self._last_health_check.isoformat()
            if self._last_health_check
            else None,
            "uptime_seconds": uptime.total_seconds(),
            "start_time": self._service_start_time.isoformat(),
            "trace_id": self._init_trace_id,
        }

    def initialize(self) -> bool:
        """初始化服务

        Returns:
            初始化是否成功

        """
        if self._initialized:
            return True
        try:
            result = self._initialize_service()
            if result:
                self._initialized = True
                self.audit_operation(operation="service_initialize", result="success")
            return result
        except SERVICE_LIFECYCLE_EXCEPTIONS as e:
            self.audit_exception(operation="service_initialize", exception=e)
            return False

    def is_initialized(self) -> bool:
        """检查服务是否已初始化

        Returns:
            是否已初始化

        """
        return self._initialized

    def _initialize_service(self) -> bool:
        """具体初始化逻辑

        子类可重写此方法来实现特定初始化处理

        Returns:
            初始化是否成功

        """
        return True

    def shutdown(self) -> None:
        """服务关闭处理"""
        try:
            # 执行具体关闭逻辑
            self._perform_shutdown()
            self._initialized = False
            # 记录服务关闭
            uptime = datetime.now() - self._service_start_time
            self._audit_service_lifecycle(
                "service_shutdown",
                {
                    "uptime_seconds": uptime.total_seconds(),
                    "final_health_status": self._health_status,
                },
            )
        except SERVICE_LIFECYCLE_EXCEPTIONS as e:
            self.audit_exception(operation="service_shutdown", exception=e)
            raise

    @abstractmethod
    def _perform_shutdown(self) -> None:
        """具体关闭逻辑

        子类必须实现此方法来实现特定关闭逻辑
        """

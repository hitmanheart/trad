#!/usr/bin/env python3
"""
服务治理基类

提供统一的服务配置管理和审计记录接口, 确保所有服务遵循标准化的治理机制.

核心功能:
1. 统一配置获取接口
2. 标准化审计日志记录
3. 服务健康检查基础设施
4. 错误处理和重试机制
5. 性能监控和链路追踪
"""

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from functools import wraps
from typing import Any

from config.unified_config import UnifiedConfigManager
from core.audit import AuditLevel, audit_logger, generate_trace_id


class ServiceHealthStatus:
    """服务健康状态枚举"""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


class ServiceGovernanceBase(ABC):
    """服务治理基类

    所有服务都应该继承此基类, 以获得统一的配置管理和审计功能.
    """

    def __init__(self, service_name: str, config_manager: UnifiedConfigManager | None = None):
        """
        初始化服务治理基类

        Args:
            service_name: 服务名称, 用于日志和审计标识
            config_manager: 配置管理器实例, 支持依赖注入
        """
        self.service_name = service_name
        self.config_manager = config_manager or UnifiedConfigManager()
        self.logger = logging.getLogger(f"{service_name}")
        self._health_status = ServiceHealthStatus.UNKNOWN
        self._last_health_check = None
        self._service_start_time = datetime.now()

        # 初始化审计记录
        self._init_trace_id = generate_trace_id()
        self._initialized = False
        self._audit_service_lifecycle(
            "service_initialized",
            {"service_name": service_name, "start_time": self._service_start_time.isoformat()},
        )

    def get_config_value(self, key_path: str, default: Any = None) -> Any:
        """
        统一配置获取接口

        Args:
            key_path: 配置键路径, 支持点分隔格式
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

            # 回退到通用配置
            return self.config_manager.get_config(key_path, default)

        except Exception as e:
            self.logger.warning(f"获取配置失败 {key_path}: {e}, 使用默认值: {default}")
            return default

    def audit_operation(
        self,
        operation: str,
        result: str = "success",
        data: dict[str, Any] | None = None,
        trace_id: str | None = None,
        level: AuditLevel | str = AuditLevel.INFO,
    ) -> str:
        """
        记录操作审计日志

        Args:
            operation: 操作名称
            result: 操作结果 (success/failure/warning)
            data: 额外数据
            trace_id: 追踪ID
            level: 日志级别

        Returns:
            trace_id: 追踪ID
        """
        audit_data = {"service_name": self.service_name, "operation": operation, "result": result}

        if data:
            audit_data.update(data)

        return audit_logger.log(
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
        additional_data: dict[str, Any] | None = None,
    ) -> str:
        """
        记录异常审计日志

        Args:
            operation: 操作名称
            exception: 异常对象
            trace_id: 追踪ID
            additional_data: 额外数据

        Returns:
            trace_id: 追踪ID
        """
        exception_data = {"service_name": self.service_name, "operation": operation}

        if additional_data:
            exception_data.update(additional_data)

        return audit_logger.log_exception(
            stage=f"{self.service_name}_exception",
            exception=exception,
            operation=operation,
            module=self.service_name,
            trace_id=trace_id,
            additional_data=exception_data,
        )

    def _audit_service_lifecycle(self, event: str, data: dict[str, Any] | None = None) -> str:
        """
        记录服务生命周期审计日志

        Args:
            event: 生命周期事件
            data: 事件数据

        Returns:
            trace_id: 追踪ID
        """
        lifecycle_data = {"service_name": self.service_name, "event": event}

        if data:
            lifecycle_data.update(data)

        return audit_logger.log(
            stage="service_lifecycle",
            event=event,
            data=lifecycle_data,
            trace_id=self._init_trace_id,
            level=AuditLevel.INFO,
        )

    def with_monitoring(self, operation_name: str = None):
        """
        装饰器: 为方法添加监控和审计

        Args:
            operation_name: 操作名称, 默认使用方法名
        """

        def decorator(func: Callable):
            @wraps(func)
            def wrapper(*args, **kwargs):
                op_name = operation_name or func.__name__
                trace_id = generate_trace_id()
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

                except Exception as e:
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

    def check_health(self) -> dict[str, Any]:
        """
        检查服务健康状态

        Returns:
            健康状态信息
        """
        try:
            # 执行具体的健康检查
            health_info = self._perform_health_check()

            # 更新健康状态
            self._health_status = health_info.get("status", ServiceHealthStatus.UNKNOWN)
            self._last_health_check = datetime.now()

            # 记录健康检查结果
            self.audit_operation(operation="health_check", result="completed", data=health_info)

            return health_info

        except Exception as e:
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
    def _perform_health_check(self) -> dict[str, Any]:
        """
        执行具体的健康检查逻辑

        子类必须实现此方法来定义具体的健康检查逻辑

        Returns:
            健康状态信息字典, 必须包含 'status' 字段
        """
        pass

    def get_service_info(self) -> dict[str, Any]:
        """
        获取服务基本信息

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
        """
        初始化服务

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
        except Exception as e:
            self.audit_exception(operation="service_initialize", exception=e)
            return False

    def is_initialized(self) -> bool:
        """
        检查服务是否已初始化

        Returns:
            是否已初始化
        """
        return self._initialized

    def _initialize_service(self) -> bool:
        """
        执行具体的初始化逻辑

        子类可以重写此方法来实现特定的初始化处理

        Returns:
            初始化是否成功
        """
        return True

    def shutdown(self):
        """
        服务关闭处理
        """
        try:
            # 执行具体的关闭逻辑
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

        except Exception as e:
            self.audit_exception(operation="service_shutdown", exception=e)
            raise

    @abstractmethod
    def _perform_shutdown(self):
        """
        执行具体的关闭逻辑

        子类必须实现此方法来实现特定的关闭处理
        """
        pass

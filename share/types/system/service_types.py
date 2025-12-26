"""服务相关类型定义

统一管理服务注册、健康检查、监控等系统相关的字段和枚举。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from ..core.base_enums import HealthStatus
from ..core.base_fields import BaseEntity, MetricsFields


class ServiceType(Enum):
    """服务类型枚举"""

    DATA_SERVICE = "data_service"
    TRADING_SERVICE = "trading_service"
    STRATEGY_SERVICE = "strategy_service"
    MONITORING_SERVICE = "monitoring_service"
    NOTIFICATION_SERVICE = "notification_service"


class ServiceLifecycleState(Enum):
    """服务生命周期状态枚举"""

    INITIALIZING = "initializing"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    RESTARTING = "restarting"  # 重启中
    ERROR = "error"

    def __str__(self) -> str:  # 确保字符串表示返回枚举值
        return self.value


@dataclass
class ServiceRegistration(BaseEntity):
    """服务注册字段"""

    name: str = field(default="")
    service_type: ServiceType | None = field(default=None)
    status: HealthStatus = HealthStatus.UNKNOWN
    lifecycle_state: ServiceLifecycleState = ServiceLifecycleState.INITIALIZING
    endpoint: str | None = None
    health_check_url: str | None = None
    dependencies: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ServiceHealthFields:
    """服务健康字段"""

    status: HealthStatus = HealthStatus.UNKNOWN
    last_check_time: datetime = field(default_factory=datetime.now)
    response_time: float = 0.0
    error_count: int = 0
    uptime: float = 0.0
    metrics: MetricsFields = field(default_factory=MetricsFields)
    details: dict[str, Any] = field(default_factory=dict)

"""监控相关类型定义

统一管理性能监控、告警、日志等系统监控相关的字段和枚举。
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from ..core.base_fields import MetricsFields


class AlertLevel(Enum):
    """告警级别枚举"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class MonitoringStatus(Enum):
    """监控状态枚举"""

    ACTIVE = "active"
    INACTIVE = "inactive"
    PAUSED = "paused"
    ERROR = "error"


@dataclass
class AlertFields:
    """告警字段"""

    level: AlertLevel = AlertLevel.INFO
    message: str = field(default="")
    source: str = field(default="")
    timestamp: datetime = field(default_factory=datetime.now)
    acknowledged: bool = False
    resolved: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PerformanceFields:
    """性能字段"""

    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    disk_usage: float = 0.0
    network_io: float = 0.0
    response_time: float = 0.0
    throughput: float = 0.0
    error_rate: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    metrics: MetricsFields = field(default_factory=MetricsFields)

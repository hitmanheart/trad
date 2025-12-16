"""系统类型模块

统一管理系统相关的字段和枚举定义。
"""

# 服务类型
# 监控类型
from .monitoring_types import (
    AlertFields,
    AlertLevel,
    MonitoringStatus,
    PerformanceFields,
)
from .service_types import (
    ServiceHealthFields,
    ServiceLifecycleState,
    ServiceRegistration,
    ServiceType,
)

__all__ = [
    # 服务相关
    "ServiceLifecycleState",
    "ServiceType",
    "ServiceRegistration",
    "ServiceHealthFields",
    # 监控相关
    "AlertLevel",
    "MonitoringStatus",
    "AlertFields",
    "PerformanceFields",
]

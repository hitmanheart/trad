"""系统类型定义模块

统一管理系统状态、服务治理等相关的枚举类型。
"""

from enum import Enum


class ServiceHealthStatus(Enum):
    """服务健康状态枚举

    定义服务运行时的健康状态级别。
    """

    HEALTHY = "healthy"      # 健康状态
    DEGRADED = "degraded"    # 降级状态
    UNHEALTHY = "unhealthy"  # 不健康状态
    UNKNOWN = "unknown"      # 未知状态


class ServiceScope(Enum):
    """服务生命周期范围

    定义依赖注入容器中服务的生命周期管理策略。
    """

    SINGLETON = "singleton"  # 单例模式
    TRANSIENT = "transient"  # 瞬态模式
    SCOPED = "scoped"        # 作用域模式
    FACTORY = "factory"      # 工厂模式


# 导出列表
__all__ = [
    "ServiceHealthStatus",
    "ServiceScope",
]

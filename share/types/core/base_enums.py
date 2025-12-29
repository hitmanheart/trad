"""核心基础枚举定义

统一管理系统中最基础的枚举类型，所有模块必须从此处导入。
"""

from enum import Enum


class AuditLevel(Enum):
    """审计级别枚举 - 系统统一权威定义

    提供多种审计级别映射：
    - 优先级级别：LOW, MEDIUM, HIGH, CRITICAL
    - 日志级别：INFO, WARNING, ERROR (兼容logging模块)

    所有模块必须从此处导入，禁止重复定义。
    """
    # 优先级级别
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    # 日志级别（兼容logging模块）
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class TaskStatus(Enum):
    """任务状态枚举 - 系统统一权威定义"""
    IDLE = "idle"  # 空闲状态（无任务）
    PENDING = "pending"  # 待执行（有任务但未开始）
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"  # 跳过执行

    def __str__(self) -> str:
        return str(self.value)


class HealthStatus(Enum):
    """健康状态枚举 - 系统统一权威定义

    用于表示系统组件、服务的健康状态（非生命周期状态）。
    生命周期状态请使用 ServiceLifecycleState。
    """
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return str(self.value)


class ValidationLevel(Enum):
    """验证级别枚举 - 系统统一权威定义"""
    BASIC = "basic"
    NORMAL = "normal"
    COMPREHENSIVE = "comprehensive"
    STRICT = "strict"
    LOOSE = "loose"

    # Backward compatibility (legacy naming)
    LENIENT = "loose"
    DISABLED = "disabled"


class CacheLevel(Enum):
    """缓存级别枚举 - 系统统一权威定义"""
    L1 = "l1"
    L2 = "l2"
    L3 = "l3"
    DISTRIBUTED = "distributed"


class OrderStatus(Enum):
    """订单状态枚举 - 系统统一权威定义"""
    PENDING = "pending"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"

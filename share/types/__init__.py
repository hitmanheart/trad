#!/usr/bin/env python3
"""统一类型管理模块

提供项目中所有字段和枚举的统一导入入口。
所有模块必须从此处导入类型定义，禁止重复定义。

使用示例:
    from share.types import AuditLevel, TaskStatus, DataType
    from share.types import BaseEntity, TraderType
"""

# 核心类型
# 业务类型
from .business import (
    CacheStrategy,
    DataEntityFields,
    DataFormat,
    DataProcessingFields,
    DataSource,
    # 数据相关
    DataStatus,
    DataStatusLevel,
    DataType,
    MarketEnvironmentFields,
    # 市场相关
    MarketStatus,
    MarketTrend,
    # 操作和格式
    OperationType,
    # 策略相关
    ValidationIssue,
    ValidationReport,
    # 验证相关
    ValidationSeverity,
    normalize_data_type,
)

# Backward-compatible business enums re-exported at top-level
from .business.data_types import (
    DataFrequency,
    IntegrityLevel,
    IntegrityStatus,
    MarketType,
)

# TraderType（团队角色）统一从 business_types 导入，避免与 strategy_types/market_env 的同名枚举混淆
from .business_types import TraderType

# 配置类型（保持兼容）
from .config_types import (
    ConfigSource,
    ConfigurationProfile,
)
from .core import (
    AuditFields,
    AuditLevel,
    BaseEntity,
    CacheLevel,
    HealthStatus,
    MetricsFields,
    OrderStatus,
    StatusFields,
    TaskStatus,
    ValidationLevel,
    ValidationResult,
)

# 系统类型
from .system import (
    AlertFields,
    # 监控相关
    AlertLevel,
    MonitoringStatus,
    PerformanceFields,
    ServiceHealthFields,
    # 服务相关
    ServiceLifecycleState,
    ServiceRegistration,
    ServiceType,
)

# 从 system_types 导入 ServiceHealthStatus（用于旧代码兼容）
from .system_types import ServiceHealthStatus, ServiceScope

# 交易操作类型
from .trading_types import TradingActionType

# 兼容性导入（过渡期使用）
# ServiceHealthStatus 已废弃，请直接使用 HealthStatus

__all__ = [
    # 核心枚举
    "AuditLevel",
    "CacheLevel",
    "HealthStatus",
    "OrderStatus",
    "TaskStatus",
    "ValidationLevel",
    # 核心字段
    "AuditFields",
    "BaseEntity",
    "MetricsFields",
    "StatusFields",
    "ValidationResult",
    # 业务枚举
    "DataStatus",
    "DataStatusLevel",
    "DataType",
    "TraderType",
    "MarketStatus",
    "MarketTrend",
    # 业务字段
    "DataEntityFields",
    "DataProcessingFields",
    "MarketEnvironmentFields",
    # 操作和格式
    "OperationType",
    "DataFormat",
    "DataSource",
    "CacheStrategy",
    "DataFrequency",
    "MarketType",
    "IntegrityLevel",
    "IntegrityStatus",
    # 验证相关
    "ValidationSeverity",
    "ValidationIssue",
    "ValidationReport",
    "normalize_data_type",
    # 交易操作类型
    "TradingActionType",
    # 系统枚举
    "ServiceLifecycleState",
    "ServiceType",
    "AlertLevel",
    "MonitoringStatus",
    "ConfigSource",
    "ConfigurationProfile",
    # 系统字段
    "ServiceRegistration",
    "ServiceHealthFields",
    "AlertFields",
    "PerformanceFields",
    # 系统类型（用于旧代码兼容）
    "ServiceHealthStatus",
    "ServiceScope",
]

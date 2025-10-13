"""统一性能管理引擎模块

本模块提供统一的性能管理解决方案，整合了缓存引擎、优化引擎、刷新管理器等组件，
通过智能协调和监控，实现全面的性能管理和优化。
设计目标：
- 统一管理接口：提供统一的性能管理API，简化使用复杂度
- 智能协调：自动协调各组件工作，避免资源冲突和重复操作
- 全生命周期管理：管理所有性能组件的初始化、运行和关闭
- 性能监控：实时监控整体性能状态，提供性能分析和告警
- 配置管理：集中管理所有性能相关配置，支持动态配置更新
设计原则：
- 统一接口：对外提供统一的性能管理接口，隐藏内部复杂性
- 智能协调：通过协调器自动管理组件间的协作和资源分配
- 可观测性：提供全面的性能监控、分析和报告功能
- 可配置性：支持灵活的配置管理和运行时配置更新
- 高可用性：确保系统稳定运行，提供故障恢复机制
核心组件：
- UnifiedPerformanceEngine：统一性能管理引擎，整合所有功能
- PerformanceCoordinator：性能协调器，协调各组件工作
- PerformanceMonitor：性能监控器，监控整体性能状态
- ConfigurationManager：配置管理器，管理所有性能配置

集成组件：
- UnifiedCacheEngine：统一缓存引擎
- UnifiedOptimizationEngine：统一优化引擎
- UnifiedRefreshManager：统一刷新管理器
"""

from .configuration_manager import (
    CacheConfig,
    ConfigurationManager,
    ConfigurationProfile,
    CoordinationConfig,
    MonitoringConfig,
    OptimizationConfig,
    PerformanceConfig,
    RefreshConfig,
    get_configuration_manager,
)
from .performance_coordinator import (
    ComponentInfo,
    ComponentPriority,
    ComponentType,
    CoordinationStats,
    CoordinationStrategy,
    CoordinationTask,
    PerformanceCoordinator,
)
from .performance_monitor import (
    AlertLevel,
    ComponentHealth,
    ComponentStatus,
    MetricType,
    MetricValue,
    MonitoringConfig as MonitorConfig,
    MonitoringMetrics,
    PerformanceAlert,
    PerformanceMonitor,
)
from .unified_performance_engine import (
    EngineState,
    EngineStats,
    PerformanceMode,
    PerformanceReport,
    UnifiedPerformanceEngine,
    get_unified_performance_engine,
)

# 导出所有核心组件
__all__ = [
    # 配置管理
    "ConfigurationManager",
    "PerformanceConfig",
    "CacheConfig",
    "OptimizationConfig",
    "RefreshConfig",
    "MonitoringConfig",
    "CoordinationConfig",
    "ConfigurationProfile",
    "get_configuration_manager",

    # 性能协调
    "PerformanceCoordinator",
    "CoordinationStrategy",
    "ComponentPriority",
    "ComponentType",
    "ComponentInfo",
    "CoordinationTask",
    "CoordinationStats",

    # 性能监控
    "PerformanceMonitor",
    "MetricType",
    "AlertLevel",
    "ComponentHealth",
    "MetricValue",
    "PerformanceAlert",
    "ComponentStatus",
    "MonitoringMetrics",
    "MonitorConfig",

    # 统一引擎
    "UnifiedPerformanceEngine",
    "EngineState",
    "PerformanceMode",
    "EngineStats",
    "PerformanceReport",
    "get_unified_performance_engine",
]

# 路径：zinfra/web_performance/contracts/optimization_types.py
# 文件：optimization_types.py
# 职责：定义性能优化相关的稳定契约类型（OptimizationType/OptimizationResult），供契约层与实现层共享，避免循环导入。

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

JsonDict = dict[str, object]


class OptimizationType(Enum):
    # 优化类型

    UI_RENDERING = "ui_rendering"  # UI渲染优化
    DATA_LOADING = "data_loading"  # 数据加载优化
    MEMORY_USAGE = "memory_usage"  # 内存使用优化
    CPU_USAGE = "cpu_usage"  # CPU使用优化
    NETWORK_IO = "network_io"  # 网络IO优化
    DATABASE_IO = "database_io"  # 数据库IO优化
    CONTAINER = "container"  # 容器优化
    CACHE = "cache"  # 缓存优化
    REFRESH = "refresh"  # 刷新优化


@dataclass
class OptimizationResult:
    # 优化结果

    optimization_name: str
    optimization_type: OptimizationType
    success: bool
    old_config: JsonDict
    new_config: JsonDict
    performance_improvement: float  # 性能提升百分比
    execution_time: float
    timestamp: float
    error_message: str | None = None
    metrics: JsonDict = field(default_factory=dict)

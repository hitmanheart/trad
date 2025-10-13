#!/usr/bin/env python3
"""策略模型定义

定义策略相关的数据模型，包括配置、元数据、结果和状态等
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class StrategyStatus(Enum):
    """策略状态枚举"""

    PENDING = "pending"  # 待审核
    REGISTERED = "registered"  # 已注册
    READY = "ready"  # 准备就绪
    RUNNING = "running"  # 运行中
    ACTIVE = "active"  # 活跃中
    PAUSED = "paused"  # 暂停
    SUSPENDED = "suspended"  # 暂停使用
    RETIRED = "retired"  # 已退役
    FAILED = "failed"  # 错误失败
    UNKNOWN = "unknown"  # 未知状态


class StrategyType(Enum):
    """策略类型枚举"""

    MANUAL = "manual"  # 人工策略
    GENERATED = "generated"  # 自动生成
    HYBRID = "hybrid"  # 混合策略
    EXPERIMENTAL = "experimental"  # 实验性策略


@dataclass
class StrategyConfig:
    """策略配置"""

    strategy_id: str
    name: str
    description: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    symbols: list[str] = field(default_factory=list)
    environment: str = ""
    enabled: bool = True
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class StrategyMetadata:
    """策略元数据"""

    strategy_id: str
    name: str
    description: str
    version: str = "1.0.0"
    author: str = "Unknown"
    type: StrategyType = StrategyType.MANUAL
    status: StrategyStatus = StrategyStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    tags: list[str] = field(default_factory=list)
    category: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    performance_metrics: dict[str, Any] = field(default_factory=dict)
    environment_affinity: dict[str, float] = field(default_factory=dict)


@dataclass
class StrategyResult:
    """策略执行结果"""

    strategy_id: str
    success: bool
    data: Any = None
    error: str = ""
    execution_time: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskStatus:
    """任务状态"""

    task_id: str
    status: str
    progress: float = 0.0
    message: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    result: Any = None
    error: str = ""

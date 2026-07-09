#!/usr/bin/env python3
"""策略模型定义

定义策略相关的数据模型，包括配置、元数据、结果和状态等

注意：StrategyStatus 和 StrategyType 已迁移到 share.types.business_types
"""

from dataclasses import dataclass, field
from datetime import datetime

# 向后兼容导入
from share.types.business_types import StrategyStatus, StrategyType

JsonDict = dict[str, object]


@dataclass
class StrategyConfig:
    """策略配置"""

    strategy_id: str
    name: str
    description: str = ""
    parameters: JsonDict = field(default_factory=dict)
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
    parameters: JsonDict = field(default_factory=dict)
    performance_metrics: JsonDict = field(default_factory=dict)
    environment_affinity: dict[str, float] = field(default_factory=dict)


@dataclass
class StrategyResult:
    """策略执行结果"""

    strategy_id: str
    success: bool
    data: object | None = None
    error: str = ""
    execution_time: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    metadata: JsonDict = field(default_factory=dict)


@dataclass
class TaskStatus:
    """任务状态"""

    task_id: str
    status: str
    progress: float = 0.0
    message: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    result: object | None = None
    error: str = ""

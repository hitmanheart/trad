#!/usr/bin/env python3
"""策略核心模块

提供策略相关的接口、模型和基础设施
"""

from share.types.business_types import StrategyStatus, StrategyType

from .interfaces import IStrategy, IStrategyManager, IStrategyRegistry
from .models import StrategyConfig, StrategyMetadata, StrategyResult

__all__ = [
    # 接口
    "IStrategy",
    "IStrategyManager",
    "IStrategyRegistry",
    # 模型
    "StrategyConfig",
    "StrategyMetadata",
    "StrategyResult",
    "StrategyStatus",
    "StrategyType",
]

"""
角色特定训练引擎（对外稳定入口）

说明：
- 该模块保持历史导入路径不变：strategies.ai_traders.role_training_engines
- 具体实现已拆分到 strategies/ai_traders/role_training/ 子包，以降低单文件规模并便于治理
"""

from __future__ import annotations

import logging

from .role_training.config import RoleSpecificConfig
from .role_training.factory import create_role_training_engine
from .role_training.opportunistic_engine import OpportunisticTrainingEngine
from .role_training.stable_engine import StableTrainingEngine
from .role_training.trend_engine import TrendTrainingEngine
from .role_training.types import RoleType

logger = logging.getLogger(__name__)

__all__ = [
    "OpportunisticTrainingEngine",
    "RoleSpecificConfig",
    "RoleType",
    "StableTrainingEngine",
    "TrendTrainingEngine",
    "create_role_training_engine",
]

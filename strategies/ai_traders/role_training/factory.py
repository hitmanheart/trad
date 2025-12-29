"""
文件路径：strategies/ai_traders/role_training/factory.py
文件名：factory.py
主要职责：角色训练引擎工厂（保持 strategies.ai_traders.role_training_engines 的对外 API 不变）。
"""

from __future__ import annotations

from ..unified_training_engine import TrainingConfig, UnifiedTrainingEngine
from .config import RoleSpecificConfig
from .opportunistic_engine import OpportunisticTrainingEngine
from .stable_engine import StableTrainingEngine
from .trend_engine import TrendTrainingEngine
from .types import RoleType


def create_role_training_engine(
    role_type: RoleType,
    config: TrainingConfig,
    role_config: RoleSpecificConfig | None = None,
) -> UnifiedTrainingEngine:
    """创建角色特定训练引擎的工厂函数

    Args:
        role_type: 角色类型
        config: 训练配置
        role_config: 角色特定配置

    Returns:
        对应的角色训练引擎实例

    """
    engine_map = {
        RoleType.TREND: TrendTrainingEngine,
        RoleType.OPPORTUNISTIC: OpportunisticTrainingEngine,
        RoleType.STABLE: StableTrainingEngine,
    }

    if role_type not in engine_map:
        raise ValueError(f"不支持的角色类型: {role_type}")

    engine_class = engine_map[role_type]
    return engine_class(config, role_config)  # type: ignore[abstract]


__all__ = ["create_role_training_engine"]

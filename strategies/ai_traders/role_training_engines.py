"""
角色特定训练引擎（对外稳定入口）

说明：
- 该模块保持历史导入路径不变：strategies.ai_traders.role_training_engines
- 具体实现已拆分到 strategies/ai_traders/role_training/ 子包，以降低单文件规模并便于治理
- 该入口属于历史统一训练引擎兼容面，不是当前 `RL schedule + observation_schema_version` 正式夜跑主链
"""

from __future__ import annotations

import logging

from .role_training.config import RoleSpecificConfig
from .role_training.factory import create_role_training_engine as _legacy_create_role_training_engine
from .role_training.opportunistic_engine import OpportunisticTrainingEngine
from .role_training.stable_engine import StableTrainingEngine
from .role_training.trend_engine import TrendTrainingEngine
from .role_training.types import RoleType

logger = logging.getLogger(__name__)


def _align_legacy_rl_environment_defaults(engine):
    """历史统一训练引擎兼容降噪：

    - 当前正式 RL 主链不经由 `FundamentalAnalyzer` 吃基本面；
    - 旧研究引擎若仍默认 `enable_fundamental=True`，很容易误导新 AI；
    - 因 role_training 子目录当前不可写，这里通过兼容入口统一把默认值压回 `False`。
    """

    getter = getattr(engine, "_get_rl_environment_defaults", None)
    if not callable(getter):
        return engine

    original_getter = getter

    def _wrapped_getter():
        defaults = original_getter()
        if not isinstance(defaults, dict):
            return defaults
        out = dict(defaults)
        custom_params = out.get("custom_params")
        custom_params = dict(custom_params) if isinstance(custom_params, dict) else {}
        if custom_params.get("enable_fundamental") is not False:
            custom_params["enable_fundamental"] = False
            custom_params.setdefault(
                "legacy_boundary_note",
                "legacy_role_training_engine_non_formal_rl_mainline",
            )
        out["custom_params"] = custom_params
        return out

    setattr(engine, "_get_rl_environment_defaults", _wrapped_getter)
    return engine


def create_role_training_engine(role_type, config, role_config=None):
    engine = _legacy_create_role_training_engine(role_type, config, role_config)
    return _align_legacy_rl_environment_defaults(engine)

__all__ = [
    "OpportunisticTrainingEngine",
    "RoleSpecificConfig",
    "RoleType",
    "StableTrainingEngine",
    "TrendTrainingEngine",
    "create_role_training_engine",
]

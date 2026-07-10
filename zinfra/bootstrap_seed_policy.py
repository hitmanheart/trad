"""
文件路径: zinfra/bootstrap_seed_policy.py
文件名: bootstrap_seed_policy.py
文件职责: 统一解析应用启动阶段的全局随机种子来源与优先级。
"""

from __future__ import annotations

import logging
import os
from argparse import Namespace

logger = logging.getLogger(__name__)


def resolve_bootstrap_seed(args: Namespace) -> tuple[int, str]:
    """解析应用启动时应使用的全局随机种子及来源。"""
    env_seed = os.getenv("TRAD_GLOBAL_SEED")
    if env_seed:
        try:
            return int(env_seed), "env:TRAD_GLOBAL_SEED"
        except (TypeError, ValueError, OverflowError):
            logger.warning("Invalid TRAD_GLOBAL_SEED=%r; falling back to config", env_seed)

    try:
        from config.unified_config_v2 import get_system_config, get_training_config

        is_training_mode = bool(getattr(args, "cli", False)) and str(
            getattr(args, "mode", ""),
        ) == "training"

        if is_training_mode:
            training_config = get_training_config()
            seed_raw = (training_config.environment or {}).get("seed")
            if seed_raw is not None:
                if not isinstance(seed_raw, (str, bytes, bytearray, int, float)):
                    raise TypeError("config.training.environment.seed must be numeric")
                return int(seed_raw), "config.training.environment.seed"

        return int(get_system_config().random_seed), "config.system.random_seed"
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        logger.warning(
            "Failed to load seed from unified config; using fallback seed=42: %s",
            exc,
        )
        return 42, f"fallback:42 ({exc!s})"

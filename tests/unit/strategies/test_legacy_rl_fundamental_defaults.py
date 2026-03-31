"""路径：tests/unit/strategies/test_legacy_rl_fundamental_defaults.py
文件：test_legacy_rl_fundamental_defaults.py
职责：保护旧研究链默认值不再误导为正式 RL 主链基本面默认开启。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from share.types.training_types import ModelType
from strategies.ai_traders.role_training_engines import RoleType, create_role_training_engine
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.unified_training_engine import TrainingConfig, TrainingMode


def _build_training_config() -> TrainingConfig:
    return TrainingConfig(
        mode=TrainingMode.HYBRID,
        model_type=ModelType.NEURAL_NETWORK,
        epochs=1,
        batch_size=4,
        learning_rate=0.001,
        validation_split=0.2,
        random_seed=42,
    )


def _build_ohlcv(rows: int = 80) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=rows, freq="D")
    base = np.linspace(10.0, 20.0, rows)
    return pd.DataFrame(
        {
            "open": base,
            "high": base + 0.3,
            "low": base - 0.3,
            "close": base + 0.1,
            "volume": np.linspace(1000.0, 2000.0, rows),
        },
        index=idx,
    )


def test_legacy_role_training_factory_default_disable_fundamental() -> None:
    config = _build_training_config()

    stable_engine = create_role_training_engine(RoleType.STABLE, config)
    opportunistic_engine = create_role_training_engine(RoleType.OPPORTUNISTIC, config)

    stable_defaults = stable_engine._get_rl_environment_defaults()
    opportunistic_defaults = opportunistic_engine._get_rl_environment_defaults()

    assert bool((stable_defaults.get("custom_params") or {}).get("enable_fundamental")) is False
    assert bool((opportunistic_defaults.get("custom_params") or {}).get("enable_fundamental")) is False


def test_stable_trader_legacy_create_environment_default_disable_fundamental() -> None:
    trader = StableTrader(config={})
    env = trader.create_environment(_build_ohlcv())

    assert bool(env.enable_fundamental) is False

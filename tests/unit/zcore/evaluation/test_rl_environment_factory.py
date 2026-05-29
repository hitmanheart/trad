"""文件路径：tests/unit/zcore/evaluation/test_rl_environment_factory.py
文件名：test_rl_environment_factory.py
文件职责：验证 zcore RL 环境工厂不再隐式创建旧 TradingEnv。
"""

from __future__ import annotations

from typing import Any, cast

import pandas as pd
import pytest

from share.contracts.rl_environment_contracts import RLEnvironmentConfig, RLEnvironmentType
from zcore.evaluation.rl_environment_factory import MockTradingEnv, RLEnvironmentFactory


def _market_data() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [1.0, 1.1, 1.2],
            "high": [1.1, 1.2, 1.3],
            "low": [0.9, 1.0, 1.1],
            "close": [1.0, 1.15, 1.25],
            "volume": [1000, 1100, 1200],
        }
    )


def test_trading_env_factory_retires_legacy_real_trading_env() -> None:
    config = RLEnvironmentConfig(
        env_type=RLEnvironmentType.TRADING,
        market_data=_market_data(),
        lookback_window=2,
        initial_capital=10000.0,
    )

    with pytest.raises(RuntimeError, match="legacy_trading_env_retired:single_symbol_episode_v1"):
        cast(Any, RLEnvironmentFactory)().create_trading_env(config)


def test_trading_env_factory_allows_explicit_mock_after_legacy_retirement() -> None:
    config = RLEnvironmentConfig(
        env_type=RLEnvironmentType.TRADING,
        market_data=_market_data(),
        lookback_window=2,
        initial_capital=10000.0,
        custom_params={"allow_mock_data": True},
    )

    env = cast(Any, RLEnvironmentFactory)().create_trading_env(config)

    assert isinstance(env, MockTradingEnv)

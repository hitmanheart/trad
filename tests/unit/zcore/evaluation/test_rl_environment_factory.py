"""文件路径：tests/unit/zcore/evaluation/test_rl_environment_factory.py
文件名：test_rl_environment_factory.py
文件职责：验证 zcore RL 环境工厂不再隐式创建旧 TradingEnv。
"""

from __future__ import annotations

from typing import get_args, get_type_hints

import pandas as pd
import pytest

from share.contracts.rl_environment_contracts import RLEnvironmentConfig, RLEnvironmentType
from zcore.evaluation.rl_environment_factory import (
    MockTradingEnv,
    MockTradingStepInfo,
    RLEnvironmentFactory,
    RLEnvironmentValidationResult,
)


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
        RLEnvironmentFactory().create_trading_env(config)


def test_trading_env_factory_allows_explicit_mock_after_legacy_retirement() -> None:
    config = RLEnvironmentConfig(
        env_type=RLEnvironmentType.TRADING,
        market_data=_market_data(),
        lookback_window=2,
        initial_capital=10000.0,
        custom_params={"allow_mock_data": True},
    )

    env = RLEnvironmentFactory().create_trading_env(config)

    assert isinstance(env, MockTradingEnv)


def test_rl_environment_factory_readout_annotations_stay_typed() -> None:
    factory_hints = get_type_hints(RLEnvironmentFactory.validate_config)
    reset_hints = get_type_hints(MockTradingEnv.reset)
    step_hints = get_type_hints(MockTradingEnv.step)

    assert factory_hints["return"] == RLEnvironmentValidationResult
    assert get_args(reset_hints["return"])[1] == dict[str, object]
    assert get_args(step_hints["return"])[-1] == MockTradingStepInfo


def test_mock_env_returns_stable_info_payload() -> None:
    config = RLEnvironmentConfig(
        env_type=RLEnvironmentType.TRADING,
        market_data=_market_data(),
        lookback_window=2,
        initial_capital=10000.0,
        custom_params={"allow_mock_data": True},
    )
    env = MockTradingEnv(config)

    _state, reward, terminated, truncated, info = env.step(action=0)

    assert reward == 0.0
    assert terminated is False
    assert truncated is False
    assert info == {"step": 1, "portfolio_value": 10000.0}

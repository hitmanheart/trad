from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest


def _make_flat_ohlcv_df(n: int = 120, price: float = 100.0, symbol: str | None = None) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=int(n), freq="D")
    base = np.full(int(n), float(price), dtype=float)
    payload: dict[str, Any] = {
        "open": base,
        "high": base,
        "low": base,
        "close": base,
        "volume": np.full(int(n), 1_000_000.0, dtype=float),
    }
    if symbol:
        payload["symbol"] = [str(symbol)] * int(n)
    df = pd.DataFrame(payload, index=idx)
    df.index.name = "date"
    return df


def test_reward_mode_switch_does_not_change_observation_or_action_contract() -> None:
    """Contract test（契约测试，人话：不因为 reward 换挡就改输入输出形状）。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df()
    env0 = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="legacy_sharpe_like",
        state_standardization_mode="window",
    )
    env1 = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return",
        state_standardization_mode="window",
    )

    assert tuple(env0.observation_space.shape) == tuple(env1.observation_space.shape)
    assert int(getattr(env0.action_space, "n", 0)) == int(getattr(env1.action_space, "n", 0))


def test_default_reward_mode_is_log_return_net_fee() -> None:
    """默认口径必须对齐正式训练配置，避免漏传参数时悄悄回旧奖励。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df()
    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        state_standardization_mode="window",
    )

    assert str(getattr(env, "reward_mode", "")) == "log_return_net_fee"


def test_invalid_reward_mode_raises_error() -> None:
    """未知奖励模式必须尽早阻断，不能静默回退到旧逻辑。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df()
    with pytest.raises(ValueError, match="unsupported_reward_mode"):
        TradingEnv(
            data=df,
            window_size=30,
            initial_balance=100000.0,
            trader_id="stable_rl_trainer",
            enable_fundamental=False,
            fundamental_analyzer=None,
            reward_mode="mystery_reward",
            state_standardization_mode="window",
        )


def test_log_return_net_fee_reward_subtracts_rate_only_fee() -> None:
    """费后奖励语义：成交后应显式扣费，而不是只在报告里估算。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df(price=100.0, symbol="000001.SZ")
    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return_net_fee",
        turnover_penalty_coef=0.0,
        invalid_action_penalty=0.0,
        state_standardization_mode="window",
    )
    _obs, _info = env.reset(seed=0)
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})
    _obs2, reward, _done, _trunc, info2 = env.step(1)

    assert bool((info2.get("trade") or {}).get("executed")) is True
    assert str(info2.get("fee_reward_model") or "") == "rate_only_min0"
    assert abs(float(info2.get("estimated_fee_value") or 0.0) - 2.4) < 1e-9
    assert abs(float(info2.get("estimated_fee_ratio") or 0.0) - (2.4 / 100000.0)) < 1e-12
    assert abs(float(reward) - (-(2.4 / 100000.0))) < 1e-12


def test_log_return_reward_is_zero_when_portfolio_value_unchanged() -> None:
    """赚钱语义：不交易且资产不变 -> reward 应为 0（而不是 NaN/inf）。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df()
    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return",
        state_standardization_mode="window",
    )
    _obs, _info = env.reset(seed=42)
    _obs2, reward, _done, _trunc, _info2 = env.step(0)

    assert math.isfinite(float(reward))
    assert abs(float(reward)) < 1e-12


def test_invalid_action_penalty_applies_to_sell_no_position() -> None:
    """卖出无仓位 -> 给一个很小惩罚，避免无效动作刷噪声。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df()
    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return",
        invalid_action_penalty=0.123,
        state_standardization_mode="window",
    )
    _obs, _info = env.reset(seed=0)
    _obs2, reward, _done, _trunc, info2 = env.step(2)
    assert isinstance(info2, dict)
    assert str((info2.get("trade") or {}).get("reason")) == "no_position"
    assert math.isfinite(float(reward))
    assert abs(float(reward) - (-0.123)) < 1e-9


def test_turnover_penalty_proxy_applies_on_executed_trade() -> None:
    """成交一次就扣一次 turnover proxy（Phase 0 的成本兜底）。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df()
    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return",
        turnover_penalty_coef=0.5,
        state_standardization_mode="window",
    )
    _obs, _info = env.reset(seed=0)
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})
    _obs2, reward, _done, _trunc, info2 = env.step(1)
    assert isinstance(info2, dict)
    assert bool((info2.get("trade") or {}).get("executed")) is True
    assert math.isfinite(float(reward))
    assert abs(float(reward) - (-0.5)) < 1e-8


def test_sell_executes_after_t_plus_1_even_without_tp_sl_hit() -> None:
    """契约语义（人话）：满足 T+1 且有持仓时，SELL 应当可以执行。

    背景：历史实现把 SELL 绑定成“必须命中止盈/止损才允许卖”，会让 RL 学不到完整交易链条。
    """

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df(n=80, price=100.0)
    env = TradingEnv(
        data=df,
        window_size=10,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return",
        state_standardization_mode="window",
    )
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})

    _obs, _info = env.reset(seed=0)

    _obs1, _r1, _done1, _trunc1, info1 = env.step(1)  # buy
    assert bool((info1.get("trade") or {}).get("executed")) is True

    # Next day: should pass T+1, and execute SELL even if price is flat (no tp/sl hit).
    _obs2, _r2, _done2, _trunc2, info2 = env.step(2)  # sell
    assert bool((info2.get("trade") or {}).get("executed")) is True
    assert float(getattr(env, "shares_held", 0.0)) == 0.0


def test_portfolio_features_present_and_consistent() -> None:
    """契约语义（人话）：状态里应包含组合信息（是否持仓/仓位占比/现金占比），且三者数值自洽。"""

    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_flat_ohlcv_df(n=80, price=100.0)
    env = TradingEnv(
        data=df,
        window_size=10,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
        reward_mode="log_return",
        state_standardization_mode="window",
    )
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})

    obs0, _info0 = env.reset(seed=0)
    fn = list(getattr(env, "feature_names"))
    i_has = fn.index("has_position")
    i_pos = fn.index("position_ratio")
    i_cash = fn.index("cash_ratio")
    i_max_pos = fn.index("max_position_size")
    i_room = fn.index("position_room_ratio")

    assert float(obs0[i_has]) == 0.0
    assert abs(float(obs0[i_pos]) - 0.0) < 1e-9
    assert abs(float(obs0[i_cash]) - 1.0) < 1e-9
    assert abs(float(obs0[i_max_pos]) - 0.8) < 1e-9
    # 空仓时，距离上限的空间应等于上限本身。
    assert abs(float(obs0[i_room]) - float(obs0[i_max_pos])) < 1e-9

    obs1, _r1, _done1, _trunc1, info1 = env.step(1)  # buy
    assert bool((info1.get("trade") or {}).get("executed")) is True

    # After an executed BUY, state should reflect having a position.
    assert float(obs1[i_has]) == 1.0
    assert float(obs1[i_pos]) > 0.0
    assert float(obs1[i_cash]) < 1.0
    assert abs(float(obs1[i_pos]) + float(obs1[i_cash]) - 1.0) < 1e-6
    # 买入后，仓位空间应减少（但不应为负）。
    assert float(obs1[i_room]) >= 0.0
    assert float(obs1[i_room]) <= float(obs1[i_max_pos]) + 1e-9

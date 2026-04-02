from __future__ import annotations

import numpy as np
import pandas as pd


def _make_ohlcv_df(n: int = 120) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=int(n), freq="D")
    base = np.linspace(100.0, 110.0, int(n))
    df = pd.DataFrame(
        {
            "open": base,
            "high": base * 1.01,
            "low": base * 0.99,
            "close": base * 1.001,
            "volume": np.full(int(n), 1_000_000.0),
        },
        index=idx,
    )
    df.index.name = "date"
    return df


def test_trading_env_step_includes_trade_info_for_buy_and_sell() -> None:
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    env = TradingEnv(
        data=_make_ohlcv_df(),
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    _obs, _info = env.reset(seed=42)

    # Force buy to be possible (avoid dependence on external RiskManager defaults).
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})

    _obs, _reward, _done, _trunc, info = env.step(1)
    assert isinstance(info, dict)
    assert isinstance(info.get("trade"), dict)
    assert info["trade"].get("action") == "buy"
    assert bool(info["trade"].get("attempted")) is True
    assert bool(info["trade"].get("executed")) is True
    assert float(info["trade"].get("shares") or 0.0) > 0.0

    # Selling with no position should be reported as blocked.
    env2 = TradingEnv(
        data=_make_ohlcv_df(),
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    _obs, _info = env2.reset(seed=0)
    _obs, _reward, _done, _trunc, info2 = env2.step(2)
    assert isinstance(info2, dict)
    assert isinstance(info2.get("trade"), dict)
    assert info2["trade"].get("action") == "sell"
    assert bool(info2["trade"].get("attempted")) is True
    assert bool(info2["trade"].get("executed")) is False
    assert str(info2["trade"].get("reason")) == "no_position"


def test_trading_env_buy_block_reason_no_cash() -> None:
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    env = TradingEnv(
        data=_make_ohlcv_df(),
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    _obs, _info = env.reset(seed=42)
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})

    # No cash, no position: BUY 应被拦截为 no_cash（用于解释“为什么没成交”）。
    env.balance = 0.0
    env.shares_held = 0.0
    env.purchase_dates = []

    _obs, _reward, _done, _trunc, info2 = env.step(1)
    assert isinstance(info2, dict)
    t = info2.get("trade")
    assert isinstance(t, dict)
    assert t.get("action") == "buy"
    assert bool(t.get("attempted")) is True
    assert bool(t.get("executed")) is False
    assert str(t.get("reason")) == "no_cash"

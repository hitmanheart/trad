"""
Path: tests/strategies/ai_traders/test_trading_env_buy_action.py
Role: regression tests for TradingEnv buy semantics (A-share long-only)
"""

from __future__ import annotations

import pandas as pd

from strategies.ai_traders.trader_stable_legacy_env import TradingEnv
from strategies.risk.risk_manager import RiskManager


def _make_ohlcv_df(*, n: int = 240) -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=int(n), freq="D")
    close = pd.Series(range(1, int(n) + 1), index=dates, dtype=float)
    df = pd.DataFrame(
        {
            "open": close * 1.0,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1000.0,
        },
        index=dates,
    )
    return df


def test_trading_env_buy_action_increases_position() -> None:
    df = _make_ohlcv_df()
    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=10_000.0,
        trader_id="stable_test",
        risk_manager=RiskManager(config={"max_position_size": 0.8}),
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    # Ensure deterministic buy behavior for the test.
    env.risk_params.update({"max_position_size": 0.8, "buy_step_ratio": 0.2})

    obs, _info = env.reset(seed=123)
    assert obs is not None
    before_balance = env.balance
    before_shares = env.shares_held

    _obs2, _reward, _terminated, _truncated, _info2 = env.step(1)

    assert env.shares_held > before_shares
    assert env.balance < before_balance
    assert env.purchase_dates

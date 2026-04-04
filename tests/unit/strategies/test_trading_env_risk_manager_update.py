from __future__ import annotations

import numpy as np
import pandas as pd


class _FakeRiskManager:
    def __init__(self) -> None:
        self.update_calls = 0

    def get_trader_risk_params(self, _trader_id: str) -> dict:
        # After first update, tighten max_position_size to prove env refreshed the params.
        if self.update_calls > 0:
            return {"max_position_size": 0.1, "buy_step_ratio": 0.1}
        return {"max_position_size": 0.8, "buy_step_ratio": 0.1}

    def update_trader_performance(self, trader_id: str, performance: dict) -> None:  # noqa: ARG002
        assert "sharpe_ratio" in performance
        assert "max_drawdown" in performance
        self.update_calls += 1


class _ExplodingRiskManager(_FakeRiskManager):
    def update_trader_performance(self, trader_id: str, performance: dict) -> None:  # noqa: ARG002
        raise RuntimeError("risk_manager_update_failed")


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


def test_trading_env_updates_risk_manager_and_refreshes_risk_params() -> None:
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    rm = _FakeRiskManager()
    env = TradingEnv(
        data=_make_ohlcv_df(),
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        risk_manager=rm,
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    _obs, _info = env.reset(seed=42)

    # Step 10 triggers the periodic risk manager update.
    for _ in range(10):
        _obs, _reward, done, _trunc, _info = env.step(0)
        if done:
            break

    assert int(rm.update_calls) >= 1
    assert abs(float(env.risk_params.get("max_position_size") or 0.0) - 0.1) < 1e-12


def test_trading_env_can_disable_dynamic_risk_scaling() -> None:
    """训练域可冻结动态风控缩放，避免早期把 RL 压成几乎不交易。"""
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    rm = _FakeRiskManager()
    env = TradingEnv(
        data=_make_ohlcv_df(),
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        risk_manager=rm,
        enable_dynamic_risk_scaling=False,
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    _obs, _info = env.reset(seed=42)

    for _ in range(10):
        _obs, _reward, done, _trunc, _info = env.step(0)
        if done:
            break

    assert int(rm.update_calls) == 0


def test_trading_env_records_risk_manager_update_error_but_keeps_training_running() -> None:
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    rm = _ExplodingRiskManager()
    env = TradingEnv(
        data=_make_ohlcv_df(),
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        risk_manager=rm,
        enable_fundamental=False,
        fundamental_analyzer=None,
    )
    _obs, _info = env.reset(seed=42)

    info = {}
    for _ in range(10):
        _obs, _reward, done, _trunc, info = env.step(0)
        if done:
            break

    assert str(info.get("risk_manager_update_status") or "") == "error"
    assert "risk_manager_update_failed" in str(info.get("risk_manager_update_error") or "")

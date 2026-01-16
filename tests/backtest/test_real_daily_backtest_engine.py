"""
文件路径: tests/backtest/test_real_daily_backtest_engine.py
文件名: test_real_daily_backtest_engine.py
主要功能/职责: 验证逐日回测引擎的关键语义（T+1 开盘成交、输出包含 config_snapshot），避免回归到事件驱动旧实现或产生“看起来像真的”假数据。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from share.contracts.evaluation_contracts import EvaluationConfig
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType


@dataclass(frozen=True)
class _BuyAndHoldStrategy:
    """最小策略：每个交易日收盘信号都满仓（用于验证引擎语义，不代表业务策略）。"""

    symbol: str

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: dict[str, dict[str, object]],
        market_data: pd.DataFrame,
    ) -> dict[str, float]:
        _ = (ts, market_snapshot, market_data)
        return {"target_position": 1.0}


def _make_market_data() -> pd.DataFrame:
    # 3 天数据：确保至少会产生一次 T+1 开盘成交
    dates = pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])
    return pd.DataFrame(
        {
            "date": dates,
            "open": [10.0, 10.5, 11.0],
            "high": [10.2, 10.7, 11.2],
            "low": [9.8, 10.3, 10.8],
            "close": [10.1, 10.6, 11.1],
            "volume": [1000, 1100, 1200],
        }
    )


def test_real_daily_backtest_has_config_snapshot_and_t1_open_execution() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
    )
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()

    out = engine.run_backtest(cfg, strategy_instance=strat, market_data=df)
    assert out.get("engine") == "real_daily_backtest"
    assert out.get("is_stub") is False

    snap = out.get("config_snapshot")
    assert isinstance(snap, dict)
    assert abs(float(snap.get("commission") or 0.0) - 0.00012) < 1e-12
    assert abs(float(snap.get("slippage") or 0.0) - 0.0002) < 1e-12

    trades = out.get("trade_history")
    assert isinstance(trades, list)
    assert len(trades) >= 1

    first = trades[0]
    assert isinstance(first, dict)
    # 第一次成交应发生在第 2 天（T+1）的 09:30
    ts = str(first.get("timestamp") or "")
    assert "2024-01-03T09:30:00" in ts


def _final_portfolio_value(out: dict[str, object]) -> float:
    hist = out.get("portfolio_history")
    assert isinstance(hist, list)
    assert hist
    last = hist[-1]
    assert isinstance(last, dict)
    return float(last.get("portfolio_value") or 0.0)


def test_real_daily_backtest_updates_portfolio_positions_and_daily_returns() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
    )
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()

    out = engine.run_backtest(cfg, strategy_instance=strat, market_data=df)

    portfolio_history = out.get("portfolio_history")
    assert isinstance(portfolio_history, list)
    assert len(portfolio_history) == 3

    # After first T+1 open buy, portfolio should reflect a position and reduced cash.
    day2 = portfolio_history[1]
    assert isinstance(day2, dict)
    positions = day2.get("positions")
    assert isinstance(positions, dict)
    assert float(positions.get(symbol) or 0.0) > 0.0
    assert float(day2.get("cash") or 0.0) < 100000.0

    daily_returns = out.get("daily_returns")
    assert isinstance(daily_returns, list)
    assert len(daily_returns) == len(portfolio_history) - 1
    assert any(abs(float(x)) > 0.0 for x in daily_returns)


def test_real_daily_backtest_costs_reduce_final_portfolio_value() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()

    cfg_no_cost = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
    )
    out0 = engine.run_backtest(cfg_no_cost, strategy_instance=strat, market_data=df)

    cfg_cost = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.001,
        slippage=0.002,
    )
    out1 = engine.run_backtest(cfg_cost, strategy_instance=strat, market_data=df)

    assert _final_portfolio_value(out1) < _final_portfolio_value(out0)


def test_real_daily_backtest_requires_open_high_low_close_columns() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST_ENGINE,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
    )
    strat = _BuyAndHoldStrategy(symbol=symbol)

    df = _make_market_data().drop(columns=["open"])
    try:
        engine.run_backtest(cfg, strategy_instance=strat, market_data=df)
        assert False, "expected ValueError for missing required columns"
    except ValueError as exc:
        assert "missing required columns" in str(exc).lower()

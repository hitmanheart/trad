"""
文件路径: tests/backtest/test_real_daily_backtest_engine.py
文件名: test_real_daily_backtest_engine.py
主要功能/职责: 验证逐日回测引擎的关键语义（T+1 开盘成交、输出包含 config_snapshot），避免回归到事件驱动旧实现或产生"看起来像真的"假数据。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

import pandas as pd
import pytest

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


@dataclass
class _PortfolioAwareBuyAndHoldStrategy:
    """Strategy variant that expects portfolio_snapshot (new optional engine interface)."""

    symbol: str
    seen: list[dict[str, object]]

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: dict[str, dict[str, object]],
        market_data: pd.DataFrame,
        portfolio_snapshot: dict[str, object] | None = None,
    ) -> dict[str, float]:
        _ = (ts, market_snapshot, market_data)
        assert isinstance(portfolio_snapshot, dict)
        # Must contain basic portfolio facts for policy adaptation.
        assert "cash" in portfolio_snapshot
        assert "total_value" in portfolio_snapshot
        assert "positions" in portfolio_snapshot
        assert "cost_price_by_symbol" in portfolio_snapshot
        self.seen.append(dict(portfolio_snapshot))
        return {"target_position": 1.0}


@dataclass(frozen=True)
class _TwoAssetHoldStrategy:
    """最小多标的策略：收盘后把两个标的各配 50%。"""

    def generate_signals(
        self,
        ts: datetime,
        market_snapshot: dict[str, dict[str, object]],
        market_data: pd.DataFrame,
    ) -> dict[str, float]:
        _ = (ts, market_snapshot, market_data)
        return {"AAA": 0.5, "BBB": 0.5}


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
        evaluator_type=EvaluatorType.BACKTEST,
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


def _float_field(row: dict[str, object], key: str) -> float:
    value = row.get(key)
    if isinstance(value, (str, bytes, bytearray, int, float)):
        return float(value)
    return 0.0


def test_real_daily_backtest_updates_portfolio_positions_and_daily_returns() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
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


def test_real_daily_backtest_passes_portfolio_snapshot_to_strategy_if_supported() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.00012,
        slippage=0.0002,
    )
    seen: list[dict[str, object]] = []
    strat = _PortfolioAwareBuyAndHoldStrategy(symbol=symbol, seen=seen)
    df = _make_market_data()

    out = engine.run_backtest(cfg, strategy_instance=strat, market_data=df)
    # Signals are generated at close for each day except the last day.
    assert len(seen) == 2
    # Basic sanity: engine output still has expected keys.
    assert isinstance(out.get("portfolio_history"), list)


def test_real_daily_backtest_costs_reduce_final_portfolio_value() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()

    cfg_no_cost = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
    )
    out0 = engine.run_backtest(cfg_no_cost, strategy_instance=strat, market_data=df)

    cfg_cost = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.001,
        slippage=0.002,
    )
    out1 = engine.run_backtest(cfg_cost, strategy_instance=strat, market_data=df)

    assert _final_portfolio_value(dict(out1)) < _final_portfolio_value(dict(out0))


def test_real_daily_backtest_requires_open_high_low_close_columns() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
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
        raise AssertionError("expected ValueError for missing required columns")
    except ValueError as exc:
        assert "missing required columns" in str(exc).lower()


def test_real_daily_backtest_supports_initial_account_snapshot_seed() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
        evaluator_specific_config={
            "initial_account_snapshot": {
                "as_of_date": "2024-01-01",
                "cash": 50000.0,
                "current_portfolio_value": 60000.0,
                "positions": {
                    "000001.SZ": {
                        "shares": 1000.0,
                        "cost_price": 10.0,
                        "seat_holdings": [
                            {
                                "purchase_lots": [
                                    {
                                        "buy_date": "2023-12-29",
                                        "quantity": 1000.0,
                                        "cost_price": 10.0,
                                    }
                                ]
                            }
                        ],
                    }
                },
            }
        },
    )
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()

    out = engine.run_backtest(cfg, strategy_instance=strat, market_data=df)

    portfolio_history = out.get("portfolio_history")
    assert isinstance(portfolio_history, list)
    assert portfolio_history
    day1 = portfolio_history[0]
    assert isinstance(day1, dict)
    positions = day1.get("positions")
    assert isinstance(positions, dict)
    assert float(positions.get(symbol) or 0.0) == 1000.0
    assert float(day1.get("cash") or 0.0) == 50000.0


def test_real_daily_backtest_ignores_empty_initial_account_snapshot() -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
        evaluator_specific_config={"initial_account_snapshot": {}},
    )
    strat = _BuyAndHoldStrategy(symbol=symbol)
    df = _make_market_data()

    out = engine.run_backtest(cfg, strategy_instance=strat, market_data=df)

    portfolio_history = out.get("portfolio_history")
    assert isinstance(portfolio_history, list)
    assert portfolio_history
    day1 = portfolio_history[0]
    assert isinstance(day1, dict)
    assert float(day1.get("cash") or 0.0) == 100000.0
    assert float(day1.get("portfolio_value") or 0.0) == 100000.0


def test_real_daily_backtest_allows_multi_asset_market_data_min_bars_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = RealDailyBacktestEngine()
    captured: dict[str, object] = {}

    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    df = pd.DataFrame(
        {
            "date": dates,
            "open": [10.0, 10.5],
            "high": [10.2, 10.7],
            "low": [9.8, 10.3],
            "close": [10.1, 10.6],
            "volume": [1000, 1100],
        }
    ).set_index("date")

    def _fake_ensure_market_data_ready_for_range(**kwargs):
        captured["min_bars"] = kwargs.get("min_bars")
        return {"AAA": df.copy(), "BBB": df.copy()}

    monkeypatch.setattr(
        "backtest.engine.real_daily_backtest.ensure_market_data_ready_for_range",
        _fake_ensure_market_data_ready_for_range,
    )
    monkeypatch.setattr(
        "backtest.engine.real_daily_backtest.ensure_trading_calendar_ready",
        lambda **kwargs: ["2024-01-02", "2024-01-03"],
    )

    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol="AAA",
        start_date="2024-01-02",
        end_date="2024-01-03",
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
        evaluator_specific_config={
            "universe": ["AAA", "BBB"],
            "market_data_min_bars": 2,
        },
    )

    out = engine.run_backtest(cfg, strategy_instance=_TwoAssetHoldStrategy())

    assert captured["min_bars"] == 2
    portfolio_history = out.get("portfolio_history")
    assert isinstance(portfolio_history, list)
    assert len(portfolio_history) == 2


def test_real_daily_backtest_adj_factor_prevents_split_drop_fact(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = RealDailyBacktestEngine()
    raw = pd.DataFrame(
        {
            "open": [100.0, 50.0],
            "high": [100.0, 50.0],
            "low": [100.0, 50.0],
            "close": [100.0, 50.0],
            "volume": [1000.0, 1000.0],
        },
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )
    adj = pd.DataFrame(
        {"adj_factor": [1.0, 2.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )

    def _fake_load_adj_factor(_symbol: str) -> pd.DataFrame:
        return adj

    monkeypatch.setattr(
        RealDailyBacktestEngine,
        "_load_adj_factor_for_symbol",
        staticmethod(_fake_load_adj_factor),
    )
    out, facts = engine._apply_adj_factor({"000001.SZ": raw})

    adjusted = out["000001.SZ"]
    close_day1 = adjusted.loc[pd.Timestamp("2024-01-02"), "close"]
    close_day2 = adjusted.loc[pd.Timestamp("2024-01-03"), "close"]
    assert float(cast(float, close_day1)) == 50.0
    assert float(cast(float, close_day2)) == 50.0
    assert facts["status"] == "ok"
    assert facts["applied_count"] == 1
    assert facts["missing_count"] == 0


def test_real_daily_backtest_adj_factor_missing_is_observable(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = RealDailyBacktestEngine()
    raw = _make_market_data().set_index("date")

    def _fake_load_adj_factor(_symbol: str) -> pd.DataFrame | None:
        return None

    monkeypatch.setattr(
        RealDailyBacktestEngine,
        "_load_adj_factor_for_symbol",
        staticmethod(_fake_load_adj_factor),
    )
    out, facts = engine._apply_adj_factor({"000001.SZ": raw})

    assert out["000001.SZ"].equals(raw)
    assert facts["status"] == "partial"
    assert facts["applied_count"] == 0
    assert facts["missing_count"] == 1
    assert facts["missing_symbols_sample"] == ["000001.SZ"]


def test_real_daily_backtest_adj_factor_compact_dates_are_calendar_dates(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    symbol = "000001.SZ"
    factor_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "adj_factor" / "symbol"
    factor_dir.mkdir(parents=True)
    pd.DataFrame(
        {
            "symbol": [symbol, symbol],
            "date": [20260102, 20260105],
            "adj_factor": [1.0, 2.0],
        }
    ).to_csv(factor_dir / f"{symbol}_adj_factor.csv", index=False)
    monkeypatch.chdir(tmp_path)

    factors = RealDailyBacktestEngine._load_adj_factor_for_symbol(symbol)

    assert factors is not None
    assert list(factors.index) == [pd.Timestamp("2026-01-02"), pd.Timestamp("2026-01-05")]
    raw = pd.DataFrame(
        {"open": [100.0, 50.0], "high": [100.0, 50.0], "low": [100.0, 50.0], "close": [100.0, 50.0]},
        index=pd.to_datetime(["2026-01-02", "2026-01-05"]),
    )
    adjusted, facts = RealDailyBacktestEngine()._apply_adj_factor({symbol: raw})

    assert float(adjusted[symbol].loc[pd.Timestamp("2026-01-02"), "close"]) == 50.0
    assert float(adjusted[symbol].loc[pd.Timestamp("2026-01-05"), "close"]) == 50.0
    assert facts["status"] == "ok"


def test_real_daily_backtest_delisting_facts_surface_inactive_symbol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = pd.DataFrame(
        [
            {"ts_code": "000001.SZ", "list_status": "L", "delist_date": None},
            {"ts_code": "000002.SZ", "list_status": "D", "delist_date": "20240103"},
        ]
    )

    monkeypatch.setattr(
        RealDailyBacktestEngine,
        "_load_stock_lifecycle_snapshot",
        classmethod(
            lambda cls, *, as_of_yyyymmdd: (
                lifecycle,
                {
                    "status": "ok",
                    "path": "trad_data/unified/raw/stock/basic/stock_basic_20240103.csv",
                    "as_of_yyyymmdd": as_of_yyyymmdd,
                },
            )
        ),
    )

    facts = RealDailyBacktestEngine._build_delisting_facts(
        universe=["000001.SZ", "000002.SZ", "000003.SZ"],
        as_of_yyyymmdd="20240103",
    )

    assert facts["status"] == "ok"
    assert facts["affected_count"] == 1
    assert facts["affected_symbols_sample"] == ["000002.SZ"]
    assert facts["unknown_count"] == 1
    assert facts["unknown_symbols_sample"] == ["000003.SZ"]


def test_real_daily_backtest_zero_values_explicitly_delisted_holding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = RealDailyBacktestEngine()
    symbol = "000001.SZ"
    lifecycle = pd.DataFrame(
        [
            {"ts_code": symbol, "list_status": "D", "delist_date": "20240103"},
        ]
    )
    monkeypatch.setattr(
        RealDailyBacktestEngine,
        "_load_stock_lifecycle_snapshot",
        classmethod(
            lambda cls, *, as_of_yyyymmdd: (
                lifecycle,
                {
                    "status": "ok",
                    "path": "trad_data/unified/raw/stock/basic/stock_basic_20240104.csv",
                    "as_of_yyyymmdd": as_of_yyyymmdd,
                },
            )
        ),
    )
    monkeypatch.setattr(
        RealDailyBacktestEngine,
        "_load_adj_factor_for_symbol",
        staticmethod(lambda _symbol: None),
    )
    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        initial_capital=100000.0,
        commission=0.0,
        slippage=0.0,
        evaluator_specific_config={
            "initial_account_snapshot": {
                "as_of_date": "2024-01-02",
                "cash": 0.0,
                "current_portfolio_value": 10000.0,
                "positions": {symbol: {"shares": 1000.0, "cost_price": 10.0}},
            }
        },
    )

    out = engine.run_backtest(cfg, strategy_instance=_BuyAndHoldStrategy(symbol=symbol), market_data=_make_market_data())

    portfolio_history = out.get("portfolio_history")
    assert isinstance(portfolio_history, list)
    assert _float_field(cast(dict[str, object], portfolio_history[0]), "portfolio_value") > 0.0
    assert _float_field(cast(dict[str, object], portfolio_history[1]), "portfolio_value") == 0.0
    trade_history = out.get("trade_history")
    assert isinstance(trade_history, list)
    assert trade_history == []
    facts = out.get("engine_facts")
    assert isinstance(facts, dict)
    valuation = facts.get("delisting_valuation")
    assert isinstance(valuation, dict)
    assert valuation["status"] == "applied"
    assert valuation["affected_symbols_sample"] == [symbol]
    assert float(valuation["impact_value_total"]) > 0.0

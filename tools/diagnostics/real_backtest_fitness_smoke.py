#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/real_backtest_fitness_smoke.py
文件名：real_backtest_fitness_smoke.py
主要功能/职责：
- 用本地 SSOT 行情数据跑一条可复现的“真实回测语义”smoke（T+1 open + 成本口径）。
- 产出 metrics -> FitnessPolicy 的最小证据闭环，便于快速验证“不是假能力”。
"""

from __future__ import annotations

import argparse
import json
from datetime import timedelta

import pandas as pd

from backtest.engine.real_daily_backtest import RealDailyBacktestEngine
from backtest.strategies.ma_crossover_strategy import (
    MACrossoverParams,
    MovingAverageCrossoverStrategy,
)
from share.contracts.evaluation_contracts import EvaluationConfig
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from zcore.evaluation import compute_trading_fitness
from zinfra.persistence.unified_data_manager import get_unified_data_manager
from zservices.monitoring.performance.performance_utils import (
    calculate_performance_metrics,
)


def _resolve_date_window_for_symbol(symbol: str, *, lookback_days: int) -> tuple[str, str]:
    mgr = get_unified_data_manager()
    df = mgr.get_stock_data(symbol=str(symbol))
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"no local market data for symbol={symbol}")

    idx = None
    if "trade_date" in df.columns:
        idx = pd.to_datetime(df["trade_date"], errors="coerce")
    elif "date" in df.columns:
        idx = pd.to_datetime(df["date"], errors="coerce")
    else:
        if isinstance(df.index, pd.DatetimeIndex):
            idx = df.index
    if idx is None:
        raise ValueError("cannot resolve date index from stock data")

    idx = pd.to_datetime(idx, errors="coerce").dropna().sort_values()
    if idx.empty:
        raise ValueError("no valid dates in stock data")

    end_dt = idx.iloc[-1].to_pydatetime().date()
    start_dt = (end_dt - timedelta(days=int(lookback_days))).isoformat()
    end_dt_s = end_dt.isoformat()
    return start_dt, end_dt_s


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--symbol", default="000001.SZ")
    parser.add_argument("--lookback-days", type=int, default=420)
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="")
    args = parser.parse_args()

    symbol = str(args.symbol).strip()
    if not symbol:
        raise ValueError("symbol is required")

    start_date = str(args.start_date or "").strip()
    end_date = str(args.end_date or "").strip()
    if not start_date or not end_date:
        start_date, end_date = _resolve_date_window_for_symbol(
            symbol,
            lookback_days=int(args.lookback_days),
        )

    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.SSOT,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol=symbol,
        start_date=start_date,
        end_date=end_date,
        initial_capital=100000.0,
        # 成本口径 SSOT：佣金万分之 1.2 = 0.00012；滑点默认 2bp = 0.0002。
        commission=0.00012,
        slippage=0.0002,
    )

    strategy = MovingAverageCrossoverStrategy(
        MACrossoverParams(symbol=symbol, short_window=5, long_window=20, target_position=1.0)
    )
    engine = RealDailyBacktestEngine()
    res = engine.run_backtest(cfg, strategy_instance=strategy)

    ph = pd.DataFrame(res.get("portfolio_history") or [])
    if ph.empty or "portfolio_value" not in ph.columns:
        raise ValueError("missing portfolio_history/portfolio_value from backtest result")
    ph = ph.copy()
    ph["date"] = pd.to_datetime(ph["date"], errors="coerce")
    ph = ph.dropna(subset=["date"]).sort_values("date")
    if len(ph) < 10:
        raise ValueError("insufficient backtest bars (<10)")

    returns = ph["portfolio_value"].pct_change().dropna()
    metrics = calculate_performance_metrics(returns)
    if not metrics:
        raise ValueError("empty performance metrics (unexpected)")

    fitness = compute_trading_fitness(metrics)

    payload = {
        "symbol": symbol,
        "start_date": start_date,
        "end_date": end_date,
        "engine": "RealDailyBacktestEngine(T+1 open)",
        "cost_model": {"commission": cfg.commission, "slippage": cfg.slippage},
        "orders": len(res.get("order_history") or []),
        "trades": len(res.get("trade_history") or []),
        "metrics": {k: float(v) for k, v in metrics.items()},
        "fitness": {
            "status": str(fitness.status),
            "score": float(fitness.score),
            "policy_version_id": str(fitness.policy_version_id),
            "missing_fields": list((fitness.breakdown or {}).get("missing_fields", [])),
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))

    # Smoke pass rule: fitness must be computed and not pretend success on missing data.
    return 0 if str(fitness.status) in {"ok", "no_data"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/real_backtest_fitness_smoke.py
文件名：real_backtest_fitness_smoke.py
主要功能/职责：
- 用本地 SSOT 行情数据跑一条可复现的“真实回测语义”smoke（T+1 open + 成本口径）。
- 产出 metrics -> FitnessPolicy 的最小证据闭环，便于快速验证“不是假能力”。
- 重要：本工具不再 direct 调用 backtest 引擎；统一通过 UnifiedTrainingEvaluator(BACKTEST) 路由，
  避免再造评估入口导致口径脑裂（见 docs/howto/evaluation_entrypoints.md）。
"""

from __future__ import annotations

import argparse
import json
from datetime import timedelta
from typing import Any, cast

import pandas as pd

from backtest.strategies.ma_crossover_strategy import (
    MACrossoverParams,
    MovingAverageCrossoverStrategy,
)
from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator
from zcore.evaluation import compute_trading_fitness
from zinfra.persistence.unified_data_manager import get_unified_data_manager


def _resolve_date_window_for_symbol(symbol: str, *, lookback_days: int) -> tuple[str, str]:
    mgr = get_unified_data_manager()
    df = mgr.get_stock_data(symbol=str(symbol))
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError(f"no local market data for symbol={symbol}")

    idx: Any = None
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
        evaluator_type=EvaluatorType.BACKTEST,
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
    request = EvaluationRequest(config=cfg, strategy_instance=strategy)

    ue = UnifiedTrainingEvaluator()
    resp = cast(Any, ue.evaluate(request))
    if not hasattr(resp, "is_success") or not callable(resp.is_success):
        raise TypeError("UnifiedTrainingEvaluator must return EvaluationResponse for EvaluationRequest input")
    if not resp.is_success():
        raise ValueError(f"unified backtest failed: {getattr(resp.result, 'error_message', '')}")

    result = resp.result
    meta = result.metadata or {}
    snap = meta.get("config_snapshot") or {}

    # Basic sanity: ensure we actually hit the real daily engine semantics.
    if meta.get("engine") != "real_daily_backtest":
        raise ValueError(f"unexpected backtest engine: {meta.get('engine')}")

    # Ensure there is enough evidence bars so metrics are meaningful for smoke.
    ph = pd.DataFrame(result.portfolio_history or [])
    if ph.empty or "portfolio_value" not in ph.columns:
        raise ValueError("missing portfolio_history/portfolio_value from unified backtest result")
    if "date" in ph.columns:
        dt = pd.to_datetime(ph["date"], errors="coerce")
    elif "timestamp" in ph.columns:
        dt = pd.to_datetime(ph["timestamp"], errors="coerce")
    else:
        dt = None
    if dt is not None:
        ph = ph.assign(_dt=dt).dropna(subset=["_dt"]).sort_values("_dt")
    if len(ph) < 10:
        raise ValueError("insufficient backtest bars (<10)")

    fitness = compute_trading_fitness(result.performance_metrics)

    payload = {
        "symbol": symbol,
        "start_date": start_date,
        "end_date": end_date,
        "engine": "UnifiedTrainingEvaluator(BACKTEST) -> RealDailyBacktestEngine(T+1 open)",
        "cost_model": {
            "commission": float(snap.get("commission", cfg.commission) or 0.0),
            "slippage": float(snap.get("slippage", cfg.slippage) or 0.0),
        },
        # Note: Unified evaluator currently returns trade_history but not order_history.
        "orders": None,
        "trades": len(result.trade_history or []),
        "metrics": {k: float(v) for k, v in (result.performance_metrics.to_dict() or {}).items()},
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

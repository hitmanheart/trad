"""
文件路径：zservices/autogen/champions_refresh_service.py
文件名：champions_refresh_service.py
主要功能/职责：刷新 AutoGen champions SSOT（facts-only），供 shadow lane 消费（preview plan / offline compare / promotion evidence）。

设计约束（来自 DESIGN.md）：
- 只读本地 SSOT（runtime_data/*.json / trad_data/*），不触网取数；
- 回测必须使用 T+1 open 的真实回测引擎（禁止 lookahead）；
- champions 缺数据/无法评估时必须 fail-fast（status=failed），禁止返回“看起来像真的”的兜底结果。
"""

from __future__ import annotations

import json
import uuid
from datetime import date as _date
from datetime import datetime as _dt
from datetime import timedelta as _timedelta
from pathlib import Path
from typing import Any


def refresh_autogen_champions_ssot(
    *,
    end_date: str | None = None,
    window_calendar_days: int = 180,
    population_size: int = 20,
    max_symbols_per_trader: int = 40,
    max_insufficient_history_symbols: int = 2,
    max_behind_symbols: int = 2,
    seed: int | None = None,
    candidate_symbols_path: str = "runtime_data/candidate_symbols_by_trader.json",
    output_last_path: str = "runtime_data/autogen_champions_last.json",
    output_history_dir: str = "runtime_data/autogen_champions_history",
    trace_id: str | None = None,
) -> dict[str, Any]:
    """Refresh AutoGen champions and write SSOT files (last + history).

    Return value is the payload written to SSOT (facts-only).
    """
    from backtest.engine.backtest_engine import BacktestEngine
    from zservices.autogen.evaluator import StrategyEvaluator
    from zservices.autogen.generator import StrategyGenerator
    from zservices.autogen.search_space import get_default_search_space

    end = str(end_date or "").strip() or _date.today().isoformat()
    window_days = int(window_calendar_days or 365)
    if window_days <= 0:
        window_days = 365
    start_date = (_date.fromisoformat(end) - _timedelta(days=window_days)).isoformat()

    pop = int(population_size or 20)
    pop = max(5, min(50, pop))
    max_syms = int(max_symbols_per_trader or 40)
    max_syms = max(5, min(80, max_syms))

    if seed is None:
        try:
            seed_int = int(end.replace("-", ""))  # YYYYMMDD
        except Exception:
            seed_int = 0
    else:
        seed_int = int(seed)

    trace = str(trace_id or "").strip() or uuid.uuid4().hex[:8]
    run_id = f"autogen_{end.replace('-', '')}_{trace}"
    generated_at = _dt.utcnow().isoformat()

    # Candidate universe SSOT (preferred): runtime_data/candidate_symbols_by_trader.json
    cand_path = Path(str(candidate_symbols_path))
    cand_by_trader: dict[str, list[str]] = {}
    if cand_path.exists():
        try:
            obj = json.loads(cand_path.read_text(encoding="utf-8"))
            raw = obj.get("candidate_symbols_by_trader") if isinstance(obj, dict) else None
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(k, str) and isinstance(v, list):
                        syms = [str(s) for s in v if isinstance(s, str) and s]
                        if syms:
                            cand_by_trader[k.lower()] = syms
        except Exception:
            cand_by_trader = {}

    trader_types = ["stable", "trend", "opportunistic", "explorer"]
    for t in trader_types:
        cand_by_trader.setdefault(t, [])

    # Fitness weights (same as zservices/autogen/run_autogen.py).
    fitness_weights = {
        "stable": {"total_return": 0.3, "sharpe_ratio": 0.4, "max_drawdown": -0.3, "novelty_score": 0.1},
        "trend": {"total_return": 0.5, "sharpe_ratio": 0.2, "max_drawdown": -0.2, "novelty_score": 0.1},
        "opportunistic": {"total_return": 0.4, "sharpe_ratio": 0.3, "max_drawdown": -0.2, "novelty_score": 0.1},
        "explorer": {"total_return": 0.2, "sharpe_ratio": 0.2, "max_drawdown": -0.1, "novelty_score": 0.5},
    }

    backtesting_engine = BacktestEngine()
    evaluator = StrategyEvaluator(backtesting_engine, fitness_weights)
    search_space = get_default_search_space()

    champions: dict[str, dict[str, Any]] = {}
    errors: dict[str, list[str]] = {}
    universe_used_by_trader: dict[str, list[str]] = {}

    for trader in trader_types:
        syms = list(cand_by_trader.get(trader, []) or [])[:max_syms]
        if not syms:
            errors.setdefault(trader, []).append("no_candidate_symbols")
            continue

        # Phase 0: tradability/staleness filter (facts-only, local SSOT).
        # Rationale:
        # - UnifiedDataManager may return the latest available bar <= as_of_date; without an explicit bar_date,
        #   stale bars could be treated as tradable and later fail preflight (behind).
        # - Exclude "missing_bar_as_of / stale_bar_date / non_positive_volume/close" before D1/D2 preflight.
        try:
            from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
            from zservices.trading.stock_selection_service import (
                coerce_market_snapshot_df,
                filter_universe_tradable_as_of_snapshot,
            )

            dm = get_local_unified_data_manager()
            md = dm.load_equity_market_data(as_of_date=str(end), universe=list(syms))
            snap = coerce_market_snapshot_df(md)
            kept, excl_diag = filter_universe_tradable_as_of_snapshot(
                as_of_date=str(end),
                universe=list(syms),
                market_snapshot=snap,
            )
            dropped = int(len(syms) - len(kept))
            if dropped > 0:
                errors.setdefault(trader, []).append(f"excluded_not_tradable_or_stale_count={dropped}")
            syms = list(kept)
        except Exception as exc:
            # Best-effort: do not block champions refresh on snapshot filter errors; let preflight decide.
            errors.setdefault(trader, []).append(f"tradability_filter_error:{exc}")

        # Local market data preflight (D1/D2 discipline): exclude short-history symbols
        # to avoid generating misleading champions (fail-fast beyond threshold).
        try:
            from zservices.preflight.local_data_coverage_service import (
                LocalMarketDataCoverageError,
                ensure_local_stock_daily_covers_trading_day_window,
            )

            horizon_td = 60
            try:
                from zservices.trading.calendar_service import get_calendar_service

                cal = get_calendar_service()
                cal_res = cal.get_trading_days(start_date=str(start_date), end_date=str(end))
                if isinstance(getattr(cal_res, "trading_days", None), list) and cal_res.trading_days:
                    horizon_td = int(len(cal_res.trading_days))
            except Exception:
                horizon_td = 60

            pre = ensure_local_stock_daily_covers_trading_day_window(
                symbols=list(syms),
                window_end=str(end),
                horizon_trading_days=int(max(1, horizon_td)),
                calendar_lookback_days=int(window_days),
                max_insufficient_history_symbols=int(max_insufficient_history_symbols),
                max_behind_symbols=int(max_behind_symbols),
                sample_limit=max(200, int(len(syms))),
                use_cache=True,
                write_report=True,
            )
            excluded = pre.get("excluded_symbols") if isinstance(pre, dict) else None
            if isinstance(excluded, list) and excluded:
                ex_set = {str(s) for s in excluded if str(s)}
                syms = [s for s in syms if s not in ex_set]
                errors.setdefault(trader, []).append(f"excluded_by_preflight_count={len(ex_set)}")
        except LocalMarketDataCoverageError as exc:
            errors.setdefault(trader, []).append(f"local_market_data_preflight_failed:{exc}")
            continue
        except Exception as exc:
            errors.setdefault(trader, []).append(f"local_market_data_preflight_error:{exc}")
            continue

        if len(syms) < 5:
            errors.setdefault(trader, []).append("too_few_symbols_after_preflight")
            continue

        # Record the final filtered universe used for evaluation (facts-only).
        universe_used_by_trader[trader] = list(syms)

        # Deterministic seed per trader type.
        g = StrategyGenerator(
            search_space=search_space,
            symbols=syms,
            seed=int(seed_int) + (trader_types.index(trader) * 1000),
        )

        best: dict[str, Any] | None = None
        best_fitness = float("-inf")
        eval_ok = 0
        eval_fail = 0

        for i in range(pop):
            try:
                sid = f"{run_id}:{trader}:p{i+1}"
                strat = g.generate(sid)
                ev = evaluator.evaluate(strat, start_date, end, {})
                fit = 0.0
                try:
                    tf = ev.get("trader_fitness") if isinstance(ev, dict) else None
                    fit = float(tf.get(trader, 0.0)) if isinstance(tf, dict) else 0.0
                except Exception:
                    fit = 0.0
                if fit > best_fitness:
                    best_fitness = float(fit)
                    best = {"strategy": strat, "evaluation": ev, "fitness": float(fit)}
                eval_ok += 1
            except Exception as e:
                eval_fail += 1
                errors.setdefault(trader, []).append(str(e))

        if best is None:
            errors.setdefault(trader, []).append("no_successful_evaluations")
            continue

        strat = best["strategy"]
        ev = best["evaluation"] if isinstance(best.get("evaluation"), dict) else {}
        gp = ev.get("general_performance") if isinstance(ev.get("general_performance"), dict) else {}
        champions[trader] = {
            "strategy_id": getattr(strat, "strategy_id", None) or getattr(strat, "id", None) or "",
            "parameters_summary": getattr(strat, "parameters", None),
            "overall_fitness": float(best_fitness),
            "metrics_summary": dict(gp),
            "novelty_score": float(ev.get("novelty_score", 0.0) or 0.0),
            "universe_size": int(len(syms)),
            "evaluation_window": {"start_date": str(start_date), "end_date": str(end)},
            "evaluation_counts": {"ok": int(eval_ok), "failed": int(eval_fail)},
        }

    status = "success" if champions else "failed"
    payload: dict[str, Any] = {
        "status": status,
        "generated_at": generated_at,
        "run_id": run_id,
        "start_date": str(start_date),
        "end_date": str(end),
        "champions_by_trader_type": champions,
        # Downstream shadow lane (preview plan/offline compare) must use the same universe that
        # passed preflight/tradability filters; otherwise it will frequently fail with "behind"
        # due to stale bars in the raw candidate list.
        "universe_by_trader_type": {
            t: list(universe_used_by_trader.get(t) or list(cand_by_trader.get(t, []) or [])[:max_syms])
            for t in trader_types
        },
        "universe_raw_by_trader_type": {k: v[:max_syms] for k, v in cand_by_trader.items()},
        "metadata": {
            "population_size": int(pop),
            "max_symbols_per_trader": int(max_syms),
            "seed": int(seed_int),
            "source_candidate_symbols": str(cand_path).replace("\\", "/") if cand_path.exists() else None,
        },
        "errors": {k: v[:3] for k, v in errors.items()} if errors else {},
        "is_stub": False,
    }

    out_last = Path(str(output_last_path))
    out_hist_dir = Path(str(output_history_dir))
    out_hist_dir.mkdir(parents=True, exist_ok=True)
    out_hist = out_hist_dir / f"{run_id}.json"

    tmp = out_last.with_suffix(out_last.suffix + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out_last)
    out_hist.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    return payload


__all__ = ["refresh_autogen_champions_ssot"]

"""
Preflight data readiness helpers for backtest engines.

This module exists to provide the import surface expected by:
  backtest.engine.real_daily_backtest.RealDailyBacktestEngine

It performs minimal, explicit validation and raises DataReadinessError on missing
requirements. It must be deterministic and must not silently downgrade.

CN Header:
文件路径: zservices/preflight/data_readiness_service.py
文件名: data_readiness_service.py
主要功能/职责: 为回测/对照引擎提供数据就绪性检查(交易日历/行情数据/Universe 对齐), 缺失则 fail-fast.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd

from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.trading.calendar_service import get_calendar_service


@dataclass(frozen=True)
class DataReadinessIssue:
    code: str
    message: str
    details: dict[str, object]


class DataReadinessError(RuntimeError):
    def __init__(self, issue: DataReadinessIssue) -> None:
        super().__init__(f"{issue.code}: {issue.message}")
        self.issue = issue


def ensure_universe_ready(universe: list[str] | tuple[str, ...]) -> list[str]:
    if not isinstance(universe, (list, tuple)) or not universe:
        raise DataReadinessError(
            DataReadinessIssue(
                code="universe_empty",
                message="Universe must be a non-empty list/tuple of symbols.",
                details={"universe": universe},
            )
        )
    out: list[str] = []
    seen: set[str] = set()
    for s in universe:
        sym = str(s or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    if not out:
        raise DataReadinessError(
            DataReadinessIssue(
                code="universe_empty_after_clean",
                message="Universe became empty after cleaning.",
                details={"universe": universe},
            )
        )
    return out


def ensure_trading_calendar_ready(*, start_date: str, end_date: str, context: Mapping[str, object]) -> list[str]:
    cal = get_calendar_service()
    days = cal.get_trading_dates(start_date=start_date, end_date=end_date)
    if not days:
        raise DataReadinessError(
            DataReadinessIssue(
                code="trading_calendar_empty",
                message="Trading calendar returned empty range.",
                details={"start_date": start_date, "end_date": end_date, "context": context},
            )
        )
    return [str(d) for d in days]


def ensure_market_data_ready_for_range(
    *,
    universe: list[str],
    start_date: str,
    end_date: str,
    require_calendar_alignment: bool,
    min_bars: int,
    context: Mapping[str, object],
) -> dict[str, pd.DataFrame]:
    syms = ensure_universe_ready(universe)
    mgr = get_local_unified_data_manager()

    data_by_symbol: dict[str, pd.DataFrame] = {}
    for sym in syms:
        df = mgr.get_stock_data(symbol=sym, start_date=start_date, end_date=end_date)
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            raise DataReadinessError(
                DataReadinessIssue(
                    code="market_data_missing",
                    message="Market data is missing for symbol.",
                    details={"symbol": sym, "start_date": start_date, "end_date": end_date, "context": context},
                )
            )
        data_by_symbol[sym] = df

    if require_calendar_alignment:
        cal_days = ensure_trading_calendar_ready(start_date=start_date, end_date=end_date, context=context)
        cal_set = set(cal_days)

        for sym, df in data_by_symbol.items():
            # Normalize index to date strings
            d = df.copy()
            if "date" in d.columns:
                d["date"] = pd.to_datetime(d["date"], errors="coerce")
                d = d.dropna(subset=["date"]).set_index("date")
            elif "trade_date" in d.columns:
                d["trade_date"] = pd.to_datetime(d["trade_date"], errors="coerce")
                d = d.dropna(subset=["trade_date"]).set_index("trade_date")
            elif not isinstance(d.index, pd.DatetimeIndex):
                raise DataReadinessError(
                    DataReadinessIssue(
                        code="market_data_missing_date_index",
                        message="Market data missing date index/column.",
                        details={"symbol": sym, "context": context},
                    )
                )
            try:
                normalized_index = pd.DatetimeIndex(pd.to_datetime(d.index, errors="coerce")).normalize()
                d.index = normalized_index
                valid_index_mask = [not bool(pd.isna(value)) for value in normalized_index]
                d = d.loc[valid_index_mask]
            except (TypeError, ValueError):
                pass

            available = {x.strftime("%Y-%m-%d") for x in d.index.to_list()}
            missing = sorted([x for x in cal_set if x not in available])
            if missing:
                raise DataReadinessError(
                    DataReadinessIssue(
                        code="market_data_missing_trading_days",
                        message="Market data does not cover all trading days in calendar range.",
                        details={
                            "symbol": sym,
                            "missing_count": int(len(missing)),
                            "missing_sample": missing[:5],
                            "context": context,
                        },
                    )
                )

            if len(d) < int(min_bars):
                raise DataReadinessError(
                    DataReadinessIssue(
                        code="market_data_insufficient_bars",
                        message="Market data has insufficient bars for evaluation.",
                        details={"symbol": sym, "bars": int(len(d)), "min_bars": int(min_bars), "context": context},
                    )
                )

    return data_by_symbol


__all__ = [
    "DataReadinessIssue",
    "DataReadinessError",
    "ensure_trading_calendar_ready",
    "ensure_market_data_ready_for_range",
    "ensure_universe_ready",
]

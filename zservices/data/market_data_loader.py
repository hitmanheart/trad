"""行情快照加载（SSOT）。

调度器/选股等上层逻辑需要一个“按 symbol 聚合的一行快照”，用于过滤与打分。

注意：
- 这里做的是“快照”而不是全量历史行情；
- 真实数据源由调用方传入的 data_manager 决定（通常为 UnifiedDataManager）。
"""

from __future__ import annotations

import datetime as _dt
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Sequence

import pandas as pd


def _parse_date(value: str) -> _dt.date:
    return _dt.datetime.strptime(value, "%Y-%m-%d").date()


def _safe_last_row(df: pd.DataFrame) -> pd.Series | None:
    if df is None or df.empty:
        return None
    if "date" in df.columns:
        try:
            return df.sort_values("date").iloc[-1]
        except Exception:
            return df.iloc[-1]
    return df.iloc[-1]


def load_equity_market_snapshot(
    *,
    as_of_date: str,
    universe: Sequence[str],
    data_manager: Any,
    lookback_days: int = 60,
    max_workers: int = 8,
) -> pd.DataFrame:
    """加载股票快照（每个 symbol 一行）。"""

    symbols = [str(s).strip() for s in universe if str(s).strip()]
    if not symbols:
        return pd.DataFrame()

    end = _parse_date(as_of_date)
    start = end - _dt.timedelta(days=max(1, int(lookback_days)))
    start_s = start.strftime("%Y-%m-%d")
    end_s = end.strftime("%Y-%m-%d")

    def load_one(sym: str) -> dict[str, Any] | None:
        df = None
        if hasattr(data_manager, "load_stock_data"):
            df = data_manager.load_stock_data(sym, start_date=start_s, end_date=end_s)
        elif hasattr(data_manager, "get_data"):
            df = data_manager.get_data(sym, start_date=start_s, end_date=end_s)
        if df is None:
            return None
        row = _safe_last_row(df)
        if row is None:
            return None
        payload: dict[str, Any] = {"symbol": sym}
        for k, v in row.items():
            payload[str(k)] = v
        return payload

    rows: list[dict[str, Any]] = []
    if max_workers <= 1:
        for sym in symbols:
            item = load_one(sym)
            if item:
                rows.append(item)
    else:
        with ThreadPoolExecutor(max_workers=int(max_workers)) as ex:
            futs = {ex.submit(load_one, sym): sym for sym in symbols}
            for fut in as_completed(futs):
                item = fut.result()
                if item:
                    rows.append(item)

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    if "symbol" in df.columns:
        df = df.set_index("symbol", drop=True)
    return df


__all__ = ["load_equity_market_snapshot"]

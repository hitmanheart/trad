"""
文件路径：share/utils/tradability_checks.py
文件名：tradability_checks.py
文件职责：
- 提供"基于本地快照"的可交易性检查（facts-only）；
- 供选股过滤/离线评估/计划生成复用，避免各处散落实现导致口径漂移。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, SupportsFloat, SupportsIndex

import pandas as pd

from share.contracts.tradability_contracts import TradabilityCheck

_EPS = 1e-8
JsonDict = dict[str, object]
MarketSnapshotInput = pd.DataFrame | Mapping[str, object]


def _safe_float(v: object) -> float | None:
    if not isinstance(v, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if x == x else None


def _check_tradability_from_row(
    *,
    symbol: str,
    as_of_date: str,
    row: object,
    columns: set[str],
    suspended: set[str] | None,
    stk_limit: dict[str, dict[str, float]] | None,
    side: Literal["buy", "sell"],
    price_field: str,
    require_bar_date_match: bool,
) -> TradabilityCheck:
    """Apply the canonical facts-only rule to one already-resolved market row."""
    sym = str(symbol).strip()
    dt = str(as_of_date).strip()
    reasons: list[str] = []
    details: JsonDict = {"side": str(side), "price_field": str(price_field)}
    row_get = getattr(row, "get", None)
    if not callable(row_get):
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=["missing_bar_as_of"])

    # 1) bar_date alignment (avoid stale facts)
    if require_bar_date_match and "bar_date" in columns:
        try:
            bd = row_get("bar_date")
            bd_s = str(bd or "").strip()
            if bd_s and bd_s != dt:
                reasons.append("stale_bar_date")
                return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=reasons, details=details)
        except (TypeError, ValueError, AttributeError):
            # Defensive: a failed bar-date read must not mass-exclude symbols.
            pass

    # 2) suspension (snapshot first; volume<=0 is the conservative fallback)
    if suspended is not None and sym in set(str(s) for s in suspended):
        reasons.append("suspended_snapshot")
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=reasons, details=details)

    vol = _safe_float(row_get("volume", 0.0))
    if vol is not None and vol <= 0.0:
        reasons.append("non_positive_volume")
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=reasons, details=details)

    # 3) valid price
    px_col = price_field if price_field in columns else ("close" if "close" in columns else price_field)
    px = _safe_float(row_get(px_col, 0.0))
    details["price_col_used"] = str(px_col)
    if px is None or px <= 0.0:
        reasons.append("non_positive_price")
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=reasons, details=details)

    # 4) price limits
    if stk_limit is not None:
        lim = stk_limit.get(sym)
        if isinstance(lim, dict):
            up = _safe_float(lim.get("up_limit"))
            dn = _safe_float(lim.get("down_limit"))
            if up is not None and side == "buy" and px >= up - _EPS:
                reasons.append("limit_up_block_buy")
            if dn is not None and side == "sell" and px <= dn + _EPS:
                reasons.append("limit_down_block_sell")
            if reasons:
                details["up_limit"] = up
                details["down_limit"] = dn
                details["price"] = px
                return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=reasons, details=details)

    return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=True, reasons=reasons, details=details)


def check_tradability_from_snapshot(
    *,
    symbol: str,
    as_of_date: str,
    market_snapshot: MarketSnapshotInput,
    suspended: set[str] | None = None,
    stk_limit: dict[str, dict[str, float]] | None = None,
    side: Literal["buy", "sell"] = "buy",
    price_field: str = "open",
    require_bar_date_match: bool = True,
) -> TradabilityCheck:
    """基于本地 market_snapshot +（可选）停牌/涨跌停快照的可交易性检查。

    约束：
    - facts-only：不下载、不模拟；
    - 只做"最小、保守"的可交易性约束：缺 bar、停牌、价格<=0、涨停不可买、跌停不可卖。
    """
    sym = str(symbol).strip()
    dt = str(as_of_date).strip()
    if not sym:
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=["empty_symbol"])

    if isinstance(market_snapshot, Mapping):
        snapshot_symbol = str(market_snapshot.get("symbol") or "").strip()
        if snapshot_symbol != sym:
            return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=["missing_bar_as_of"])
        return _check_tradability_from_row(
            symbol=sym,
            as_of_date=dt,
            row=market_snapshot,
            columns={str(column) for column in market_snapshot},
            suspended=suspended,
            stk_limit=stk_limit,
            side=side,
            price_field=price_field,
            require_bar_date_match=require_bar_date_match,
        )

    if not isinstance(market_snapshot, pd.DataFrame) or market_snapshot.empty:
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=True, reasons=["snapshot_empty_skipped"])

    columns = set(str(c) for c in market_snapshot.columns)
    if sym not in market_snapshot.index:
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=["missing_bar_as_of"])

    try:
        row = market_snapshot.loc[sym]
    except (KeyError, TypeError, ValueError, AttributeError):
        return TradabilityCheck(symbol=sym, as_of_date=dt, is_tradable=False, reasons=["row_access_error"])
    return _check_tradability_from_row(
        symbol=sym,
        as_of_date=dt,
        row=row,
        columns=columns,
        suspended=suspended,
        stk_limit=stk_limit,
        side=side,
        price_field=price_field,
        require_bar_date_match=require_bar_date_match,
    )


__all__ = ["check_tradability_from_snapshot"]

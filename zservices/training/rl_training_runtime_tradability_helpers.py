"""
文件路径：zservices/training/rl_training_runtime_tradability_helpers.py
文件名：rl_training_runtime_tradability_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 tradability snapshot / market snapshot / tradability check 逻辑。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

JsonDict = dict[str, object]


def build_tradability_market_snapshot(
    *,
    symbol: str,
    current_step: int,
    for_trade: bool,
    window_size: int,
    get_or_create_symbol_env_fn: Any,
    get_step_date_fn: Any,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> pd.DataFrame:
    sym = str(symbol)
    env = get_or_create_symbol_env_fn(sym)
    data = getattr(env, "data", None)
    if data is None or len(getattr(data, "index", [])) <= 0:
        return pd.DataFrame()
    offset = int(window_size) if bool(for_trade) else int(window_size) - 1
    idx = max(0, min(int(current_step) + int(offset), int(len(data.index)) - 1))
    bar_date = get_step_date_fn(env=env, current_step=int(current_step), for_trade=bool(for_trade))
    try:
        open_values = getattr(env, "_seat_cached_open_values", None)
        high_values = getattr(env, "_seat_cached_high_values", None)
        low_values = getattr(env, "_seat_cached_low_values", None)
        close_values = getattr(env, "_seat_cached_close_values", None)
        volume_values = getattr(env, "_seat_cached_volume_values", None)
        if (
            isinstance(open_values, np.ndarray)
            and isinstance(high_values, np.ndarray)
            and isinstance(low_values, np.ndarray)
            and isinstance(close_values, np.ndarray)
            and isinstance(volume_values, np.ndarray)
            and int(idx) < int(len(close_values))
        ):
            payload = {
                "symbol": sym,
                "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
                "open": float(open_values[int(idx)] or 0.0),
                "high": float(high_values[int(idx)] or 0.0),
                "low": float(low_values[int(idx)] or 0.0),
                "close": float(close_values[int(idx)] or 0.0),
                "volume": float(volume_values[int(idx)] or 0.0),
            }
            return pd.DataFrame([payload]).set_index("symbol")
    except diagnostic_exceptions:
        pass
    try:
        row = data.iloc[idx]
    except diagnostic_exceptions:
        return pd.DataFrame()
    payload = {
        "symbol": sym,
        "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
        "open": float(row.get("open", 0.0) or 0.0),
        "high": float(row.get("high", 0.0) or 0.0),
        "low": float(row.get("low", 0.0) or 0.0),
        "close": float(row.get("close", 0.0) or 0.0),
        "volume": float(row.get("volume", 0.0) or 0.0),
    }
    return pd.DataFrame([payload]).set_index("symbol")


def get_tradability_snapshot_bundle(
    *,
    current_date: pd.Timestamp | None,
    tradability_snapshot_cache: dict[str, JsonDict],
    load_suspend_snapshot_fn: Any,
    load_stk_limit_snapshot_fn: Any,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    dt = pd.Timestamp(current_date).strftime("%Y%m%d") if current_date is not None else ""
    if not dt:
        return {"as_of_date": "", "suspended": None, "stk_limit": None}
    cached = tradability_snapshot_cache.get(dt)
    if cached is not None:
        return dict(cached)
    suspended: set[str] | None = None
    stk_limit: dict[str, dict[str, float]] | None = None
    try:
        suspended = load_suspend_snapshot_fn(dt)
    except diagnostic_exceptions:
        suspended = None
    try:
        stk_limit = load_stk_limit_snapshot_fn(dt)
    except diagnostic_exceptions:
        stk_limit = None
    payload = {"as_of_date": str(dt), "suspended": suspended, "stk_limit": stk_limit}
    tradability_snapshot_cache[dt] = dict(payload)
    return dict(payload)


def check_symbol_tradability(
    *,
    symbol: str,
    side: str,
    current_step: int,
    current_date: pd.Timestamp | None,
    for_trade: bool,
    build_tradability_market_snapshot_fn: Any,
    get_tradability_snapshot_bundle_fn: Any,
    check_tradability_from_snapshot_fn: Any,
) -> JsonDict:
    snapshot = build_tradability_market_snapshot_fn(
        symbol=str(symbol),
        current_step=int(current_step),
        for_trade=bool(for_trade),
    )
    tradability_bundle = get_tradability_snapshot_bundle_fn(current_date=current_date)
    dt = str(tradability_bundle.get("as_of_date") or "")
    result = check_tradability_from_snapshot_fn(
        symbol=str(symbol),
        as_of_date=str(dt),
        market_snapshot=snapshot,
        suspended=tradability_bundle.get("suspended"),
        stk_limit=tradability_bundle.get("stk_limit"),
        side=str(side),
        price_field="close",
        require_bar_date_match=True,
    )
    return {
        "is_tradable": bool(getattr(result, "is_tradable", True)),
        "reasons": list(getattr(result, "reasons", []) or []),
        "details": dict(getattr(result, "details", {}) or {}),
    }

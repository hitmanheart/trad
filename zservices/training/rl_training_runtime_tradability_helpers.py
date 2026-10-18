"""
文件路径：zservices/training/rl_training_runtime_tradability_helpers.py
文件名：rl_training_runtime_tradability_helpers.py
文件职责：承接 rl_training_runtime 中 SeatPortfolioEnv 的 tradability snapshot / market snapshot / tradability check 逻辑。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from typing import Protocol, TypedDict

import numpy as np
import pandas as pd

JsonDict = dict[str, object]


class FrozenTrainingTradabilitySnapshot(TypedDict):
    as_of_date: str
    suspended: list[str]
    stk_limit: dict[str, dict[str, float]]


def build_frozen_training_tradability_cache(
    snapshots: Mapping[str, FrozenTrainingTradabilitySnapshot],
) -> dict[str, JsonDict]:
    cache: dict[str, JsonDict] = {}
    for day, row in snapshots.items():
        if (not isinstance(day, str) or len(day) != 8 or not day.isdigit()
                or pd.isna(pd.to_datetime(day, format="%Y%m%d", errors="coerce"))
                or not isinstance(row, Mapping) or row.get("as_of_date") != day):
            raise ValueError("training_tradability_snapshot_date_invalid")
        suspended, limits = row.get("suspended"), row.get("stk_limit")
        if (not isinstance(suspended, list) or any(not isinstance(sym, str) or not sym for sym in suspended)
                or not isinstance(limits, Mapping)):
            raise ValueError("training_tradability_snapshot_content_invalid")
        for symbol, prices in limits.items():
            if not isinstance(symbol, str) or not symbol or not isinstance(prices, Mapping):
                raise ValueError("training_tradability_snapshot_limits_invalid")
            if set(prices) != {"up_limit", "down_limit"} or any(
                isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value)
                for value in prices.values()
            ):
                raise ValueError("training_tradability_snapshot_limits_invalid")
        cache[day] = {"as_of_date": day, "suspended": set(suspended), "stk_limit": deepcopy(dict(limits))}
    return cache


def build_training_tradability_snapshots(
    *, symbol_maps: Sequence[Mapping[str, pd.DataFrame]],
) -> dict[str, FrozenTrainingTradabilitySnapshot]:
    from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

    symbols_by_date: dict[str, set[str]] = {}
    for symbol_map in symbol_maps:
        for symbol, frame in symbol_map.items():
            for raw_date in frame["date"] if "date" in frame else frame.index:
                timestamp = pd.Timestamp(raw_date)
                if pd.isna(timestamp):
                    raise ValueError("training_tradability_frame_date_invalid")
                symbols_by_date.setdefault(timestamp.strftime("%Y%m%d"), set()).add(symbol)
    snapshots: dict[str, FrozenTrainingTradabilitySnapshot] = {}
    for day, symbols in sorted(symbols_by_date.items()):
        suspended = load_suspend_snapshot(day)
        limits = load_stk_limit_snapshot(day)
        snapshots[day] = {
            "as_of_date": day, "suspended": sorted(set(suspended).intersection(symbols)),
            "stk_limit": {sym: dict(prices) for sym, prices in limits.items() if sym in symbols},
        }
    return snapshots


def build_training_tradability_identity(
    snapshots: Mapping[str, FrozenTrainingTradabilitySnapshot],
) -> JsonDict:
    build_frozen_training_tradability_cache(snapshots)
    canonical = {
        day: {**row, "suspended": sorted(set(row["suspended"]))}
        for day, row in sorted(snapshots.items())
    }
    encoded = json.dumps(canonical, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    dates = sorted(snapshots)
    return {"contract_version": "training_tradability_snapshots_v1", "sha256": hashlib.sha256(encoded.encode()).hexdigest(),
            "date_count": len(dates), "date_start": dates[0] if dates else "", "date_end": dates[-1] if dates else ""}


def validate_training_tradability_identity(identity: object) -> JsonDict:
    if not isinstance(identity, Mapping):
        raise ValueError("training_tradability_identity_missing_or_invalid")
    digest, count = identity.get("sha256"), identity.get("date_count")
    if (identity.get("contract_version") != "training_tradability_snapshots_v1"
            or not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)
            or isinstance(count, bool) or not isinstance(count, int) or count <= 0):
        raise ValueError("training_tradability_identity_missing_or_invalid")
    dates = [identity.get(key) for key in ("date_start", "date_end")]
    if any(not isinstance(day, str) or len(day) != 8 or not day.isdigit()
           or pd.isna(pd.to_datetime(day, format="%Y%m%d", errors="coerce")) for day in dates):
        raise ValueError("training_tradability_identity_dates_invalid")
    start, end = str(dates[0]), str(dates[1])
    if start > end or count > (pd.Timestamp(end) - pd.Timestamp(start)).days + 1:
        raise ValueError("training_tradability_identity_dates_invalid")
    return dict(identity)


class _SymbolEnvLike(Protocol):
    data: pd.DataFrame
    _seat_cached_open_values: object
    _seat_cached_high_values: object
    _seat_cached_low_values: object
    _seat_cached_close_values: object
    _seat_cached_volume_values: object


SymbolEnvGetter = Callable[[str], _SymbolEnvLike]
StepDateGetter = Callable[..., pd.Timestamp | None]
SuspendSnapshotLoader = Callable[[str], set[str] | None]
StkLimitSnapshotLoader = Callable[[str], dict[str, dict[str, float]] | None]
MarketSnapshotBuilder = Callable[..., pd.DataFrame | Mapping[str, object]]
TradabilityBundleGetter = Callable[..., Mapping[str, object]]
TradabilitySnapshotChecker = Callable[..., object]


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _market_fact_float(value: object) -> float:
    if isinstance(value, (int, float, np.integer, np.floating)):
        return float(value)
    return 0.0


def _build_tradability_market_facts(
    *,
    symbol: str,
    current_step: int,
    for_trade: bool,
    window_size: int,
    get_or_create_symbol_env_fn: SymbolEnvGetter,
    get_step_date_fn: StepDateGetter,
    diagnostic_exceptions: tuple[type[BaseException], ...],
 ) -> JsonDict:
    sym = str(symbol)
    env = get_or_create_symbol_env_fn(sym)
    data = getattr(env, "data", None)
    if data is None or len(getattr(data, "index", [])) <= 0:
        return {}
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
            return {
                "symbol": sym,
                "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
                "open": float(open_values[int(idx)] or 0.0),
                "high": float(high_values[int(idx)] or 0.0),
                "low": float(low_values[int(idx)] or 0.0),
                "close": float(close_values[int(idx)] or 0.0),
                "volume": float(volume_values[int(idx)] or 0.0),
            }
    except diagnostic_exceptions:
        pass
    try:
        row = data.iloc[idx]
    except diagnostic_exceptions:
        return {}
    return {
        "symbol": sym,
        "bar_date": pd.Timestamp(bar_date).strftime("%Y%m%d") if bar_date is not None else "",
        "open": float(row.get("open", 0.0) or 0.0),
        "high": float(row.get("high", 0.0) or 0.0),
        "low": float(row.get("low", 0.0) or 0.0),
        "close": float(row.get("close", 0.0) or 0.0),
        "volume": float(row.get("volume", 0.0) or 0.0),
    }


def build_tradability_market_facts(
    *,
    symbol: str,
    current_step: int,
    for_trade: bool,
    window_size: int,
    get_or_create_symbol_env_fn: SymbolEnvGetter,
    get_step_date_fn: StepDateGetter,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    """Build one canonical tradability fact row without a pandas allocation."""
    return _build_tradability_market_facts(
        symbol=symbol,
        current_step=current_step,
        for_trade=for_trade,
        window_size=window_size,
        get_or_create_symbol_env_fn=get_or_create_symbol_env_fn,
        get_step_date_fn=get_step_date_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )


def build_tradability_market_snapshot(
    *,
    symbol: str,
    current_step: int,
    for_trade: bool,
    window_size: int,
    get_or_create_symbol_env_fn: SymbolEnvGetter,
    get_step_date_fn: StepDateGetter,
    diagnostic_exceptions: tuple[type[BaseException], ...],
    market_snapshot_cache: dict[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Build the legacy single-row DataFrame view from the canonical fact row."""
    sym = str(symbol)
    payload = build_tradability_market_facts(
        symbol=sym,
        current_step=current_step,
        for_trade=for_trade,
        window_size=window_size,
        get_or_create_symbol_env_fn=get_or_create_symbol_env_fn,
        get_step_date_fn=get_step_date_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    if not payload:
        return pd.DataFrame()
    columns = ("bar_date", "open", "high", "low", "close", "volume")
    if market_snapshot_cache is not None:
        cached = market_snapshot_cache.get(sym)
        if cached is None:
            cached = pd.DataFrame(
                {column: [0.0 if column != "bar_date" else ""] for column in columns},
                index=pd.Index([sym], name="symbol"),
            )
            market_snapshot_cache[sym] = cached
        cached.at[sym, "bar_date"] = str(payload.get("bar_date") or "")
        for column in columns[1:]:
            cached.at[sym, column] = _market_fact_float(payload.get(column))
        return cached
    return pd.DataFrame([{column: payload.get(column, "" if column == "bar_date" else 0.0) for column in columns}], index=pd.Index([sym], name="symbol"))


def get_tradability_snapshot_bundle(
    *,
    current_date: pd.Timestamp | None,
    tradability_snapshot_cache: dict[str, JsonDict],
    load_suspend_snapshot_fn: SuspendSnapshotLoader,
    load_stk_limit_snapshot_fn: StkLimitSnapshotLoader,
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
    build_tradability_market_snapshot_fn: MarketSnapshotBuilder,
    get_tradability_snapshot_bundle_fn: TradabilityBundleGetter,
    check_tradability_from_snapshot_fn: TradabilitySnapshotChecker,
) -> JsonDict:
    snapshot = build_tradability_market_snapshot_fn(
        symbol=str(symbol),
        current_step=int(current_step),
        for_trade=bool(for_trade),
    )
    tradability_bundle = _dict_or_empty(get_tradability_snapshot_bundle_fn(current_date=current_date))
    dt = str(tradability_bundle.get("as_of_date") or "")
    result = check_tradability_from_snapshot_fn(
        symbol=str(symbol),
        as_of_date=str(dt),
        market_snapshot=snapshot,
        suspended=tradability_bundle.get("suspended"),
        stk_limit=tradability_bundle.get("stk_limit"),
        side=str(side),
        price_field="open" if bool(for_trade) else "close",
        require_bar_date_match=True,
    )
    return {
        "is_tradable": bool(getattr(result, "is_tradable", True)),
        "reasons": list(getattr(result, "reasons", []) or []),
        "details": _dict_or_empty(getattr(result, "details", {}) or {}),
    }

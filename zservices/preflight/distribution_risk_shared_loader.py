"""
文件路径：zservices/preflight/distribution_risk_shared_loader.py
文件名：distribution_risk_shared_loader.py
文件职责：
- 为 `fix-yj-1` 出货风险四轨提供共享只读 latest/history 读取 helper；
- 统一 `distribution_risk_daily_snapshot / distribution_risk_fact` 的按日回放读法；
- 提供最小交易日解析与 JSON latest/history 写入 helper，避免四轨各写一套。
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from share.utils.stock_selection_supervised_features import build_open_to_open_return_label

_STOCK_DAILY_AVAILABLE_DAYS_CACHE: dict[tuple[str, int, int], list[str]] = {}
_STOCK_DAILY_DAY_FRAME_CACHE: dict[tuple[str, int, int], pd.DataFrame] = {}
_STOCK_DAILY_SYMBOL_DAY_FRAME_CACHE: dict[tuple[str, int, int, str], pd.DataFrame] = {}
_STOCK_DAILY_FUTURE_RETURN_CACHE: dict[tuple[object, ...], float | None] = {}
JsonObject = dict[str, object]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def normalize_iso_date(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.split(" ")[0].split("T")[0]


def iso_to_compact(date_iso: str) -> str:
    return normalize_iso_date(date_iso).replace("-", "")[:8]


def compact_to_iso(date_compact: str) -> str:
    raw = str(date_compact or "").replace("-", "").strip()
    if len(raw) != 8 or not raw.isdigit():
        return ""
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"


def try_read_json(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _path_cache_signature(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path).replace("\\", "/"), int(stat.st_mtime_ns), int(stat.st_size))


def safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def resolve_runtime_latest_or_history_payload(
    *,
    input_root: Path,
    stem: str,
    as_of_date: str | None,
) -> tuple[JsonObject | None, str | None]:
    last_path = input_root / f"{stem}_last.json"
    hist_dir = input_root / f"{stem}_history"
    target_date = normalize_iso_date(as_of_date)

    def matches_date(payload: JsonObject) -> bool:
        if not target_date:
            return True
        source_day = normalize_iso_date(payload.get("source_trade_date"))
        return normalize_iso_date(payload.get("as_of_date")) == target_date and source_day in ("", target_date)

    if target_date and hist_dir.exists():
        candidates = sorted(hist_dir.glob(f"{target_date}_*.json"))
        for candidate in reversed(candidates):
            payload = try_read_json(candidate)
            if payload is not None and matches_date(payload):
                return payload, candidate.as_posix()
    payload = try_read_json(last_path)
    if payload is not None and matches_date(payload):
        return payload, last_path.as_posix()
    return None, None


def read_open_days(calendar_path: Path) -> list[str]:
    if not calendar_path.exists():
        return []
    out: list[str] = []
    try:
        with calendar_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                raw_day = str(row.get("cal_date") or row.get("trade_date") or "").strip().replace("-", "")
                raw_open = str(row.get("is_open") or "").strip()
                if len(raw_day) == 8 and raw_day.isdigit() and raw_open == "1":
                    out.append(raw_day)
    except (OSError, csv.Error, TypeError, ValueError):
        return []
    return sorted(set(out))


def resolve_previous_open_day(*, calendar_path: Path, as_of_date: str) -> str:
    target = iso_to_compact(as_of_date)
    if not target:
        return ""
    open_days = read_open_days(calendar_path)
    prev = [day for day in open_days if day < target]
    return compact_to_iso(prev[-1]) if prev else ""


def resolve_stock_daily_dir(repo_root: Path) -> Path:
    return repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"


def list_cached_stock_daily_trade_days(repo_root: Path) -> list[str]:
    daily_dir = resolve_stock_daily_dir(repo_root)
    signature = _path_cache_signature(daily_dir)
    if signature is None:
        return []
    cache_key = signature
    cached = _STOCK_DAILY_AVAILABLE_DAYS_CACHE.get(cache_key)
    if cached is not None:
        return list(cached)
    out = sorted(
        [
            path.name[:8]
            for path in daily_dir.glob("*_stock_daily.csv")
            if len(path.name) >= 8 and path.name[:8].isdigit()
        ]
    )
    _STOCK_DAILY_AVAILABLE_DAYS_CACHE[cache_key] = list(out)
    return list(out)


def load_cached_stock_daily_day_frame(repo_root: Path, day_compact: str) -> pd.DataFrame:
    day = str(day_compact or "").strip()
    if len(day) != 8 or not day.isdigit():
        return pd.DataFrame()
    path = resolve_stock_daily_dir(repo_root) / f"{day}_stock_daily.csv"
    signature = _path_cache_signature(path)
    if signature is None:
        return pd.DataFrame()
    cache_key = signature
    cached = _STOCK_DAILY_DAY_FRAME_CACHE.get(cache_key)
    if cached is not None:
        return cached.copy(deep=False)
    try:
        frame = pd.read_csv(
            path,
            usecols=["trade_date", "symbol", "open", "high", "low", "close"],
        )
    except (OSError, ValueError, pd.errors.ParserError):
        frame = pd.DataFrame()
    if not frame.empty and "symbol" in frame.columns:
        frame["symbol"] = frame["symbol"].astype(str)
    _STOCK_DAILY_DAY_FRAME_CACHE[cache_key] = frame
    return frame.copy(deep=False)


def load_cached_stock_daily_symbol_day_frame(repo_root: Path, day_compact: str, symbol: str) -> pd.DataFrame:
    day = str(day_compact or "").strip()
    symbol_text = str(symbol or "").strip()
    if len(day) != 8 or not day.isdigit() or not symbol_text:
        return pd.DataFrame()
    path = resolve_stock_daily_dir(repo_root) / f"{day}_stock_daily.csv"
    signature = _path_cache_signature(path)
    if signature is None:
        return pd.DataFrame()
    cache_key = (signature[0], signature[1], signature[2], symbol_text)
    cached = _STOCK_DAILY_SYMBOL_DAY_FRAME_CACHE.get(cache_key)
    if cached is not None:
        return cached.copy(deep=False)
    day_frame = load_cached_stock_daily_day_frame(repo_root, day)
    if day_frame.empty or "symbol" not in day_frame.columns:
        out = pd.DataFrame()
    else:
        out = day_frame[day_frame["symbol"] == symbol_text].copy()
    _STOCK_DAILY_SYMBOL_DAY_FRAME_CACHE[cache_key] = out
    return out.copy(deep=False)


def resolve_forward_trade_dates_from_available(
    *,
    repo_root: Path,
    as_of_date: str,
    required_days: int,
    available_days: list[str] | None = None,
) -> list[str]:
    target = iso_to_compact(as_of_date)
    available = list(available_days or list_cached_stock_daily_trade_days(repo_root))
    if not target or not available or target not in available:
        return []
    idx = available.index(target)
    return available[idx : idx + max(1, int(required_days))]


def calc_cached_symbol_future_return(
    *,
    repo_root: Path,
    symbol: str,
    as_of_date: str,
    horizon_days: int,
    entry_delay_days: int,
    commission: float,
    slippage: float,
    available_days: list[str] | None = None,
) -> float | None:
    symbol_text = str(symbol or "").strip()
    if not symbol_text:
        return None
    required_days = 1 + int(entry_delay_days) + int(horizon_days)
    forward_days = resolve_forward_trade_dates_from_available(
        repo_root=repo_root,
        as_of_date=as_of_date,
        required_days=required_days,
        available_days=available_days,
    )
    if not forward_days:
        return None
    day_signatures: list[tuple[str, int, int]] = []
    for day in forward_days:
        path = resolve_stock_daily_dir(repo_root) / f"{day}_stock_daily.csv"
        signature = _path_cache_signature(path)
        if signature is None:
            day_signatures.append((str(day), 0, 0))
        else:
            day_signatures.append((str(day), int(signature[1]), int(signature[2])))
    cache_key = (
        str(repo_root).replace("\\", "/"),
        symbol_text,
        normalize_iso_date(as_of_date),
        int(horizon_days),
        int(entry_delay_days),
        float(commission),
        float(slippage),
        tuple(day_signatures),
    )
    if cache_key in _STOCK_DAILY_FUTURE_RETURN_CACHE:
        return _STOCK_DAILY_FUTURE_RETURN_CACHE[cache_key]
    frames: list[pd.DataFrame] = []
    for day in forward_days:
        part = load_cached_stock_daily_symbol_day_frame(repo_root, day, symbol_text)
        if part.empty:
            continue
        frames.append(part)
    if not frames:
        _STOCK_DAILY_FUTURE_RETURN_CACHE[cache_key] = None
        return None
    ohlcv_df = pd.concat(frames, ignore_index=True)
    out = build_open_to_open_return_label(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        entry_delay_days=int(entry_delay_days),
        horizon_days=int(horizon_days),
        commission=float(commission),
        slippage=float(slippage),
    )
    _STOCK_DAILY_FUTURE_RETURN_CACHE[cache_key] = out
    return out


def clear_stock_daily_read_caches() -> None:
    _STOCK_DAILY_AVAILABLE_DAYS_CACHE.clear()
    _STOCK_DAILY_DAY_FRAME_CACHE.clear()
    _STOCK_DAILY_SYMBOL_DAY_FRAME_CACHE.clear()
    _STOCK_DAILY_FUTURE_RETURN_CACHE.clear()


__all__ = [
    "clear_stock_daily_read_caches",
    "calc_cached_symbol_future_return",
    "compact_to_iso",
    "iso_to_compact",
    "list_cached_stock_daily_trade_days",
    "load_cached_stock_daily_day_frame",
    "load_cached_stock_daily_symbol_day_frame",
    "normalize_iso_date",
    "prune_history",
    "read_open_days",
    "resolve_previous_open_day",
    "resolve_forward_trade_dates_from_available",
    "resolve_runtime_latest_or_history_payload",
    "resolve_stock_daily_dir",
    "safe_write_json",
    "try_read_json",
    "utc_now_iso",
    "utc_now_stamp",
]

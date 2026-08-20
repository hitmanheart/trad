"""文件路径：zservices/market_env/market_index_risk_facts_service.py
文件名：market_index_risk_facts_service.py
文件职责：输出多指数市场价格风险 facts-only 事实，不改变交易行为。
"""

from __future__ import annotations

import csv
import math
from pathlib import Path

import pandas as pd

from trad_data.data_validation_utils import filter_valid_index_daily_ohlcv_rows

SCHEMA_VERSION = "market_index_risk_facts_v1"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
INDEX_MINUTE_30M_DIR = Path("trad_data") / "unified" / "raw" / "index" / "minute_30m"
DEFAULT_INDEX_SYMBOLS: dict[str, str] = {
    "399006.SZ": "创业板指",
    "000300.SH": "沪深300",
    "000001.SH": "上证指数",
}
DEFAULT_INDEX_MINUTE_30M_SYMBOLS: dict[str, str] = {
    "000300.SH": "沪深300",
    "000905.SH": "中证500",
    "000852.SH": "中证1000",
    "399006.SZ": "创业板指",
}

RETURNS_DAYS = (3, 10, 20, 30, 60)
RISK_FACT_WINDOWS = (20, 60)
FORMAL_COMPAT_INDEX_SYMBOL = "399006.SZ"
FORMAL_DEFAULT_CAP = 0.30
FORMAL_SHORT_RISK_CAP = 0.20
FORMAL_EXTREME_RISK_CAP = 0.15
FORMAL_SHORT_3D_THRESHOLD = 0.0
FORMAL_SHORT_10D_THRESHOLD = -0.03
FORMAL_EXTREME_30D_THRESHOLD = -0.10
FORMAL_EXTREME_60D_THRESHOLD = -0.15

MULTI_INDEX_SHORT_10D_THRESHOLD = -0.02
MULTI_INDEX_EXTREME_30D_THRESHOLD = -0.08
MULTI_INDEX_EXTREME_60D_THRESHOLD = -0.12
MULTI_INDEX_STRONG_20D_THRESHOLD = 0.03
MULTI_INDEX_STRONG_60D_THRESHOLD = 0.05

_INDEX_DAILY_ROWS_CACHE: dict[tuple[str, str, int, int], tuple[JsonRows, JsonDict]] = {}
_INDEX_MINUTE_30M_ROWS_CACHE: dict[tuple[str, str, int, int], tuple[JsonRows, JsonDict]] = {}


def _date_key(value: object) -> str:
    return str(value or "").strip().split(" ")[0]


def _safe_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (str, int, float)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(out):
        return None
    return float(out)


def _json_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float) and math.isfinite(value):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


def _increment_json_int(payload: JsonDict, key: str) -> None:
    payload[key] = _json_int(payload.get(key)) + 1


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _float_dict_or_empty(value: object) -> dict[str, float | None]:
    return {str(key): _safe_float(item) for key, item in _dict_or_empty(value).items()}


def _nested_float(row: JsonDict, section: str, key: str) -> float | None:
    return _safe_float(_dict_or_empty(row.get(section)).get(key))


def _required_return_values(row: JsonDict) -> list[float | None]:
    returns = _dict_or_empty(row.get("returns"))
    return [_safe_float(returns.get(f"ret_{days}d")) for days in (3, 10, 20, 30, 60)]


def _cacheable_file_signature(path: Path) -> tuple[str, int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path).replace("\\", "/"), int(stat.st_mtime_ns), int(stat.st_size))


def _clone_cached_rows(
    cached: tuple[JsonRows, JsonDict],
) -> tuple[JsonRows, JsonDict]:
    rows, diag = cached
    return [dict(row) for row in rows], dict(diag)


def _clear_market_index_risk_facts_caches() -> None:
    _INDEX_DAILY_ROWS_CACHE.clear()
    _INDEX_MINUTE_30M_ROWS_CACHE.clear()


def _load_index_daily_rows(index_symbol: str, *, index_daily_dir: Path) -> tuple[JsonRows, JsonDict]:
    source_path = index_daily_dir / f"{index_symbol}_daily.csv"
    signature = _cacheable_file_signature(source_path)
    if signature is not None:
        cache_key = ("daily", signature[0], signature[1], signature[2])
        cached = _INDEX_DAILY_ROWS_CACHE.get(cache_key)
        if cached is not None:
            return _clone_cached_rows(cached)
    diag: JsonDict = {
        "source_path": str(source_path).replace("\\", "/"),
        "raw_rows": 0,
        "invalid_rows": 0,
        "invalid_close_rows": 0,
        "invalid_amount_rows": 0,
        "duplicate_date_rows": 0,
    }
    if not source_path.exists():
        diag["status"] = "missing"
        return [], diag

    try:
        raw_frame = pd.read_csv(source_path)
    except (OSError, UnicodeError, ValueError, pd.errors.EmptyDataError, pd.errors.ParserError):
        diag["status"] = "invalid"
        return [], diag
    diag["raw_rows"] = len(raw_frame)
    valid_frame = filter_valid_index_daily_ohlcv_rows(raw_frame)
    diag["invalid_rows"] = len(raw_frame) - len(valid_frame)

    by_date: dict[str, JsonDict] = {}
    for raw_row in valid_frame.to_dict(orient="records"):
        row = {str(key): value for key, value in raw_row.items()}
        date_key = _date_key(row.get("date"))
        close = _safe_float(row.get("close"))
        amount = _safe_float(row.get("amount"))
        if not date_key or close is None:
            _increment_json_int(diag, "invalid_rows")
            continue
        if close <= 1000.0:
            _increment_json_int(diag, "invalid_close_rows")
            continue
        if amount is None or amount < 0.0:
            _increment_json_int(diag, "invalid_amount_rows")
            amount = None
        if date_key in by_date:
            _increment_json_int(diag, "duplicate_date_rows")
        by_date[date_key] = {"date": date_key, "close": float(close), "amount": amount}
    rows = sorted(by_date.values(), key=lambda item: str(item.get("date") or ""))
    diag["status"] = "ready" if rows else "empty"
    diag["valid_rows"] = len(rows)
    if rows:
        diag["trade_date_min"] = str(rows[0].get("date") or "")
        diag["trade_date_max"] = str(rows[-1].get("date") or "")
    if signature is not None:
        _INDEX_DAILY_ROWS_CACHE[cache_key] = ([dict(row) for row in rows], dict(diag))
    return rows, diag


def _load_index_minute_30m_rows(
    index_symbol: str,
    *,
    index_minute_30m_dir: Path,
) -> tuple[JsonRows, JsonDict]:
    source_path = index_minute_30m_dir / f"{index_symbol}_minute_30m.csv"
    signature = _cacheable_file_signature(source_path)
    if signature is not None:
        cache_key = ("minute_30m", signature[0], signature[1], signature[2])
        cached = _INDEX_MINUTE_30M_ROWS_CACHE.get(cache_key)
        if cached is not None:
            return _clone_cached_rows(cached)
    diag: JsonDict = {
        "source_path": str(source_path).replace("\\", "/"),
        "raw_rows": 0,
        "invalid_rows": 0,
        "invalid_price_rows": 0,
        "duplicate_trade_time_rows": 0,
    }
    if not source_path.exists():
        diag["status"] = "missing"
        return [], diag

    by_trade_time: dict[str, JsonDict] = {}
    with source_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            _increment_json_int(diag, "raw_rows")
            trade_time = str(row.get("trade_time") or "").strip()
            if not trade_time:
                _increment_json_int(diag, "invalid_rows")
                continue
            close = _safe_float(row.get("close"))
            high = _safe_float(row.get("high"))
            low = _safe_float(row.get("low"))
            open_price = _safe_float(row.get("open"))
            amount = _safe_float(row.get("amount"))
            if close is None or high is None or low is None or open_price is None:
                _increment_json_int(diag, "invalid_price_rows")
                continue
            if close <= 0.0 or high <= 0.0 or low <= 0.0 or open_price <= 0.0:
                _increment_json_int(diag, "invalid_price_rows")
                continue
            if trade_time in by_trade_time:
                _increment_json_int(diag, "duplicate_trade_time_rows")
            by_trade_time[trade_time] = {
                "trade_time": trade_time,
                "date": _date_key(trade_time),
                "open": float(open_price),
                "high": float(high),
                "low": float(low),
                "close": float(close),
                "amount": amount if amount is None or amount >= 0.0 else None,
            }
    rows = sorted(by_trade_time.values(), key=lambda item: str(item.get("trade_time") or ""))
    diag["status"] = "ready" if rows else "empty"
    diag["valid_rows"] = len(rows)
    if rows:
        diag["trade_time_min"] = str(rows[0].get("trade_time") or "")
        diag["trade_time_max"] = str(rows[-1].get("trade_time") or "")
    if signature is not None:
        _INDEX_MINUTE_30M_ROWS_CACHE[cache_key] = ([dict(row) for row in rows], dict(diag))
    return rows, diag


def _rows_before_asof(rows: JsonRows, *, as_of_date: str) -> JsonRows:
    return [row for row in rows if str(row.get("date") or "") < str(as_of_date)]


def _return_before_asof(rows: JsonRows, *, as_of_date: str, days: int) -> float | None:
    before = _rows_before_asof(rows, as_of_date=str(as_of_date))
    if len(before) < int(days):
        return None
    latest_close = _safe_float(before[-1].get("close"))
    base_close = _safe_float(before[-int(days)].get("close"))
    if latest_close is None or base_close is None:
        return None
    if base_close <= 0.0:
        return None
    return float(latest_close / base_close - 1.0)


def _ma60_gap_before_asof(rows: JsonRows, *, as_of_date: str) -> float | None:
    before = [
        float(close)
        for close in (_safe_float(row.get("close")) for row in _rows_before_asof(rows, as_of_date=str(as_of_date)))
        if close is not None
    ]
    if len(before) < 60:
        return None
    latest_close = float(before[-1])
    ma60 = sum(before[-60:]) / 60.0
    if ma60 <= 0.0:
        return None
    return float(latest_close / ma60 - 1.0)


def _drawdown_before_asof(rows: JsonRows, *, as_of_date: str, days: int) -> float | None:
    closes = [
        float(close)
        for close in (_safe_float(row.get("close")) for row in _rows_before_asof(rows, as_of_date=str(as_of_date)))
        if close is not None
    ]
    if len(closes) < int(days):
        return None
    window = closes[-int(days) :]
    peak = max(window) if window else 0.0
    if peak <= 0.0:
        return None
    return float(window[-1] / peak - 1.0)


def _volatility_before_asof(rows: JsonRows, *, as_of_date: str, days: int) -> float | None:
    closes = [
        float(close)
        for close in (_safe_float(row.get("close")) for row in _rows_before_asof(rows, as_of_date=str(as_of_date)))
        if close is not None
    ]
    if len(closes) < int(days) + 1:
        return None
    window = closes[-(int(days) + 1) :]
    daily_returns = [
        float(window[idx] / window[idx - 1] - 1.0)
        for idx in range(1, len(window))
        if float(window[idx - 1]) > 0.0
    ]
    if not daily_returns:
        return None
    mean = sum(daily_returns) / float(len(daily_returns))
    variance = sum((value - mean) ** 2 for value in daily_returns) / float(len(daily_returns))
    return float(math.sqrt(max(0.0, variance)))


def _amount_percentile_before_asof(rows: JsonRows, *, as_of_date: str, days: int) -> float | None:
    amounts: list[float] = []
    for row in _rows_before_asof(rows, as_of_date=str(as_of_date)):
        amount = _safe_float(row.get("amount"))
        if amount is not None:
            amounts.append(float(amount))
    if len(amounts) < int(days):
        return None
    window = [float(value) for value in amounts[-int(days) :]]
    latest = float(window[-1])
    if latest < 0.0:
        return None
    return float(sum(1 for value in window if value <= latest) / float(len(window)))


def _latest_amount_before_asof(rows: JsonRows, *, as_of_date: str) -> float | None:
    amounts: list[float] = []
    for row in _rows_before_asof(rows, as_of_date=str(as_of_date)):
        amount = _safe_float(row.get("amount"))
        if amount is not None:
            amounts.append(float(amount))
    if not amounts:
        return None
    return float(amounts[-1])


def _avg_optional(values: list[float | None]) -> float | None:
    valid = [float(value) for value in values if value is not None]
    if len(valid) != len(values) or not valid:
        return None
    return float(sum(valid) / float(len(valid)))


def _minute_30m_latest_session_before_asof(
    rows: JsonRows,
    *,
    as_of_date: str,
) -> JsonRows:
    before = [row for row in rows if str(row.get("date") or "") < str(as_of_date)]
    if not before:
        return []
    latest_date = str(before[-1].get("date") or "")
    return [row for row in before if str(row.get("date") or "") == latest_date]


def _minute_30m_session_facts(
    rows: JsonRows,
    *,
    as_of_date: str,
) -> JsonDict:
    session = _minute_30m_latest_session_before_asof(rows, as_of_date=str(as_of_date))
    if len(session) < 2:
        return {
            "status": "skipped",
            "reason": "insufficient_index_minute_30m_session_bars",
            "bar_count": len(session),
            "session_direction_state": "unknown",
            "session_direction_confidence": 0.0,
            "session_confirmation_state": "isolated",
            "facts_only": True,
            "no_behavior_change": True,
        }

    session_open = _safe_float(session[0].get("open"))
    session_close = _safe_float(session[-1].get("close"))
    session_high = max(
        [value for value in (_safe_float(row.get("high")) for row in session) if value is not None],
        default=None,
    )
    session_low = min(
        [value for value in (_safe_float(row.get("low")) for row in session) if value is not None],
        default=None,
    )

    session_direction_state = "unknown"
    session_direction_confidence = 0.0
    if session_open is not None and session_open > 0.0 and session_close is not None and session_high is not None and session_low is not None:
        session_return = float(session_close / session_open - 1.0)
        session_range = float(session_high - session_low)
        close_location = float((session_close - session_low) / session_range) if session_range > 0.0 else None
        if close_location is not None and session_return <= -0.01 and close_location <= 0.35:
            session_direction_state = "confirmed_down"
            session_direction_confidence = 0.78
        elif close_location is not None and session_return >= 0.01 and close_location >= 0.65:
            session_direction_state = "confirmed_up"
            session_direction_confidence = 0.78
        else:
            session_direction_state = "neutral"
            session_direction_confidence = 0.42 if len(session) >= 8 else 0.35

    if session_direction_state in {"confirmed_down", "confirmed_up"} and len(session) >= 8:
        session_confirmation_state = "confirmed"
    elif len(session) >= 4:
        session_confirmation_state = "mixed"
    else:
        session_confirmation_state = "isolated"

    return {
        "status": "ready",
        "session_date": str(session[-1].get("date") or ""),
        "latest_trade_time": str(session[-1].get("trade_time") or ""),
        "bar_count": len(session),
        "session_direction_state": session_direction_state,
        "session_direction_confidence": float(session_direction_confidence),
        "session_confirmation_state": session_confirmation_state,
        "continuous_session_facts_status": "retired",
        "retired_continuous_fields": [
            "session_return_30m",
            "late_session_return_30m",
            "afternoon_return_30m",
            "intraday_max_drawdown_30m",
            "close_location_30m",
        ],
        "retirement_reason": "local_history_review_found_low_confidence_or_noisy_continuous_30m_facts",
        "allowed_future_shape": "sparse_high_confidence_binary_flags_with_coverage_and_precision_only",
        "facts_only": True,
        "no_behavior_change": True,
    }


def _build_index_minute_30m_read(
    *,
    as_of_date: str,
    index_minute_30m_dir: Path,
    index_minute_symbols: dict[str, str],
) -> JsonDict:
    index_facts: dict[str, JsonDict] = {}
    for symbol, label in index_minute_symbols.items():
        rows, diag = _load_index_minute_30m_rows(
            symbol,
            index_minute_30m_dir=index_minute_30m_dir,
        )
        facts = _minute_30m_session_facts(rows, as_of_date=str(as_of_date))
        status = str(facts.get("status") or "")
        index_facts[symbol] = {
            "symbol": str(symbol),
            "label": str(label),
            "status": "ready" if status == "ready" else "degraded",
            "source_path": diag.get("source_path"),
            "data_quality": diag,
            "session_facts": facts,
        }

    ready_count = sum(1 for row in index_facts.values() if str(row.get("status") or "") == "ready")
    status = "ready" if ready_count == len(index_minute_symbols) else "degraded"
    return {
        "status": status,
        "as_of_date": str(as_of_date),
        "source_root": str(index_minute_30m_dir).replace("\\", "/"),
        "index_symbols": dict(index_minute_symbols),
        "ready_count": int(ready_count),
        "required_count": int(len(index_minute_symbols)),
        "index_facts": index_facts,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_consumers": [],
        "formal_latest_written": False,
        "formal_history_written": False,
    }


def _formal_compat_bucket(returns: dict[str, float | None]) -> tuple[str, float, str]:
    ret_3d = returns.get("ret_3d")
    ret_10d = returns.get("ret_10d")
    ret_30d = returns.get("ret_30d")
    ret_60d = returns.get("ret_60d")
    if ret_3d is None or ret_10d is None or ret_30d is None or ret_60d is None:
        return "unknown", float(FORMAL_DEFAULT_CAP), "insufficient_market_regime_index_history"
    if (
        float(ret_30d) <= float(FORMAL_EXTREME_30D_THRESHOLD)
        or float(ret_60d) <= float(FORMAL_EXTREME_60D_THRESHOLD)
    ):
        return "extreme_risk", float(FORMAL_EXTREME_RISK_CAP), "ret30_or_ret60_extreme_weak"
    if (
        float(ret_3d) <= float(FORMAL_SHORT_3D_THRESHOLD)
        and float(ret_10d) <= float(FORMAL_SHORT_10D_THRESHOLD)
    ):
        return "short_risk", float(FORMAL_SHORT_RISK_CAP), "ret3_nonpositive_and_ret10_weak"
    return "normal", float(FORMAL_DEFAULT_CAP), "default_30pct"


def _multi_index_read(index_rows: dict[str, JsonDict]) -> JsonDict:
    ready = [row for row in index_rows.values() if str(row.get("status") or "") == "ready"]
    required = [row for row in ready if all(value is not None for value in _required_return_values(row))]
    if len(required) < len(DEFAULT_INDEX_SYMBOLS):
        return {
            "status": "degraded",
            "bucket_4_state": "unknown",
            "risk_floor_state": "unknown",
            "reason": "insufficient_multi_index_history",
            "facts_only": True,
            "no_behavior_change": True,
        }

    avg_returns: dict[str, float] = {}
    for days in RETURNS_DAYS:
        day_returns = [_nested_float(row, "returns", f"ret_{days}d") for row in required]
        valid_day_returns = [float(value) for value in day_returns if value is not None]
        if len(valid_day_returns) != len(required) or not valid_day_returns:
            return {
                "status": "degraded",
                "bucket_4_state": "unknown",
                "risk_floor_state": "unknown",
                "reason": "insufficient_multi_index_history",
                "facts_only": True,
                "no_behavior_change": True,
            }
        avg_returns[f"ret_{days}d"] = float(
            sum(valid_day_returns) / float(len(valid_day_returns))
        )
    avg_drawdowns: dict[str, float | None] = {}
    avg_volatility: dict[str, float | None] = {}
    avg_amount_percentiles: dict[str, float | None] = {}
    for days in RISK_FACT_WINDOWS:
        avg_drawdowns[f"drawdown_{days}d"] = _avg_optional(
            [_nested_float(row, "drawdowns", f"drawdown_{days}d") for row in required]
        )
        avg_volatility[f"volatility_{days}d"] = _avg_optional(
            [_nested_float(row, "volatility", f"volatility_{days}d") for row in required]
        )
        avg_amount_percentiles[f"amount_percentile_{days}d"] = _avg_optional(
            [_nested_float(row, "amount", f"amount_percentile_{days}d") for row in required]
        )
    ma60_positive_count = sum(
        1
        for row in required
        if (_safe_float(row.get("ma60_gap")) or 0.0) > 0.0
    )
    ret20_strong_count = sum(
        1
        for row in required
        if (_nested_float(row, "returns", "ret_20d") or 0.0) > MULTI_INDEX_STRONG_20D_THRESHOLD
    )
    ret60_strong_count = sum(
        1
        for row in required
        if (_nested_float(row, "returns", "ret_60d") or 0.0) > MULTI_INDEX_STRONG_60D_THRESHOLD
    )

    if (
        avg_returns["ret_30d"] <= MULTI_INDEX_EXTREME_30D_THRESHOLD
        or avg_returns["ret_60d"] <= MULTI_INDEX_EXTREME_60D_THRESHOLD
    ):
        bucket_4_state = "extreme_risk"
        reason = "multi_index_avg_ret30_or_ret60_extreme_weak"
    elif avg_returns["ret_3d"] <= 0.0 and avg_returns["ret_10d"] <= MULTI_INDEX_SHORT_10D_THRESHOLD:
        bucket_4_state = "short_risk"
        reason = "multi_index_avg_ret3_nonpositive_and_ret10_weak"
    elif ret20_strong_count >= 2 and ret60_strong_count >= 2 and ma60_positive_count >= 2:
        bucket_4_state = "strong"
        reason = "multi_index_broad_strength_readonly"
    else:
        bucket_4_state = "normal"
        reason = "multi_index_default_normal"
    cap_if_promoted = {
        "strong": float(FORMAL_DEFAULT_CAP),
        "normal": float(FORMAL_DEFAULT_CAP),
        "short_risk": float(FORMAL_SHORT_RISK_CAP),
        "extreme_risk": float(FORMAL_EXTREME_RISK_CAP),
    }.get(bucket_4_state, float(FORMAL_DEFAULT_CAP))

    return {
        "status": "ready",
        "bucket_4_state": bucket_4_state,
        "cap_if_promoted": float(cap_if_promoted),
        "cap_policy": "strong_equals_normal_30pct_no_auto_boost",
        "reason": reason,
        "avg_returns": avg_returns,
        "avg_drawdowns": avg_drawdowns,
        "avg_volatility": avg_volatility,
        "avg_amount_percentiles": avg_amount_percentiles,
        "strong_confirmations": {
            "ret20_gt_3pct_count": int(ret20_strong_count),
            "ret60_gt_5pct_count": int(ret60_strong_count),
            "ma60_positive_count": int(ma60_positive_count),
            "required_count": 2,
        },
        "facts_only": True,
        "no_behavior_change": True,
    }


def _apply_position_sizing_compat_split_only_floor(
    *,
    multi_index_read: JsonDict,
    compat: JsonDict,
) -> JsonDict:
    if str(multi_index_read.get("status") or "") != "ready":
        return dict(multi_index_read)
    compat_bucket = str(compat.get("bucket") or "unknown")
    compat_cap = _safe_float(compat.get("cap"))
    if compat_bucket == "unknown" or compat_cap is None:
        return dict(multi_index_read)

    raw_multi_index_read = dict(multi_index_read)
    raw_bucket = str(raw_multi_index_read.get("bucket_4_state") or "unknown")
    out = dict(multi_index_read)
    out["raw_multi_index_read"] = raw_multi_index_read
    out["split_only_floor"] = {
        "status": "applied",
        "policy": "compat_3state_first_then_split_normal_to_strong_or_normal",
        "compat_bucket": compat_bucket,
        "compat_cap": float(compat_cap),
        "raw_bucket_4_state": raw_bucket,
        "raw_cap_if_promoted": raw_multi_index_read.get("cap_if_promoted"),
        "reason": "prevent_multi_index_candidate_from_reclassifying_legacy_risk_buckets",
        "facts_only": True,
    }
    if compat_bucket != "normal":
        out["bucket_4_state"] = compat_bucket
        out["risk_floor_state"] = compat_bucket
        out["cap_if_promoted"] = float(compat_cap)
        out["reason"] = f"position_sizing_compat_{compat_bucket}_preserved_split_only_floor"
        return out

    if raw_bucket == "strong":
        out["bucket_4_state"] = "strong"
        out["risk_floor_state"] = "normal"
        out["cap_if_promoted"] = float(FORMAL_DEFAULT_CAP)
        out["reason"] = "compat_normal_split_to_multi_index_strong"
        return out

    out["bucket_4_state"] = "normal"
    out["risk_floor_state"] = "normal"
    out["cap_if_promoted"] = float(FORMAL_DEFAULT_CAP)
    if raw_bucket in {"short_risk", "extreme_risk"}:
        out["reason"] = "compat_normal_preserved_multi_index_risk_readonly"
    else:
        out["reason"] = "compat_normal_and_multi_index_default_normal"
    return out


def build_market_index_risk_facts(
    *,
    as_of_date: str,
    index_daily_dir: Path | str = INDEX_DAILY_DIR,
    index_minute_30m_dir: Path | str = INDEX_MINUTE_30M_DIR,
    index_symbols: dict[str, str] | None = None,
    index_minute_symbols: dict[str, str] | None = None,
) -> JsonDict:
    symbols = dict(index_symbols or DEFAULT_INDEX_SYMBOLS)
    root = Path(index_daily_dir)
    index_rows: dict[str, JsonDict] = {}
    for symbol, label in symbols.items():
        rows, diag = _load_index_daily_rows(symbol, index_daily_dir=root)
        returns = {f"ret_{days}d": _return_before_asof(rows, as_of_date=str(as_of_date), days=days) for days in RETURNS_DAYS}
        drawdowns = {
            f"drawdown_{days}d": _drawdown_before_asof(rows, as_of_date=str(as_of_date), days=days)
            for days in RISK_FACT_WINDOWS
        }
        volatility = {
            f"volatility_{days}d": _volatility_before_asof(rows, as_of_date=str(as_of_date), days=days)
            for days in RISK_FACT_WINDOWS
        }
        amount = {
            "latest_amount": _latest_amount_before_asof(rows, as_of_date=str(as_of_date)),
            **{
                f"amount_percentile_{days}d": _amount_percentile_before_asof(
                    rows,
                    as_of_date=str(as_of_date),
                    days=days,
                )
                for days in RISK_FACT_WINDOWS
            },
        }
        dates_before_asof = [str(row.get("date") or "") for row in rows if str(row.get("date") or "") < str(as_of_date)]
        status = "ready" if rows and all(returns.get(f"ret_{days}d") is not None for days in (3, 10, 30, 60)) else "degraded"
        index_rows[symbol] = {
            "symbol": str(symbol),
            "label": str(label),
            "status": status,
            "source_path": diag.get("source_path"),
            "data_quality": diag,
            "latest_index_date_before_asof": str(dates_before_asof[-1]) if dates_before_asof else "",
            "returns": returns,
            "ma60_gap": _ma60_gap_before_asof(rows, as_of_date=str(as_of_date)),
            "drawdowns": drawdowns,
            "volatility": volatility,
            "amount": amount,
        }

    compat_source = _dict_or_empty(index_rows.get(FORMAL_COMPAT_INDEX_SYMBOL))
    compat_returns = _float_dict_or_empty(compat_source.get("returns"))
    bucket, cap, reason = _formal_compat_bucket(compat_returns)
    risk_floor_read: JsonDict = {
        "status": "success" if bucket != "unknown" else "degraded",
        "mode": "market_regime_position_overlay_v1_risk_floor_readonly",
        "index_symbol": FORMAL_COMPAT_INDEX_SYMBOL,
        "bucket": bucket,
        "cap": float(cap),
        "reason": reason,
        "returns": compat_returns,
        "thresholds": {
            "short_risk_ret_3d_lte": float(FORMAL_SHORT_3D_THRESHOLD),
            "short_risk_ret_10d_lte": float(FORMAL_SHORT_10D_THRESHOLD),
            "extreme_risk_ret_30d_lte": float(FORMAL_EXTREME_30D_THRESHOLD),
            "extreme_risk_ret_60d_lte": float(FORMAL_EXTREME_60D_THRESHOLD),
        },
        "facts_only": True,
        "no_behavior_change": True,
    }
    multi_index_read = _apply_position_sizing_compat_split_only_floor(
        multi_index_read=_multi_index_read(index_rows),
        compat=risk_floor_read,
    )
    index_minute_30m_read = {
        "status": "retired",
        "reason": "idx_mins_permission_unavailable_retired",
        "as_of_date": str(as_of_date),
        "ready_count": 0,
        "required_count": 0,
        "index_facts": {},
        "facts_only": True,
        "no_behavior_change": True,
        "formal_consumers": [],
        "retired_at": "2026-06-11",
    }
    status = "ready" if str(multi_index_read.get("status") or "") == "ready" else "degraded"
    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "as_of_date": str(as_of_date),
        "source_root": str(root).replace("\\", "/"),
        "index_symbols": symbols,
        "index_facts": index_rows,
        "risk_floor_read": risk_floor_read,
        "multi_index_read": multi_index_read,
        "index_minute_30m_read": index_minute_30m_read,
        "shadow_fact_fields": [
            "drawdowns.drawdown_20d",
            "drawdowns.drawdown_60d",
            "volatility.volatility_20d",
            "volatility.volatility_60d",
            "amount.amount_percentile_20d",
            "amount.amount_percentile_60d",
        ],
        "claim_boundary": (
            "facts-only 市场价格事实；第一阶段不写 latest/history/manifest，不接调度，"
            "不改变 PositionSizing 正式 cap、订单、仓位、RL、训练或选股。"
        ),
        "formal_consumers": [],
        "formal_latest_written": False,
        "formal_history_written": False,
        "no_behavior_change": True,
    }


__all__ = ["SCHEMA_VERSION", "build_market_index_risk_facts"]

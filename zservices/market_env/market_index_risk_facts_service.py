"""文件路径：zservices/market_env/market_index_risk_facts_service.py
文件名：market_index_risk_facts_service.py
文件职责：输出多指数市场价格风险 facts-only 事实，不改变交易行为。
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "market_index_risk_facts_v1"
INDEX_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "index" / "daily"
DEFAULT_INDEX_SYMBOLS: dict[str, str] = {
    "399006.SZ": "创业板指",
    "000300.SH": "沪深300",
    "000001.SH": "上证指数",
}

RETURNS_DAYS = (3, 10, 20, 30, 60)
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


def _date_key(value: Any) -> str:
    return str(value or "").strip().split(" ")[0]


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except Exception:
        return None
    if out != out:
        return None
    return float(out)


def _load_index_close_rows(index_symbol: str, *, index_daily_dir: Path) -> tuple[list[tuple[str, float]], dict[str, Any]]:
    source_path = index_daily_dir / f"{index_symbol}_daily.csv"
    diag: dict[str, Any] = {
        "source_path": str(source_path).replace("\\", "/"),
        "raw_rows": 0,
        "invalid_rows": 0,
        "invalid_close_rows": 0,
        "duplicate_date_rows": 0,
    }
    if not source_path.exists():
        diag["status"] = "missing"
        return [], diag

    by_date: dict[str, float] = {}
    with source_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            diag["raw_rows"] += 1
            date_key = _date_key(row.get("date"))
            close = _safe_float(row.get("close"))
            if not date_key or close is None:
                diag["invalid_rows"] += 1
                continue
            if close <= 1000.0:
                diag["invalid_close_rows"] += 1
                continue
            if date_key in by_date:
                diag["duplicate_date_rows"] += 1
            by_date[date_key] = float(close)
    rows = sorted(by_date.items(), key=lambda item: item[0])
    diag["status"] = "ready" if rows else "empty"
    diag["valid_rows"] = len(rows)
    if rows:
        diag["trade_date_min"] = rows[0][0]
        diag["trade_date_max"] = rows[-1][0]
    return rows, diag


def _return_before_asof(rows: list[tuple[str, float]], *, as_of_date: str, days: int) -> float | None:
    before = [(date_key, close) for date_key, close in rows if str(date_key) < str(as_of_date)]
    if len(before) < int(days):
        return None
    latest_close = float(before[-1][1])
    base_close = float(before[-int(days)][1])
    if base_close <= 0.0:
        return None
    return float(latest_close / base_close - 1.0)


def _ma60_gap_before_asof(rows: list[tuple[str, float]], *, as_of_date: str) -> float | None:
    before = [float(close) for date_key, close in rows if str(date_key) < str(as_of_date)]
    if len(before) < 60:
        return None
    latest_close = float(before[-1])
    ma60 = sum(before[-60:]) / 60.0
    if ma60 <= 0.0:
        return None
    return float(latest_close / ma60 - 1.0)


def _formal_compat_bucket(returns: dict[str, float | None]) -> tuple[str, float, str]:
    if any(returns.get(f"ret_{days}d") is None for days in (3, 10, 30, 60)):
        return "unknown", float(FORMAL_DEFAULT_CAP), "insufficient_market_regime_index_history"
    if (
        float(returns["ret_30d"]) <= float(FORMAL_EXTREME_30D_THRESHOLD)
        or float(returns["ret_60d"]) <= float(FORMAL_EXTREME_60D_THRESHOLD)
    ):
        return "extreme_risk", float(FORMAL_EXTREME_RISK_CAP), "ret30_or_ret60_extreme_weak"
    if (
        float(returns["ret_3d"]) <= float(FORMAL_SHORT_3D_THRESHOLD)
        and float(returns["ret_10d"]) <= float(FORMAL_SHORT_10D_THRESHOLD)
    ):
        return "short_risk", float(FORMAL_SHORT_RISK_CAP), "ret3_nonpositive_and_ret10_weak"
    return "normal", float(FORMAL_DEFAULT_CAP), "default_30pct"


def _multi_index_read(index_rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ready = [row for row in index_rows.values() if str(row.get("status") or "") == "ready"]
    required = [row for row in ready if all(row.get("returns", {}).get(f"ret_{days}d") is not None for days in (3, 10, 20, 30, 60))]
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
        avg_returns[f"ret_{days}d"] = float(
            sum(float(row["returns"][f"ret_{days}d"]) for row in required) / float(len(required))
        )
    ma60_positive_count = sum(1 for row in required if float(row.get("ma60_gap") or 0.0) > 0.0)
    ret20_strong_count = sum(1 for row in required if float(row["returns"]["ret_20d"]) > MULTI_INDEX_STRONG_20D_THRESHOLD)
    ret60_strong_count = sum(1 for row in required if float(row["returns"]["ret_60d"]) > MULTI_INDEX_STRONG_60D_THRESHOLD)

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
    multi_index_read: dict[str, Any],
    compat: dict[str, Any],
) -> dict[str, Any]:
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
    index_symbols: dict[str, str] | None = None,
) -> dict[str, Any]:
    symbols = dict(index_symbols or DEFAULT_INDEX_SYMBOLS)
    root = Path(index_daily_dir)
    index_rows: dict[str, dict[str, Any]] = {}
    for symbol, label in symbols.items():
        rows, diag = _load_index_close_rows(symbol, index_daily_dir=root)
        returns = {f"ret_{days}d": _return_before_asof(rows, as_of_date=str(as_of_date), days=days) for days in RETURNS_DAYS}
        status = "ready" if rows and all(returns.get(f"ret_{days}d") is not None for days in (3, 10, 30, 60)) else "degraded"
        index_rows[symbol] = {
            "symbol": str(symbol),
            "label": str(label),
            "status": status,
            "source_path": diag.get("source_path"),
            "data_quality": diag,
            "latest_index_date_before_asof": str([date_key for date_key, _close in rows if str(date_key) < str(as_of_date)][-1])
            if [date_key for date_key, _close in rows if str(date_key) < str(as_of_date)]
            else "",
            "returns": returns,
            "ma60_gap": _ma60_gap_before_asof(rows, as_of_date=str(as_of_date)),
        }

    compat_source = index_rows.get(FORMAL_COMPAT_INDEX_SYMBOL, {})
    bucket, cap, reason = _formal_compat_bucket(dict(compat_source.get("returns") or {}))
    risk_floor_read = {
        "status": "success" if bucket != "unknown" else "degraded",
        "mode": "market_regime_position_overlay_v1_risk_floor_readonly",
        "index_symbol": FORMAL_COMPAT_INDEX_SYMBOL,
        "bucket": bucket,
        "cap": float(cap),
        "reason": reason,
        "returns": dict(compat_source.get("returns") or {}),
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

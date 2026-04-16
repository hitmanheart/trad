"""
文件路径：zservices/data/stock_behavior_runtime.py
文件名：stock_behavior_runtime.py
文件职责：
- 维护正式 `stock_behavior` 日级派生层（daily + manifest + last pointer）；
- 为 LGBM / RL / compare 提供统一股性事实来源，避免训练/推理各算一套；
- 只基于本地 SSOT `stock_daily` 快照生成，不触发隐式下载。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager

STOCK_BEHAVIOR_SCHEMA_VERSION = "stock_behavior_v1"
STOCK_BEHAVIOR_FEATURE_VERSION = "stock_behavior_features_v1"
STOCK_BEHAVIOR_FEATURE_COLUMNS: tuple[str, ...] = (
    "amplitude_mean_20d",
    "gap_up_freq_20d",
    "limit_up_like_freq_60d",
    "long_upper_shadow_freq_20d",
    "long_lower_shadow_freq_20d",
    "turnover_spike_freq_20d",
    "return_skew_20d",
    "crash_tail_ratio_20d",
)
_DEFAULT_LOOKBACK_DAYS = 70


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _unified_root() -> Path:
    return get_path_manager().get_data_dir()


def _stock_daily_dir() -> Path:
    return _unified_root() / "raw" / "stock" / "stock_daily" / "daily"


def _stock_behavior_daily_dir() -> Path:
    return _unified_root() / "derived" / "stock_behavior" / "daily"


def _stock_behavior_manifest_dir() -> Path:
    return _unified_root() / "derived" / "stock_behavior" / "manifest"


def _stock_behavior_last_path() -> Path:
    return get_path_manager().get_runtime_dir() / "stock_behavior_last.json"


def _normalize_yyyymmdd(value: str | None) -> str:
    s = str(value or "").strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    raise ValueError(f"invalid_yyyymmdd:{value!r}")


def _yyyymmdd_to_iso(value: str) -> str:
    s = _normalize_yyyymmdd(value)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}"


def _list_snapshot_days(*, end_date: str, lookback_days: int) -> list[str]:
    daily_dir = _stock_daily_dir()
    if not daily_dir.exists():
        return []
    end_ymd = _normalize_yyyymmdd(end_date)
    days = sorted(
        {
            p.name[:8]
            for p in daily_dir.glob("*_stock_daily.csv")
            if len(p.name) >= 8 and p.name[:8].isdigit() and p.name[:8] <= end_ymd
        }
    )
    if not days:
        return []
    return days[-max(1, int(lookback_days)) :]


def _list_snapshot_days_in_range(*, start_date: str, end_date: str) -> list[str]:
    daily_dir = _stock_daily_dir()
    if not daily_dir.exists():
        return []
    start_ymd = _normalize_yyyymmdd(start_date)
    end_ymd = _normalize_yyyymmdd(end_date)
    return sorted(
        {
            p.name[:8]
            for p in daily_dir.glob("*_stock_daily.csv")
            if len(p.name) >= 8 and p.name[:8].isdigit() and start_ymd <= p.name[:8] <= end_ymd
        }
    )


def _list_stock_behavior_days_in_range(*, start_date: str, end_date: str) -> list[str]:
    daily_dir = _stock_behavior_daily_dir()
    if not daily_dir.exists():
        return []
    start_ymd = _normalize_yyyymmdd(start_date)
    end_ymd = _normalize_yyyymmdd(end_date)
    return sorted(
        {
            p.name[:8]
            for p in daily_dir.glob("*_stock_behavior.csv")
            if len(p.name) >= 8 and p.name[:8].isdigit() and start_ymd <= p.name[:8] <= end_ymd
        }
    )


def _load_stock_daily_snapshot(yyyymmdd: str) -> pd.DataFrame:
    path = _stock_daily_dir() / f"{_normalize_yyyymmdd(yyyymmdd)}_stock_daily.csv"
    if not path.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(
            path,
            usecols=["trade_date", "symbol", "open", "high", "low", "close", "volume"],
        )
    except Exception:
        return pd.DataFrame()
    if df.empty or "symbol" not in df.columns:
        return pd.DataFrame()
    out = df.copy()
    out["symbol"] = out["symbol"].astype(str)
    out["trade_date"] = pd.to_datetime(
        out.get("trade_date", _yyyymmdd_to_iso(yyyymmdd)),
        errors="coerce",
    ).dt.normalize()
    if out["trade_date"].isna().all():
        out["trade_date"] = pd.Timestamp(_yyyymmdd_to_iso(yyyymmdd))
    for col in ("open", "high", "low", "close", "volume"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.dropna(subset=["symbol", "trade_date"]).reset_index(drop=True)


def _safe_ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    safe_den = den.where(den.abs() > 1e-12, other=np.nan)
    return num / safe_den


def _empty_behavior_feature_payload() -> dict[str, float]:
    return {col: float("nan") for col in STOCK_BEHAVIOR_FEATURE_COLUMNS}


def _compute_symbol_behavior(symbol_df: pd.DataFrame, *, target_ts: pd.Timestamp) -> dict[str, Any]:
    work = symbol_df.copy()
    work = work.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last").reset_index(drop=True)
    if work.empty:
        return {
            **_empty_behavior_feature_payload(),
            "ready_flag": 0,
            "missing_reason": "symbol_history_missing",
            "source_window_start": "",
            "source_window_end": "",
        }
    last_trade_date = pd.Timestamp(work["trade_date"].iloc[-1]).normalize()
    if last_trade_date != target_ts:
        return {
            **_empty_behavior_feature_payload(),
            "ready_flag": 0,
            "missing_reason": "target_trade_date_missing",
            "source_window_start": "",
            "source_window_end": "",
        }
    for col in ("open", "high", "low", "close", "volume"):
        if col not in work.columns:
            return {
                **_empty_behavior_feature_payload(),
                "ready_flag": 0,
                "missing_reason": f"missing_column:{col}",
                "source_window_start": "",
                "source_window_end": "",
            }

    work["prev_close"] = pd.to_numeric(work["close"], errors="coerce").shift(1)
    work["daily_ret"] = pd.to_numeric(work["close"], errors="coerce").pct_change()
    amp_base = work["prev_close"].where(work["prev_close"] > 0.0, other=work["close"])
    work["amplitude"] = _safe_ratio(
        pd.to_numeric(work["high"], errors="coerce") - pd.to_numeric(work["low"], errors="coerce"),
        amp_base,
    )
    work["gap_up_ratio"] = _safe_ratio(
        pd.to_numeric(work["open"], errors="coerce") - work["prev_close"],
        work["prev_close"],
    )
    spread = pd.to_numeric(work["high"], errors="coerce") - pd.to_numeric(work["low"], errors="coerce")
    spread = spread.where(spread.abs() > 1e-12, other=np.nan)
    max_oc = pd.concat(
        [pd.to_numeric(work["open"], errors="coerce"), pd.to_numeric(work["close"], errors="coerce")],
        axis=1,
    ).max(axis=1)
    min_oc = pd.concat(
        [pd.to_numeric(work["open"], errors="coerce"), pd.to_numeric(work["close"], errors="coerce")],
        axis=1,
    ).min(axis=1)
    work["upper_shadow_ratio"] = _safe_ratio(pd.to_numeric(work["high"], errors="coerce") - max_oc, spread)
    work["lower_shadow_ratio"] = _safe_ratio(min_oc - pd.to_numeric(work["low"], errors="coerce"), spread)
    vol_ma20 = pd.to_numeric(work["volume"], errors="coerce").rolling(20, min_periods=10).mean()
    work["turnover_spike_ratio"] = _safe_ratio(pd.to_numeric(work["volume"], errors="coerce"), vol_ma20)

    recent20 = work.tail(20).copy()
    recent60 = work.tail(60).copy()
    if len(recent20) < 20 or len(recent60) < 60:
        source_window = recent60 if not recent60.empty else work
        return {
            **_empty_behavior_feature_payload(),
            "ready_flag": 0,
            "missing_reason": "insufficient_history",
            "source_window_start": str(pd.Timestamp(source_window["trade_date"].iloc[0]).date()) if not source_window.empty else "",
            "source_window_end": str(pd.Timestamp(source_window["trade_date"].iloc[-1]).date()) if not source_window.empty else "",
        }

    ret20 = pd.to_numeric(recent20["daily_ret"], errors="coerce").dropna()
    skew = 0.0
    if len(ret20) >= 3:
        try:
            skew_raw = float(ret20.skew())
            skew = 0.0 if not np.isfinite(skew_raw) else float(skew_raw)
        except Exception:
            skew = 0.0
    ret_mean = float(ret20.mean()) if not ret20.empty else 0.0
    ret_std = float(ret20.std(ddof=0)) if len(ret20) >= 2 else 0.0
    crash_threshold = min(-0.05, float(ret_mean - 1.5 * ret_std))

    feats = {
        "amplitude_mean_20d": float(pd.to_numeric(recent20["amplitude"], errors="coerce").mean()),
        "gap_up_freq_20d": float((pd.to_numeric(recent20["gap_up_ratio"], errors="coerce") >= 0.01).mean()),
        "limit_up_like_freq_60d": float((pd.to_numeric(recent60["daily_ret"], errors="coerce") >= 0.095).mean()),
        "long_upper_shadow_freq_20d": float((pd.to_numeric(recent20["upper_shadow_ratio"], errors="coerce") >= 0.4).mean()),
        "long_lower_shadow_freq_20d": float((pd.to_numeric(recent20["lower_shadow_ratio"], errors="coerce") >= 0.4).mean()),
        "turnover_spike_freq_20d": float((pd.to_numeric(recent20["turnover_spike_ratio"], errors="coerce") >= 1.8).mean()),
        "return_skew_20d": float(skew),
        "crash_tail_ratio_20d": float((ret20 <= float(crash_threshold)).mean()) if not ret20.empty else float("nan"),
    }
    ready = all(np.isfinite(float(v)) for v in feats.values())
    return {
        **feats,
        "ready_flag": 1 if ready else 0,
        "missing_reason": "" if ready else "nonfinite_feature",
        "source_window_start": str(pd.Timestamp(recent60["trade_date"].iloc[0]).date()),
        "source_window_end": str(pd.Timestamp(recent60["trade_date"].iloc[-1]).date()),
    }


def build_stock_behavior_frame_for_date(
    *,
    trade_date: str,
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    target_ymd = _normalize_yyyymmdd(trade_date)
    target_ts = pd.Timestamp(_yyyymmdd_to_iso(target_ymd)).normalize()
    days = _list_snapshot_days(end_date=target_ymd, lookback_days=max(_DEFAULT_LOOKBACK_DAYS, int(lookback_days)))
    if not days or target_ymd not in set(days):
        return pd.DataFrame(), {
            "status": "missing_stock_daily_snapshot",
            "trade_date": str(target_ymd),
            "snapshot_days": list(days),
        }

    frames: list[pd.DataFrame] = []
    target_symbols: list[str] = []
    for ymd in days:
        df = _load_stock_daily_snapshot(ymd)
        if df.empty:
            continue
        frames.append(df)
        if ymd == target_ymd:
            target_symbols = [str(x) for x in df["symbol"].astype(str).dropna().tolist() if str(x).strip()]
    if not frames or not target_symbols:
        return pd.DataFrame(), {
            "status": "empty_stock_daily_history",
            "trade_date": str(target_ymd),
            "snapshot_days": list(days),
        }

    panel = pd.concat(frames, ignore_index=True)
    panel["symbol"] = panel["symbol"].astype(str)
    panel = panel.sort_values(["symbol", "trade_date"]).reset_index(drop=True)

    rows: list[dict[str, Any]] = []
    grouped = {str(sym): grp.copy() for sym, grp in panel.groupby("symbol", sort=False)}
    for sym in target_symbols:
        grp = grouped.get(str(sym))
        base = {
            "trade_date": str(target_ts.date()),
            "symbol": str(sym),
            "feature_version": str(STOCK_BEHAVIOR_FEATURE_VERSION),
        }
        if grp is None or grp.empty:
            rows.append(
                {
                    **base,
                    **{col: float("nan") for col in STOCK_BEHAVIOR_FEATURE_COLUMNS},
                    "ready_flag": 0,
                    "missing_reason": "symbol_history_missing",
                    "source_window_start": "",
                    "source_window_end": "",
                }
            )
            continue
        rows.append({**base, **_compute_symbol_behavior(grp, target_ts=target_ts)})

    out = pd.DataFrame(rows)
    if out.empty:
        return out, {"status": "empty_behavior_rows", "trade_date": str(target_ymd)}
    for col in STOCK_BEHAVIOR_FEATURE_COLUMNS:
        if col not in out.columns:
            out[col] = float("nan")

    ready_count = int(pd.to_numeric(out["ready_flag"], errors="coerce").fillna(0).sum())
    total = int(len(out))
    ratios = {}
    for col in STOCK_BEHAVIOR_FEATURE_COLUMNS:
        ratios[col] = float(pd.to_numeric(out[col], errors="coerce").notna().mean()) if total > 0 else 0.0
    manifest = {
        "status": "ready",
        "schema_version": str(STOCK_BEHAVIOR_SCHEMA_VERSION),
        "feature_version": str(STOCK_BEHAVIOR_FEATURE_VERSION),
        "trade_date": str(target_ymd),
        "trade_date_iso": str(target_ts.date()),
        "generated_at_utc": _utc_now_iso(),
        "source_snapshot_days": list(days),
        "source_snapshot_count": int(len(days)),
        "symbol_count_total": int(total),
        "symbol_count_ready": int(ready_count),
        "ready_ratio": float(ready_count / total) if total > 0 else 0.0,
        "non_null_ratio_by_feature": ratios,
        "feature_columns": list(STOCK_BEHAVIOR_FEATURE_COLUMNS),
    }
    return out, manifest


def refresh_stock_behavior_for_date(
    *,
    trade_date: str,
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
    refresh_reason: str = "",
) -> dict[str, Any]:
    target_ymd = _normalize_yyyymmdd(trade_date)
    daily_dir = _stock_behavior_daily_dir()
    manifest_dir = _stock_behavior_manifest_dir()
    pointer_path = _stock_behavior_last_path()
    _ensure_dir(daily_dir)
    _ensure_dir(manifest_dir)
    _ensure_dir(pointer_path.parent)

    frame, manifest = build_stock_behavior_frame_for_date(
        trade_date=target_ymd,
        lookback_days=int(lookback_days),
    )
    if frame.empty:
        return {
            "status": str(manifest.get("status") or "empty"),
            "success": False,
            "trade_date": str(target_ymd),
            "refresh_reason": str(refresh_reason or ""),
            **dict(manifest),
        }

    daily_path = daily_dir / f"{target_ymd}_stock_behavior.csv"
    manifest_path = manifest_dir / f"{target_ymd}_stock_behavior_manifest.json"
    frame.to_csv(daily_path, index=False, encoding="utf-8")
    manifest_payload = {
        **dict(manifest),
        "daily_path": str(daily_path).replace("\\", "/"),
        "manifest_path": str(manifest_path).replace("\\", "/"),
        "refresh_reason": str(refresh_reason or ""),
    }
    manifest_path.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pointer_payload = {
        "status": "ready",
        "schema_version": str(STOCK_BEHAVIOR_SCHEMA_VERSION),
        "feature_version": str(STOCK_BEHAVIOR_FEATURE_VERSION),
        "trade_date": str(target_ymd),
        "trade_date_iso": str(_yyyymmdd_to_iso(target_ymd)),
        "generated_at_utc": _utc_now_iso(),
        "daily_path": str(daily_path).replace("\\", "/"),
        "manifest_path": str(manifest_path).replace("\\", "/"),
        "refresh_reason": str(refresh_reason or ""),
        "ready_ratio": float(manifest_payload.get("ready_ratio") or 0.0),
        "symbol_count_total": int(manifest_payload.get("symbol_count_total") or 0),
        "symbol_count_ready": int(manifest_payload.get("symbol_count_ready") or 0),
    }
    pointer_path.write_text(json.dumps(pointer_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "status": "ready",
        "success": True,
        **pointer_payload,
        "non_null_ratio_by_feature": dict(manifest_payload.get("non_null_ratio_by_feature") or {}),
    }


def load_stock_behavior_daily_frame(
    *,
    trade_date: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    target_ymd = _normalize_yyyymmdd(trade_date)
    path = _stock_behavior_daily_dir() / f"{target_ymd}_stock_behavior.csv"
    if not path.exists():
        return pd.DataFrame(), {
            "status": "missing",
            "trade_date": str(target_ymd),
            "path": str(path).replace("\\", "/"),
        }
    try:
        frame = pd.read_csv(path)
    except Exception as exc:
        return pd.DataFrame(), {
            "status": "read_failed",
            "trade_date": str(target_ymd),
            "path": str(path).replace("\\", "/"),
            "reason": str(exc),
        }
    if frame.empty or "symbol" not in frame.columns:
        return pd.DataFrame(), {
            "status": "empty",
            "trade_date": str(target_ymd),
            "path": str(path).replace("\\", "/"),
        }
    out = frame.copy()
    out["symbol"] = out["symbol"].astype(str)
    return out, {
        "status": "ready",
        "trade_date": str(target_ymd),
        "path": str(path).replace("\\", "/"),
        "row_count": int(len(out)),
    }


def ensure_stock_behavior_ready(
    *,
    required_end_date: str | None,
    allow_refresh: bool = True,
    refresh_reason: str = "",
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
) -> dict[str, Any]:
    if required_end_date:
        target_ymd = _normalize_yyyymmdd(required_end_date)
    else:
        days = _list_snapshot_days(end_date="29991231", lookback_days=1)
        if not days:
            return {"status": "missing_stock_daily_snapshot", "success": False}
        target_ymd = str(days[-1])

    frame, diag = load_stock_behavior_daily_frame(trade_date=target_ymd)
    if not frame.empty and str(diag.get("status") or "") == "ready":
        return {
            "status": "ready",
            "success": True,
            "source": "existing_cache",
            **dict(diag),
        }
    if not bool(allow_refresh):
        return {
            "status": "attention",
            "success": False,
            "source": "cache_not_ready_and_refresh_disabled",
            **dict(diag),
        }
    refreshed = refresh_stock_behavior_for_date(
        trade_date=target_ymd,
        lookback_days=int(lookback_days),
        refresh_reason=str(refresh_reason or "ensure_stock_behavior_ready"),
    )
    return {
        "status": str(refreshed.get("status") or "ready"),
        "success": bool(refreshed.get("success")),
        "source": "refreshed_cache",
        **dict(refreshed),
    }


def ensure_stock_behavior_range_ready(
    *,
    start_date: str,
    end_date: str,
    allow_refresh: bool = True,
    refresh_reason: str = "",
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
) -> dict[str, Any]:
    start_ymd = _normalize_yyyymmdd(start_date)
    end_ymd = _normalize_yyyymmdd(end_date)
    if start_ymd > end_ymd:
        raise ValueError(f"invalid_stock_behavior_range:{start_ymd}>{end_ymd}")

    expected_days = _list_snapshot_days_in_range(start_date=start_ymd, end_date=end_ymd)
    if not expected_days:
        return {
            "status": "missing_stock_daily_snapshot",
            "success": False,
            "requested_start_date": str(start_ymd),
            "requested_end_date": str(end_ymd),
            "expected_days": 0,
            "ready_days": 0,
            "missing_days": 0,
        }

    ready_days = set(_list_stock_behavior_days_in_range(start_date=start_ymd, end_date=end_ymd))
    missing_days = [ymd for ymd in expected_days if ymd not in ready_days]
    if not missing_days:
        return {
            "status": "ready",
            "success": True,
            "source": "existing_range_cache",
            "requested_start_date": str(start_ymd),
            "requested_end_date": str(end_ymd),
            "expected_days": int(len(expected_days)),
            "ready_days": int(len(expected_days)),
            "missing_days": 0,
            "refreshed_days": 0,
        }

    if not bool(allow_refresh):
        return {
            "status": "attention",
            "success": False,
            "source": "range_cache_not_ready_and_refresh_disabled",
            "requested_start_date": str(start_ymd),
            "requested_end_date": str(end_ymd),
            "expected_days": int(len(expected_days)),
            "ready_days": int(len(expected_days) - len(missing_days)),
            "missing_days": int(len(missing_days)),
            "missing_day_examples": list(missing_days[:20]),
        }

    refresh_success_days = 0
    refresh_failed_days = 0
    failed_day_examples: list[str] = []
    for ymd in missing_days:
        out = refresh_stock_behavior_for_date(
            trade_date=ymd,
            lookback_days=int(lookback_days),
            refresh_reason=str(refresh_reason or "ensure_stock_behavior_range_ready"),
        )
        if bool(out.get("success")):
            refresh_success_days += 1
        else:
            refresh_failed_days += 1
            if len(failed_day_examples) < 20:
                failed_day_examples.append(str(ymd))

    ready_days_after_refresh = set(_list_stock_behavior_days_in_range(start_date=start_ymd, end_date=end_ymd))
    remaining_missing_days = [ymd for ymd in expected_days if ymd not in ready_days_after_refresh]
    return {
        "status": "ready" if not remaining_missing_days else "partial",
        "success": len(remaining_missing_days) == 0,
        "source": "range_refresh",
        "requested_start_date": str(start_ymd),
        "requested_end_date": str(end_ymd),
        "expected_days": int(len(expected_days)),
        "ready_days": int(len(ready_days_after_refresh)),
        "missing_days": int(len(remaining_missing_days)),
        "missing_day_examples": list(remaining_missing_days[:20]),
        "refreshed_days": int(len(missing_days)),
        "refresh_success_days": int(refresh_success_days),
        "refresh_failed_days": int(refresh_failed_days),
        "refresh_failed_day_examples": failed_day_examples,
    }


def backfill_stock_behavior_range(
    *,
    start_date: str,
    end_date: str,
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
    refresh_reason: str = "backfill_stock_behavior_range",
) -> dict[str, Any]:
    start_ymd = _normalize_yyyymmdd(start_date)
    end_ymd = _normalize_yyyymmdd(end_date)
    all_days = sorted(
        ymd
        for ymd in _list_snapshot_days(end_date=end_ymd, lookback_days=100000)
        if start_ymd <= ymd <= end_ymd
    )
    results: list[dict[str, Any]] = []
    success = 0
    for ymd in all_days:
        out = refresh_stock_behavior_for_date(
            trade_date=ymd,
            lookback_days=int(lookback_days),
            refresh_reason=str(refresh_reason),
        )
        results.append(
            {
                "trade_date": str(ymd),
                "status": str(out.get("status") or ""),
                "success": bool(out.get("success")),
            }
        )
        if bool(out.get("success")):
            success += 1
    return {
        "status": "ready" if success == len(all_days) else "partial",
        "success": success == len(all_days),
        "requested_start_date": str(start_ymd),
        "requested_end_date": str(end_ymd),
        "total_days": int(len(all_days)),
        "success_days": int(success),
        "failed_days": int(len(all_days) - success),
        "results": results,
    }


__all__ = [
    "STOCK_BEHAVIOR_SCHEMA_VERSION",
    "STOCK_BEHAVIOR_FEATURE_VERSION",
    "STOCK_BEHAVIOR_FEATURE_COLUMNS",
    "build_stock_behavior_frame_for_date",
    "refresh_stock_behavior_for_date",
    "load_stock_behavior_daily_frame",
    "ensure_stock_behavior_ready",
    "ensure_stock_behavior_range_ready",
    "backfill_stock_behavior_range",
]

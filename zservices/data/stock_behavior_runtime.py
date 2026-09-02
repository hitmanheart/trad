"""
文件路径：zservices/data/stock_behavior_runtime.py
文件名：stock_behavior_runtime.py
文件职责：
- 维护正式 `stock_behavior` 日级派生层（daily + manifest + last pointer）；
- 为 LGBM / RL / compare 提供统一股性事实来源，避免训练/推理各算一套；
- 只基于本地 SSOT `stock_daily` 快照生成，不触发隐式下载。
"""

from __future__ import annotations

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict

import json
import os
import numbers
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, cast

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager

STOCK_BEHAVIOR_SCHEMA_VERSION = "stock_behavior_v1"
STOCK_BEHAVIOR_FEATURE_VERSION = "stock_behavior_features_v2"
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
STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS: tuple[str, ...] = (
    *STOCK_BEHAVIOR_FEATURE_COLUMNS,
    "volume_ratio_10d",
    "relative_strength_20d",
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "quiet_pullback_quality",
)
_DEFAULT_LOOKBACK_DAYS = 70
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _Closable(Protocol):
    def close(self) -> None: ...


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)




def _int_value(value: object, default: int = 0) -> int:
    if isinstance(value, numbers.Real):
        return int(float(value))
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return int(default)
    return int(default)


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, (str, bytes, bytearray, numbers.Real)):
        try:
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return float(default)
    return float(default)


def _unified_root() -> Path:
    return get_path_manager().get_data_dir()


def _stock_daily_dir() -> Path:
    return _unified_root() / "raw" / "stock" / "stock_daily" / "daily"


def _stock_behavior_daily_dir(derived_root: Path | None = None) -> Path:
    if derived_root is None:
        override = str(os.environ.get("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT") or "").strip()
        if override:
            derived_root = Path(override)
    root = derived_root if derived_root is not None else _unified_root() / "derived"
    return root / "stock_behavior" / "daily"


def _stock_behavior_manifest_dir(derived_root: Path | None = None) -> Path:
    if derived_root is None:
        override = str(os.environ.get("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT") or "").strip()
        if override:
            derived_root = Path(override)
    root = derived_root if derived_root is not None else _unified_root() / "derived"
    return root / "stock_behavior" / "manifest"


def _stock_behavior_last_path(derived_root: Path | None = None) -> Path:
    if derived_root is None:
        override = str(os.environ.get("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT") or "").strip()
        if override:
            derived_root = Path(override)
    if derived_root is not None:
        return derived_root / "stock_behavior_last.json"
    return get_path_manager().get_runtime_dir() / "stock_behavior_last.json"


def _refresh_stock_behavior_asset_index_best_effort(*, daily_path: Path, manifest_path: Path, research_isolated: bool = False) -> JsonDict:
    research_isolated = research_isolated or bool(str(os.environ.get("TRAD_STOCK_BEHAVIOR_DERIVED_ROOT") or "").strip())
    if research_isolated:
        return {"status": "skipped_research_isolation", "formal_consumer_changed": False}
    try:
        from zservices.data.trad_data_asset_index.index_service import (
            get_trad_data_asset_index_collection,
            upsert_trad_data_asset_index_for_paths,
        )

        client, collection = get_trad_data_asset_index_collection()
        try:
            result = upsert_trad_data_asset_index_for_paths(
                collection=collection,
                paths=[daily_path, manifest_path],
                unified_root=_unified_root(),
            )
        finally:
            cast(_Closable, client).close()
        return {
            "status": str(result.get("status") or "ok"),
            "upserted_count": _int_value(result.get("upserted_count")),
            "indexed_files": _int_value(result.get("indexed_files")),
            "collection": str(result.get("collection") or ""),
            "formal_consumer_changed": False,
        }
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:  # pragma: no cover - best-effort guard for optional Mongo path
        return {
            "status": "skipped",
            "upserted_count": 0,
            "indexed_files": 0,
            "error": f"{type(exc).__name__}:{exc}",
            "formal_consumer_changed": False,
        }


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


def _has_required_stock_behavior_columns(frame: pd.DataFrame) -> bool:
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return False
    cols = {str(col) for col in frame.columns}
    return all(str(col) in cols for col in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS)


def _load_stock_daily_snapshot(yyyymmdd: str) -> pd.DataFrame:
    path = _stock_daily_dir() / f"{_normalize_yyyymmdd(yyyymmdd)}_stock_daily.csv"
    if not path.exists():
        return pd.DataFrame()
    try:
        df = pd.read_csv(path)
    except (OSError, pd.errors.ParserError, UnicodeDecodeError, TypeError, ValueError):
        return pd.DataFrame()
    if df.empty or "symbol" not in df.columns:
        return pd.DataFrame()
    out = df.copy()
    out["symbol"] = out["symbol"].astype(str)
    trade_date_raw = out.get("trade_date", _yyyymmdd_to_iso(yyyymmdd))
    trade_date_text = pd.Series(trade_date_raw, index=out.index).astype(str).str.strip()
    yyyymmdd_mask = trade_date_text.str.fullmatch(r"\d{8}")
    parsed_trade_date = pd.to_datetime(trade_date_text, errors="coerce")
    if bool(yyyymmdd_mask.any()):
        parsed_trade_date.loc[yyyymmdd_mask] = pd.to_datetime(
            trade_date_text.loc[yyyymmdd_mask],
            format="%Y%m%d",
            errors="coerce",
        )
    out["trade_date"] = parsed_trade_date.dt.normalize()
    if out["trade_date"].isna().all():
        out["trade_date"] = pd.Timestamp(_yyyymmdd_to_iso(yyyymmdd))
    required_cols = ["trade_date", "symbol", "open", "high", "low", "close", "volume"]
    for col in required_cols:
        if col not in out.columns:
            return pd.DataFrame()
    keep_cols = [*required_cols, *(["amount"] if "amount" in out.columns else [])]
    out = out[keep_cols].copy()
    for col in ("open", "high", "low", "close", "volume", "amount"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.dropna(subset=["symbol", "trade_date"]).reset_index(drop=True)


def _safe_ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    safe_den = den.where(den.abs() > 1e-12, other=np.nan)
    return num / safe_den


def _clip_unit_series(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce").clip(lower=0.0, upper=1.0)


def _float_or_nan(value: object) -> float:
    if isinstance(value, (str, bytes, bytearray, numbers.Real)):
        raw_value = value
    else:
        return float("nan")
    try:
        return float(raw_value)
    except (TypeError, ValueError, OverflowError):
        return float("nan")


def _empty_behavior_feature_payload() -> dict[str, float]:
    return {col: float("nan") for col in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS}


def _compute_symbol_behavior(
    symbol_df: pd.DataFrame,
    *,
    target_ts: pd.Timestamp,
    market_return_20d_by_date: dict[pd.Timestamp, float] | None = None,
) -> JsonDict:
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
    if "amount" not in work.columns:
        work["amount"] = np.nan

    close_numeric = pd.to_numeric(work["close"], errors="coerce")
    volume_numeric = pd.to_numeric(work["volume"], errors="coerce")
    amount_numeric = pd.to_numeric(work["amount"], errors="coerce")
    work["amount_eff"] = amount_numeric.where(amount_numeric.notna(), close_numeric * volume_numeric)
    work["prev_close"] = close_numeric.shift(1)
    work["daily_ret"] = close_numeric.pct_change()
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
    vol_ma20 = volume_numeric.rolling(20, min_periods=10).mean()
    work["turnover_spike_ratio"] = _safe_ratio(volume_numeric, vol_ma20)
    vol_ma10 = volume_numeric.rolling(10, min_periods=5).mean()
    work["volume_ratio_10d"] = _safe_ratio(volume_numeric, vol_ma10)
    amount_cur10 = pd.to_numeric(work["amount_eff"], errors="coerce").rolling(10, min_periods=8).mean()
    amount_prev10 = pd.to_numeric(work["amount_eff"], errors="coerce").shift(10).rolling(10, min_periods=8).mean()
    volume_cur10 = volume_numeric.rolling(10, min_periods=8).mean()
    volume_prev10 = volume_numeric.shift(10).rolling(10, min_periods=8).mean()
    work["amount_ratio_10v10"] = _safe_ratio(amount_cur10, amount_prev10)
    work["volume_ratio_10v10"] = _safe_ratio(volume_cur10, volume_prev10)
    amount_confirm = _clip_unit_series((work["amount_ratio_10v10"] - 0.85) / 1.15)
    volume_confirm = _clip_unit_series((work["volume_ratio_10v10"] - 0.85) / 1.15)
    work["energy_confirm_raw"] = (0.75 * amount_confirm) + (0.25 * volume_confirm)
    close_series = close_numeric
    work["stock_return_20d"] = close_series.pct_change(20)
    work["stock_return_10d"] = close_series.pct_change(10)
    work["energy_confirm_uptrend"] = work["energy_confirm_raw"] * _clip_unit_series((work["stock_return_10d"] + 0.03) / 0.15)
    work["energy_stall_risk"] = work["energy_confirm_raw"] * _clip_unit_series((0.03 - work["stock_return_10d"]) / 0.08)
    work["quiet_pullback_quality"] = (
        _clip_unit_series((1.05 - work["amount_ratio_10v10"]) / 0.45)
        * _clip_unit_series((-work["stock_return_10d"]) / 0.08)
        * _clip_unit_series((work["stock_return_20d"] + 0.05) / 0.25)
    )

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
            skew_raw = _float_or_nan(ret20.skew())
            skew = 0.0 if not np.isfinite(skew_raw) else float(skew_raw)
        except (TypeError, ValueError, OverflowError):
            skew = 0.0
    ret_mean = float(ret20.mean()) if not ret20.empty else 0.0
    ret_std = float(ret20.std(ddof=0)) if len(ret20) >= 2 else 0.0
    crash_threshold = min(-0.05, float(ret_mean - 1.5 * ret_std))
    market_return_now = float("nan")
    if isinstance(market_return_20d_by_date, dict):
        market_return_now = float(market_return_20d_by_date.get(target_ts, float("nan")))
    stock_return_now = float(pd.to_numeric(work["stock_return_20d"], errors="coerce").iloc[-1])

    feats = {
        "amplitude_mean_20d": float(pd.to_numeric(recent20["amplitude"], errors="coerce").mean()),
        "gap_up_freq_20d": float((pd.to_numeric(recent20["gap_up_ratio"], errors="coerce") >= 0.01).mean()),
        "limit_up_like_freq_60d": float((pd.to_numeric(recent60["daily_ret"], errors="coerce") >= 0.095).mean()),
        "long_upper_shadow_freq_20d": float((pd.to_numeric(recent20["upper_shadow_ratio"], errors="coerce") >= 0.4).mean()),
        "long_lower_shadow_freq_20d": float((pd.to_numeric(recent20["lower_shadow_ratio"], errors="coerce") >= 0.4).mean()),
        "turnover_spike_freq_20d": float((pd.to_numeric(recent20["turnover_spike_ratio"], errors="coerce") >= 1.8).mean()),
        "return_skew_20d": float(skew),
        "crash_tail_ratio_20d": float((ret20 <= float(crash_threshold)).mean()) if not ret20.empty else float("nan"),
        "volume_ratio_10d": float(pd.to_numeric(work["volume_ratio_10d"], errors="coerce").iloc[-1]),
        "relative_strength_20d": (
            float(stock_return_now - market_return_now)
            if np.isfinite(stock_return_now) and np.isfinite(market_return_now)
            else float("nan")
        ),
        "amount_ratio_10v10": float(pd.to_numeric(work["amount_ratio_10v10"], errors="coerce").iloc[-1]),
        "volume_ratio_10v10": float(pd.to_numeric(work["volume_ratio_10v10"], errors="coerce").iloc[-1]),
        "energy_confirm_uptrend": float(pd.to_numeric(work["energy_confirm_uptrend"], errors="coerce").iloc[-1]),
        "energy_stall_risk": float(pd.to_numeric(work["energy_stall_risk"], errors="coerce").iloc[-1]),
        "quiet_pullback_quality": float(pd.to_numeric(work["quiet_pullback_quality"], errors="coerce").iloc[-1]),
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
) -> tuple[pd.DataFrame, JsonDict]:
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
    close_panel = panel[["trade_date", "symbol", "close"]].copy()
    close_panel["close"] = pd.to_numeric(close_panel["close"], errors="coerce")
    close_wide = close_panel.pivot_table(index="trade_date", columns="symbol", values="close", aggfunc="last").sort_index()
    stock_return_20d_wide = close_wide.pct_change(20)
    market_return_20d_by_date = {
        pd.Timestamp(str(idx)).normalize(): float(value)
        for idx, value in stock_return_20d_wide.mean(axis=1, skipna=True).dropna().items()
        if np.isfinite(float(value))
    }

    rows: JsonRows = []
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
                    **{col: float("nan") for col in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS},
                    "ready_flag": 0,
                    "missing_reason": "symbol_history_missing",
                    "source_window_start": "",
                    "source_window_end": "",
                }
            )
            continue
        rows.append(
            {
                **base,
                **_compute_symbol_behavior(
                    grp,
                    target_ts=target_ts,
                    market_return_20d_by_date=market_return_20d_by_date,
                ),
            }
        )

    out = pd.DataFrame(rows)
    if out.empty:
        return out, {"status": "empty_behavior_rows", "trade_date": str(target_ymd)}
    for col in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS:
        if col not in out.columns:
            out[col] = float("nan")

    ready_count = int(pd.to_numeric(out["ready_flag"], errors="coerce").fillna(0).sum())
    total = int(len(out))
    ratios = {}
    for col in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS:
        ratios[col] = float(pd.to_numeric(out[col], errors="coerce").notna().mean()) if total > 0 else 0.0
    manifest: JsonDict = {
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
        "feature_columns": list(STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS),
    }
    return out, manifest


def refresh_stock_behavior_for_date(
    *,
    trade_date: str,
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
    refresh_reason: str = "",
) -> JsonDict:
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
    manifest_payload: JsonDict = {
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
        "ready_ratio": _float_value(manifest_payload.get("ready_ratio")),
        "symbol_count_total": _int_value(manifest_payload.get("symbol_count_total")),
        "symbol_count_ready": _int_value(manifest_payload.get("symbol_count_ready")),
    }
    pointer_path.write_text(json.dumps(pointer_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    asset_index_refresh = _refresh_stock_behavior_asset_index_best_effort(
        daily_path=daily_path,
        manifest_path=manifest_path,
    )
    return {
        "status": "ready",
        "success": True,
        **pointer_payload,
        "non_null_ratio_by_feature": _json_dict(manifest_payload.get("non_null_ratio_by_feature")),
        "trad_data_asset_index_refresh": asset_index_refresh,
    }


def load_stock_behavior_daily_frame(
    *,
    trade_date: str,
) -> tuple[pd.DataFrame, JsonDict]:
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
    except (OSError, pd.errors.ParserError, UnicodeDecodeError, TypeError, ValueError) as exc:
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
    has_required_columns = _has_required_stock_behavior_columns(out)
    return out, {
        "status": "ready" if has_required_columns else "stale_schema",
        "trade_date": str(target_ymd),
        "path": str(path).replace("\\", "/"),
        "row_count": int(len(out)),
        "has_required_columns": bool(has_required_columns),
    }


def ensure_stock_behavior_ready(
    *,
    required_end_date: str | None,
    allow_refresh: bool = True,
    refresh_reason: str = "",
    lookback_days: int = _DEFAULT_LOOKBACK_DAYS,
) -> JsonDict:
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
) -> JsonDict:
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

    cached_days = set(_list_stock_behavior_days_in_range(start_date=start_ymd, end_date=end_ymd))
    stale_days: list[str] = []
    ready_days_filtered: list[str] = []
    for ymd in expected_days:
        if ymd not in cached_days:
            continue
        frame, diag = load_stock_behavior_daily_frame(trade_date=ymd)
        if not frame.empty and str(diag.get("status") or "") == "ready":
            ready_days_filtered.append(ymd)
        else:
            stale_days.append(ymd)
    ready_days = set(ready_days_filtered)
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
            "stale_schema_days": int(len(stale_days)),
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
        "stale_schema_days": int(len(stale_days)),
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
) -> JsonDict:
    start_ymd = _normalize_yyyymmdd(start_date)
    end_ymd = _normalize_yyyymmdd(end_date)
    all_days = sorted(
        ymd
        for ymd in _list_snapshot_days(end_date=end_ymd, lookback_days=100000)
        if start_ymd <= ymd <= end_ymd
    )
    results: JsonRows = []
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
    "STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS",
    "build_stock_behavior_frame_for_date",
    "refresh_stock_behavior_for_date",
    "load_stock_behavior_daily_frame",
    "ensure_stock_behavior_ready",
    "ensure_stock_behavior_range_ready",
    "backfill_stock_behavior_range",
]

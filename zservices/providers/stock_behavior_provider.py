"""
文件路径：zservices/providers/stock_behavior_provider.py
文件名：stock_behavior_provider.py
文件职责：
- 从正式 `stock_behavior` 派生层读取单票/单日/区间股性特征；
- 供 LGBM 推理、RL observation、后续 compare 诊断复用；
- 只读 derived 层，不在 provider 内隐式刷新数据。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import SupportsFloat, SupportsIndex, SupportsInt, TypeAlias, cast

import numpy as np
import pandas as pd

from zservices.data.stock_behavior_runtime import (
    STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
    load_stock_behavior_daily_frame,
)

FloatLikeValue: TypeAlias = str | bytes | SupportsFloat | SupportsIndex
IntLikeValue: TypeAlias = str | bytes | bytearray | SupportsInt | SupportsIndex


def _normalize_yyyymmdd(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


def _is_supported_scalar(value: object) -> bool:
    if (
        value is None
        or isinstance(
            value,
            (
                str,
                bytes,
                int,
                float,
                date,
                datetime,
                time,
                timedelta,
                Decimal,
                complex,
                np.generic,
                type(pd.NaT),
            ),
        )
    ):
        return True
    return False


def _is_missing_scalar(value: object) -> bool:
    if value is None or value is pd.NaT or value is pd.NA:
        return True
    if not _is_supported_scalar(value):
        return True
    if isinstance(value, float):
        return math.isnan(value)
    if isinstance(value, np.floating):
        return bool(np.isnan(value))
    if isinstance(value, Decimal):
        return value.is_nan()
    return False


def _as_float_like(value: object) -> FloatLikeValue | None:
    if isinstance(value, str | bytes | SupportsFloat | SupportsIndex):
        return value
    return None


def _optional_float(value: object) -> float | None:
    if _is_missing_scalar(value):
        return None
    float_like = _as_float_like(value)
    if float_like is None:
        return None
    try:
        return float(float_like)
    except (TypeError, ValueError):
        return None


def _as_int_like(value: object) -> IntLikeValue | None:
    if isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
        return value
    return None


def _int_or_default(value: object, default: int = 0) -> int:
    if _is_missing_scalar(value):
        return default
    int_like = _as_int_like(value)
    if int_like is None:
        return default
    try:
        return int(int_like)
    except (TypeError, ValueError):
        return default


def _string_or_default(value: object, default: str = "") -> str:
    if _is_missing_scalar(value):
        return default
    text = str(value).strip()
    return text or default


def _series_to_str_dict(row: pd.Series) -> dict[str, object]:
    raw = row.to_dict()
    if not isinstance(raw, dict):
        return {}
    return {str(key): value for key, value in raw.items()}


@dataclass(frozen=True)
class StockBehaviorFeatures:
    amplitude_mean_20d: float | None = None
    gap_up_freq_20d: float | None = None
    limit_up_like_freq_60d: float | None = None
    long_upper_shadow_freq_20d: float | None = None
    long_lower_shadow_freq_20d: float | None = None
    turnover_spike_freq_20d: float | None = None
    return_skew_20d: float | None = None
    crash_tail_ratio_20d: float | None = None
    volume_ratio_10d: float | None = None
    relative_strength_20d: float | None = None
    amount_ratio_10v10: float | None = None
    volume_ratio_10v10: float | None = None
    energy_confirm_uptrend: float | None = None
    energy_stall_risk: float | None = None
    quiet_pullback_quality: float | None = None
    ready_flag: int = 0
    missing_reason: str = ""


def _features_from_payload(payload: dict[str, object]) -> StockBehaviorFeatures:
    return StockBehaviorFeatures(
        amplitude_mean_20d=_optional_float(payload.get("amplitude_mean_20d")),
        gap_up_freq_20d=_optional_float(payload.get("gap_up_freq_20d")),
        limit_up_like_freq_60d=_optional_float(payload.get("limit_up_like_freq_60d")),
        long_upper_shadow_freq_20d=_optional_float(payload.get("long_upper_shadow_freq_20d")),
        long_lower_shadow_freq_20d=_optional_float(payload.get("long_lower_shadow_freq_20d")),
        turnover_spike_freq_20d=_optional_float(payload.get("turnover_spike_freq_20d")),
        return_skew_20d=_optional_float(payload.get("return_skew_20d")),
        crash_tail_ratio_20d=_optional_float(payload.get("crash_tail_ratio_20d")),
        volume_ratio_10d=_optional_float(payload.get("volume_ratio_10d")),
        relative_strength_20d=_optional_float(payload.get("relative_strength_20d")),
        amount_ratio_10v10=_optional_float(payload.get("amount_ratio_10v10")),
        volume_ratio_10v10=_optional_float(payload.get("volume_ratio_10v10")),
        energy_confirm_uptrend=_optional_float(payload.get("energy_confirm_uptrend")),
        energy_stall_risk=_optional_float(payload.get("energy_stall_risk")),
        quiet_pullback_quality=_optional_float(payload.get("quiet_pullback_quality")),
        ready_flag=_int_or_default(payload.get("ready_flag")),
        missing_reason=_string_or_default(payload.get("missing_reason")),
    )


class StockBehaviorProvider:
    def __init__(self) -> None:
        self._day_cache: dict[str, pd.DataFrame] = {}

    def _load_day(self, trade_date: str) -> pd.DataFrame:
        day = _normalize_yyyymmdd(trade_date)
        if not day:
            return pd.DataFrame()
        cached = self._day_cache.get(day)
        if isinstance(cached, pd.DataFrame):
            return cached
        frame, _diag = load_stock_behavior_daily_frame(trade_date=day)
        out = frame if isinstance(frame, pd.DataFrame) else pd.DataFrame()
        self._day_cache[day] = out
        return out

    def build_stock_behavior_feature_frame(
        self,
        *,
        symbol: str,
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        sym = str(symbol or "").strip()
        start = _normalize_yyyymmdd(start_date)
        end = _normalize_yyyymmdd(end_date)
        if not sym or not start or not end:
            return pd.DataFrame()
        start_ts = pd.Timestamp(f"{start[:4]}-{start[4:6]}-{start[6:8]}")
        end_ts = pd.Timestamp(f"{end[:4]}-{end[4:6]}-{end[6:8]}")
        days = pd.date_range(start_ts, end_ts, freq="D")
        rows: list[dict[str, object]] = []
        for day in days:
            ymd = day.strftime("%Y%m%d")
            frame = self._load_day(ymd)
            if frame.empty or "symbol" not in frame.columns:
                continue
            row = frame.loc[frame["symbol"].astype(str) == sym]
            if row.empty:
                continue
            payload = _series_to_str_dict(row.tail(1).iloc[0])
            payload["trade_date"] = _string_or_default(payload.get("trade_date"), day.date().isoformat())
            rows.append(payload)
        if not rows:
            return pd.DataFrame()
        out = pd.DataFrame(rows)
        out["trade_date"] = pd.to_datetime(out["trade_date"], errors="coerce").dt.normalize()
        out = out.dropna(subset=["trade_date"]).drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date")
        return out.set_index("trade_date")

    def attach_stock_behavior_features_to_stock_df(
        self,
        *,
        stock_df: pd.DataFrame,
        symbol: str,
    ) -> pd.DataFrame:
        if stock_df is None or stock_df.empty:
            return stock_df
        if not isinstance(stock_df.index, pd.DatetimeIndex):
            try:
                base = stock_df.copy()
                converted_index = pd.DatetimeIndex(pd.to_datetime(base.index, errors="coerce"))
                valid_mask = converted_index.notna()
                base = base.loc[valid_mask].copy()
                base.index = converted_index[valid_mask]
                stock_df = base
            except (TypeError, ValueError, AttributeError):
                return stock_df
        stock_index = stock_df.index
        if not isinstance(stock_index, pd.DatetimeIndex):
            return stock_df
        start = stock_index.min()
        end = stock_index.max()
        if pd.isna(start) or pd.isna(end):
            return stock_df
        feat = self.build_stock_behavior_feature_frame(
            symbol=str(symbol),
            start_date=pd.Timestamp(start).strftime("%Y%m%d"),
            end_date=pd.Timestamp(end).strftime("%Y%m%d"),
        )
        out = stock_df.copy()
        required_cols = list(STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS) + ["ready_flag", "missing_reason"]
        if feat.empty:
            for col in required_cols:
                if col not in out.columns:
                    out[col] = float("nan") if col != "missing_reason" else ""
            return out
        orig_index = out.index
        out.index = cast(pd.DatetimeIndex, out.index).normalize()
        join_cols = [c for c in required_cols if c in feat.columns]
        out = out.join(feat[join_cols], how="left")
        try:
            if len(out.index) == len(orig_index):
                out.index = orig_index
        except (TypeError, ValueError, AttributeError):
            pass
        return out

    def get_stock_behavior_features(
        self,
        *,
        symbol: str,
        trade_date: str,
    ) -> StockBehaviorFeatures:
        sym = str(symbol or "").strip()
        day = _normalize_yyyymmdd(trade_date)
        if not sym or not day:
            return StockBehaviorFeatures()
        frame = self._load_day(day)
        if frame.empty or "symbol" not in frame.columns:
            return StockBehaviorFeatures()
        row = frame.loc[frame["symbol"].astype(str) == sym]
        if row.empty:
            return StockBehaviorFeatures()
        payload = _series_to_str_dict(row.tail(1).iloc[0])
        return _features_from_payload(payload)


__all__ = [
    "StockBehaviorFeatures",
    "StockBehaviorProvider",
]

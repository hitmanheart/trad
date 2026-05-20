"""
文件路径：zservices/providers/stock_behavior_provider.py
文件名：stock_behavior_provider.py
文件职责：
- 从正式 `stock_behavior` 派生层读取单票/单日/区间股性特征；
- 供 LGBM 推理、RL observation、后续 compare 诊断复用；
- 只读 derived 层，不在 provider 内隐式刷新数据。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from zservices.data.stock_behavior_runtime import (
    STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
    load_stock_behavior_daily_frame,
)


def _normalize_yyyymmdd(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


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
        rows: list[dict[str, Any]] = []
        for day in days:
            ymd = day.strftime("%Y%m%d")
            frame = self._load_day(ymd)
            if frame.empty or "symbol" not in frame.columns:
                continue
            row = frame.loc[frame["symbol"].astype(str) == sym]
            if row.empty:
                continue
            payload = row.tail(1).iloc[0].to_dict()
            payload["trade_date"] = str(payload.get("trade_date") or day.date().isoformat())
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
                base.index = pd.to_datetime(base.index, errors="coerce")
                base = base[~base.index.isna()]
                stock_df = base
            except (TypeError, ValueError, AttributeError):
                return stock_df
        start = stock_df.index.min()
        end = stock_df.index.max()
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
        out.index = out.index.normalize()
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
        last = row.tail(1).iloc[0]
        payload = {}
        for col in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS:
            value = last.get(col)
            payload[col] = float(value) if pd.notna(value) else None
        payload["ready_flag"] = int(last.get("ready_flag") or 0)
        payload["missing_reason"] = str(last.get("missing_reason") or "")
        return StockBehaviorFeatures(**payload)


__all__ = [
    "StockBehaviorFeatures",
    "StockBehaviorProvider",
]

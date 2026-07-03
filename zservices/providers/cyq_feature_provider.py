"""
文件路径：zservices/providers/cyq_feature_provider.py
文件名：cyq_feature_provider.py
文件职责：
- 从本地 SSOT（cyq_perf）为"股票在某日/某段时间"的训练与计划生成构建筹码特征；
- 只读 unified/raw，不触发隐式下载，避免口径漂移；
- 提供轻量缓存，避免同一只股票重复读取 symbol_based 文件。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, cast

import numpy as np
import pandas as pd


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
class StockCyqFeatures:
    cyq_winner_rate: float | None
    cyq_cost_50pct: float | None
    cyq_cost_band_width: float | None
    cyq_price_to_cost50: float | None


class CyqPerfDataManagerLike(Protocol):
    def load_cyq_perf(
        self,
        *,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame: ...


class CyqFeatureProvider:
    """筹码特征提供器（股票 -> cyq_perf 历史 -> 只读特征聚合）。"""

    def __init__(self, udm: CyqPerfDataManagerLike) -> None:
        self._udm = udm
        self._cached_symbol: str | None = None
        self._cached_start: str | None = None
        self._cached_end: str | None = None
        self._cached_df: pd.DataFrame | None = None

    def prepare_range(self, *, symbol: str, start_date: str, end_date: str) -> None:
        sym = str(symbol or "").strip()
        start = _normalize_yyyymmdd(start_date)
        end = _normalize_yyyymmdd(end_date)
        if not sym or not start or not end:
            return
        if (self._cached_symbol, self._cached_start, self._cached_end) == (sym, start, end):
            return

        self._cached_symbol = sym
        self._cached_start = start
        self._cached_end = end
        self._cached_df = pd.DataFrame()

        try:
            df = self._udm.load_cyq_perf(symbol=sym, start_date=start, end_date=end)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            df = pd.DataFrame()
        if not isinstance(df, pd.DataFrame) or df.empty:
            self._cached_df = pd.DataFrame()
            return

        out = df.copy()
        if "trade_date" in out.columns:
            td = pd.to_datetime(out["trade_date"].astype(str), errors="coerce")
            out["date"] = td
            out["trade_date"] = td.dt.strftime("%Y%m%d")
        elif "date" in out.columns:
            out["date"] = pd.to_datetime(out["date"], errors="coerce")
            out["trade_date"] = out["date"].dt.strftime("%Y%m%d")
        else:
            self._cached_df = pd.DataFrame()
            return

        for col in ("winner_rate", "cost_15pct", "cost_50pct", "cost_85pct"):
            if col in out.columns:
                out[col] = pd.to_numeric(out[col], errors="coerce")
        out = out.dropna(subset=["date"])
        self._cached_df = out.reset_index(drop=True)

    def build_stock_cyq_feature_frame(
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

        self.prepare_range(symbol=sym, start_date=start, end_date=end)
        df = self._cached_df if isinstance(self._cached_df, pd.DataFrame) else pd.DataFrame()
        if df.empty:
            return pd.DataFrame()

        idx = pd.to_datetime(df["date"], errors="coerce")
        out = pd.DataFrame(index=idx)
        if "winner_rate" in df.columns:
            out["cyq_winner_rate"] = pd.to_numeric(df["winner_rate"], errors="coerce").to_numpy()
        if "cost_50pct" in df.columns:
            out["cyq_cost_50pct"] = pd.to_numeric(df["cost_50pct"], errors="coerce").to_numpy()
        if {"cost_15pct", "cost_85pct"}.issubset(set(df.columns)):
            out["cyq_cost_band_width"] = (
                pd.to_numeric(df["cost_85pct"], errors="coerce") - pd.to_numeric(df["cost_15pct"], errors="coerce")
            ).round(10).astype(float).to_numpy()
        out_index = pd.DatetimeIndex(out.index)
        valid_mask = out_index.notna()
        out = out.loc[valid_mask].copy()
        out.index = out_index[valid_mask]
        out = out.sort_index()
        return out

    def attach_cyq_features_to_stock_df(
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
            except (RuntimeError, TypeError, ValueError, KeyError, AttributeError):
                return stock_df

        stock_index = stock_df.index
        if not isinstance(stock_index, pd.DatetimeIndex):
            return stock_df
        start = stock_index.min()
        end = stock_index.max()
        if pd.isna(start) or pd.isna(end):
            return stock_df

        start_s = pd.Timestamp(start).strftime("%Y%m%d")
        end_s = pd.Timestamp(end).strftime("%Y%m%d")
        feat = self.build_stock_cyq_feature_frame(symbol=str(symbol), start_date=start_s, end_date=end_s)

        out = stock_df.copy()
        required = ("cyq_winner_rate", "cyq_cost_50pct", "cyq_cost_band_width", "cyq_price_to_cost50")
        if feat is None or feat.empty:
            for col in required:
                if col not in out.columns:
                    out[col] = float("nan")
            return out

        orig_index = out.index
        out.index = cast(pd.DatetimeIndex, out.index).normalize()
        feat2 = feat.copy()
        feat2.index = pd.DatetimeIndex(pd.to_datetime(feat2.index, errors="coerce")).normalize()
        join_cols = [c for c in ("cyq_winner_rate", "cyq_cost_50pct", "cyq_cost_band_width") if c in feat2.columns]
        out = out.join(feat2[join_cols], how="left")

        if "close" in out.columns and "cyq_cost_50pct" in out.columns:
            close = pd.to_numeric(out["close"], errors="coerce")
            cost50 = pd.to_numeric(out["cyq_cost_50pct"], errors="coerce")
            safe_cost50 = cost50.where(cost50.abs() > 1e-12, other=np.nan)
            out["cyq_price_to_cost50"] = (close / safe_cost50 - 1.0).round(10)
        elif "cyq_price_to_cost50" not in out.columns:
            out["cyq_price_to_cost50"] = float("nan")

        try:
            if len(out.index) == len(orig_index):
                out.index = orig_index
        except (RuntimeError, TypeError, ValueError, AttributeError):
            pass
        return out

    def get_stock_cyq_features(
        self,
        *,
        symbol: str,
        trade_date: str,
        last_close: float | None = None,
    ) -> StockCyqFeatures:
        sym = str(symbol or "").strip()
        day = _normalize_yyyymmdd(trade_date)
        if not sym or not day:
            return StockCyqFeatures(None, None, None, None)
        self.prepare_range(symbol=sym, start_date=day, end_date=day)
        df = self._cached_df if isinstance(self._cached_df, pd.DataFrame) else pd.DataFrame()
        if df.empty or "trade_date" not in df.columns:
            return StockCyqFeatures(None, None, None, None)

        row = df[df["trade_date"].astype(str) == str(day)]
        if row.empty:
            return StockCyqFeatures(None, None, None, None)
        last = row.tail(1).iloc[0]
        winner_rate = float(last["winner_rate"]) if "winner_rate" in row.columns and np.isfinite(last.get("winner_rate", np.nan)) else None
        cost_50pct = float(last["cost_50pct"]) if "cost_50pct" in row.columns and np.isfinite(last.get("cost_50pct", np.nan)) else None
        cost_band_width = None
        if {"cost_15pct", "cost_85pct"}.issubset(set(row.columns)):
            low = float(last["cost_15pct"]) if np.isfinite(last.get("cost_15pct", np.nan)) else float("nan")
            high = float(last["cost_85pct"]) if np.isfinite(last.get("cost_85pct", np.nan)) else float("nan")
            if np.isfinite(low) and np.isfinite(high):
                cost_band_width = round(float(high - low), 10)
        price_to_cost50 = None
        if cost_50pct is not None and last_close is not None and abs(float(cost_50pct)) > 1e-12:
            price_to_cost50 = float(float(last_close) / float(cost_50pct) - 1.0)
        return StockCyqFeatures(winner_rate, cost_50pct, cost_band_width, price_to_cost50)

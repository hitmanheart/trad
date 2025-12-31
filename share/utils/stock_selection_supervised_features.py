"""
文件路径：share/utils/stock_selection_supervised_features.py
文件名：stock_selection_supervised_features.py
主要功能/职责：为“监督学习选股”提供统一的特征/标签计算工具（训练与生产共用），严格禁止任何假数据兜底。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd


def normalise_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """把多来源 OHLCV 统一为以日期为 index 的 DataFrame。

    约束：
    - 不生成任何模拟/随机字段；
    - 无法对齐到时间轴时返回空 DF（由上游决定丢弃/空态/fail-fast）。
    """
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()

    work = df.copy()
    if "symbol" in work.columns:
        work["symbol"] = work["symbol"].astype(str)

    # 统一时间轴字段
    if "date" in work.columns:
        work["date"] = pd.to_datetime(work["date"], errors="coerce")
        work = work.dropna(subset=["date"]).set_index("date")
    elif "trade_date" in work.columns:
        work["trade_date"] = pd.to_datetime(work["trade_date"], errors="coerce")
        work = work.dropna(subset=["trade_date"]).set_index("trade_date")
    elif "timestamp" in work.columns:
        work["timestamp"] = pd.to_datetime(work["timestamp"], errors="coerce")
        work = work.dropna(subset=["timestamp"]).set_index("timestamp")
    else:
        if not isinstance(work.index, pd.DatetimeIndex):
            return pd.DataFrame()

    try:
        work.index = pd.to_datetime(work.index, errors="coerce").normalize()
        work = work[~work.index.isna()]
    except Exception:
        return pd.DataFrame()

    for col in ("close", "volume"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    work = work.dropna(subset=["close"])
    work = work.sort_index()
    return work


def build_supervised_features(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    amount_window: int = 60,
    vol_window: int = 20,
    ret_period: int = 20,
) -> dict[str, float] | None:
    """从“截至 as_of_date 的历史”构造监督学习特征。

    返回 None 表示缺数据应丢弃；禁止用默认值伪造特征。
    """
    df = normalise_ohlcv_df(ohlcv_df)
    if df.empty or "close" not in df.columns or "volume" not in df.columns:
        return None

    base_ts = pd.Timestamp(as_of_date).normalize()
    try:
        pos0 = int(df.index.searchsorted(base_ts, side="left"))
    except Exception:
        return None
    if pos0 < 0 or pos0 >= len(df.index):
        return None

    hist = df.iloc[: pos0 + 1].copy()
    hist = hist.dropna(subset=["close", "volume"])
    if hist.empty:
        return None

    amount = (hist["close"] * hist["volume"]).astype(float)
    amount_tail = amount.tail(int(amount_window))
    vol_tail = hist["volume"].tail(int(amount_window))
    if amount_tail.empty or vol_tail.empty:
        return None

    returns = hist["close"].pct_change().dropna()
    vol_slice = returns.tail(int(vol_window))
    if len(vol_slice) < 2:
        return None

    ret_series = hist["close"].pct_change(periods=int(ret_period))
    if ret_series.empty:
        return None
    ret_last = ret_series.iloc[-1]
    if pd.isna(ret_last):
        return None

    features: dict[str, float] = {
        "avg_amount_60d": float(amount_tail.mean()),
        "avg_volume_60d": float(vol_tail.mean()),
        "volatility_20d": float(vol_slice.std(ddof=0)),
        "return_20d": float(ret_last),
    }
    if not all(np.isfinite(v) for v in features.values()):
        return None
    return features


def build_forward_return_label(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    horizon_days: int,
    commission: float,
    slippage: float,
) -> float | None:
    """label：forward return - 成本惩罚（近似口径即可，但必须可追溯、无假数据）。"""
    df = normalise_ohlcv_df(ohlcv_df)
    if df.empty or "close" not in df.columns:
        return None

    base_ts = pd.Timestamp(as_of_date).normalize()
    try:
        pos0 = int(df.index.searchsorted(base_ts, side="left"))
    except Exception:
        return None
    if pos0 < 0 or pos0 >= len(df.index):
        return None

    pos1 = pos0 + int(horizon_days)
    if pos1 <= pos0 or pos1 >= len(df.index):
        return None

    close0 = float(df.iloc[pos0]["close"])
    close1 = float(df.iloc[pos1]["close"])
    if close0 <= 0.0:
        return None

    gross = (close1 / close0) - 1.0
    cost_penalty = 2.0 * float(commission + slippage)
    y = float(gross - cost_penalty)
    if not np.isfinite(y):
        return None
    return y


def parse_date_ymd(s: str) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%d")
    except Exception:
        return None


def safe_float(v: Any) -> float | None:
    try:
        out = float(v)
    except Exception:
        return None
    return out if np.isfinite(out) else None

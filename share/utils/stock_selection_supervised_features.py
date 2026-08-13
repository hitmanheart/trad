"""
文件路径：share/utils/stock_selection_supervised_features.py
文件名：stock_selection_supervised_features.py
主要功能/职责：为"监督学习选股"提供统一的特征/标签计算工具（训练与生产共用），严格禁止任何假数据兜底。
"""

from __future__ import annotations

from datetime import datetime
from typing import SupportsFloat, SupportsIndex

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION
from share.utils.asof_window_utils import slice_history_df_until_as_of
from share.utils.json_mapping import as_json_dict as _json_dict

JsonDict = dict[str, object]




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
        normalized_index = pd.DatetimeIndex(pd.to_datetime(work.index, errors="coerce")).normalize()
        work.index = normalized_index
        work = work[~pd.Series(normalized_index.isna(), index=work.index).to_numpy()]
    except (TypeError, ValueError, KeyError, AttributeError):
        return pd.DataFrame()

    for col in ("close", "volume"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")
    # Optional but useful for "可执行口径" labels (open->open).
    for col in ("open",):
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
    """从"截至 as_of_date 的历史"构造监督学习特征。

    返回 None 表示缺数据应丢弃；禁止用默认值伪造特征。
    """
    df = normalise_ohlcv_df(ohlcv_df)
    if df.empty or "close" not in df.columns or "volume" not in df.columns:
        return None

    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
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

    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
    if hist.empty:
        return None
    pos0 = int(len(hist) - 1)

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


def build_open_to_open_return_label(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    entry_delay_days: int,
    horizon_days: int,
    commission: float,
    slippage: float,
) -> float | None:
    """label（可执行口径）：open(t+entry_delay) -> open(t+entry_delay+horizon) - 成本惩罚。

    语义对齐：
    - 系统回测/执行为 T 日收盘出信号，T+1 开盘成交；
    - 因此选股离线评估应优先使用 open->open 的可执行价格口径。
    """
    df = normalise_ohlcv_df(ohlcv_df)
    if df.empty or "open" not in df.columns:
        return None

    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
    if hist.empty:
        return None
    pos0 = int(len(hist) - 1)

    pos_entry = pos0 + int(entry_delay_days)
    pos_exit = pos_entry + int(horizon_days)
    if pos_entry <= pos0 or pos_exit <= pos_entry:
        return None
    if pos_exit >= len(df.index):
        return None

    open0 = float(df.iloc[pos_entry]["open"])
    open1 = float(df.iloc[pos_exit]["open"])
    if open0 <= 0.0:
        return None

    gross = (open1 / open0) - 1.0
    cost_penalty = 2.0 * float(commission + slippage)
    y = float(gross - cost_penalty)
    if not np.isfinite(y):
        return None
    return y


def calc_max_intraday_drawdown(*, highs: list[float], lows: list[float]) -> float | None:
    """计算窗口内的最大回撤（使用 high/low 近似，facts-only）。

    口径：
    - running_max 用 high 的累积最大值；
    - drawdown = (running_max - low) / running_max；
    - max_drawdown = max(drawdown)；

    返回 None 表示数据不足/不可用（由上游决定回退逻辑）。
    """
    if not highs or not lows:
        return None
    n = int(min(len(highs), len(lows)))
    if n <= 0:
        return None

    running_max = None
    max_dd = 0.0
    saw = False
    for i in range(n):
        try:
            h = float(highs[i])
        except (TypeError, ValueError, OverflowError):
            h = float("nan")
        try:
            low = float(lows[i])
        except (TypeError, ValueError, OverflowError):
            low = float("nan")

        if np.isfinite(h) and h > 0.0:
            running_max = h if running_max is None else float(max(float(running_max), float(h)))
        if running_max is None or not (np.isfinite(float(running_max)) and float(running_max) > 0.0):
            continue
        if not np.isfinite(low):
            continue
        dd = (float(running_max) - float(low)) / float(running_max)
        if not np.isfinite(dd):
            continue
        saw = True
        if dd < 0.0:
            dd = 0.0
        if float(dd) > float(max_dd):
            max_dd = float(dd)

    return float(max_dd) if saw and np.isfinite(float(max_dd)) else None


def build_risk_adjusted_open_to_open_return_label(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    entry_delay_days: int,
    horizon_days: int,
    commission: float,
    slippage: float,
    epsilon: float = 0.005,
) -> float | None:
    """风险调整标签：label = forward_return / max(max_intraday_drawdown, epsilon)。

    - forward_return 复用 open->open 可执行口径（含成本惩罚）。
    - max_intraday_drawdown 使用 high/low 近似；缺 high/low 时回退到 raw forward_return。
    """
    y = build_open_to_open_return_label(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        entry_delay_days=int(entry_delay_days),
        horizon_days=int(horizon_days),
        commission=float(commission),
        slippage=float(slippage),
    )
    if y is None:
        return None

    df = normalise_ohlcv_df(ohlcv_df)
    if df.empty or "high" not in df.columns or "low" not in df.columns:
        # facts-only fallback
        return float(y)

    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
    if hist.empty:
        return float(y)
    pos0 = int(len(hist) - 1)

    pos_entry = pos0 + int(entry_delay_days)
    pos_exit = pos_entry + int(horizon_days)
    if pos_entry <= pos0 or pos_exit <= pos_entry or pos_exit >= len(df.index):
        return None

    win = df.iloc[pos_entry : pos_exit + 1].copy()
    if win.empty:
        return float(y)

    if "high" not in win.columns or "low" not in win.columns:
        return float(y)
    highs = pd.to_numeric(win["high"], errors="coerce").astype(float).tolist()
    lows = pd.to_numeric(win["low"], errors="coerce").astype(float).tolist()
    max_dd = calc_max_intraday_drawdown(highs=highs, lows=lows)
    if max_dd is None:
        return float(y)

    denom = max(float(max_dd), float(epsilon))
    if denom <= 0.0 or not np.isfinite(denom):
        return float(y)

    out = float(float(y) / float(denom))
    return out if np.isfinite(out) else None


DEFAULT_LGBM_RANKER_LABEL_FAMILY_BY_TRADER: dict[str, str] = {
    "stable": "quality_guard_v2",
    "trend": "trend_retention_v2",
    "opportunistic": "asymmetric_offense_v2",
    "explorer": "explorer_repair_horizon_confirmation_v1",
}

MULTI_HORIZON_RANKER_LABEL_FAMILIES: frozenset[str] = frozenset(
    {
        "style_horizon_weighting_v1",
        "opportunistic_style_horizon_weighting_v1",
        "explorer_repair_horizon_confirmation_v1",
        "explorer_repair_short_confirmation_v1",
        "explorer_repair_max20_confirmation_v1",
        "stable_compounding_consistency_v1",
        "stable_compounding_quality_floor_v1",
        "stable_short_mid_confirmation_floor_v1",
        "stable_high_certainty_trade_quality_v1",
        "stable_positive_rate_return_floor_v1",
        "stable_return_first_compounding_v1",
        "stable_mid_short_return_confirmation_v1",
        "stable_profit_capture_no_cap_v1",
    }
)

FORMAL_MULTI_HORIZON_RANKER_LABEL_FAMILIES: frozenset[str] = frozenset(
    {
        "explorer_repair_horizon_confirmation_v1",
        "stable_compounding_consistency_v1",
        "stable_compounding_quality_floor_v1",
        "stable_short_mid_confirmation_floor_v1",
        "stable_high_certainty_trade_quality_v1",
        "stable_positive_rate_return_floor_v1",
        "stable_return_first_compounding_v1",
        "stable_mid_short_return_confirmation_v1",
        "stable_profit_capture_no_cap_v1",
    }
)

MULTI_HORIZON_RANKER_LABEL_DEFAULTS: dict[str, JsonDict] = {
    "opportunistic_style_horizon_weighting_v1": {
        "return_horizon_weights": {"5d": 0.30, "10d": 0.35, "20d": 0.25, "60d": 0.10},
        "drawdown_penalty_weights": {"20d": 0.45, "60d": 0.55},
        "terminal_loss_penalty_weights": {"20d": 0.40, "60d": 0.60},
        "hard_risk_guards": {
            "20d_return_floor": -0.12,
            "60d_return_floor": -0.20,
            "20d_max_drawdown_ceiling": 0.25,
            "60d_max_drawdown_ceiling": 0.35,
        },
    },
    "explorer_repair_horizon_confirmation_v1": {
        "return_horizon_weights": {"5d": 0.05, "10d": 0.35, "20d": 0.45, "60d": 0.15},
        "drawdown_penalty_weights": {"10d": 0.15, "20d": 0.60, "60d": 0.25},
        "terminal_loss_penalty_weights": {"10d": 0.15, "20d": 0.65, "60d": 0.20},
        "hard_risk_guards": {
            "10d_return_floor": -0.02,
            "20d_return_floor": -0.02,
            "60d_return_floor": -0.08,
            "10d_max_drawdown_ceiling": 0.16,
            "20d_max_drawdown_ceiling": 0.18,
            "60d_max_drawdown_ceiling": 0.28,
        },
    },
    # Research-only paired control. It changes only the return-horizon emphasis
    # from the formal explorer label and deliberately preserves all risk terms.
    "explorer_repair_short_confirmation_v1": {
        "return_horizon_weights": {"5d": 0.15, "10d": 0.35, "20d": 0.35, "60d": 0.15},
        "drawdown_penalty_weights": {"10d": 0.15, "20d": 0.60, "60d": 0.25},
        "terminal_loss_penalty_weights": {"10d": 0.15, "20d": 0.65, "60d": 0.20},
        "hard_risk_guards": {
            "10d_return_floor": -0.02,
            "20d_return_floor": -0.02,
            "60d_return_floor": -0.08,
            "10d_max_drawdown_ceiling": 0.16,
            "20d_max_drawdown_ceiling": 0.18,
            "60d_max_drawdown_ceiling": 0.28,
        },
    },
    # Research-only paired control. It preserves the formal explorer label's
    # relative 5d/10d/20d emphasis while removing every 60d outcome term.
    "explorer_repair_max20_confirmation_v1": {
        "return_horizon_weights": {
            "5d": 0.058823529411764705,
            "10d": 0.4117647058823529,
            "20d": 0.5294117647058824,
        },
        "drawdown_penalty_weights": {"10d": 0.20, "20d": 0.80},
        "terminal_loss_penalty_weights": {"10d": 0.1875, "20d": 0.8125},
        "hard_risk_guards": {
            "10d_return_floor": -0.02,
            "20d_return_floor": -0.02,
            "10d_max_drawdown_ceiling": 0.16,
            "20d_max_drawdown_ceiling": 0.18,
        },
    },
    "stable_compounding_consistency_v1": {
        "return_horizon_weights": {"5d": 0.10, "10d": 0.20, "20d": 0.35, "60d": 0.35},
        "drawdown_penalty_weights": {"20d": 0.45, "60d": 0.55},
        "terminal_loss_penalty_weights": {"20d": 0.35, "60d": 0.65},
        "hard_risk_guards": {
            "20d_return_floor": -0.08,
            "60d_return_floor": -0.12,
            "20d_max_drawdown_ceiling": 0.18,
            "60d_max_drawdown_ceiling": 0.24,
        },
    },
    "stable_compounding_quality_floor_v1": {
        "return_horizon_weights": {"5d": 0.05, "10d": 0.15, "20d": 0.35, "60d": 0.45},
        "drawdown_penalty_weights": {"20d": 0.40, "60d": 0.60},
        "terminal_loss_penalty_weights": {"20d": 0.30, "60d": 0.70},
        "hard_risk_guards": {
            "20d_return_floor": 0.02,
            "60d_return_floor": 0.06,
            "20d_max_drawdown_ceiling": 0.16,
            "60d_max_drawdown_ceiling": 0.22,
        },
    },
    "stable_short_mid_confirmation_floor_v1": {
        "return_horizon_weights": {"5d": 0.12, "10d": 0.23, "20d": 0.35, "60d": 0.30},
        "drawdown_penalty_weights": {"10d": 0.25, "20d": 0.35, "60d": 0.40},
        "terminal_loss_penalty_weights": {"5d": 0.15, "10d": 0.20, "20d": 0.30, "60d": 0.35},
        "hard_risk_guards": {
            "5d_return_floor": -0.03,
            "10d_return_floor": -0.02,
            "20d_return_floor": 0.02,
            "60d_return_floor": 0.06,
            "10d_max_drawdown_ceiling": 0.16,
            "20d_max_drawdown_ceiling": 0.18,
            "60d_max_drawdown_ceiling": 0.24,
        },
    },
    "stable_high_certainty_trade_quality_v1": {
        "return_horizon_weights": {"5d": 0.20, "10d": 0.35, "20d": 0.35, "60d": 0.10},
        "return_reward_caps": {"5d": 0.015, "10d": 0.030, "20d": 0.050, "60d": 0.080},
        "drawdown_penalty_weights": {"5d": 0.10, "10d": 0.30, "20d": 0.40, "60d": 0.20},
        "terminal_loss_penalty_weights": {"5d": 0.15, "10d": 0.25, "20d": 0.35, "60d": 0.25},
        "hard_risk_guards": {
            "5d_return_floor": -0.01,
            "10d_return_floor": -0.01,
            "20d_return_floor": 0.00,
            "60d_return_floor": -0.03,
            "5d_max_drawdown_ceiling": 0.06,
            "10d_max_drawdown_ceiling": 0.08,
            "20d_max_drawdown_ceiling": 0.12,
            "60d_max_drawdown_ceiling": 0.18,
        },
    },
    "stable_positive_rate_return_floor_v1": {
        "return_horizon_weights": {"5d": 0.15, "10d": 0.30, "20d": 0.35, "60d": 0.20},
        "return_reward_caps": {"5d": 0.035, "10d": 0.060, "20d": 0.100, "60d": 0.160},
        "drawdown_penalty_weights": {"5d": 0.06, "10d": 0.18, "20d": 0.26, "60d": 0.14},
        "terminal_loss_penalty_weights": {"5d": 0.10, "10d": 0.18, "20d": 0.25, "60d": 0.18},
        "hard_risk_guards": {
            "5d_return_floor": -0.02,
            "10d_return_floor": -0.015,
            "20d_return_floor": -0.005,
            "60d_return_floor": -0.04,
            "5d_max_drawdown_ceiling": 0.08,
            "10d_max_drawdown_ceiling": 0.10,
            "20d_max_drawdown_ceiling": 0.14,
            "60d_max_drawdown_ceiling": 0.22,
        },
    },
    "stable_return_first_compounding_v1": {
        "return_horizon_weights": {"5d": 0.05, "10d": 0.20, "20d": 0.45, "60d": 0.30},
        "drawdown_penalty_weights": {"20d": 0.18, "60d": 0.18},
        "terminal_loss_penalty_weights": {"20d": 0.12, "60d": 0.12},
        "hard_risk_guards": {
            "20d_return_floor": -0.03,
            "60d_return_floor": -0.06,
            "20d_max_drawdown_ceiling": 0.20,
            "60d_max_drawdown_ceiling": 0.28,
        },
    },
    "stable_mid_short_return_confirmation_v1": {
        "return_horizon_weights": {"5d": 0.08, "10d": 0.32, "20d": 0.40, "60d": 0.20},
        "drawdown_penalty_weights": {"10d": 0.08, "20d": 0.16, "60d": 0.10},
        "terminal_loss_penalty_weights": {"10d": 0.08, "20d": 0.12, "60d": 0.08},
        "hard_risk_guards": {
            "10d_return_floor": -0.025,
            "20d_return_floor": -0.02,
            "60d_return_floor": -0.07,
            "10d_max_drawdown_ceiling": 0.14,
            "20d_max_drawdown_ceiling": 0.18,
            "60d_max_drawdown_ceiling": 0.28,
        },
    },
    "stable_profit_capture_no_cap_v1": {
        "return_horizon_weights": {"5d": 0.15, "10d": 0.25, "20d": 0.40, "60d": 0.20},
        "drawdown_penalty_weights": {"5d": 0.03, "10d": 0.08, "20d": 0.13, "60d": 0.06},
        "terminal_loss_penalty_weights": {"5d": 0.04, "10d": 0.07, "20d": 0.10, "60d": 0.06},
        "hard_risk_guards": {
            "5d_return_floor": -0.04,
            "10d_return_floor": -0.035,
            "20d_return_floor": -0.03,
            "60d_return_floor": -0.08,
            "5d_max_drawdown_ceiling": 0.12,
            "10d_max_drawdown_ceiling": 0.16,
            "20d_max_drawdown_ceiling": 0.22,
            "60d_max_drawdown_ceiling": 0.32,
        },
    },
}


def is_multi_horizon_ranker_label_family(label_family: str) -> bool:
    family = str(label_family or "").strip().lower()
    return family in MULTI_HORIZON_RANKER_LABEL_FAMILIES


def requires_experimental_multi_horizon_label_gate(label_family: str) -> bool:
    family = str(label_family or "").strip().lower()
    return is_multi_horizon_ranker_label_family(family) and family not in FORMAL_MULTI_HORIZON_RANKER_LABEL_FAMILIES


def calc_terminal_loss_penalty(*, ret_open_h: float) -> float:
    """终点亏损惩罚：负收益越大，惩罚越重。"""
    try:
        ret_v = float(ret_open_h)
    except (TypeError, ValueError, OverflowError):
        ret_v = 0.0
    if not np.isfinite(ret_v):
        ret_v = 0.0
    return float(max(-float(ret_v), 0.0))


def calc_deep_loss_penalty(*, ret_open_h: float, threshold: float = 0.03) -> float:
    """终点深亏惩罚：超过阈值后追加更重惩罚。"""
    try:
        ret_v = float(ret_open_h)
    except (TypeError, ValueError, OverflowError):
        ret_v = 0.0
    if not np.isfinite(ret_v):
        ret_v = 0.0
    return float(max(-float(ret_v) - float(threshold), 0.0))


def calc_positive_retention_ratio(*, ret_open_h: float, mfe_open_h: float | None, epsilon: float = 0.005) -> float:
    """正收益保留率：窗口内最好涨幅最后真正留下了多少。"""
    try:
        ret_v = float(ret_open_h)
    except (TypeError, ValueError, OverflowError):
        ret_v = 0.0
    try:
        mfe_v = float(mfe_open_h) if mfe_open_h is not None else 0.0
    except (TypeError, ValueError, OverflowError):
        mfe_v = 0.0
    if not np.isfinite(ret_v):
        ret_v = 0.0
    if not np.isfinite(mfe_v):
        mfe_v = 0.0
    kept = max(float(ret_v), 0.0)
    denom = max(float(mfe_v), float(epsilon))
    out = float(kept / denom)
    return float(min(max(out, 0.0), 1.5)) if np.isfinite(out) else 0.0


def calc_max_adverse_excursion_rate(*, entry_open: float, lows: list[float]) -> float | None:
    """最大不利波动（MAE）占 entry_open 的比例，返回正数风险幅度。"""
    try:
        entry = float(entry_open)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(entry) or entry <= 0.0:
        return None

    low_values = [float(x) for x in list(lows or []) if safe_float(x) is not None]
    if not low_values:
        return None
    worst_low = min(low_values)
    out = max((float(entry) - float(worst_low)) / float(entry), 0.0)
    return float(out) if np.isfinite(out) else None


def calc_max_favorable_excursion_rate(*, entry_open: float, highs: list[float]) -> float | None:
    """最大有利波动（MFE）占 entry_open 的比例，返回正数弹性幅度。"""
    try:
        entry = float(entry_open)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(entry) or entry <= 0.0:
        return None

    high_values = [float(x) for x in list(highs or []) if safe_float(x) is not None]
    if not high_values:
        return None
    best_high = max(high_values)
    out = max((float(best_high) - float(entry)) / float(entry), 0.0)
    return float(out) if np.isfinite(out) else None


def calc_retrace_from_mfe(*, ret_open_h: float, mfe_open_h: float | None) -> float:
    """计算从窗口内最佳浮盈回落到最终 exit 收益的回吐幅度。"""
    try:
        ret_v = float(ret_open_h)
    except (TypeError, ValueError, OverflowError):
        ret_v = 0.0
    try:
        mfe_v = float(mfe_open_h) if mfe_open_h is not None else 0.0
    except (TypeError, ValueError, OverflowError):
        mfe_v = 0.0
    if not np.isfinite(ret_v):
        ret_v = 0.0
    if not np.isfinite(mfe_v):
        mfe_v = 0.0
    return float(max(float(mfe_v) - max(float(ret_v), 0.0), 0.0))


def build_ranker_label_from_window(
    *,
    label_family: str,
    open_entry: float,
    open_exit: float,
    highs: list[float] | None,
    lows: list[float] | None,
    commission: float,
    slippage: float,
    epsilon: float = 0.005,
    tail_risk_threshold: float = 0.08,
) -> float | None:
    """从 entry/exit/high/low 窗口构造 LGBMRanker 用的单标量标签。"""
    try:
        entry = float(open_entry)
        exit_ = float(open_exit)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (np.isfinite(entry) and np.isfinite(exit_)) or entry <= 0.0:
        return None

    gross = (float(exit_) / float(entry)) - 1.0
    ret_open_h = float(gross - 2.0 * float(commission + slippage))
    if not np.isfinite(ret_open_h):
        return None

    family = str(label_family or "raw_return_v1").strip().lower()
    mae_open_h = calc_max_adverse_excursion_rate(entry_open=float(entry), lows=list(lows or []))
    mfe_open_h = calc_max_favorable_excursion_rate(entry_open=float(entry), highs=list(highs or []))
    mae = float(mae_open_h) if mae_open_h is not None and np.isfinite(float(mae_open_h)) else None
    mfe = float(mfe_open_h) if mfe_open_h is not None and np.isfinite(float(mfe_open_h)) else 0.0
    retrace = calc_retrace_from_mfe(ret_open_h=ret_open_h, mfe_open_h=mfe)
    big_gain_bonus = max(float(ret_open_h) - 0.03, 0.0)
    terminal_loss_penalty = calc_terminal_loss_penalty(ret_open_h=ret_open_h)
    deep_loss_penalty = calc_deep_loss_penalty(ret_open_h=ret_open_h, threshold=0.03)
    retention_ratio = calc_positive_retention_ratio(ret_open_h=ret_open_h, mfe_open_h=mfe, epsilon=epsilon)

    if family in {"raw_return_v1", "open_open_return_v1"}:
        out = float(ret_open_h)
    elif family == "efficiency_v1":
        if mae is None:
            out = float(ret_open_h)
        else:
            out = float(ret_open_h / max(float(mae), float(epsilon)))
    elif family == "trend_keep_v1":
        if mae is None:
            out = float(ret_open_h)
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(ret_open_h + 0.15 * float(mfe) - 1.10 * float(mae) - 0.75 * float(tail_excess))
    elif family == "controlled_offensive_v1":
        if mae is None:
            out = float(ret_open_h + 0.25 * float(mfe))
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(ret_open_h + 0.35 * float(mfe) - 0.60 * float(mae) - 1.50 * float(tail_excess))
    elif family == "exploration_balance_v1":
        if mae is None:
            out = float(ret_open_h + 0.20 * float(mfe))
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(ret_open_h + 0.25 * float(mfe) - 0.35 * float(mae) - 0.50 * float(tail_excess))
    elif family == "quality_guard_v1":
        if mae is None:
            out = float(ret_open_h + 0.05 * max(float(ret_open_h), 0.0))
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.08 * float(max(ret_open_h, 0.0))
                + 0.08 * float(mfe)
                - 0.95 * float(mae)
                - 1.55 * float(tail_excess)
                - 0.55 * float(retrace)
            )
    elif family == "trend_retention_v1":
        if mae is None:
            out = float(ret_open_h + 0.18 * float(mfe))
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.22 * float(mfe)
                + 0.10 * float(max(ret_open_h, 0.0))
                - 0.72 * float(mae)
                - 0.95 * float(tail_excess)
                - 0.85 * float(retrace)
            )
    elif family == "conviction_offense_v1":
        if mae is None:
            out = float(ret_open_h + 0.28 * float(mfe) + 0.45 * float(big_gain_bonus))
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.32 * float(mfe)
                + 0.85 * float(big_gain_bonus)
                - 0.48 * float(mae)
                - 1.15 * float(tail_excess)
                - 0.32 * float(retrace)
            )
    elif family == "exploration_quality_v1":
        if mae is None:
            out = float(ret_open_h + 0.24 * float(mfe) + 0.30 * float(big_gain_bonus))
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.28 * float(mfe)
                + 0.45 * float(big_gain_bonus)
                - 0.38 * float(mae)
                - 0.85 * float(tail_excess)
                - 0.28 * float(retrace)
            )
    elif family == "quality_guard_v2":
        if mae is None:
            out = float(
                ret_open_h
                + 0.06 * float(max(ret_open_h, 0.0))
                - 1.20 * float(terminal_loss_penalty)
                - 1.75 * float(deep_loss_penalty)
            )
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.08 * float(max(ret_open_h, 0.0))
                + 0.05 * float(mfe)
                - 1.05 * float(mae)
                - 1.70 * float(tail_excess)
                - 0.72 * float(retrace)
                - 1.20 * float(terminal_loss_penalty)
                - 1.85 * float(deep_loss_penalty)
            )
    elif family == "trend_retention_v2":
        if mae is None:
            out = float(
                ret_open_h
                + 0.16 * float(mfe)
                + 0.16 * float(retention_ratio)
                - 0.95 * float(terminal_loss_penalty)
                - 1.35 * float(deep_loss_penalty)
            )
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.20 * float(mfe)
                + 0.18 * float(retention_ratio)
                - 0.62 * float(mae)
                - 1.05 * float(tail_excess)
                - 1.08 * float(retrace)
                - 0.95 * float(terminal_loss_penalty)
                - 1.45 * float(deep_loss_penalty)
            )
    elif family == "asymmetric_offense_v2":
        if mae is None:
            out = float(
                ret_open_h
                + 0.42 * float(mfe)
                + 1.00 * float(big_gain_bonus)
                - 0.90 * float(terminal_loss_penalty)
                - 1.90 * float(deep_loss_penalty)
            )
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.40 * float(mfe)
                + 1.00 * float(big_gain_bonus)
                + 0.10 * float(retention_ratio)
                - 0.42 * float(mae)
                - 1.25 * float(tail_excess)
                - 0.30 * float(retrace)
                - 0.95 * float(terminal_loss_penalty)
                - 1.95 * float(deep_loss_penalty)
            )
    elif family == "front_row_drawdown_guard_v1":
        if mae is None:
            out = float(
                ret_open_h
                + 0.30 * float(mfe)
                + 0.72 * float(big_gain_bonus)
                + 0.08 * float(retention_ratio)
                - 1.20 * float(terminal_loss_penalty)
                - 2.45 * float(deep_loss_penalty)
                - 0.72 * float(retrace)
            )
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.30 * float(mfe)
                + 0.72 * float(big_gain_bonus)
                + 0.08 * float(retention_ratio)
                - 0.78 * float(mae)
                - 2.20 * float(tail_excess)
                - 0.92 * float(retrace)
                - 1.20 * float(terminal_loss_penalty)
                - 2.55 * float(deep_loss_penalty)
            )
    elif family == "discovery_balance_v2":
        if mae is None:
            out = float(
                ret_open_h
                + 0.32 * float(mfe)
                + 0.55 * float(big_gain_bonus)
                - 0.82 * float(terminal_loss_penalty)
                - 1.65 * float(deep_loss_penalty)
            )
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.30 * float(mfe)
                + 0.55 * float(big_gain_bonus)
                + 0.08 * float(retention_ratio)
                - 0.34 * float(mae)
                - 0.95 * float(tail_excess)
                - 0.36 * float(retrace)
                - 0.82 * float(terminal_loss_penalty)
                - 1.70 * float(deep_loss_penalty)
            )
    elif family == "structural_repair_v1":
        if mae is None:
            out = float(
                ret_open_h
                + 0.18 * float(mfe)
                + 0.12 * float(retention_ratio)
                + 0.10 * float(big_gain_bonus)
                - 1.05 * float(terminal_loss_penalty)
                - 2.05 * float(deep_loss_penalty)
            )
        else:
            tail_excess = max(float(mae) - float(tail_risk_threshold), 0.0)
            out = float(
                ret_open_h
                + 0.16 * float(mfe)
                + 0.18 * float(retention_ratio)
                + 0.10 * float(big_gain_bonus)
                - 0.58 * float(mae)
                - 1.45 * float(tail_excess)
                - 0.62 * float(retrace)
                - 1.05 * float(terminal_loss_penalty)
                - 2.10 * float(deep_loss_penalty)
            )
    else:
        out = float(ret_open_h)
    return float(out) if np.isfinite(out) else None


def build_ranker_label_from_multi_horizon_outcomes(
    *,
    label_family: str,
    future_returns_by_horizon: dict[str | int, float],
    future_max_drawdowns_by_horizon: dict[str | int, float] | None = None,
    return_horizon_weights: dict[str | int, float] | None = None,
    drawdown_penalty_weights: dict[str | int, float] | None = None,
    terminal_loss_penalty_weights: dict[str | int, float] | None = None,
    hard_risk_guards: dict[str, float] | None = None,
) -> float | None:
    """从多周期 future outcome 聚合单标量标签。

    当前用于多周期 trader 标签族的最小能力：
    - 输入直接消费 `future_returns_by_horizon / future_max_drawdowns_by_horizon`
    - 支持按 `label_family` 固定不同的收益权重、回撤惩罚和硬风险线
    - 不改默认 trader baseline label family；只有显式 override/preset 才会启用
    - 若关键 horizon 缺失，则返回 None，禁止伪造多周期标签
    """
    family = str(label_family or "").strip().lower()
    if not is_multi_horizon_ranker_label_family(family):
        return None

    def _normalize_horizon_key(raw: str | int) -> str:
        if isinstance(raw, int):
            return f"{int(raw)}d"
        text = str(raw or "").strip().lower()
        if not text:
            return ""
        if text.endswith("d"):
            return text
        try:
            return f"{int(text)}d"
        except (TypeError, ValueError, OverflowError):
            return text

    def _numeric(value: object) -> float | None:
        return safe_float(value)

    def _positive_numeric(value: object) -> float | None:
        parsed = safe_float(value)
        return parsed if parsed is not None and parsed > 0.0 else None

    norm_returns = {
        _normalize_horizon_key(key): parsed
        for key, val in dict(future_returns_by_horizon or {}).items()
        for parsed in [_numeric(val)]
        if _normalize_horizon_key(key) and parsed is not None
    }
    norm_drawdowns = {
        _normalize_horizon_key(key): parsed
        for key, val in dict(future_max_drawdowns_by_horizon or {}).items()
        for parsed in [_numeric(val)]
        if _normalize_horizon_key(key) and parsed is not None
    }

    family_defaults = dict(MULTI_HORIZON_RANKER_LABEL_DEFAULTS.get(family) or {})
    resolved_return_weights = {
        _normalize_horizon_key(key): parsed
        for key, val in dict(
            return_horizon_weights
            or _json_dict(family_defaults.get("return_horizon_weights"))
            or {"5d": 0.30, "10d": 0.35, "20d": 0.25, "60d": 0.10}
        ).items()
        for parsed in [_positive_numeric(val)]
        if _normalize_horizon_key(key) and parsed is not None
    }
    resolved_drawdown_weights = {
        _normalize_horizon_key(key): parsed
        for key, val in dict(
            drawdown_penalty_weights
            or _json_dict(family_defaults.get("drawdown_penalty_weights"))
            or {"20d": 0.45, "60d": 0.55}
        ).items()
        for parsed in [_positive_numeric(val)]
        if _normalize_horizon_key(key) and parsed is not None
    }
    resolved_terminal_loss_weights = {
        _normalize_horizon_key(key): parsed
        for key, val in dict(
            terminal_loss_penalty_weights
            or _json_dict(family_defaults.get("terminal_loss_penalty_weights"))
            or {"20d": 0.40, "60d": 0.60}
        ).items()
        for parsed in [_positive_numeric(val)]
        if _normalize_horizon_key(key) and parsed is not None
    }
    required_return_horizons = sorted(resolved_return_weights.keys())
    if any(h not in norm_returns for h in required_return_horizons):
        return None
    resolved_return_reward_caps = {
        _normalize_horizon_key(key): parsed
        for key, val in _json_dict(family_defaults.get("return_reward_caps")).items()
        for parsed in [_positive_numeric(val)]
        if _normalize_horizon_key(key) and parsed is not None
    }

    fallback_guards = {
        "20d_return_floor": -0.12,
        "60d_return_floor": -0.20,
        "20d_max_drawdown_ceiling": 0.25,
        "60d_max_drawdown_ceiling": 0.35,
    }
    family_guard_defaults = _json_dict(family_defaults.get("hard_risk_guards"))
    guards = dict(family_guard_defaults if family_defaults else fallback_guards)
    guards.update(
        {
            str(key): parsed
            for key, val in family_guard_defaults.items()
            for parsed in [_numeric(val)]
            if str(key or "").strip() and parsed is not None
        }
    )
    guards.update(
        {
            str(key): parsed
            for key, val in dict(hard_risk_guards or {}).items()
            for parsed in [_numeric(val)]
            if str(key or "").strip() and parsed is not None
        }
    )

    weighted_return = float(
        sum(
            min(float(norm_returns[horizon]), float(resolved_return_reward_caps.get(horizon, float("inf")))) * float(weight)
            for horizon, weight in resolved_return_weights.items()
        )
    )
    drawdown_penalty = float(
        sum(
            float(norm_drawdowns.get(horizon, 0.0)) * float(weight)
            for horizon, weight in resolved_drawdown_weights.items()
        )
    )
    terminal_loss_penalty = float(
        sum(
            calc_terminal_loss_penalty(ret_open_h=float(norm_returns.get(horizon, 0.0))) * float(weight)
            for horizon, weight in resolved_terminal_loss_weights.items()
        )
    )

    hard_penalty = 0.0
    guard_horizons = sorted(
        {
            str(key).split("_", 1)[0]
            for key in guards
            if str(key).endswith(("_return_floor", "_max_drawdown_ceiling"))
            and str(key).split("_", 1)[0]
        }
    )
    for horizon in guard_horizons:
        ret_floor = safe_float(guards.get(f"{horizon}_return_floor"))
        ret_value = safe_float(norm_returns.get(horizon))
        if ret_floor is not None and ret_value is not None and ret_value < ret_floor:
            hard_penalty += float(ret_floor - ret_value) * 4.0
        dd_ceiling = safe_float(guards.get(f"{horizon}_max_drawdown_ceiling"))
        dd_value = safe_float(norm_drawdowns.get(horizon))
        if dd_ceiling is not None and dd_value is not None and dd_value > dd_ceiling:
            hard_penalty += float(dd_value - dd_ceiling) * 4.0

    out = float(weighted_return - drawdown_penalty - terminal_loss_penalty - hard_penalty)
    return float(out) if np.isfinite(out) else None


def resolve_ranker_label_maturity_horizon_days(*, label_family: str, fallback_horizon_days: int) -> int:
    """Return the longest realized outcome horizon needed before a label is usable."""
    fallback = max(1, int(fallback_horizon_days))
    family = str(label_family or "").strip().lower()
    if not is_multi_horizon_ranker_label_family(family):
        return fallback

    defaults = _json_dict(MULTI_HORIZON_RANKER_LABEL_DEFAULTS.get(family))
    horizons: set[int] = {fallback}

    def _collect(mapping: object) -> None:
        for raw_key in _json_dict(mapping):
            text = str(raw_key or "").split("_", 1)[0].strip().lower()
            if text.endswith("d"):
                text = text[:-1]
            try:
                value = int(text)
            except (TypeError, ValueError, OverflowError):
                continue
            if value > 0:
                horizons.add(value)

    _collect(defaults.get("return_horizon_weights"))
    _collect(defaults.get("drawdown_penalty_weights"))
    _collect(defaults.get("terminal_loss_penalty_weights"))
    _collect(defaults.get("hard_risk_guards"))
    return max(horizons)


def resolve_ranker_label_lookahead_trading_days(
    *,
    trader_type: str,
    horizon_days: int,
    entry_delay_days: int = 1,
    label_spec_overrides: object = None,
) -> int:
    """Resolve the T+1-aware maturity cutoff from the effective label family."""
    label_spec = get_default_lgbm_ranker_label_spec(
        trader_type=str(trader_type),
        horizon_days=int(horizon_days),
    )
    overrides = _json_dict(label_spec_overrides)
    label_family_override = str(overrides.get("label_family") or "").strip()
    if label_family_override:
        label_spec["label_family"] = label_family_override
    maturity_horizon = resolve_ranker_label_maturity_horizon_days(
        label_family=str(label_spec.get("label_family") or "raw_return_v1"),
        fallback_horizon_days=int(horizon_days),
    )
    return int(max(0, int(entry_delay_days)) + maturity_horizon)


def get_default_lgbm_ranker_label_spec(
    *,
    trader_type: str,
    horizon_days: int,
    industry_neutral_label: bool = True,
    epsilon: float = 0.005,
) -> JsonDict:
    """返回 4 类 trader 的默认 LGBM 标签规格。"""
    tt = str(trader_type or "stable").strip().lower() or "stable"
    family = str(DEFAULT_LGBM_RANKER_LABEL_FAMILY_BY_TRADER.get(tt, "raw_return_v1"))
    tail_risk_threshold_map = {
        "stable": 0.05,
        "trend": 0.07,
        "opportunistic": 0.10,
        "explorer": 0.12,
    }
    prefix = "industry_neutral_" if bool(industry_neutral_label) else ""
    label_version = f"{STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION}_{prefix}{family}_h{int(horizon_days)}"
    return {
        "trader_type": tt,
        "label_family": family,
        "label_version": label_version,
        "industry_neutral_label": bool(industry_neutral_label),
        "label_epsilon": float(epsilon),
        "tail_risk_threshold": float(tail_risk_threshold_map.get(tt, 0.08)),
    }


def neutralize_labels_by_industry(*, labels: dict[str, float], industry_map: dict[str, str]) -> dict[str, float]:
    """截面标签行业中性化：label_neutral = label - industry_mean。

    Facts-only 约束：
    - 缺 industry 的股票不参与中性化（保持原 label）。
    - 某行业只有 1 只股票时不做中性化（避免"单样本=0"造成信号损失）。
    """
    if not labels:
        return {}
    out = {str(k): float(v) for k, v in labels.items() if str(k).strip() and np.isfinite(float(v))}
    if not out:
        return {}

    by_ind: dict[str, list[float]] = {}
    for sym, y in out.items():
        ind = str((industry_map or {}).get(str(sym), "") or "").strip()
        if not ind:
            continue
        by_ind.setdefault(ind, []).append(float(y))

    ind_mean: dict[str, float] = {}
    for ind, ys in by_ind.items():
        ys2 = [float(x) for x in ys if np.isfinite(float(x))]
        if len(ys2) < 2:
            continue
        ind_mean[str(ind)] = float(sum(ys2) / float(len(ys2)))

    neutral: dict[str, float] = {}
    for sym, y in out.items():
        ind = str((industry_map or {}).get(str(sym), "") or "").strip()
        if not ind or ind not in ind_mean:
            neutral[str(sym)] = float(y)
            continue
        neutral[str(sym)] = float(float(y) - float(ind_mean[ind]))
    return neutral


def parse_date_ymd(s: str) -> datetime | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%d")
    except ValueError:
        return None


def safe_float(v: object) -> float | None:
    if not isinstance(v, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        out = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if np.isfinite(out) else None

"""
文件路径：share/utils/stock_selection_feature_builders.py
文件名：stock_selection_feature_builders.py
文件职责：
- 中性命名正式实现入口：为"截面选股（含 LGBMRanker）"提供当前正式特征构建函数；
- 当前正式特征集版本由 `share/contracts/model_version_contracts.py` 中
  `STOCK_SELECTION_LGBM_FEATURE_SET_VERSION=stock_selection_features_v11_1_energy_profile_trader_specific` 定义；
- 只基于已有 SSOT 行情字段（OHLCV），不引入外部数据源，不做假数据兜底；
- 缺关键字段/数据不足则返回 None（由上游丢弃或降级）。
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Mapping
from typing import SupportsFloat, SupportsIndex, cast

import numpy as np
import pandas as pd

from share.contracts.sector_moneyflow_feature_contracts import SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES
from share.utils.asof_window_utils import slice_history_df_until_as_of

STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE = "stock_selection_features_v7_sector_resonance_candidate"
STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE = "stock_selection_features_v8_large_order_flow_candidate"
STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE = "stock_selection_features_v9_structure_intent_candidate"
STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE = (
    "stock_selection_features_v10_1_market_heat_plus_structure_candidate"
)
STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE = (
    "stock_selection_features_v10_2a_market_heat_candidate"
)
STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE = (
    "stock_selection_features_v10_2b_structure_candidate"
)
STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT = (
    "stock_selection_features_v11_structure_stable_heat"
)
STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE = (
    "stock_selection_features_v11_1_energy_profile_candidate"
)
STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC = (
    "stock_selection_features_v11_1_energy_profile_trader_specific"
)
SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "sector_heat_persistence_3d",
    "sector_heat_persistence_7d",
    "sector_heat_persistence_10d",
    "sector_heat_persistence_20d",
    "sector_heat_3d_signal",
    "sector_heat_5d_signal",
    "sector_heat_7d_signal",
    "sector_heat_10d_signal",
    "sector_heat_20d_signal",
    "sector_heat_resonance_score",
)
LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "large_order_buy_ratio",
    "large_order_net_buy_ratio",
    "large_order_net_buy_amount",
)
STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "structure_pullback_quality",
    "structure_distribution_risk_score",
)
MARKET_HEAT_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "relative_strength_20d",
    "volume_ratio_10d",
)
MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "relative_strength_20d",
    "volume_ratio_10d",
    "structure_pullback_quality",
    "structure_distribution_risk_score",
)
ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    "amount_ratio_10v10",
    "volume_ratio_10v10",
    "energy_confirm_uptrend",
    "energy_stall_risk",
    "quiet_pullback_quality",
)
MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES: tuple[str, ...] = (
    *MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES,
    *ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES,
)


def _normalise_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    # 惰性导入，避免 `share.contracts -> feature_builders -> supervised_features`
    # 在直 import research service 时形成循环导入。
    from share.utils.stock_selection_supervised_features import normalise_ohlcv_df

    return normalise_ohlcv_df(df)


def build_stock_selection_features_v2(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    amount_window: int = 60,
    vol_window: int = 20,
    ret_windows: tuple[int, ...] = (5, 10, 20, 60),
    atr_window: int = 20,
) -> dict[str, float] | None:
    """v2 特征：在 v1(4个特征)基础上扩展一些常见、低风险的量价/波动特征。"""
    df = _normalise_ohlcv_df(ohlcv_df)
    if df.empty:
        return None

    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
    if hist.empty:
        return None

    # Required: close/volume for amount and return-based features.
    if "close" not in hist.columns or "volume" not in hist.columns:
        return None

    hist = hist.dropna(subset=["close", "volume"])
    if hist.empty:
        return None

    close = pd.to_numeric(hist["close"], errors="coerce").astype(float)
    vol = pd.to_numeric(hist["volume"], errors="coerce").astype(float)
    if close.empty or vol.empty:
        return None

    amount = close * vol
    amount_tail = amount.tail(int(amount_window))
    vol_tail = vol.tail(int(amount_window))
    if amount_tail.empty or vol_tail.empty:
        return None

    rets_1d = close.pct_change().dropna()
    vol_slice = rets_1d.tail(int(vol_window))
    if len(vol_slice) < 2:
        return None

    feats: dict[str, float] = {
        # v1 features (保持同名，便于复用旧 pipeline / 兼容)
        "avg_amount_60d": float(amount_tail.mean()),
        "avg_volume_60d": float(vol_tail.mean()),
        "volatility_20d": float(vol_slice.std(ddof=0)),
        "return_20d": float(close.pct_change(periods=20).iloc[-1]),
    }

    # Extra returns
    for w in ret_windows:
        if int(w) <= 0:
            continue
        s = close.pct_change(periods=int(w))
        if s.empty:
            return None
        v = float(s.iloc[-1])
        if not np.isfinite(v):
            return None
        feats[f"return_{int(w)}d"] = float(v)

    # ATR-like (requires high/low if present)
    if {"high", "low", "close"}.issubset(set(hist.columns)):
        high = pd.to_numeric(hist["high"], errors="coerce").astype(float)
        low = pd.to_numeric(hist["low"], errors="coerce").astype(float)
        prev_close = close.shift(1)
        tr = pd.concat(
            [
                (high - low).abs(),
                (high - prev_close).abs(),
                (low - prev_close).abs(),
            ],
            axis=1,
        ).max(axis=1)
        atr = tr.rolling(int(atr_window)).mean()
        v = float(atr.iloc[-1]) if not atr.empty else float("nan")
        if np.isfinite(v):
            feats["atr_20d"] = float(v)

    if not all(np.isfinite(v) for v in feats.values()):
        return None
    return feats


JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(k): v for k, v in value.items()}


def _safe_get(d: Mapping[str, object], k: str, default: float = 0.0) -> float:
    value = d.get(k, default)
    if value is None or value == "":
        return float(default)
    out = _safe_float(value)
    if not np.isfinite(out):
        return float(default)
    return float(out)


def _safe_float(v: object) -> float:
    if not isinstance(v, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return float("nan")
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return float("nan")
    return float(x) if np.isfinite(x) else float("nan")


def build_stock_selection_features_v3(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    # 基本面（daily_basic SSOT 快照行）
    fundamental_row: Mapping[str, object] | None = None,
    # 行业编码（由训练侧落盘的 mapping 推理复用）
    industry_code: int | float | None = None,
    # 融资融券（margin SSOT 快照）
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    # A5: sector（同花顺板块；可选增量特征，不破坏旧口径）
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
) -> dict[str, float] | None:
    """v3 特征：在 v2 量价/波动特征基础上，追加"估值/市值 + 行业 + 融资情绪"。

    设计约束（SSOT / 防脑裂）：
    - 仍以 v2 的 OHLCV 事实为基础（缺关键行情字段仍返回 None）。
    - 基本面/行业/margin 缺失时，不造假兜底：对应列为 NaN（由 LightGBM 处理）。
    """
    base = build_stock_selection_features_v2(ohlcv_df=ohlcv_df, as_of_date=as_of_date)
    if base is None:
        return None

    feats: dict[str, float] = dict(base)

    # --- A1: fundamental (daily_basic snapshot) ---
    fr = _dict_or_empty(fundamental_row)
    feats["pe_ttm"] = _safe_float(fr.get("pe_ttm"))
    feats["pb"] = _safe_float(fr.get("pb"))
    feats["ps_ttm"] = _safe_float(fr.get("ps_ttm"))
    feats["dv_ttm"] = _safe_float(fr.get("dv_ttm"))
    feats["turnover_rate_f"] = _safe_float(fr.get("turnover_rate_f"))

    total_mv = _safe_float(fr.get("total_mv"))
    circ_mv2 = _safe_float(fr.get("circ_mv"))

    feats["total_mv_log"] = float("nan") if not (np.isfinite(total_mv) and total_mv > 0.0) else float(math.log(total_mv))
    feats["circ_mv_log"] = float("nan") if not (np.isfinite(circ_mv2) and circ_mv2 > 0.0) else float(math.log(circ_mv2))

    # --- A2: industry ---
    # 兼容迁移：若上游已切到 THS 板块映射，但仍复用 industry_code 这一旧特征名，
    # 则允许用 sector_code 回填 industry_code（避免强制改一大片调用方）。
    if industry_code is None and sector_code is not None:
        industry_code = sector_code
    ind = _safe_float(industry_code)
    feats["industry_code"] = float("nan") if not np.isfinite(ind) else float(ind)

    # --- A2b: sector (incremental) ---
    sp = _safe_float(sector_pct_change)
    feats["sector_pct_change"] = float("nan") if not np.isfinite(sp) else float(sp)
    st = _safe_float(sector_turnover_rate)
    feats["sector_turnover_rate"] = float("nan") if not np.isfinite(st) else float(st)
    sc = _safe_float(sector_count)
    feats["sector_count"] = float("nan") if not np.isfinite(sc) else float(sc)

    # --- A3: margin ---
    mb = _safe_float(margin_balance)
    cmv = _safe_float(circ_mv) if circ_mv is not None else circ_mv2
    feats["margin_balance_ratio"] = (
        float(mb / cmv) if (np.isfinite(mb) and np.isfinite(cmv) and cmv > 0.0 and mb >= 0.0) else float("nan")
    )

    chg = float("nan")
    if margin_buy_hist and len(margin_buy_hist) >= 6:
        try:
            b0 = _safe_float(margin_buy_hist[0])  # 5d ago (oldest)
            b1 = _safe_float(margin_buy_hist[-1])  # today (latest)
            if np.isfinite(b0) and np.isfinite(b1) and b0 > 0.0:
                chg = float(b1 / b0 - 1.0)
        except (TypeError, ValueError, OverflowError):
            chg = float("nan")
    feats["margin_buy_chg_5d"] = float(chg) if np.isfinite(chg) else float("nan")

    return feats


def build_stock_selection_features_v4(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    # v3 inputs
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    # A5: sector（同花顺板块；可选增量特征，不破坏旧口径）
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    # A4: 财务指标 PIT（fina_indicator 的 as-of 对齐行）
    fina_indicator_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """v4 特征：在 v3 基础上追加"财务指标（季报，PIT 对齐）"。

    设计约束：
    - PIT 对齐必须由上游保证（ann_date <= as_of_date），本函数只做数值落盘；
    - 财务指标缺失时不造假兜底：对应列为 NaN（由 LightGBM 处理）。
    """
    feats = build_stock_selection_features_v3(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
    )
    if feats is None:
        return None

    fr = _dict_or_empty(fina_indicator_row)
    feats["roe"] = _safe_float(fr.get("roe"))
    feats["gross_margin"] = _safe_float(fr.get("gross_margin"))
    feats["debt_to_assets"] = _safe_float(fr.get("debt_to_assets"))
    feats["ocf_to_or"] = _safe_float(fr.get("ocf_to_or"))
    feats["current_ratio"] = _safe_float(fr.get("current_ratio"))
    return feats


def _extract_hist_until_as_of(*, ohlcv_df: pd.DataFrame, as_of_date: str) -> pd.DataFrame | None:
    df = _normalise_ohlcv_df(ohlcv_df)
    if df.empty:
        return None
    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
    return hist if not hist.empty else None


def _resolve_market_env_feature_row(market_env_row: Mapping[str, object] | None) -> dict[str, float]:
    from share.contracts.market_env_contracts import (
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        build_market_env_probability_observation_features,
    )

    payload = _dict_or_empty(market_env_row)
    direct_vals = []
    for col in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES:
        v = _safe_float(payload.get(col))
        direct_vals.append(v)
    if any(np.isfinite(v) for v in direct_vals):
        return {
            str(name): float(val) if np.isfinite(val) else float("nan")
            for name, val in zip(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES, direct_vals, strict=True)
        }

    probability_distribution = payload.get("probability_distribution")
    if not isinstance(probability_distribution, Mapping):
        probability_distribution = payload.get("market_env_probability_distribution")
    if not isinstance(probability_distribution, Mapping):
        probability_distribution = payload.get("market_env_probability_distribution_json")
        if isinstance(probability_distribution, str):
            try:
                probability_distribution = json.loads(probability_distribution)
            except (TypeError, ValueError, json.JSONDecodeError):
                probability_distribution = None
    values = build_market_env_probability_observation_features(
        probability_distribution=dict(probability_distribution) if isinstance(probability_distribution, Mapping) else None,
        market_env_confidence=_safe_float(payload.get("market_env_confidence")),
        market_trend_direction=str(payload.get("market_trend_direction") or ""),
        market_volatility_state=str(payload.get("market_volatility_state") or ""),
        drawdown_from_60d_high=_safe_float(payload.get("drawdown_from_60d_high")),
        rally_from_60d_low=_safe_float(payload.get("rally_from_60d_low")),
    )
    return {
        str(name): float(values[idx])
        for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
    }


def build_stock_selection_features_v5(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_net_amount_rate: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_net_amount_rate: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    concept_net_amount_per_company: float | None = None,
    sector_heat_level_code: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    industry_moneyflow_strength: float | None = None,
    concept_moneyflow_strength: float | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    feats = build_stock_selection_features_v4(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
    )
    if feats is None:
        return None

    hist = _extract_hist_until_as_of(ohlcv_df=ohlcv_df, as_of_date=as_of_date)
    if hist is None or hist.empty:
        return None

    if "close" not in hist.columns or "volume" not in hist.columns:
        return None
    close = pd.to_numeric(hist["close"], errors="coerce").astype(float)
    high = pd.to_numeric(hist["high"], errors="coerce").astype(float) if "high" in hist.columns else close
    volume = pd.to_numeric(hist["volume"], errors="coerce").astype(float)
    if close.empty or volume.empty:
        return None
    rets = close.pct_change().replace([np.inf, -np.inf], np.nan)

    ma5 = close.rolling(5).mean()
    ma20 = close.rolling(20).mean()
    ma60 = close.rolling(60).mean()
    feats["ma_spread_5_20"] = _safe_float((ma5.iloc[-1] / ma20.iloc[-1] - 1.0) if len(ma20) else float("nan"))
    feats["ma_spread_20_60"] = _safe_float((ma20.iloc[-1] / ma60.iloc[-1] - 1.0) if len(ma60) else float("nan"))
    recent10 = rets.tail(10).dropna()
    feats["trend_persistence_10d"] = float((recent10 > 0.0).mean()) if not recent10.empty else float("nan")
    high20 = high.rolling(20).max()
    feats["pullback_from_20d_high"] = _safe_float((close.iloc[-1] / high20.iloc[-1] - 1.0) if len(high20) else float("nan"))

    recent5 = rets.tail(5).dropna()
    feats["upside_capture_5d"] = float(recent5.clip(lower=0.0).mean()) if not recent5.empty else float("nan")
    feats["downside_capture_5d"] = (
        float((-recent5.clip(upper=0.0)).mean()) if not recent5.empty else float("nan")
    )
    recent_path = close.tail(6)
    if len(recent_path) >= 6 and float(recent_path.iloc[0]) > 0.0:
        path_ret = recent_path / float(recent_path.iloc[0]) - 1.0
        mfe = float(pd.to_numeric(path_ret.iloc[1:], errors="coerce").max())
        mae = abs(float(pd.to_numeric(path_ret.iloc[1:], errors="coerce").min()))
    else:
        mfe = float("nan")
        mae = float("nan")
    feats["mfe_5d"] = float(mfe) if np.isfinite(mfe) else float("nan")
    feats["mae_5d"] = float(mae) if np.isfinite(mae) else float("nan")
    feats["profit_loss_asymmetry_5d"] = (
        float(mfe / (mae + 1e-6))
        if np.isfinite(mfe) and np.isfinite(mae)
        else float("nan")
    )

    feats["industry_net_amount"] = _safe_float(industry_net_amount)
    feats["industry_net_amount_rate"] = _safe_float(industry_net_amount_rate)
    feats["industry_flow_balance_ratio"] = _safe_float(industry_flow_balance_ratio)
    feats["industry_net_amount_per_company"] = _safe_float(industry_net_amount_per_company)
    feats["concept_net_amount"] = _safe_float(concept_net_amount)
    feats["concept_net_amount_rate"] = _safe_float(concept_net_amount_rate)
    feats["concept_flow_balance_ratio"] = _safe_float(concept_flow_balance_ratio)
    feats["concept_net_amount_per_company"] = _safe_float(concept_net_amount_per_company)
    feats["sector_heat_level_code"] = _safe_float(sector_heat_level_code)
    feats["sector_heat_strength"] = _safe_float(sector_heat_strength)
    feats["sector_heat_persistence"] = _safe_float(sector_heat_persistence)
    feats["sector_breadth_ratio"] = _safe_float(sector_breadth_ratio)
    feats["sector_concentration_hhi"] = _safe_float(sector_concentration_hhi)
    feats["industry_moneyflow_strength"] = _safe_float(industry_moneyflow_strength)
    feats["concept_moneyflow_strength"] = _safe_float(concept_moneyflow_strength)

    for key, value in _resolve_market_env_feature_row(market_env_row).items():
        feats[str(key)] = float(value) if np.isfinite(value) else float("nan")

    sbr = _dict_or_empty(stock_behavior_row)
    for col in (
        "amplitude_mean_20d",
        "gap_up_freq_20d",
        "limit_up_like_freq_60d",
        "long_upper_shadow_freq_20d",
        "long_lower_shadow_freq_20d",
        "turnover_spike_freq_20d",
        "return_skew_20d",
        "crash_tail_ratio_20d",
    ):
        feats[col] = _safe_float(sbr.get(col))

    return feats


def build_stock_selection_features_v6(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    sector_heat_level_code: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    feats = build_stock_selection_features_v5(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
        industry_net_amount=industry_net_amount,
        industry_flow_balance_ratio=industry_flow_balance_ratio,
        industry_net_amount_per_company=industry_net_amount_per_company,
        concept_net_amount=concept_net_amount,
        concept_flow_balance_ratio=concept_flow_balance_ratio,
        sector_heat_level_code=sector_heat_level_code,
        sector_heat_strength=sector_heat_strength,
        sector_heat_persistence=sector_heat_persistence,
        sector_breadth_ratio=sector_breadth_ratio,
        sector_concentration_hhi=sector_concentration_hhi,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    for key in SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES:
        feats.pop(key, None)
    return feats


def build_stock_selection_features_v7_sector_resonance_candidate(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    sector_resonance_row: Mapping[str, object] | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """v7 candidate = v6 formal base + S2 sector resonance shadow features.

    This function is candidate-only. It does not change the formal v6 feature set or registry.
    """

    feats = build_stock_selection_features_v6(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
        industry_net_amount=industry_net_amount,
        industry_flow_balance_ratio=industry_flow_balance_ratio,
        industry_net_amount_per_company=industry_net_amount_per_company,
        concept_net_amount=concept_net_amount,
        concept_flow_balance_ratio=concept_flow_balance_ratio,
        sector_heat_strength=sector_heat_strength,
        sector_heat_persistence=sector_heat_persistence,
        sector_breadth_ratio=sector_breadth_ratio,
        sector_concentration_hhi=sector_concentration_hhi,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.pop("sector_heat_level_code", None)
    row = _dict_or_empty(sector_resonance_row)
    for key in SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES:
        feats[key] = _safe_float(row.get(key))
    return feats


def _resolve_large_order_flow_features(fund_flow_row: Mapping[str, object] | None) -> dict[str, float]:
    row = _dict_or_empty(fund_flow_row)
    buy_lg = _safe_float(row.get("buy_lg_amount"))
    buy_elg = _safe_float(row.get("buy_elg_amount"))
    sell_lg = _safe_float(row.get("sell_lg_amount"))
    sell_elg = _safe_float(row.get("sell_elg_amount"))
    amount_cols = (
        "buy_sm_amount",
        "sell_sm_amount",
        "buy_md_amount",
        "sell_md_amount",
        "buy_lg_amount",
        "sell_lg_amount",
        "buy_elg_amount",
        "sell_elg_amount",
    )
    total_amount = sum(
        float(v)
        for v in (_safe_float(row.get(col)) for col in amount_cols)
        if np.isfinite(v) and v > 0.0
    )
    large_buy = sum(float(v) for v in (buy_lg, buy_elg) if np.isfinite(v) and v > 0.0)
    large_sell = sum(float(v) for v in (sell_lg, sell_elg) if np.isfinite(v) and v > 0.0)
    net_buy = float(large_buy - large_sell)
    denom = float(total_amount)
    return {
        "large_order_buy_ratio": float(large_buy / denom) if denom > 0.0 else float("nan"),
        "large_order_net_buy_ratio": float(net_buy / denom) if denom > 0.0 else float("nan"),
        "large_order_net_buy_amount": float(net_buy) if np.isfinite(net_buy) else float("nan"),
    }


def build_stock_selection_features_v8_large_order_flow_candidate(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    sector_heat_level_code: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    fund_flow_row: Mapping[str, object] | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """v8 candidate = v6 formal base + S4 large-order fund-flow fields."""

    feats = build_stock_selection_features_v6(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
        industry_net_amount=industry_net_amount,
        industry_flow_balance_ratio=industry_flow_balance_ratio,
        industry_net_amount_per_company=industry_net_amount_per_company,
        concept_net_amount=concept_net_amount,
        concept_flow_balance_ratio=concept_flow_balance_ratio,
        sector_heat_level_code=sector_heat_level_code,
        sector_heat_strength=sector_heat_strength,
        sector_heat_persistence=sector_heat_persistence,
        sector_breadth_ratio=sector_breadth_ratio,
        sector_concentration_hhi=sector_concentration_hhi,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.update(_resolve_large_order_flow_features(fund_flow_row))
    return feats


def _resolve_structure_intent_features(structure_intent_row: Mapping[str, object] | None) -> dict[str, float]:
    row = _dict_or_empty(structure_intent_row)
    raw_scores = row.get("structure_scores")
    scores = _dict_or_empty(raw_scores) if isinstance(raw_scores, Mapping) else row
    return {
        "structure_pullback_quality": _safe_float(scores.get("pullback_quality")),
        "structure_distribution_risk_score": _safe_float(scores.get("distribution_risk_score")),
    }


def _resolve_market_heat_plus_structure_candidate_features(
    *,
    stock_behavior_row: Mapping[str, object] | None,
    market_env_row: Mapping[str, object] | None,
    structure_intent_row: Mapping[str, object] | None,
) -> dict[str, float]:
    sbr = _dict_or_empty(stock_behavior_row)
    out = {
        "relative_strength_20d": _safe_float(sbr.get("relative_strength_20d")),
        "volume_ratio_10d": _safe_float(sbr.get("volume_ratio_10d")),
    }
    out.update(_resolve_structure_intent_features(structure_intent_row))
    return out


def _resolve_energy_profile_candidate_features(stock_behavior_row: Mapping[str, object] | None) -> dict[str, float]:
    sbr = _dict_or_empty(stock_behavior_row)
    return {
        "amount_ratio_10v10": _safe_float(sbr.get("amount_ratio_10v10")),
        "volume_ratio_10v10": _safe_float(sbr.get("volume_ratio_10v10")),
        "energy_confirm_uptrend": _safe_float(sbr.get("energy_confirm_uptrend")),
        "energy_stall_risk": _safe_float(sbr.get("energy_stall_risk")),
        "quiet_pullback_quality": _safe_float(sbr.get("quiet_pullback_quality")),
    }


def build_stock_selection_features_v9_structure_intent_candidate(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    sector_heat_level_code: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    structure_intent_row: Mapping[str, object] | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """v9 candidate = v6 formal base + structure_intent research-only scores."""

    feats = build_stock_selection_features_v6(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
        industry_net_amount=industry_net_amount,
        industry_flow_balance_ratio=industry_flow_balance_ratio,
        industry_net_amount_per_company=industry_net_amount_per_company,
        concept_net_amount=concept_net_amount,
        concept_flow_balance_ratio=concept_flow_balance_ratio,
        sector_heat_level_code=sector_heat_level_code,
        sector_heat_strength=sector_heat_strength,
        sector_heat_persistence=sector_heat_persistence,
        sector_breadth_ratio=sector_breadth_ratio,
        sector_concentration_hhi=sector_concentration_hhi,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.update(_resolve_structure_intent_features(structure_intent_row))
    return feats


def build_stock_selection_features_v10_1_market_heat_plus_structure_candidate(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    sector_heat_level_code: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    structure_intent_row: Mapping[str, object] | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """v10 candidate = v6 formal base + market heat/location facts + structure candidate scores."""

    feats = build_stock_selection_features_v6(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
        industry_net_amount=industry_net_amount,
        industry_flow_balance_ratio=industry_flow_balance_ratio,
        industry_net_amount_per_company=industry_net_amount_per_company,
        concept_net_amount=concept_net_amount,
        concept_flow_balance_ratio=concept_flow_balance_ratio,
        sector_heat_level_code=sector_heat_level_code,
        sector_heat_strength=sector_heat_strength,
        sector_heat_persistence=sector_heat_persistence,
        sector_breadth_ratio=sector_breadth_ratio,
        sector_concentration_hhi=sector_concentration_hhi,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.update(
        _resolve_market_heat_plus_structure_candidate_features(
            stock_behavior_row=stock_behavior_row,
            market_env_row=market_env_row,
            structure_intent_row=structure_intent_row,
        )
    )
    return feats


def build_stock_selection_features_v11_1_energy_profile_candidate(
    *,
    ohlcv_df: pd.DataFrame,
    as_of_date: str,
    fundamental_row: Mapping[str, object] | None = None,
    industry_code: int | float | None = None,
    margin_balance: float | None = None,
    circ_mv: float | None = None,
    margin_buy_hist: list[float] | None = None,
    sector_code: int | float | None = None,
    sector_pct_change: float | None = None,
    sector_turnover_rate: float | None = None,
    sector_count: int | float | None = None,
    fina_indicator_row: Mapping[str, object] | None = None,
    industry_net_amount: float | None = None,
    industry_flow_balance_ratio: float | None = None,
    industry_net_amount_per_company: float | None = None,
    concept_net_amount: float | None = None,
    concept_flow_balance_ratio: float | None = None,
    sector_heat_level_code: float | None = None,
    sector_heat_strength: float | None = None,
    sector_heat_persistence: float | None = None,
    sector_breadth_ratio: float | None = None,
    sector_concentration_hhi: float | None = None,
    structure_intent_row: Mapping[str, object] | None = None,
    market_env_row: Mapping[str, object] | None = None,
    stock_behavior_row: Mapping[str, object] | None = None,
) -> dict[str, float] | None:
    """v11.1 candidate = current v11 feature surface + stock_behavior energy profile candidates."""

    feats = build_stock_selection_features_v10_1_market_heat_plus_structure_candidate(
        ohlcv_df=ohlcv_df,
        as_of_date=as_of_date,
        fundamental_row=fundamental_row,
        industry_code=industry_code,
        margin_balance=margin_balance,
        circ_mv=circ_mv,
        margin_buy_hist=margin_buy_hist,
        sector_code=sector_code,
        sector_pct_change=sector_pct_change,
        sector_turnover_rate=sector_turnover_rate,
        sector_count=sector_count,
        fina_indicator_row=fina_indicator_row,
        industry_net_amount=industry_net_amount,
        industry_flow_balance_ratio=industry_flow_balance_ratio,
        industry_net_amount_per_company=industry_net_amount_per_company,
        concept_net_amount=concept_net_amount,
        concept_flow_balance_ratio=concept_flow_balance_ratio,
        sector_heat_level_code=sector_heat_level_code,
        sector_heat_strength=sector_heat_strength,
        sector_heat_persistence=sector_heat_persistence,
        sector_breadth_ratio=sector_breadth_ratio,
        sector_concentration_hhi=sector_concentration_hhi,
        structure_intent_row=structure_intent_row,
        market_env_row=market_env_row,
        stock_behavior_row=stock_behavior_row,
    )
    if feats is None:
        return None
    feats.update(_resolve_energy_profile_candidate_features(stock_behavior_row))
    return feats


def build_stock_selection_features_v11_1_energy_profile_trader_specific(
    **kwargs: object,
) -> dict[str, float] | None:
    """v11.1 formal surface; per-trader enable/disable is handled by feature scope."""

    builder = cast(
        Callable[..., dict[str, float] | None],
        build_stock_selection_features_v11_1_energy_profile_candidate,
    )
    return builder(**kwargs)


__all__ = [
    "ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES",
    "LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES",
    "MARKET_HEAT_CANDIDATE_FEATURE_NAMES",
    "MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES",
    "MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES",
    "SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES",
    "STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE",
    "STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE",
    "STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE",
    "STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT",
    "STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE",
    "STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC",
    "STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES",
    "build_stock_selection_features_v6",
    "build_stock_selection_features_v10_1_market_heat_plus_structure_candidate",
    "build_stock_selection_features_v11_1_energy_profile_candidate",
    "build_stock_selection_features_v11_1_energy_profile_trader_specific",
    "build_stock_selection_features_v9_structure_intent_candidate",
]

# 文件路径：zservices/market_env/training_runtime.py
# 文件名：training_runtime.py
# 主要职责：MarketEnv 训练运行时（生产训练运行时）。
#
# 约束：
# - 只做"可回放事实落盘"（manifest/history），不产生任何假训练产物；
# - 不触网取数；不使用随机/合成行情；
# - 后续要接入真实训练时，必须以本地 SSOT 数据源为唯一输入，并把产物路径/版本写入同一份 manifest。
#
# 当前实现：真实训练（本地指数 SSOT -> 版本化模型产物）
# - 输入严格限制为本地指数 OHLCV；缺失则 fail-fast；
# - 训练随机性允许存在但必须可追溯（seed 落盘到 manifest/history）；
# - 产物写入 `models/registry/models/*.pkl` 并注册版本；label_mapping 必须可解释且写入产物与 manifest。
#
# 正式 market_env 日级事实缓存说明（供 RL 训练优先复用，避免每次逐日重算）：
# - 最新指针：`runtime_data/market_env_daily_facts_last.json`
# - 数据目录：`runtime_data/market_env_daily_facts/`
from __future__ import annotations

import hashlib
import itertools
import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, SupportsInt

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    MARKET_ENV_FEATURE_PROFILE_VERSION,
    MARKET_ENV_MANIFEST_SCHEMA_VERSION,
    MARKET_ENV_MODEL_FAMILY_VERSION,
)
from share.types.market_environment_types import MarketEnvironment
from share.utils.utc_time import utc_now
from zcore.market_env.feature_engineering import FeatureConfig, MarketFeatureEngineer
from zcore.market_env.ml_models import KMeansTransformerModel, ModelConfig
from zinfra.logging import get_logger
from zservices.market_env.daily_facts_runtime import (
    _sanitize_index_daily_ohlcv_frame,
    write_market_env_daily_facts_artifacts,
)
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW,
    build_market_env_feature_inventory,
    get_market_env_model_feature_names,
    market_state_features_to_vector,
    normalize_market_env_feature_profile,
)
from zservices.market_env.model_management import ModelRegistry, ModelVersion

logger = get_logger(__name__)

_RECOVERABLE_TORCH_SEED_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    AttributeError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


@dataclass
class MarketEnvTrainingRunManifest:
    """MarketEnv 训练运行清单（facts-only）。"""

    job_id: str
    created_at_utc: str
    status: str  # running | completed | failed
    window_days: int  # requested window_days
    actual_window_days: int | None
    primary_index: str | None
    index_universe: list[str] | None
    as_of_date: str | None
    data_start_date: str | None
    data_end_date: str | None
    sampling_strategy: str | None
    trigger_source: str
    seed: int
    training_sample_count: int | None
    model_type: str | None
    model_version_id: str | None
    model_path: str | None
    label_mapping: dict[str, str] | None
    cluster_stats: JsonDict | None
    metrics: JsonDict | None
    metadata: JsonDict


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _int_or_zero(value: object) -> int:
    if isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return 0
    return 0


def _int_or_default(value: object, default: int) -> int:
    if isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return int(default)
    return int(default)


def _append_history(history_path: Path, entry: JsonDict, max_keep: int = 200) -> None:
    history: JsonRows
    if history_path.exists():
        try:
            raw_history = json.loads(history_path.read_text(encoding="utf-8"))
            history = [_dict_or_empty(item) for item in raw_history] if isinstance(raw_history, list) else []
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            history = []
    else:
        history = []

    # Migration cleanup:
    # - Old placeholder runs may have status=not_implemented. They are not replayable
    #   and confuse Web display, so we drop them on the next real append.
    cleaned: JsonRows = []
    for x in history:
        if not isinstance(x, dict):
            continue
        row = _dict_or_empty(x)
        if str(row.get("status") or "").lower() == "not_implemented":
            continue
        cleaned.append(row)
    history = cleaned

    history.append(dict(entry))
    if len(history) > max_keep:
        history = history[-max_keep:]

    history_path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _hash_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _hash_dataframe_for_training(df: pd.DataFrame) -> str:
    """用于版本/训练事实记录的轻量 data hash（确定性，避免全量序列化）。"""
    if df.empty:
        return _hash_bytes(b"empty")
    cols = [c for c in ("date", "close", "open", "high", "low", "volume") if c in df.columns]
    sample = df[cols].head(128).to_csv(index=False).encode("utf-8")
    shape = f"{df.shape[0]}x{df.shape[1]}".encode()
    return _hash_bytes(shape + b"|" + sample)


def _finite_float(value: object) -> float | None:
    if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not np.isfinite(out):
        return None
    return float(out)


def _load_index_daily_csv(symbol: str) -> pd.DataFrame:
    path = Path("trad_data") / "unified" / "raw" / "index" / "daily" / f"{symbol}_daily.csv"
    if not path.exists():
        raise FileNotFoundError(f"index daily csv not found: {path}")
    df = pd.read_csv(path)
    df = _sanitize_index_daily_ohlcv_frame(df, date_column="date")
    return df


def _select_primary_index(index_universe: list[str] | None) -> str:
    if not index_universe:
        return "000300.SH"
    if "000300.SH" in index_universe:
        return "000300.SH"
    return str(index_universe[0])


def _slice_by_window(df: pd.DataFrame, *, window_days: int, as_of_date: str | None) -> pd.DataFrame:
    if df.empty:
        return df
    if as_of_date is not None:
        as_of = pd.to_datetime(as_of_date)
        df = df[df["date"] <= as_of]
    if df.empty:
        return df
    end = df["date"].max()
    start = end - pd.Timedelta(days=int(window_days))
    sliced = df[df["date"] >= start].reset_index(drop=True)
    return pd.DataFrame(sliced)


def _build_feature_matrix(
    df: pd.DataFrame,
    *,
    feature_engineer: MarketFeatureEngineer,
    feature_profile: str | None = None,
    trailing_rows: int = 80,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """将指数日线转成训练矩阵 + mapping 所需的 return/vol 统计。"""
    if df.empty:
        raise ValueError("empty index data for training")

    close = df["close"].astype(float)
    ret_20d = close.pct_change(20, fill_method=None)
    vol_20d = close.pct_change(fill_method=None).rolling(20).std()

    feature_cfg = FeatureConfig()
    normalized_profile = normalize_market_env_feature_profile(feature_profile)
    min_required = max(
        feature_cfg.ma_long_period,
        feature_cfg.rsi_period,
        feature_cfg.macd_slow,
        feature_cfg.volatility_window,
        feature_cfg.parkinson_window,
        feature_cfg.volume_ma_period,
    )
    if str(normalized_profile) != "index_core_v2":
        min_required = max(
            min_required,
            feature_cfg.trend_long_period + feature_cfg.trend_slope_lookback,
        )

    xs: list[list[float]] = []
    rets: list[float] = []
    vols: list[float] = []
    dates: list[str] = []

    for i in range(len(df)):
        start = max(0, i - int(trailing_rows) + 1)
        window_df = df.iloc[start : i + 1]
        if len(window_df) < min_required:
            continue

        fs = feature_engineer.extract_all_features(index_data=window_df)
        xs.append(list(market_state_features_to_vector(fs, profile=feature_profile).reshape(-1)))

        r = ret_20d.iloc[i]
        v = vol_20d.iloc[i]
        rets.append(float(r) if np.isfinite(r) else 0.0)
        vols.append(float(v) if np.isfinite(v) else 0.0)
        dates.append(df["date"].iloc[i].date().isoformat())

    if not xs:
        raise ValueError(f"insufficient index data for features (min_required={min_required})")

    return np.asarray(xs, dtype=float), np.asarray(rets, dtype=float), np.asarray(vols, dtype=float), dates


def _sanitize_feature_matrix(X: np.ndarray) -> tuple[np.ndarray, JsonDict]:
    """清洗训练矩阵里的 NaN/inf，避免自动训练因脏数据中断。"""
    arr = np.asarray(X, dtype=float)
    if arr.ndim != 2:
        raise ValueError(f"feature matrix must be 2d, got ndim={arr.ndim}")
    finite_mask = np.isfinite(arr)
    diag = {
        "strategy": "column_median_then_zero_degraded_fill",
        "rows": int(arr.shape[0]),
        "cols": int(arr.shape[1]),
        "nonfinite_total_before": int(arr.size - int(finite_mask.sum())),
        "rows_with_nonfinite": int((~finite_mask.all(axis=1)).sum()) if arr.size else 0,
        "cols_with_nonfinite": int((~finite_mask.all(axis=0)).sum()) if arr.size else 0,
        "fully_nonfinite_columns": 0,
        "nonfinite_total_after": 0,
    }
    if bool(finite_mask.all()):
        return arr, diag
    if not bool(finite_mask.any()):
        raise ValueError("feature_matrix_all_nonfinite")

    out = np.array(arr, copy=True)
    fully_nonfinite_columns = 0
    for idx in range(int(out.shape[1])):
        col = out[:, idx]
        valid = col[np.isfinite(col)]
        if valid.size <= 0:
            fill_value = 0.0
            fully_nonfinite_columns += 1
        else:
            fill_value = float(np.median(valid))
        bad_mask = ~np.isfinite(col)
        if bool(bad_mask.any()):
            out[bad_mask, idx] = float(fill_value)
    residual_bad_mask = ~np.isfinite(out)
    if bool(residual_bad_mask.any()):
        out[residual_bad_mask] = 0.0
    diag["fully_nonfinite_columns"] = int(fully_nonfinite_columns)
    diag["nonfinite_total_after"] = int(out.size - int(np.isfinite(out).sum()))
    return out, diag


def _derive_label_mapping(
    *,
    cluster_labels: np.ndarray,
    ret_20d: np.ndarray,
    vol_20d: np.ndarray,
) -> tuple[dict[int, MarketEnvironment], JsonDict]:
    """把聚类标签映射为可解释 MarketEnvironment（确定性，一对一）。"""
    unique = sorted({int(x) for x in np.unique(cluster_labels)})
    if len(unique) != 5:
        raise ValueError(f"expected 5 clusters for stable MarketEnv mapping, got {len(unique)}")

    stats: dict[int, dict[str, float]] = {}
    for c in unique:
        mask = cluster_labels == c
        vols = vol_20d[mask]
        rets = ret_20d[mask]
        stats[c] = {
            "count": float(np.sum(mask)),
            "ret_20d_median": float(np.median(rets)) if len(rets) else 0.0,
            "vol_20d_median": float(np.median(vols)) if len(vols) else 0.0,
        }

    by_vol = sorted(unique, key=lambda c: (stats[c]["vol_20d_median"], c))
    low_vol = by_vol[0]
    high_vol = by_vol[-1]

    remaining = [c for c in unique if c not in {low_vol, high_vol}]
    by_ret = sorted(remaining, key=lambda c: (stats[c]["ret_20d_median"], c))
    trend_down = by_ret[0]
    trend_up = by_ret[-1]
    neutral = [c for c in remaining if c not in {trend_down, trend_up}][0]

    mapping: dict[int, MarketEnvironment] = {
        int(high_vol): MarketEnvironment.HIGH_VOLATILITY,
        int(low_vol): MarketEnvironment.LOW_VOLATILITY,
        int(trend_up): MarketEnvironment.TREND_UP,
        int(trend_down): MarketEnvironment.TREND_DOWN,
        int(neutral): MarketEnvironment.NEUTRAL,
    }

    stats_out: JsonDict = {
        "by_cluster": {str(k): v for k, v in stats.items()},
        "assigned": {str(k): v.value for k, v in mapping.items()},
    }
    return mapping, stats_out


def _build_direction_axis_kline_proxy_labels_for_training(
    *,
    df: pd.DataFrame,
    sample_dates: list[str],
    short_ma: int = 20,
    mid_ma: int = 60,
    long_ma: int = 120,
    slope_days: int = 20,
    calm_return_abs_cap: float = 0.03,
) -> np.ndarray:
    """Shadow-only direction proxy labels based only on same-day/past K-line facts."""

    if df.empty or "close" not in df.columns or "date" not in df.columns:
        return np.asarray(["unknown"] * len(sample_dates), dtype=object)
    work = df.copy()
    work["date"] = pd.to_datetime(work["date"], errors="coerce")
    close = pd.to_numeric(work["close"], errors="coerce")
    ma_short = close.rolling(int(short_ma), min_periods=int(short_ma)).mean()
    ma_mid = close.rolling(int(mid_ma), min_periods=int(mid_ma)).mean()
    ma_long = close.rolling(int(long_ma), min_periods=int(long_ma)).mean()
    ma_mid_slope = ma_mid - ma_mid.shift(int(slope_days))
    ret_short = close.pct_change(int(short_ma), fill_method=None)
    distance_to_ma_short = close / ma_short - 1.0

    labels_by_date: dict[str, str] = {}
    for idx in range(len(work)):
        date_value = work["date"].iloc[idx]
        if pd.isna(date_value):
            continue
        close_value = _finite_float(close.iloc[idx])
        short_value = _finite_float(ma_short.iloc[idx])
        mid_value = _finite_float(ma_mid.iloc[idx])
        long_value = _finite_float(ma_long.iloc[idx])
        slope_value = _finite_float(ma_mid_slope.iloc[idx]) or 0.0
        ret_value = _finite_float(ret_short.iloc[idx]) or 0.0
        distance_value = _finite_float(distance_to_ma_short.iloc[idx]) or 0.0
        label = "neutral"
        if close_value is not None and short_value is not None and mid_value is not None and long_value is not None:
            if short_value > mid_value > long_value and close_value >= short_value and slope_value > 0.0:
                label = "trend_up"
            elif short_value < mid_value < long_value and close_value <= short_value and slope_value < 0.0:
                label = "trend_down"
        if label == "neutral" and (
            abs(distance_value) <= 0.03 and abs(ret_value) <= float(calm_return_abs_cap)
        ):
            label = "neutral"
        labels_by_date[pd.Timestamp(date_value).date().isoformat()] = label

    return np.asarray([labels_by_date.get(str(date), "unknown") for date in sample_dates], dtype=object)


def _derive_label_mapping_with_direction_axis_proxy(
    *,
    cluster_labels: np.ndarray,
    ret_20d: np.ndarray,
    vol_20d: np.ndarray,
    direction_proxy_labels: np.ndarray,
) -> tuple[dict[int, MarketEnvironment], JsonDict, JsonDict]:
    """Shadow-only mapping: keep vol extremes, assign direction labels by K-line proxy."""

    base_mapping, base_stats = _derive_label_mapping(
        cluster_labels=cluster_labels,
        ret_20d=ret_20d,
        vol_20d=vol_20d,
    )
    unique = sorted({int(x) for x in np.unique(cluster_labels)})
    proxy = np.asarray(direction_proxy_labels, dtype=object)
    if proxy.shape[0] != cluster_labels.shape[0]:
        return base_mapping, base_stats, {
            "candidate_id": "direction_axis_kline_label_mapping",
            "candidate_objective": "direction_axis_kline_label_mapping_v1",
            "candidate_implementation_ready": False,
            "implementation_kind": "shadow_only_direction_axis_label_mapping",
            "status": "skipped_proxy_shape_mismatch",
            "proxy_label_count": int(proxy.shape[0]),
            "cluster_label_count": int(cluster_labels.shape[0]),
        }

    stats: dict[int, JsonDict] = {}
    for c in unique:
        mask = cluster_labels == c
        vols = vol_20d[mask]
        rets = ret_20d[mask]
        proxy_values = pd.Series(proxy[mask]).astype(str)
        distribution = {
            str(k): int(v)
            for k, v in proxy_values.value_counts(dropna=False).sort_index().items()
        }
        count = int(np.sum(mask))
        stats[c] = {
            "count": count,
            "ret_20d_median": float(np.median(rets)) if len(rets) else 0.0,
            "vol_20d_median": float(np.median(vols)) if len(vols) else 0.0,
            "direction_proxy_distribution": distribution,
            "direction_proxy_share_trend_up": float(distribution.get("trend_up", 0) / count)
            if count > 0
            else 0.0,
            "direction_proxy_share_trend_down": float(distribution.get("trend_down", 0) / count)
            if count > 0
            else 0.0,
            "direction_proxy_share_neutral": float(distribution.get("neutral", 0) / count)
            if count > 0
            else 0.0,
        }

    by_vol = sorted(unique, key=lambda c: (_finite_float(stats[c].get("vol_20d_median")) or 0.0, c))
    low_vol = by_vol[0]
    high_vol = by_vol[-1]
    remaining = [c for c in unique if c not in {low_vol, high_vol}]
    if len(remaining) != 3:
        return base_mapping, base_stats, {
            "candidate_id": "direction_axis_kline_label_mapping",
            "candidate_objective": "direction_axis_kline_label_mapping_v1",
            "candidate_implementation_ready": False,
            "implementation_kind": "shadow_only_direction_axis_label_mapping",
            "status": "skipped_invalid_remaining_cluster_count",
            "remaining_cluster_count": int(len(remaining)),
        }

    best: tuple[float, float, float, tuple[int, int, int]] | None = None
    selected = (int(remaining[0]), int(remaining[1]), int(remaining[2]))
    for trend_up, trend_down, neutral in itertools.permutations(remaining, 3):
        proxy_score = (
            (_finite_float(stats[trend_up].get("direction_proxy_share_trend_up")) or 0.0)
            + (_finite_float(stats[trend_down].get("direction_proxy_share_trend_down")) or 0.0)
            + (_finite_float(stats[neutral].get("direction_proxy_share_neutral")) or 0.0)
        )
        return_separation = (_finite_float(stats[trend_up].get("ret_20d_median")) or 0.0) - (
            _finite_float(stats[trend_down].get("ret_20d_median")) or 0.0
        )
        neutral_abs_return = -abs(_finite_float(stats[neutral].get("ret_20d_median")) or 0.0)
        candidate = (proxy_score, return_separation, neutral_abs_return, (-trend_up, -trend_down, -neutral))
        if best is None or candidate > best:
            best = candidate
            selected = (int(trend_up), int(trend_down), int(neutral))

    trend_up, trend_down, neutral = selected
    mapping: dict[int, MarketEnvironment] = {
        int(high_vol): MarketEnvironment.HIGH_VOLATILITY,
        int(low_vol): MarketEnvironment.LOW_VOLATILITY,
        int(trend_up): MarketEnvironment.TREND_UP,
        int(trend_down): MarketEnvironment.TREND_DOWN,
        int(neutral): MarketEnvironment.NEUTRAL,
    }
    proxy_distribution = {
        str(k): int(v)
        for k, v in pd.Series(proxy).astype(str).value_counts(dropna=False).sort_index().items()
    }
    stats_out: JsonDict = {
        "by_cluster": {str(k): v for k, v in stats.items()},
        "assigned": {str(k): v.value for k, v in mapping.items()},
        "baseline_assigned": base_stats.get("assigned"),
        "direction_proxy_distribution": proxy_distribution,
        "assignment_policy": (
            "volatility_extremes_by_vol20_then_remaining_direction_labels_by_same_or_past_kline_proxy"
        ),
    }
    readiness = {
        "candidate_id": "direction_axis_kline_label_mapping",
        "candidate_objective": "direction_axis_kline_label_mapping_v1",
        "candidate_implementation_ready": True,
        "implementation_kind": "shadow_only_direction_axis_label_mapping",
        "status": "applied",
        "label_mapping_surface": "shadow_model_label_mapping_only",
        "classification_uses_future_data": False,
        "proxy_label_count": int(proxy.shape[0]),
        "proxy_label_distribution": proxy_distribution,
        "baseline_assigned": base_stats.get("assigned"),
        "candidate_assigned": stats_out["assigned"],
        "implemented_change_surfaces": [
            "candidate_label_mapping_policy",
            "candidate_manifest_attribution_for_this_candidate",
        ],
        "missing_change_surfaces": [
            "formal_training_loss_or_objective_term",
            "formal_training_runtime_consumption",
            "formal_daily_facts_refresh_or_active_pointer_change",
        ],
    }
    return mapping, stats_out, readiness


def _build_shadow_probability_flatness_resampling_proxy(
    *,
    X: np.ndarray,
    ret_20d: np.ndarray,
    vol_20d: np.ndarray,
    sample_dates: list[str],
    max_repeat: int = 1,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str], JsonDict]:
    """Shadow-only proxy：重复中波/趋势边界样本，让候选训练输入产生可追踪变化。"""

    arr = np.asarray(X, dtype=float)
    ret = np.asarray(ret_20d, dtype=float)
    vol = np.asarray(vol_20d, dtype=float)
    dates = list(sample_dates)
    diag: JsonDict = {
        "implementation_kind": "shadow_only_boundary_resampling_proxy",
        "candidate_objective": "probability_flatness_penalty_v1",
        "original_sample_count": int(arr.shape[0]) if arr.ndim == 2 else 0,
        "resampled_sample_count": int(arr.shape[0]) if arr.ndim == 2 else 0,
        "emphasized_sample_count": 0,
        "repeat_per_emphasized_sample": int(max(0, max_repeat)),
        "selection_policy": (
            "medium_volatility_quantile_band_and_near_zero_20d_return_boundary"
        ),
        "status": "not_applied",
    }
    if arr.ndim != 2 or arr.shape[0] <= 0 or ret.shape[0] != arr.shape[0] or vol.shape[0] != arr.shape[0]:
        diag["status"] = "skipped_invalid_shape"
        return arr, ret, vol, dates, diag
    finite_vol = vol[np.isfinite(vol)]
    finite_ret_abs = np.abs(ret[np.isfinite(ret)])
    if finite_vol.size < 20 or finite_ret_abs.size < 20:
        diag["status"] = "skipped_insufficient_finite_samples"
        return arr, ret, vol, dates, diag

    low_vol_q = float(np.quantile(finite_vol, 0.35))
    high_vol_q = float(np.quantile(finite_vol, 0.75))
    ret_abs_q = float(np.quantile(finite_ret_abs, 0.45))
    boundary_mask = (
        np.isfinite(vol)
        & np.isfinite(ret)
        & (vol >= low_vol_q)
        & (vol <= high_vol_q)
        & (np.abs(ret) <= ret_abs_q)
    )
    emphasized_idx = np.flatnonzero(boundary_mask)
    diag["thresholds"] = {
        "vol_20d_q35": low_vol_q,
        "vol_20d_q75": high_vol_q,
        "abs_ret_20d_q45": ret_abs_q,
    }
    diag["emphasized_sample_count"] = int(emphasized_idx.size)
    if emphasized_idx.size <= 0 or int(max_repeat) <= 0:
        diag["status"] = "skipped_no_matching_boundary_samples"
        return arr, ret, vol, dates, diag

    repeated_indices = np.concatenate([np.arange(arr.shape[0])] + [emphasized_idx] * int(max_repeat))
    X_out = arr[repeated_indices]
    ret_out = ret[repeated_indices]
    vol_out = vol[repeated_indices]
    dates_out = [dates[int(idx)] for idx in repeated_indices]
    diag["resampled_sample_count"] = int(X_out.shape[0])
    diag["resampled_sample_count_delta"] = int(X_out.shape[0] - arr.shape[0])
    diag["emphasized_sample_share"] = float(emphasized_idx.size / arr.shape[0])
    diag["status"] = "applied"
    return X_out, ret_out, vol_out, dates_out, diag


def run_scheduled_market_env_training_job(
    *,
    window_days: int = 730,
    index_universe: list[str] | None = None,
    as_of_date: str | None = None,
    sampling_strategy: str | None = None,
    trigger_source: str = "manual",
    extra_metadata: JsonDict | None = None,
) -> JsonDict:
    """触发一次 MarketEnv 离线训练任务（真实训练：本地指数 SSOT -> 版本化模型产物）。"""

    meta = dict(extra_metadata or {})
    meta.setdefault("model_family_version", MARKET_ENV_MODEL_FAMILY_VERSION)
    meta.setdefault("feature_profile_version", MARKET_ENV_FEATURE_PROFILE_VERSION)
    meta.setdefault("manifest_schema_version", MARKET_ENV_MANIFEST_SCHEMA_VERSION)
    seed = _int_or_default(meta.get("seed"), 42)

    job_id = f"market_env_{utc_now().strftime('%Y%m%d_%H%M%S_%f')}_{os.getpid()}"
    base_dir = Path("runtime_data") / "market_env_training_runs" / job_id
    _ensure_dir(base_dir)

    history_path = Path("runtime_data") / "market_env_training_history.json"
    _ensure_dir(history_path.parent)

    primary_index = _select_primary_index(index_universe)

    manifest = MarketEnvTrainingRunManifest(
        job_id=job_id,
        created_at_utc=_utc_now_iso(),
        status="running",
        window_days=int(window_days),
        actual_window_days=None,
        primary_index=primary_index,
        index_universe=index_universe,
        as_of_date=as_of_date,
        data_start_date=None,
        data_end_date=None,
        sampling_strategy=sampling_strategy,
        trigger_source=str(trigger_source),
        seed=seed,
        training_sample_count=None,
        model_type=None,
        model_version_id=None,
        model_path=None,
        label_mapping=None,
        cluster_stats=None,
        metrics=None,
        metadata=meta,
    )

    manifest_path = base_dir / "manifest.json"

    def _flush_manifest() -> None:
        manifest_path.write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    try:
        _flush_manifest()

        # 可复现：训练链路允许随机，但必须可追溯（seed 落盘）
        try:
            import torch

            torch.manual_seed(seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)
        except _RECOVERABLE_TORCH_SEED_EXCEPTIONS:  # pragma: no cover
            pass

        df_raw = _load_index_daily_csv(primary_index)
        df = _slice_by_window(df_raw, window_days=int(window_days), as_of_date=as_of_date)
        if df.empty:
            raise ValueError("no index rows after window slicing")

        manifest.data_start_date = df["date"].min().date().isoformat()
        manifest.data_end_date = df["date"].max().date().isoformat()
        manifest.actual_window_days = int((df["date"].max() - df["date"].min()).days)

        feature_engineer = MarketFeatureEngineer(FeatureConfig())
        feature_profile = normalize_market_env_feature_profile(meta.get("model_feature_profile"))
        X_raw, ret20, vol20, sample_dates = _build_feature_matrix(
            df,
            feature_engineer=feature_engineer,
            feature_profile=feature_profile,
        )
        X, matrix_sanitization = _sanitize_feature_matrix(X_raw)
        manifest.training_sample_count = int(X.shape[0])
        model_feature_contract = _dict_or_empty(meta.get("model_feature_contract"))
        model_feature_contract.update(
            {
                "profile": str(feature_profile),
                "feature_names": list(get_market_env_model_feature_names(profile=feature_profile)),
                "feature_count": int(len(get_market_env_model_feature_names(profile=feature_profile))),
                "feature_inventory": build_market_env_feature_inventory(),
            }
        )
        meta["model_feature_contract"] = model_feature_contract
        meta["training_matrix_sanitization"] = dict(matrix_sanitization)

        model_config = ModelConfig(
            n_clusters=5,
            kmeans_random_state=seed,
            num_epochs=_int_or_default(meta.get("num_epochs"), 30),
            early_stopping_patience=_int_or_default(meta.get("early_stopping_patience"), 5),
        )
        model = KMeansTransformerModel(model_config)
        model.feature_names = list(get_market_env_model_feature_names(profile=feature_profile))

        started = time.time()
        metrics = model.train(X)
        metrics.training_time = float(time.time() - started)

        scaler = model.scaler
        kmeans = model.kmeans
        if scaler is None or kmeans is None:
            raise RuntimeError("trained model missing scaler/kmeans")
        processed = np.clip(scaler.transform(X), -5, 5)
        labels = kmeans.predict(processed)

        mapping, cluster_stats = _derive_label_mapping(cluster_labels=labels, ret_20d=ret20, vol_20d=vol20)
        model.label_mapping = dict(mapping)

        cols_for_hash = [c for c in ("date", "close", "open", "high", "low", "volume") if c in df.columns]
        data_hash = _hash_dataframe_for_training(df[cols_for_hash])
        config_hash = _hash_bytes(
            json.dumps(asdict(model_config), sort_keys=True, ensure_ascii=False).encode("utf-8")
        )[:8]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        version_id = f"kmeans_transformer_{timestamp}_{config_hash}_{data_hash[:8]}"

        registry = ModelRegistry("models/registry")
        model_dir = Path("models/registry") / "models"
        _ensure_dir(model_dir)
        model_path = model_dir / f"{version_id}.pkl"

        model.save_model(str(model_path))
        size_mb = float(model_path.stat().st_size) / (1024 * 1024)
        registration_mode = (
            "historical_pit_model"
            if bool(meta.get("formal_pit_backfill"))
            else "single_active_model"
        )

        version = ModelVersion(
            version_id=version_id,
            model_type="KMeansTransformer",
            config_hash=config_hash,
            created_at=datetime.now(),
            training_data_hash=data_hash,
            performance_metrics={
                "metrics": asdict(metrics),
                "label_mapping": {str(k): v.value for k, v in mapping.items()},
                "cluster_stats": cluster_stats,
                "primary_index": primary_index,
                "sample_dates": {"start": sample_dates[0], "end": sample_dates[-1]},
                "model_feature_profile": str(feature_profile),
                "feature_names": list(get_market_env_model_feature_names(profile=feature_profile)),
            },
            model_size_mb=size_mb,
            description="MarketEnv index-only training (local SSOT)",
            tags=["market_env", "index_only", "local_ssot"],
            metadata={
                "trigger_source": str(trigger_source),
                "model_family_version": MARKET_ENV_MODEL_FAMILY_VERSION,
                "feature_profile_version": MARKET_ENV_FEATURE_PROFILE_VERSION,
                "manifest_schema_version": MARKET_ENV_MANIFEST_SCHEMA_VERSION,
                "registration_mode": registration_mode,
            },
        )
        registry.register_version(version)

        manifest.status = "completed"
        manifest.model_type = version.model_type
        manifest.model_version_id = version_id
        manifest.model_path = str(model_path).replace("\\", "/")
        manifest.label_mapping = {str(k): v.value for k, v in mapping.items()}
        manifest.cluster_stats = cluster_stats
        manifest.metrics = asdict(metrics)
        manifest.metadata["model_version_registration"] = {
            "model_version_id": str(version_id),
            "mode": registration_mode,
        }
        daily_facts_lookback_days = max(20, _int_or_default(meta.get("market_env_lookback_days"), 120))
        pointer_value = meta.get("market_env_daily_facts_pointer_path")
        pointer_path = pointer_value if isinstance(pointer_value, str | Path) else None
        daily_facts_cache = write_market_env_daily_facts_artifacts(
            model_version_id=str(version_id),
            model_path=str(model_path),
            index_symbols=list(index_universe or [primary_index]),
            as_of_date=as_of_date,
            lookback_days=int(daily_facts_lookback_days),
            model_feature_profile=str(feature_profile),
            model_feature_count=int(len(get_market_env_model_feature_names(profile=feature_profile))),
            pointer_path=pointer_path,
            update_pointer=registration_mode != "historical_pit_model",
            validate_trade_date_coverage=True,
        )
        manifest.metadata["daily_facts_cache"] = dict(daily_facts_cache)
        _flush_manifest()

        _append_history(
            history_path,
            {
                "job_id": job_id,
                "created_at_utc": manifest.created_at_utc,
                "status": manifest.status,
                "window_days": manifest.window_days,
                "actual_window_days": manifest.actual_window_days,
                "primary_index": primary_index,
                "index_universe": manifest.index_universe,
                "data_start_date": manifest.data_start_date,
                "data_end_date": manifest.data_end_date,
                "model_version_id": version_id,
                "model_path": manifest.model_path,
                "seed": seed,
                "trigger_source": manifest.trigger_source,
                "run_dir": str(base_dir),
                "manifest_path": str(manifest_path),
            },
        )

        return {
            "success": True,
            "status": manifest.status,
            "job_id": job_id,
            "version_id": version_id,
            "run_dir": str(base_dir),
            "manifest_path": str(manifest_path),
            "daily_facts_cache": dict(daily_facts_cache),
        }

    except Exception as exc:
        logger.error("MarketEnv training failed: %s", exc, exc_info=True)
        manifest.status = "failed"
        manifest.metadata = dict(meta)
        manifest.metadata["error"] = str(exc)
        _flush_manifest()
        _append_history(
            history_path,
            {
                "job_id": job_id,
                "created_at_utc": manifest.created_at_utc,
                "status": manifest.status,
                "window_days": manifest.window_days,
                "primary_index": primary_index,
                "seed": seed,
                "trigger_source": manifest.trigger_source,
                "run_dir": str(base_dir),
                "manifest_path": str(manifest_path),
                "error": str(exc),
            },
        )
        return {
            "success": False,
            "status": "failed",
            "job_id": job_id,
            "version_id": None,
            "run_dir": str(base_dir),
            "manifest_path": str(manifest_path),
            "error": str(exc),
        }


def run_market_env_shadow_training_dry_run(
    *,
    window_days: int = 730,
    index_universe: list[str] | None = None,
    as_of_date: str | None = None,
    output_root: str | Path = Path("runtime_data") / "tmp" / "market_env_shadow_training",
    trigger_source: str = "manual_shadow",
    extra_metadata: JsonDict | None = None,
) -> JsonDict:
    """运行隔离 MarketEnv shadow 训练；只写 tmp shadow 产物，不更新正式 registry/history/daily facts。"""

    meta = dict(extra_metadata or {})
    meta.setdefault("model_family_version", MARKET_ENV_MODEL_FAMILY_VERSION)
    meta.setdefault("feature_profile_version", MARKET_ENV_FEATURE_PROFILE_VERSION)
    meta.setdefault("manifest_schema_version", "market_env_shadow_training_manifest_v1")
    meta.setdefault("shadow_training", True)
    meta.setdefault("formal_latest_written", False)
    meta.setdefault("formal_history_written", False)
    meta.setdefault("active_pointer_updated", False)
    seed = _int_or_default(meta.get("seed"), 42)

    job_id = f"market_env_shadow_{utc_now().strftime('%Y%m%d_%H%M%S_%f')}_{os.getpid()}"
    shadow_root = Path(output_root)
    run_dir = shadow_root / "runs" / job_id
    model_dir = shadow_root / "models" / job_id
    history_dir = shadow_root / "history"
    _ensure_dir(run_dir)
    _ensure_dir(model_dir)
    _ensure_dir(history_dir)

    primary_index = _select_primary_index(index_universe)
    manifest = MarketEnvTrainingRunManifest(
        job_id=job_id,
        created_at_utc=_utc_now_iso(),
        status="running",
        window_days=int(window_days),
        actual_window_days=None,
        primary_index=primary_index,
        index_universe=index_universe,
        as_of_date=as_of_date,
        data_start_date=None,
        data_end_date=None,
        sampling_strategy="shadow_training_dry_run",
        trigger_source=str(trigger_source),
        seed=seed,
        training_sample_count=None,
        model_type=None,
        model_version_id=None,
        model_path=None,
        label_mapping=None,
        cluster_stats=None,
        metrics=None,
        metadata=meta,
    )
    manifest_path = run_dir / "manifest.json"
    last_path = shadow_root / "market_env_shadow_training_manifest_last.json"
    history_path = history_dir / f"{job_id}_market_env_shadow_training_manifest.json"

    def _flush_shadow_manifest() -> None:
        payload = asdict(manifest)
        payload["shadow_training_mode"] = "dry_run_isolated"
        payload["shadow_training"] = True
        payload["model_source_scope"] = "research_only_shadow"
        payload["training_executed"] = bool(manifest.status == "completed")
        payload["model_artifact_written"] = bool(manifest.model_path)
        payload["candidate_artifact_written_now"] = True
        payload["formal_latest_written"] = False
        payload["formal_history_written"] = False
        payload["formal_manifest_written"] = False
        payload["active_pointer_updated"] = False
        payload["daily_facts_written"] = False
        payload["formal_consumers"] = []
        payload["must_not_write_paths"] = [
            "runtime_data/market_env_training_history.json",
            "runtime_data/market_env_model_active_pointer.json",
            "runtime_data/market_env_daily_facts_last.json",
            "models/registry/versions.json",
        ]
        payload["must_not_read_as"] = [
            "formal_label_mapping_change",
            "market_env_training_target_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "daily_facts_cache_refresh",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ]
        payload["artifacts"] = {
            "manifest": str(manifest_path).replace("\\", "/"),
            "last": str(last_path).replace("\\", "/"),
            "history": str(history_path).replace("\\", "/"),
            "model_path": manifest.model_path,
        }
        _safe_payload = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
        manifest_path.write_text(_safe_payload, encoding="utf-8")
        last_path.write_text(_safe_payload, encoding="utf-8")
        history_path.write_text(_safe_payload, encoding="utf-8")

    try:
        _flush_shadow_manifest()
        try:
            import torch

            torch.manual_seed(seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)
        except _RECOVERABLE_TORCH_SEED_EXCEPTIONS:  # pragma: no cover
            pass

        df_raw = _load_index_daily_csv(primary_index)
        df = _slice_by_window(df_raw, window_days=int(window_days), as_of_date=as_of_date)
        if df.empty:
            raise ValueError("no index rows after window slicing")

        manifest.data_start_date = df["date"].min().date().isoformat()
        manifest.data_end_date = df["date"].max().date().isoformat()
        manifest.actual_window_days = int((df["date"].max() - df["date"].min()).days)

        feature_engineer = MarketFeatureEngineer(FeatureConfig())
        feature_profile = normalize_market_env_feature_profile(meta.get("model_feature_profile"))
        X_raw, ret20, vol20, sample_dates = _build_feature_matrix(
            df,
            feature_engineer=feature_engineer,
            feature_profile=feature_profile,
        )
        X, matrix_sanitization = _sanitize_feature_matrix(X_raw)
        manifest.training_sample_count = int(X.shape[0])
        model_feature_contract = _dict_or_empty(meta.get("model_feature_contract"))
        model_feature_contract.update(
            {
                "profile": str(feature_profile),
                "feature_names": list(get_market_env_model_feature_names(profile=feature_profile)),
                "feature_count": int(len(get_market_env_model_feature_names(profile=feature_profile))),
                "feature_inventory": build_market_env_feature_inventory(),
            }
        )
        meta["model_feature_contract"] = model_feature_contract
        meta["training_matrix_sanitization"] = dict(matrix_sanitization)
        candidate_objective = str(meta.get("candidate_objective") or "").strip()
        candidate_implementation_readiness: JsonDict = {
            "candidate_id": candidate_objective or "plain_shadow_dry_run",
            "candidate_objective": candidate_objective or None,
            "candidate_implementation_ready": False,
            "implementation_kind": None,
            "status": "not_requested",
        }
        if candidate_objective == "rsi_5d_change_feature_slimming_v1":
            if feature_profile != MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW:
                raise ValueError(
                    "rsi_5d_change_feature_slimming_v1_requires_profile:"
                    f"{MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW}"
                )
            candidate_implementation_readiness = {
                "candidate_id": "rsi_5d_change_feature_slimming",
                "candidate_objective": candidate_objective,
                "candidate_implementation_ready": True,
                "implementation_kind": "shadow_only_feature_profile_slimming",
                "status": "applied",
                "feature_profile": str(feature_profile),
                "excluded_features": ["rsi_5d_change"],
                "baseline_profile": "index_core_v5",
            }
            meta["candidate_implementation_readiness"] = dict(candidate_implementation_readiness)
        if candidate_objective == "probability_flatness_penalty_v1":
            X, ret20, vol20, sample_dates, resampling_diag = (
                _build_shadow_probability_flatness_resampling_proxy(
                    X=X,
                    ret_20d=ret20,
                    vol_20d=vol20,
                    sample_dates=sample_dates,
                    max_repeat=_int_or_default(meta.get("candidate_boundary_repeat"), 1),
                )
            )
            candidate_implementation_readiness = {
                "candidate_id": "probability_flatness_penalty_small_repair",
                "candidate_objective": candidate_objective,
                "candidate_implementation_ready": bool(resampling_diag.get("status") == "applied"),
                "implementation_kind": resampling_diag.get("implementation_kind"),
                "status": resampling_diag.get("status"),
                "resampling_proxy": dict(resampling_diag),
            }
            meta["candidate_implementation_readiness"] = dict(candidate_implementation_readiness)
            manifest.training_sample_count = int(X.shape[0])
        if candidate_objective == "direction_axis_kline_label_mapping_v1":
            candidate_implementation_readiness = {
                "candidate_id": "direction_axis_kline_label_mapping",
                "candidate_objective": candidate_objective,
                "candidate_implementation_ready": False,
                "implementation_kind": "shadow_only_direction_axis_label_mapping",
                "status": "pending_until_cluster_label_mapping",
                "classification_uses_future_data": False,
            }
            meta["candidate_implementation_readiness"] = dict(candidate_implementation_readiness)

        model_config = ModelConfig(
            n_clusters=5,
            kmeans_random_state=seed,
            num_epochs=_int_or_default(meta.get("num_epochs"), 1),
            early_stopping_patience=_int_or_default(meta.get("early_stopping_patience"), 1),
        )
        model = KMeansTransformerModel(model_config)
        model.feature_names = list(get_market_env_model_feature_names(profile=feature_profile))

        started = time.time()
        metrics = model.train(X)
        metrics.training_time = float(time.time() - started)

        scaler = model.scaler
        kmeans = model.kmeans
        if scaler is None or kmeans is None:
            raise RuntimeError("trained shadow model missing scaler/kmeans")
        processed = np.clip(scaler.transform(X), -5, 5)
        labels = kmeans.predict(processed)
        if candidate_objective == "direction_axis_kline_label_mapping_v1":
            direction_proxy_labels = _build_direction_axis_kline_proxy_labels_for_training(
                df=df,
                sample_dates=sample_dates,
            )
            mapping, cluster_stats, candidate_implementation_readiness = (
                _derive_label_mapping_with_direction_axis_proxy(
                    cluster_labels=labels,
                    ret_20d=ret20,
                    vol_20d=vol20,
                    direction_proxy_labels=direction_proxy_labels,
                )
            )
            meta["candidate_implementation_readiness"] = dict(candidate_implementation_readiness)
        else:
            mapping, cluster_stats = _derive_label_mapping(
                cluster_labels=labels,
                ret_20d=ret20,
                vol_20d=vol20,
            )
        model.label_mapping = dict(mapping)

        cols_for_hash = [c for c in ("date", "close", "open", "high", "low", "volume") if c in df.columns]
        data_hash = _hash_dataframe_for_training(df[cols_for_hash])
        config_hash = _hash_bytes(
            json.dumps(asdict(model_config), sort_keys=True, ensure_ascii=False).encode("utf-8")
        )[:8]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        version_id = f"shadow_kmeans_transformer_{timestamp}_{config_hash}_{data_hash[:8]}"
        model_path = model_dir / f"{version_id}.pkl"
        model.save_model(str(model_path))

        manifest.status = "completed"
        manifest.model_type = "KMeansTransformer"
        manifest.model_version_id = version_id
        manifest.model_path = str(model_path).replace("\\", "/")
        manifest.label_mapping = {str(k): v.value for k, v in mapping.items()}
        manifest.cluster_stats = cluster_stats
        manifest.metrics = asdict(metrics)
        manifest.metadata = dict(meta)
        manifest.metadata["shadow_training_contract"] = {
            "formal_registry_updated": False,
            "daily_facts_written": False,
            "active_pointer_updated": False,
            "sample_dates": {"start": sample_dates[0], "end": sample_dates[-1]},
            "model_feature_profile": str(feature_profile),
        }
        manifest.metadata["candidate_implementation_readiness"] = dict(
            candidate_implementation_readiness
        )
        _flush_shadow_manifest()
        return {
            "success": True,
            "status": manifest.status,
            "job_id": job_id,
            "version_id": version_id,
            "run_dir": str(run_dir),
            "manifest_path": str(manifest_path),
            "model_path": manifest.model_path,
            "formal_latest_written": False,
            "formal_history_written": False,
            "active_pointer_updated": False,
            "daily_facts_written": False,
        }
    except Exception as exc:
        logger.error("MarketEnv shadow training failed: %s", exc, exc_info=True)
        manifest.status = "failed"
        manifest.metadata = dict(meta)
        manifest.metadata["error"] = str(exc)
        _flush_shadow_manifest()
        return {
            "success": False,
            "status": "failed",
            "job_id": job_id,
            "version_id": None,
            "run_dir": str(run_dir),
            "manifest_path": str(manifest_path),
            "error": str(exc),
            "formal_latest_written": False,
            "formal_history_written": False,
            "active_pointer_updated": False,
            "daily_facts_written": False,
        }


def build_market_env_shadow_training_readout(
    *,
    manifest_path: str | Path = Path("runtime_data")
    / "tmp"
    / "market_env_shadow_training"
    / "market_env_shadow_training_manifest_last.json",
) -> JsonDict:
    """只读比较 shadow training 产物和当前正式 MarketEnv 上下文。"""

    from zservices.market_env.daily_facts_runtime import resolve_active_market_env_model_context

    path = Path(manifest_path)
    if not path.exists():
        return {
            "readout_version": "market_env_shadow_training_readout_v1",
            "status": "shadow_manifest_missing",
            "manifest_path": str(path).replace("\\", "/"),
            "ready_for_shadow_validation": False,
            "formal_consumers": [],
            "must_not_read_as": [
                "formal_label_mapping_change",
                "market_env_training_target_change",
                "formal_latest_history_manifest_written",
                "active_pointer_change",
                "daily_facts_cache_refresh",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return {
            "readout_version": "market_env_shadow_training_readout_v1",
            "status": "shadow_manifest_unreadable",
            "manifest_path": str(path).replace("\\", "/"),
            "error": str(exc),
            "ready_for_shadow_validation": False,
            "formal_consumers": [],
        }

    if not isinstance(manifest, dict):
        manifest = {}
    metadata = _dict_or_empty(manifest.get("metadata"))
    feature_contract = _dict_or_empty(metadata.get("model_feature_contract"))
    shadow_contract = _dict_or_empty(metadata.get("shadow_training_contract"))
    model_path = Path(str(manifest.get("model_path") or ""))
    model_exists = bool(str(manifest.get("model_path") or "") and model_path.exists())
    label_mapping = _dict_or_empty(manifest.get("label_mapping"))
    label_values = {str(value) for value in label_mapping.values()}
    required_labels = {
        MarketEnvironment.HIGH_VOLATILITY.value,
        MarketEnvironment.LOW_VOLATILITY.value,
        MarketEnvironment.TREND_UP.value,
        MarketEnvironment.TREND_DOWN.value,
        MarketEnvironment.NEUTRAL.value,
    }
    active_context = resolve_active_market_env_model_context()
    active_ready = str(active_context.get("status") or "") == "ready"
    shadow_profile = str(
        shadow_contract.get("model_feature_profile")
        or feature_contract.get("profile")
        or ""
    )
    active_profile = str(active_context.get("model_feature_profile") or "")
    shadow_feature_count = _int_or_zero(feature_contract.get("feature_count"))
    active_feature_count = _int_or_zero(active_context.get("model_feature_count"))
    same_feature_profile = bool(shadow_profile and active_profile and shadow_profile == active_profile)
    same_feature_count = bool(
        shadow_feature_count > 0
        and active_feature_count > 0
        and shadow_feature_count == active_feature_count
    )
    candidate_impl = _dict_or_empty(metadata.get("candidate_implementation_readiness"))
    candidate_objective = str(candidate_impl.get("candidate_objective") or "").strip()
    allowed_feature_slimming_profile = bool(
        candidate_objective == "rsi_5d_change_feature_slimming_v1"
        and shadow_profile == MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V5_NO_RSI_5D_CHANGE_SHADOW
        and shadow_feature_count == max(0, active_feature_count - 1)
        and candidate_impl.get("candidate_implementation_ready") is True
    )
    checks = [
        {
            "condition_id": "shadow_manifest_completed",
            "passed": str(manifest.get("status") or "") == "completed",
        },
        {
            "condition_id": "shadow_training_executed",
            "passed": bool(manifest.get("training_executed") is True),
        },
        {
            "condition_id": "shadow_model_artifact_exists",
            "passed": model_exists,
        },
        {
            "condition_id": "formal_side_effects_absent",
            "passed": bool(
                manifest.get("formal_latest_written") is False
                and manifest.get("formal_history_written") is False
                and manifest.get("active_pointer_updated") is False
            ),
        },
        {
            "condition_id": "label_mapping_covers_required_states",
            "passed": required_labels <= label_values,
        },
        {
            "condition_id": "active_market_env_context_ready",
            "passed": active_ready,
        },
        {
            "condition_id": "feature_profile_matches_active",
            "passed": bool(same_feature_profile or allowed_feature_slimming_profile),
        },
        {
            "condition_id": "feature_count_matches_active",
            "passed": bool(same_feature_count or allowed_feature_slimming_profile),
        },
    ]
    ready = bool(all(bool(row.get("passed")) for row in checks))
    return {
        "readout_version": "market_env_shadow_training_readout_v1",
        "status": "ready_for_shadow_validation" if ready else "blocked_before_shadow_validation",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "manifest_path": str(path).replace("\\", "/"),
        "shadow_model": {
            "status": manifest.get("status"),
            "job_id": manifest.get("job_id"),
            "model_version_id": manifest.get("model_version_id"),
            "model_path": str(manifest.get("model_path") or ""),
            "model_exists": model_exists,
            "training_sample_count": manifest.get("training_sample_count"),
            "feature_profile": shadow_profile,
            "feature_count": shadow_feature_count,
            "label_mapping": label_mapping,
        },
        "formal_context": {
            "status": active_context.get("status"),
            "model_version_id": active_context.get("model_version_id"),
            "model_path": active_context.get("model_path"),
            "model_feature_profile": active_profile,
            "model_feature_count": active_feature_count,
            "source": active_context.get("source"),
        },
        "compare_read": {
            "same_feature_profile": same_feature_profile,
            "same_feature_count": same_feature_count,
            "allowed_shadow_feature_slimming_profile": allowed_feature_slimming_profile,
            "formal_side_effects_absent": checks[3]["passed"],
            "ready_for_shadow_validation": ready,
        },
        "readiness_checks": checks,
        "ready_for_shadow_validation": ready,
        "ready_for_formal_promotion": False,
        "formal_consumers": [],
        "recommended_next_step": (
            "进入 shadow validation no-write 对照。"
            if ready
            else "先修复未通过的 readout 条件，再继续 shadow validation。"
        ),
        "must_not_read_as": [
            "formal_label_mapping_change",
            "market_env_training_target_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "daily_facts_cache_refresh",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def build_market_env_shadow_validation_report(
    *,
    manifest_path: str | Path = Path("runtime_data")
    / "tmp"
    / "market_env_shadow_training"
    / "market_env_shadow_training_manifest_last.json",
    output_root: str | Path = Path("runtime_data") / "tmp" / "market_env_shadow_training" / "validation",
    index_symbols: list[str] | None = None,
    as_of_date: str | None = None,
    lookback_days: int = 120,
) -> JsonDict:
    """只读生成 shadow daily facts 并复用 MarketEnv validation 做 no-write 对照。"""

    from zservices.market_env.daily_facts_runtime import (
        build_market_env_daily_facts_frame,
    )
    from zservices.market_env.market_env_judge_service import MarketEnvJudgeFactory
    from zservices.market_env.validation_report_service import generate_market_env_validation_report

    readout = build_market_env_shadow_training_readout(manifest_path=manifest_path)
    if not bool(readout.get("ready_for_shadow_validation")):
        return {
            "validation_version": "market_env_shadow_validation_no_write_v1",
            "status": "blocked_by_readout",
            "readout": readout,
            "ready_for_formal_promotion": False,
            "formal_consumers": [],
            "must_not_read_as": [
                "formal_label_mapping_change",
                "market_env_training_target_change",
                "formal_latest_history_manifest_written",
                "active_pointer_change",
                "daily_facts_cache_refresh",
                "rl_observation_change",
                "trading_decision_change",
                "team_gate_or_position_sizing_signal",
            ],
        }

    shadow_model = _dict_or_empty(readout.get("shadow_model"))
    model_path = str(shadow_model.get("model_path") or "")
    model_version_id = str(shadow_model.get("model_version_id") or "market_env_shadow_model")
    feature_profile = str(shadow_model.get("feature_profile") or MARKET_ENV_FEATURE_PROFILE_VERSION)
    feature_count = _int_or_zero(shadow_model.get("feature_count"))
    symbols = [str(x).strip() for x in (index_symbols or []) if str(x).strip()]
    if not symbols:
        symbols = ["000001.SH", "000300.SH", "000905.SH", "000852.SH"]

    root = Path(output_root)
    facts_dir = root / "daily_facts"
    _ensure_dir(facts_dir)
    pointer_path = root / "market_env_shadow_daily_facts_last.json"
    svc = MarketEnvJudgeFactory().create_market_env_judge(
        config={"model_version": str(model_version_id)}
    )
    ok = svc.load_model(str(model_path), version=str(model_version_id))
    if not ok:
        return {
            "validation_version": "market_env_shadow_validation_no_write_v1",
            "status": "shadow_model_load_failed",
            "manifest_path": str(manifest_path).replace("\\", "/"),
            "model_path": str(model_path),
            "ready_for_formal_promotion": False,
            "formal_consumers": [],
        }

    files_by_index_symbol: JsonDict = {}
    for symbol in symbols:
        idx_df = _load_index_daily_csv(str(symbol))
        if as_of_date:
            idx_df = idx_df[pd.to_datetime(idx_df["date"], errors="coerce") <= pd.Timestamp(str(as_of_date))]
        frame = build_market_env_daily_facts_frame(
            index_df=idx_df,
            market_env_service=svc,
            lookback_days=int(lookback_days),
            model_version_id=str(model_version_id),
        )
        out_path = facts_dir / f"market_env_shadow_daily_facts__{symbol}__{model_version_id}.csv"
        frame.to_csv(out_path, index=False, encoding="utf-8")
        files_by_index_symbol[str(symbol)] = {
            "status": "ready" if not frame.empty else "empty",
            "coverage_ready": bool(not frame.empty),
            "path": str(out_path).replace("\\", "/"),
            "row_count": int(len(frame)),
            "trade_date_min": str(frame["trade_date"].iloc[0]) if len(frame) else "",
            "trade_date_max": str(frame["trade_date"].iloc[-1]) if len(frame) else "",
            "refresh_mode": "shadow_full_rebuild_tmp_only",
        }

    pointer_payload = {
        "status": "ready",
        "schema_version": "market_env_shadow_daily_facts_v1",
        "generated_at_utc": _utc_now_iso(),
        "model_version_id": str(model_version_id),
        "model_feature_profile": str(feature_profile),
        "model_feature_count": int(feature_count),
        "lookback_days": int(lookback_days),
        "as_of_date": str(as_of_date or ""),
        "requested_index_symbols": list(symbols),
        "files_by_index_symbol": files_by_index_symbol,
        "formal_latest_written": False,
        "formal_consumers": [],
    }
    _ensure_dir(pointer_path.parent)
    pointer_path.write_text(json.dumps(pointer_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    formal_report = generate_market_env_validation_report(index_symbols=symbols, write=False)
    shadow_report = generate_market_env_validation_report(
        index_symbols=symbols,
        write=False,
        pointer_path=pointer_path,
    )
    metric_ids = [
        "semantic_agreement_rate_mean",
        "turn_capture_rate_mean",
        "low_confidence_rate_mean",
        "calibrated_low_confidence_rate_mean",
        "confidence_ece_proxy_mean",
        "probability_top2_margin_mean",
        "probability_flat_distribution_rate_mean",
    ]
    formal_summary = _dict_or_empty(formal_report.get("summary"))
    shadow_summary = _dict_or_empty(shadow_report.get("summary"))
    formal_confidence = _dict_or_empty(formal_report.get("confidence_system_review"))
    shadow_confidence = _dict_or_empty(shadow_report.get("confidence_system_review"))
    metric_rows: JsonRows = []
    for metric_id in metric_ids:
        formal_value = _coerce_optional_float(
            formal_summary.get(metric_id, formal_confidence.get(metric_id))
        )
        shadow_value = _coerce_optional_float(
            shadow_summary.get(metric_id, shadow_confidence.get(metric_id))
        )
        metric_rows.append(
            {
                "metric_id": metric_id,
                "formal_value": formal_value,
                "shadow_value": shadow_value,
                "delta_shadow_minus_formal": (
                    float(shadow_value - formal_value)
                    if shadow_value is not None and formal_value is not None
                    else None
                ),
            }
        )
    confidence_split_diagnosis = _build_shadow_validation_confidence_split_diagnosis(
        metric_rows=metric_rows,
        formal_report=formal_report,
        shadow_report=shadow_report,
    )
    shadow_candidate_failure_rootcause_review = (
        _build_shadow_candidate_failure_rootcause_review(
            readout=readout,
            metric_rows=metric_rows,
            confidence_split_diagnosis=confidence_split_diagnosis,
        )
    )
    payload = {
        "validation_version": "market_env_shadow_validation_no_write_v1",
        "status": "shadow_validation_no_write_ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "readout_status": readout.get("status"),
        "shadow_pointer_path": str(pointer_path).replace("\\", "/"),
        "shadow_daily_facts_written_tmp_only": True,
        "formal_latest_written": False,
        "formal_history_written": False,
        "active_pointer_updated": False,
        "formal_consumers": [],
        "shadow_model": shadow_model,
        "metric_rows": metric_rows,
        "confidence_split_diagnosis": confidence_split_diagnosis,
        "shadow_candidate_failure_rootcause_review": shadow_candidate_failure_rootcause_review,
        "result_record": _build_shadow_validation_result_record(
            metric_rows=metric_rows,
            confidence_split_diagnosis=confidence_split_diagnosis,
        ),
        "formal_summary_subset": {
            key: formal_summary.get(key, formal_confidence.get(key)) for key in metric_ids
        },
        "shadow_summary_subset": {
            key: shadow_summary.get(key, shadow_confidence.get(key)) for key in metric_ids
        },
        "ready_for_formal_promotion": False,
        "recommended_next_step": "人工检查 metric_rows；若趋势、波动、转折、置信稳定没有明显恶化，再设计更完整 shadow validation。",
        "must_not_read_as": [
            "formal_label_mapping_change",
            "market_env_training_target_change",
            "formal_latest_history_manifest_written",
            "active_pointer_change",
            "daily_facts_cache_refresh",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }
    artifacts = _write_shadow_validation_report_artifacts(payload=payload, output_root=root)
    payload["artifacts"] = artifacts
    return payload


def _coerce_optional_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return None
    try:
        out = float(value)
        if not np.isfinite(out):
            return None
        return float(out)
    except (TypeError, ValueError, OverflowError):
        return None


def _directional_metric_result(metric_id: str, delta: float | None) -> str:
    if delta is None:
        return "unknown"
    if abs(float(delta)) < 1e-12:
        return "flat"
    lower_is_better = {
        "low_confidence_rate_mean",
        "calibrated_low_confidence_rate_mean",
        "confidence_ece_proxy_mean",
        "probability_flat_distribution_rate_mean",
    }
    if metric_id in lower_is_better:
        return "improved" if float(delta) < 0 else "worse"
    return "improved" if float(delta) > 0 else "worse"


def _build_shadow_validation_result_record(
    *,
    metric_rows: JsonRows,
    confidence_split_diagnosis: JsonDict,
) -> JsonDict:
    metric_records: JsonRows = []
    improved_count = 0
    worse_count = 0
    flat_count = 0
    for row in metric_rows:
        metric_id = str(row.get("metric_id") or "")
        delta = _coerce_optional_float(row.get("delta_shadow_minus_formal"))
        direction = _directional_metric_result(metric_id, delta)
        if direction == "improved":
            improved_count += 1
        elif direction == "worse":
            worse_count += 1
        elif direction == "flat":
            flat_count += 1
        metric_records.append(
            {
                "metric_id": metric_id,
                "formal_value": row.get("formal_value"),
                "shadow_value": row.get("shadow_value"),
                "delta_shadow_minus_formal": delta,
                "directional_result": direction,
            }
        )
    diagnosis = str(confidence_split_diagnosis.get("diagnosis") or "")
    promotion_recommendation = "stop_current_candidate"
    if worse_count == 0 and improved_count > 0 and diagnosis in {
        "shadow_confidence_broadly_better",
        "mixed_confidence_tradeoff",
    }:
        promotion_recommendation = "continue_validation_only_review"
    return {
        "record_version": "market_env_shadow_validation_result_record_v1",
        "created_at_utc": _utc_now_iso(),
        "scope": "tmp_shadow_validation_only",
        "metric_records": metric_records,
        "summary": {
            "improved_metric_count": int(improved_count),
            "worse_metric_count": int(worse_count),
            "flat_metric_count": int(flat_count),
            "confidence_diagnosis": diagnosis,
            "promotion_recommendation": promotion_recommendation,
            "ready_for_formal_promotion": False,
        },
        "human_read": (
            "每次 shadow validation 只按同一组指标记录进步、退步和停止原因；"
            "允许小步进步，但只要关键置信指标恶化，就不能正式晋级。"
        ),
        "formal_consumers": [],
        "must_not_read_as": [
            "formal_label_mapping_change",
            "market_env_training_target_change",
            "active_pointer_change",
            "daily_facts_cache_refresh",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _write_shadow_validation_report_artifacts(
    *,
    payload: JsonDict,
    output_root: Path,
) -> JsonDict:
    last_path = output_root / "market_env_shadow_validation_last.json"
    history_dir = output_root / "history"
    _ensure_dir(history_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    history_path = history_dir / f"{stamp}_market_env_shadow_validation.json"
    artifacts = {
        "last": str(last_path).replace("\\", "/"),
        "history": str(history_path).replace("\\", "/"),
        "formal_latest_written": False,
        "formal_history_written": False,
        "active_pointer_updated": False,
    }
    persisted_payload = dict(payload)
    persisted_payload["artifacts"] = artifacts
    text = json.dumps(persisted_payload, ensure_ascii=False, indent=2) + "\n"
    last_path.write_text(text, encoding="utf-8")
    history_path.write_text(text, encoding="utf-8")
    return artifacts


def _metric_delta(metric_rows: JsonRows, metric_id: str) -> float | None:
    for row in metric_rows:
        if str(row.get("metric_id") or "") != str(metric_id):
            continue
        return _coerce_optional_float(row.get("delta_shadow_minus_formal"))
    return None


def _shadow_manifest_candidate_read(readout: JsonDict) -> JsonDict:
    manifest_path = (
        readout.get("manifest_path")
        if isinstance(readout.get("manifest_path"), str)
        else "runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json"
    )
    try:
        payload = json.loads(Path(str(manifest_path)).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    metadata = _dict_or_empty(payload.get("metadata"))
    candidate = metadata.get("candidate_implementation_readiness")
    return candidate if isinstance(candidate, dict) else {}


def _build_shadow_candidate_failure_rootcause_review(
    *,
    readout: JsonDict,
    metric_rows: JsonRows,
    confidence_split_diagnosis: JsonDict,
) -> JsonDict:
    """只读解释 shadow 候选为什么语义改善但概率/ECE 失败。"""

    candidate = _shadow_manifest_candidate_read(readout)
    proxy = _dict_or_empty(candidate.get("resampling_proxy"))
    semantic_delta = _metric_delta(metric_rows, "semantic_agreement_rate_mean")
    turn_delta = _metric_delta(metric_rows, "turn_capture_rate_mean")
    low_conf_delta = _metric_delta(metric_rows, "low_confidence_rate_mean")
    ece_delta = _metric_delta(metric_rows, "confidence_ece_proxy_mean")
    top2_delta = None
    flat_delta = None
    for row in _list_or_empty(confidence_split_diagnosis.get("confidence_mean_delta_rows")):
        if not isinstance(row, dict):
            continue
        field = str(row.get("field") or "")
        if field == "probability_top2_margin_mean":
            top2_delta = _coerce_optional_float(row.get("delta_shadow_minus_formal"))
        elif field == "probability_flat_distribution_rate_mean":
            flat_delta = _coerce_optional_float(row.get("delta_shadow_minus_formal"))

    rootcause = "insufficient_evidence"
    if (
        semantic_delta is not None
        and semantic_delta > 0
        and flat_delta is not None
        and flat_delta > 0.01
        and ece_delta is not None
        and ece_delta > 0.01
    ):
        rootcause = "boundary_resampling_improves_label_alignment_but_compresses_probability_calibration"
    elif flat_delta is not None and flat_delta > 0.01:
        rootcause = "candidate_increases_probability_flatness"
    elif ece_delta is not None and ece_delta > 0.01:
        rootcause = "candidate_worsens_confidence_calibration"

    emphasized = _coerce_optional_float(proxy.get("emphasized_sample_count"))
    original = _coerce_optional_float(proxy.get("original_sample_count"))
    emphasized_share = float(emphasized / original) if emphasized is not None and original else None
    stop_reasons = []
    if flat_delta is not None and flat_delta > 0.01:
        stop_reasons.append("primary_flat_rate_worsened_beyond_noise_band")
    if ece_delta is not None and ece_delta >= 0.02:
        stop_reasons.append("ece_safety_bottom_line_breached")
    if low_conf_delta is not None and low_conf_delta > 0.0:
        stop_reasons.append("raw_low_confidence_rate_worsened")
    if top2_delta is not None and top2_delta < 0.0:
        stop_reasons.append("top2_margin_weakened")
    implementation_kind = str(candidate.get("implementation_kind") or "")
    if implementation_kind == "shadow_only_direction_axis_label_mapping":
        if (
            semantic_delta is not None
            and semantic_delta > 0
            and ece_delta is not None
            and ece_delta < 0
            and flat_delta is not None
            and flat_delta < 0
            and low_conf_delta is not None
            and low_conf_delta > 0
        ):
            rootcause = "direction_label_mapping_improves_semantic_and_calibration_but_increases_raw_low_confidence"
        human_read = (
            "该候选只在 shadow 模型里用同日及过去 K 线方向代理重排 trend_up/trend_down/neutral 标签映射。"
            "本轮结果更像是方向语义和概率校准有小幅改善，但原始低置信比例变高；"
            "这说明方向轴标签映射有修复机会，但证据还不够稳定，不能正式晋级。"
        )
        recommendation = (
            "continue_validation_only_review_with_low_confidence_guard"
            if stop_reasons == ["raw_low_confidence_rate_worsened"]
            and semantic_delta is not None
            and semantic_delta > 0
            and ece_delta is not None
            and ece_delta < 0
            and flat_delta is not None
            and flat_delta < 0
            else "stop_current_direction_axis_label_mapping_candidate"
        )
        next_candidate_direction = [
            {
                "candidate_id": "multi_seed_direction_axis_label_mapping_shadow_validation",
                "role": "复跑不同 seed / 窗口，确认小幅改善不是单次聚类噪音。",
                "allowed_stage": "shadow_only_validation",
            },
            {
                "candidate_id": "direction_axis_low_confidence_profile_review",
                "role": "只读拆解低置信升高来自哪些指数、窗口和方向标签，再决定是否继续。",
                "allowed_stage": "validation_only_design",
            },
        ]
    elif implementation_kind == "shadow_only_feature_profile_slimming":
        human_read = (
            "该候选通过 shadow-only 瘦身 profile 排除短期 RSI 冲击特征，"
            "用于验证该特征是否放大低置信和概率压平。若 flat rate、top2 margin、低置信和语义一致率改善，"
            "且转折捕获不下降、ECE 只小幅波动，应继续停留在 validation-only 复核；"
            "不得据此替换正式 active profile。"
        )
        recommendation = (
            "continue_validation_only_review"
            if not stop_reasons
            else "stop_current_feature_slimming_candidate"
        )
        next_candidate_direction = [
            {
                "candidate_id": "multi_seed_rsi_5d_change_slimming_shadow_validation",
                "role": "复跑不同 seed / 窗口，确认改善不是单次训练噪音。",
                "allowed_stage": "shadow_only_validation",
            },
            {
                "candidate_id": "multi_index_consensus_weighted_readout",
                "role": "用多指数共识读法检查候选是否改善整体大盘状态，而不是只改善单指数代理。",
                "allowed_stage": "validation_only_design",
            },
        ]
    else:
        human_read = (
            "重采样代理让边界样本在训练中更重，可能把聚类映射推向更符合语义代理的方向；"
            "但这些样本本身就是低间隔、低置信、边界模糊区域，过度强调会让概率分布更平均，"
            "因此出现语义一致性改善但 flat rate/ECE 恶化。"
        )
        recommendation = "stop_current_boundary_resampling_proxy"
        next_candidate_direction = [
            {
                "candidate_id": "boundary_exclusion_or_split_review",
                "role": "先判断哪些边界样本应从训练加权中排除或拆层，而不是继续加权。",
                "allowed_stage": "validation_only_design",
            },
            {
                "candidate_id": "probability_calibration_postprocess_readonly",
                "role": "只读评估校准后处理是否能降低 flat rate/ECE，不改正式推理。",
                "allowed_stage": "validation_only_design",
            },
        ]

    return {
        "review_version": "market_env_shadow_candidate_failure_rootcause_review_v1",
        "status": "ready",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "candidate_read": {
            "candidate_objective": candidate.get("candidate_objective"),
            "candidate_implementation_ready": candidate.get("candidate_implementation_ready"),
            "implementation_kind": candidate.get("implementation_kind"),
            "proxy_label_count": candidate.get("proxy_label_count"),
            "proxy_label_distribution": candidate.get("proxy_label_distribution"),
            "baseline_assigned": candidate.get("baseline_assigned"),
            "candidate_assigned": candidate.get("candidate_assigned"),
            "classification_uses_future_data": candidate.get("classification_uses_future_data"),
            "proxy_status": proxy.get("status"),
            "original_sample_count": proxy.get("original_sample_count"),
            "resampled_sample_count": proxy.get("resampled_sample_count"),
            "emphasized_sample_count": proxy.get("emphasized_sample_count"),
            "emphasized_sample_share": emphasized_share,
            "selection_policy": proxy.get("selection_policy"),
        },
        "metric_interpretation": {
            "semantic_agreement_delta": semantic_delta,
            "turn_capture_delta": turn_delta,
            "probability_flat_distribution_rate_delta": flat_delta,
            "probability_top2_margin_delta": top2_delta,
            "confidence_ece_proxy_delta": ece_delta,
            "raw_low_confidence_delta": low_conf_delta,
            "confidence_split_diagnosis": confidence_split_diagnosis.get("diagnosis"),
        },
        "rootcause": rootcause,
        "human_read": human_read,
        "stop_reasons": stop_reasons,
        "recommendation": recommendation,
        "next_candidate_direction": next_candidate_direction,
        "ready_for_formal_promotion": False,
        "formal_consumers": [],
        "must_not_read_as": [
            "formal_label_mapping_change",
            "market_env_training_target_change",
            "model_parameter_change",
            "active_pointer_change",
            "daily_facts_cache_refresh",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }


def _confidence_review(report: JsonDict) -> JsonDict:
    review = report.get("confidence_system_review")
    return review if isinstance(review, dict) else {}


def _build_shadow_validation_confidence_split_diagnosis(
    *,
    metric_rows: JsonRows,
    formal_report: JsonDict,
    shadow_report: JsonDict,
) -> JsonDict:
    """解释 shadow validation 中置信指标同升同降不一致的只读诊断。"""

    formal_confidence = _confidence_review(formal_report)
    shadow_confidence = _confidence_review(shadow_report)
    raw_low_delta = _metric_delta(metric_rows, "low_confidence_rate_mean")
    calibrated_low_delta = _metric_delta(metric_rows, "calibrated_low_confidence_rate_mean")
    ece_delta = _metric_delta(metric_rows, "confidence_ece_proxy_mean")
    semantic_delta = _metric_delta(metric_rows, "semantic_agreement_rate_mean")
    turn_delta = _metric_delta(metric_rows, "turn_capture_rate_mean")
    diagnosis = "insufficient_confidence_review"
    if raw_low_delta is not None and calibrated_low_delta is not None and ece_delta is not None:
        if raw_low_delta > 0.05 and calibrated_low_delta < -0.05 and ece_delta > 0.02:
            diagnosis = "raw_confidence_more_conservative_but_probability_calibration_worse"
        elif raw_low_delta > 0.05 and calibrated_low_delta > 0.05:
            diagnosis = "shadow_confidence_broadly_worse"
        elif raw_low_delta <= 0.0 and ece_delta <= 0.0:
            diagnosis = "shadow_confidence_broadly_better"
        else:
            diagnosis = "mixed_confidence_tradeoff"

    def _mean_delta(field: str) -> JsonDict:
        formal_value = _coerce_optional_float(formal_confidence.get(field))
        shadow_value = _coerce_optional_float(shadow_confidence.get(field))
        return {
            "field": field,
            "formal_value": formal_value,
            "shadow_value": shadow_value,
            "delta_shadow_minus_formal": (
                float(shadow_value - formal_value)
                if shadow_value is not None and formal_value is not None
                else None
            ),
        }

    by_index_rows: JsonRows = []
    formal_by_index = {
        str(row.get("index_symbol") or ""): row
        for item in _list_or_empty(formal_confidence.get("by_index"))
        if isinstance(item, dict)
        for row in [_dict_or_empty(item)]
    }
    shadow_by_index = {
        str(row.get("index_symbol") or ""): row
        for item in _list_or_empty(shadow_confidence.get("by_index"))
        if isinstance(item, dict)
        for row in [_dict_or_empty(item)]
    }
    for symbol in sorted(set(formal_by_index) | set(shadow_by_index)):
        formal_row = formal_by_index.get(symbol) or {}
        shadow_row = shadow_by_index.get(symbol) or {}
        row: JsonDict = {"index_symbol": symbol}
        for field in (
            "lt_validation_threshold_rate",
            "calibrated_low_confidence_rate",
            "ece_proxy",
            "probability_top2_margin_mean",
            "probability_normalized_entropy_mean",
            "probability_flat_distribution_rate",
        ):
            formal_value = _coerce_optional_float(formal_row.get(field))
            shadow_value = _coerce_optional_float(shadow_row.get(field))
            row[field] = {
                "formal_value": formal_value,
                "shadow_value": shadow_value,
                "delta_shadow_minus_formal": (
                    float(shadow_value - formal_value)
                    if shadow_value is not None and formal_value is not None
                    else None
                ),
            }
        row["formal_main_driver"] = formal_row.get("main_driver")
        row["shadow_main_driver"] = shadow_row.get("main_driver")
        row["formal_probability_compression_driver"] = formal_row.get("probability_compression_driver")
        row["shadow_probability_compression_driver"] = shadow_row.get("probability_compression_driver")
        by_index_rows.append(row)

    return {
        "review_version": "market_env_shadow_validation_confidence_split_diagnosis_v1",
        "status": "ready" if formal_confidence and shadow_confidence else "missing_confidence_review",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "diagnosis": diagnosis,
        "metric_read": {
            "semantic_agreement_delta": semantic_delta,
            "turn_capture_delta": turn_delta,
            "raw_low_confidence_delta": raw_low_delta,
            "calibrated_low_confidence_delta": calibrated_low_delta,
            "confidence_ece_proxy_delta": ece_delta,
        },
        "confidence_mean_delta_rows": [
            _mean_delta("lt_validation_threshold_rate_mean"),
            _mean_delta("calibrated_low_confidence_rate_mean"),
            _mean_delta("confidence_ece_proxy_mean"),
            _mean_delta("probability_top2_margin_mean"),
            _mean_delta("probability_normalized_entropy_mean"),
            _mean_delta("probability_flat_distribution_rate_mean"),
        ],
        "driver_compare": {
            "formal_driver_counts": formal_confidence.get("driver_counts"),
            "shadow_driver_counts": shadow_confidence.get("driver_counts"),
            "formal_probability_compression_driver_counts": formal_confidence.get(
                "probability_compression_driver_counts"
            ),
            "shadow_probability_compression_driver_counts": shadow_confidence.get(
                "probability_compression_driver_counts"
            ),
        },
        "by_index_delta_rows": by_index_rows,
        "human_read": (
            "若 raw 低置信升高但 calibrated 低置信下降，同时 ECE 升高，说明候选模型可能更保守，"
            "但概率分布和实际语义/转折代理的校准关系还不稳定，不能正式晋级。"
        ),
        "ready_for_formal_promotion": False,
        "formal_consumers": [],
        "must_not_read_as": [
            "formal_label_mapping_change",
            "market_env_training_target_change",
            "active_pointer_change",
            "daily_facts_cache_refresh",
            "rl_observation_change",
            "trading_decision_change",
            "team_gate_or_position_sizing_signal",
        ],
    }

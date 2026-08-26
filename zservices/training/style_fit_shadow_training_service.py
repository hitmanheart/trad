"""
文件路径：zservices/training/style_fit_shadow_training_service.py
文件名：style_fit_shadow_training_service.py
文件职责：
- 在正式 LGBM full-scope 周训成功后，复用现有选股历史与统一特征工具重训监督式 `style_fit shadow`；
- 只产出监督式 style_fit 模型与版本留痕；本服务自身不直接改变真钱裁决或 RL 真值标签；
- 当本次重训失败时，优先保留上一版成功 shadow 元数据，避免消费者读到空白状态。
"""

from __future__ import annotations

import json
import pickle
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex

import numpy as np
import pandas as pd

from config.unified_config_v2 import get_backtest_config
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
)
from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_window,
    build_supervised_features,
    get_default_lgbm_ranker_label_spec,
    normalise_ohlcv_df,
)
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.training.lgbm_training_runtime import (
    _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH,
    _load_selection_samples,
)

DEFAULT_WINDOW_DAYS = 365
DEFAULT_MIN_TRAIN_ROWS_PER_TRADER = 12
_STYLE_FIT_VALIDATION_FRACTION = 0.20
_STYLE_FIT_MIN_VALIDATION_DATES = 2
READONLY_STYLE_FIT_EXCEPTIONS = (TypeError, ValueError, OverflowError, AttributeError)
_DEFAULT_HORIZON_DAYS_BY_TRADER = {
    "stable": 12,
    "trend": 10,
    "opportunistic": 5,
    "explorer": 5,
}
_BASE_STYLE_FIT_FEATURE_COLS = ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]
_STYLE_FIT_EXTRA_FEATURE_COLS_BY_TRADER = {
    "opportunistic": [
        "turnover_spike_freq_20d",
        "gap_up_freq_20d",
        "amplitude_mean_20d",
        "return_skew_20d",
        "trend_persistence_10d",
    ],
    "explorer": [
        "amplitude_mean_20d",
        "crash_tail_ratio_20d",
        "return_skew_20d",
        "pullback_from_20d_high",
        "trend_persistence_10d",
        "return_5d",
        "return_10d",
        "rebound_from_10d_low",
        "volume_recovery_ratio_5d",
        "repair_zone_score_20d",
        "repair_overheat_excess_20d",
        "repair_falling_knife_excess_20d",
        "volatility_contraction_ratio_5d_20d",
    ],
}
_STYLE_FIT_MAX_SAMPLES_PER_DAY_BY_TRADER = {
    "explorer": 30,
}
_STYLE_FIT_SCORE_CALIBRATION_QUANTILES = [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]
_STYLE_FIT_SAMPLE_WEIGHT_POLICY_BY_TRADER = {
    "stable": "uniform_v1",
    "trend": "uniform_v1",
    "opportunistic": "uniform_v1",
    "explorer": "explorer_repair_focus_v1",
}
_HORIZON_DAYS_PATTERN = re.compile(r"_h(\d+)(?:$|_)")
_STYLE_FIT_LABEL_MATURITY_POLICY = "label_exit_trading_date_lte_training_as_of_date_v1"
_STYLE_FIT_VALIDATION_SPLIT_POLICY = "last_20pct_complete_as_of_dates_purged_by_label_exit_v1"
_STYLE_FIT_DEPLOYMENT_REFIT_POLICY = "all_mature_rows_after_internal_time_validation_v1"

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _SelectionSampleLike(Protocol):
    @property
    def symbol(self) -> str: ...

    @property
    def as_of_date(self) -> str: ...

    @property
    def trader_type(self) -> str: ...


@dataclass(frozen=True)
class _StyleFitLabelDrop:
    reason: str
    label_exit_date: str | None


def _runtime_relative(path: Path, *, runtime_dir: Path) -> str:
    try:
        return (Path("runtime_data") / path.relative_to(runtime_dir)).as_posix()
    except ValueError:
        return path.as_posix()


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> list[object]:
    if isinstance(value, list):
        return list(value)
    if isinstance(value, tuple):
        return list(value)
    return []


def _iterable_to_list_or_empty(value: object) -> list[object]:
    if isinstance(value, (str, bytes, bytearray)):
        return []
    if isinstance(value, Iterable):
        return list(value)
    return []


def _safe_float_value(value: object, default: float = 0.0) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(default)
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _safe_int_value(value: object, default: int = 0) -> int:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsIndex)):
            return int(default)
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _float_array(values: Iterable[object]) -> np.ndarray:
    return np.asarray([_safe_float_value(item, float("nan")) for item in values], dtype=np.float64)


def _numeric_series(frame: pd.DataFrame, column: str, fallback: pd.Series | None = None) -> pd.Series:
    if column in frame.columns:
        return pd.to_numeric(frame[column], errors="coerce").astype(float)
    if fallback is not None:
        return fallback
    return pd.Series(dtype=float)


def _normalize_trader_types(items: object) -> list[str]:
    allowed = {str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
    seen: set[str] = set()
    out: list[str] = []
    for item in _list_or_empty(items):
        trader_type = str(item or "").strip().lower()
        if not trader_type or trader_type not in allowed or trader_type in seen:
            continue
        seen.add(trader_type)
        out.append(trader_type)
    return out


def _infer_horizon_days_from_label_version(*, label_version: object, trader_type: str) -> int:
    text = str(label_version or "").strip()
    match = _HORIZON_DAYS_PATTERN.search(text)
    if match:
        try:
            parsed = int(match.group(1))
            if parsed > 0:
                return parsed
        except (TypeError, ValueError, OverflowError):
            pass
    return int(_DEFAULT_HORIZON_DAYS_BY_TRADER.get(str(trader_type or "").strip().lower(), 5))


def _resolve_style_fit_training_context(
    *,
    selector_manifest: Mapping[str, object],
    previous_registry_metadata: Mapping[str, object] | None,
) -> JsonDict:
    manifest = dict(selector_manifest or {})
    previous_meta = dict(previous_registry_metadata or {})
    formal_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    formal_trader_set = set(formal_traders)
    manifest_traders = _normalize_trader_types(manifest.get("trader_types") or [])
    manifest_horizons = _dict_or_empty(manifest.get("horizon_days_by_trader"))
    manifest_label_versions = _dict_or_empty(manifest.get("label_version_by_trader"))
    manifest_feature_scopes = _dict_or_empty(manifest.get("feature_scope_by_trader"))
    manifest_context_complete = set(manifest_traders) == formal_trader_set and all(
        str(manifest_label_versions.get(trader_type) or "").strip()
        and str(manifest_feature_scopes.get(trader_type) or "").strip()
        and _safe_int_value(manifest_horizons.get(trader_type)) > 0
        for trader_type in formal_traders
    )
    if not manifest_traders:
        manifest_traders = list(formal_traders)

    registry_trader_candidates: list[str] = []
    for key in (
        "label_version_by_trader",
        "feature_scope_by_trader",
        "feature_scope_signature_by_trader",
        "selector_model_matrix_by_trader",
        "per_trader_overrides",
    ):
        node = previous_meta.get(key)
        if isinstance(node, dict):
            registry_trader_candidates.extend(list(node.keys()))
    registry_traders = _normalize_trader_types(registry_trader_candidates)

    selector_model_matrix = previous_meta.get("selector_model_matrix_by_trader")
    per_trader_overrides = previous_meta.get("per_trader_overrides")
    targeted_adopt_traders = _normalize_trader_types(previous_meta.get("targeted_adopt_trader_types") or [])
    registry_label_versions = _dict_or_empty(previous_meta.get("label_version_by_trader"))
    registry_feature_scopes = _dict_or_empty(previous_meta.get("feature_scope_by_trader"))
    registry_context_complete = set(registry_traders) == formal_trader_set and all(
        str(registry_label_versions.get(trader_type) or "").strip()
        and str(registry_feature_scopes.get(trader_type) or "").strip()
        for trader_type in formal_traders
    )
    is_mixed_formal_current = registry_context_complete and (
        isinstance(selector_model_matrix, dict) or isinstance(per_trader_overrides, dict) or bool(targeted_adopt_traders)
    )
    use_mixed_registry_context = bool(is_mixed_formal_current and not manifest_context_complete)

    selected_traders = list(registry_traders) if use_mixed_registry_context else list(manifest_traders)
    if not selected_traders:
        selected_traders = list(formal_traders)

    label_versions_by_trader = registry_label_versions if use_mixed_registry_context else manifest_label_versions
    feature_scopes_by_trader = registry_feature_scopes if use_mixed_registry_context else manifest_feature_scopes
    resolved_horizons: dict[str, int] = {}
    for trader_type in selected_traders:
        raw_horizon = None if use_mixed_registry_context else manifest_horizons.get(trader_type)
        if isinstance(raw_horizon, (str, bytes, bytearray, SupportsIndex)):
            try:
                resolved = int(raw_horizon)
            except (TypeError, ValueError, OverflowError):
                resolved = _infer_horizon_days_from_label_version(
                    label_version=label_versions_by_trader.get(trader_type),
                    trader_type=trader_type,
                )
        else:
            resolved = _infer_horizon_days_from_label_version(
                label_version=label_versions_by_trader.get(trader_type),
                trader_type=trader_type,
            )
        if resolved <= 0:
            resolved = _infer_horizon_days_from_label_version(
                label_version=label_versions_by_trader.get(trader_type),
                trader_type=trader_type,
            )
        resolved_horizons[trader_type] = int(resolved)

    return {
        "trader_types": list(selected_traders),
        "horizon_days_by_trader": dict(resolved_horizons),
        "label_version_by_trader": {trader_type: str(label_versions_by_trader.get(trader_type) or "") for trader_type in selected_traders},
        "feature_scope_by_trader": {trader_type: str(feature_scopes_by_trader.get(trader_type) or "") for trader_type in selected_traders},
        "context_source": ("previous_registry_metadata_mixed_current" if use_mixed_registry_context else "selector_manifest"),
        "is_mixed_formal_current": bool(use_mixed_registry_context),
    }


def _build_score_calibration(raw_scores: object) -> JsonDict:
    arr = _float_array(_iterable_to_list_or_empty(raw_scores))
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return {
            "method": "missing_score_calibration_v1",
            "sample_count": 0,
            "quantiles": [],
            "raw_scores": [],
            "mean": 0.0,
            "std": 0.0,
        }
    quantiles = [float(item) for item in _STYLE_FIT_SCORE_CALIBRATION_QUANTILES]
    raw_quantiles = np.quantile(arr, quantiles).astype(float).tolist()
    std = float(np.std(arr.astype(np.float64))) if arr.size >= 2 else 0.0
    return {
        "method": "empirical_quantile_v1",
        "sample_count": int(arr.size),
        "quantiles": quantiles,
        "raw_scores": [float(item) for item in raw_quantiles],
        "mean": float(np.mean(arr.astype(np.float64))),
        "std": float(std),
    }


def _clip01(value: object) -> float | None:
    out = _finite_float(value)
    if out is None:
        return None
    return float(np.clip(out, 0.0, 1.0))


def _finite_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return float(out) if np.isfinite(out) else None


def _summarise_sample_weights(weights: list[float]) -> JsonDict:
    arr = _float_array(weights)
    arr = arr[np.isfinite(arr)]
    if arr.size == 0:
        return {
            "sample_count": 0,
            "mean": None,
            "min": None,
            "p25": None,
            "p50": None,
            "p75": None,
            "max": None,
        }
    return {
        "sample_count": int(arr.size),
        "mean": float(np.mean(arr.astype(np.float64))),
        "min": float(np.min(arr)),
        "p25": float(np.quantile(arr, 0.25)),
        "p50": float(np.quantile(arr, 0.50)),
        "p75": float(np.quantile(arr, 0.75)),
        "max": float(np.max(arr)),
    }


def _compute_style_fit_sample_weight(*, trader_type: str, features: Mapping[str, object]) -> tuple[float, JsonDict]:
    tt = str(trader_type or "").strip().lower()
    policy = str(_STYLE_FIT_SAMPLE_WEIGHT_POLICY_BY_TRADER.get(tt) or "uniform_v1")
    if policy != "explorer_repair_focus_v1":
        return 1.0, {"policy": policy}

    repair_zone = _clip01(features.get("repair_zone_score_20d")) or 0.0
    rebound = _clip01((_finite_float(features.get("rebound_from_10d_low")) or 0.0) / 0.12) or 0.0
    vol_contract = _clip01(features.get("volatility_contraction_ratio_5d_20d")) or 0.0
    crash_tail = _clip01((_finite_float(features.get("crash_tail_ratio_20d")) or 0.0) / 0.10) or 0.0
    amplitude = _clip01((_finite_float(features.get("amplitude_mean_20d")) or 0.0) / 0.05) or 0.0
    pullback_raw = _finite_float(features.get("pullback_from_20d_high")) or 0.0
    pullback = _clip01(abs(min(pullback_raw, 0.0)) / 0.12) or 0.0
    overheat = _clip01((_finite_float(features.get("repair_overheat_excess_20d")) or 0.0) / 0.05) or 0.0
    falling = _clip01((_finite_float(features.get("repair_falling_knife_excess_20d")) or 0.0) / 0.05) or 0.0
    ret_10d = _finite_float(features.get("return_10d")) or 0.0
    short_chase = _clip01(max(ret_10d - 0.15, 0.0) / 0.12) or 0.0
    low_dislocation_penalty = 1.0 if crash_tail <= 0.05 and amplitude <= 0.50 else 0.0
    dislocation = float(np.clip((crash_tail + amplitude + pullback) / 3.0, 0.0, 1.0))

    weight = 0.35 + 0.70 * repair_zone + 0.25 * rebound + 0.20 * vol_contract + 0.25 * dislocation - 0.55 * overheat - 0.45 * falling - 0.35 * short_chase - 0.20 * low_dislocation_penalty
    weight = float(np.clip(weight, 0.15, 2.50))
    return weight, {
        "policy": policy,
        "repair_zone_score": float(repair_zone),
        "rebound_score": float(rebound),
        "volatility_contraction_score": float(vol_contract),
        "dislocation_score": float(dislocation),
        "overheat_penalty": float(overheat),
        "falling_knife_penalty": float(falling),
        "short_chase_penalty": float(short_chase),
        "low_dislocation_penalty": float(low_dislocation_penalty),
    }


def _read_json_dict(path: Path | None) -> JsonDict:
    candidate = Path(path) if path is not None else None
    if candidate is None or not candidate.exists():
        return {}
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return _dict_or_empty(payload)


def _build_style_fit_feature_row(*, ohlcv_df: pd.DataFrame, as_of_date: str) -> dict[str, float] | None:
    features = build_supervised_features(ohlcv_df=ohlcv_df, as_of_date=as_of_date)
    if not isinstance(features, dict):
        return None
    df = normalise_ohlcv_df(ohlcv_df)
    if df.empty or "close" not in df.columns or "volume" not in df.columns:
        return None
    base_ts = pd.Timestamp(as_of_date).normalize()
    try:
        pos0 = int(df.index.searchsorted(base_ts, side="left"))
    except (TypeError, ValueError):
        return None
    if pos0 < 0 or pos0 >= len(df.index):
        return None
    hist = df.iloc[: pos0 + 1].copy()
    if hist.empty:
        return None
    close = _numeric_series(hist, "close")
    open_ = _numeric_series(hist, "open", close)
    high = _numeric_series(hist, "high", close)
    low = _numeric_series(hist, "low", close)
    volume = _numeric_series(hist, "volume")
    rets = close.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    if close.empty or volume.empty:
        return None
    recent20_close = close.tail(20)
    recent20_high = high.tail(20)
    recent20_low = low.tail(20)
    recent20_rets = rets.tail(20)
    recent5_rets = rets.tail(5)
    recent10_rets = rets.tail(10)
    recent20_volume = volume.tail(20)
    recent5_volume = volume.tail(5)
    recent10_low = low.tail(10)
    amplitude = ((recent20_high - recent20_low) / recent20_close.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan)
    gap = (open_ / close.shift(1) - 1.0).replace([np.inf, -np.inf], np.nan).tail(20)
    volume_mean = volume.rolling(60, min_periods=5).mean()
    volume_spike = (volume / volume_mean.replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan).tail(20)
    high20 = high.rolling(20, min_periods=5).max()
    ret_5d_series = close.pct_change(periods=5)
    ret_10d_series = close.pct_change(periods=10)
    ret_5d = float(ret_5d_series.iloc[-1]) if len(ret_5d_series) else float("nan")
    ret_10d = float(ret_10d_series.iloc[-1]) if len(ret_10d_series) else float("nan")
    ret_20d_raw = _safe_float_value(features.get("return_20d"), float("nan"))
    ret_20d = float(ret_20d_raw) if np.isfinite(ret_20d_raw) else float("nan")
    recent10_low_min = float(recent10_low.min()) if not recent10_low.dropna().empty else float("nan")
    rebound_from_10d_low = float(close.iloc[-1] / recent10_low_min - 1.0) if np.isfinite(recent10_low_min) and recent10_low_min > 0.0 else float("nan")
    volume_recovery_ratio_5d = (
        float(recent5_volume.mean() / recent20_volume.mean() - 1.0)
        if not recent5_volume.dropna().empty and not recent20_volume.dropna().empty and float(recent20_volume.mean()) > 0.0
        else float("nan")
    )
    repair_zone_mid = 0.02
    repair_zone_half_width = 0.12
    repair_zone_score_20d = float(max(1.0 - abs(ret_20d - repair_zone_mid) / repair_zone_half_width, 0.0)) if np.isfinite(ret_20d) else float("nan")
    repair_overheat_excess_20d = float(max(ret_20d - 0.12, 0.0)) if np.isfinite(ret_20d) else float("nan")
    repair_falling_knife_excess_20d = float(max(-ret_20d - 0.10, 0.0)) if np.isfinite(ret_20d) else float("nan")
    recent5_vol = float(recent5_rets.std(ddof=0)) if len(recent5_rets.dropna()) >= 2 else float("nan")
    recent20_vol = float(recent20_rets.std(ddof=0)) if len(recent20_rets.dropna()) >= 2 else float("nan")
    volatility_contraction_ratio_5d_20d = float(1.0 - recent5_vol / max(recent20_vol, 1e-6)) if np.isfinite(recent5_vol) and np.isfinite(recent20_vol) and recent20_vol > 0.0 else float("nan")
    features.update(
        {
            "amplitude_mean_20d": float(amplitude.mean()) if not amplitude.dropna().empty else float("nan"),
            "gap_up_freq_20d": float((gap.dropna() > 0.01).mean()) if not gap.dropna().empty else float("nan"),
            "turnover_spike_freq_20d": float((volume_spike.dropna() > 1.8).mean()) if not volume_spike.dropna().empty else float("nan"),
            "return_skew_20d": _safe_float_value(recent20_rets.skew(), float("nan")) if len(recent20_rets.dropna()) >= 3 else float("nan"),
            "crash_tail_ratio_20d": float((recent20_rets.dropna() < -0.05).mean()) if not recent20_rets.dropna().empty else float("nan"),
            "trend_persistence_10d": float((recent10_rets.dropna() > 0.0).mean()) if not recent10_rets.dropna().empty else float("nan"),
            "pullback_from_20d_high": (
                float(_safe_float_value(close.iloc[-1], float("nan")) / _safe_float_value(high20.iloc[-1], 0.0) - 1.0)
                if len(high20) and _safe_float_value(high20.iloc[-1], 0.0) > 0.0
                else float("nan")
            ),
            "return_5d": float(ret_5d) if np.isfinite(ret_5d) else float("nan"),
            "return_10d": float(ret_10d) if np.isfinite(ret_10d) else float("nan"),
            "rebound_from_10d_low": float(rebound_from_10d_low) if np.isfinite(rebound_from_10d_low) else float("nan"),
            "volume_recovery_ratio_5d": float(volume_recovery_ratio_5d) if np.isfinite(volume_recovery_ratio_5d) else float("nan"),
            "repair_zone_score_20d": float(repair_zone_score_20d) if np.isfinite(repair_zone_score_20d) else float("nan"),
            "repair_overheat_excess_20d": float(repair_overheat_excess_20d) if np.isfinite(repair_overheat_excess_20d) else float("nan"),
            "repair_falling_knife_excess_20d": float(repair_falling_knife_excess_20d) if np.isfinite(repair_falling_knife_excess_20d) else float("nan"),
            "volatility_contraction_ratio_5d_20d": float(volatility_contraction_ratio_5d_20d) if np.isfinite(volatility_contraction_ratio_5d_20d) else float("nan"),
        }
    )
    return features


def _build_style_fit_features_and_label(
    *,
    symbol: str,
    as_of_date: str,
    trader_type: str,
    horizon_days: int,
    lookback_days: int,
    commission: float,
    slippage: float,
    label_maturity_cutoff_date: date | None = None,
) -> tuple[dict[str, float], float, JsonDict, str] | _StyleFitLabelDrop | None:
    mgr = get_local_unified_data_manager()
    base_dt = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    start = (base_dt - timedelta(days=lookback_days + 20)).isoformat()
    end = (base_dt + timedelta(days=horizon_days + 30)).isoformat()
    raw = mgr.get_stock_data(symbol=symbol, start_date=start, end_date=end)
    if not isinstance(raw, pd.DataFrame) or raw.empty:
        return None
    features = _build_style_fit_feature_row(ohlcv_df=raw, as_of_date=as_of_date)
    if features is None:
        return None
    df = normalise_ohlcv_df(raw)
    if df.empty or "open" not in df.columns:
        return None
    base_ts = pd.Timestamp(as_of_date).normalize()
    try:
        pos0 = int(df.index.searchsorted(base_ts, side="left"))
    except (TypeError, ValueError):
        return None
    pos_entry = pos0 + 1
    pos_exit = pos_entry + int(horizon_days)
    if pos_entry <= pos0 or pos_exit <= pos_entry or pos_exit >= len(df.index):
        if label_maturity_cutoff_date is not None:
            return _StyleFitLabelDrop(
                reason="label_maturity_unproven_missing_exit_date",
                label_exit_date=None,
            )
        return None
    label_exit_date = pd.Timestamp(df.index[pos_exit]).date()
    if label_maturity_cutoff_date is not None and label_exit_date > label_maturity_cutoff_date:
        return _StyleFitLabelDrop(
            reason="label_exit_after_training_as_of_date",
            label_exit_date=label_exit_date.isoformat(),
        )
    label_spec = get_default_lgbm_ranker_label_spec(trader_type=trader_type, horizon_days=horizon_days)
    win = df.iloc[pos_entry : pos_exit + 1].copy()
    label_value = build_ranker_label_from_window(
        label_family=str(label_spec.get("label_family") or "raw_return_v1"),
        open_entry=float(df.iloc[pos_entry]["open"]),
        open_exit=float(df.iloc[pos_exit]["open"]),
        highs=_numeric_series(win, "high").tolist() if "high" in win.columns else [],
        lows=_numeric_series(win, "low").tolist() if "low" in win.columns else [],
        commission=float(commission),
        slippage=float(slippage),
        epsilon=_safe_float_value(label_spec.get("label_epsilon"), 0.005),
        tail_risk_threshold=_safe_float_value(label_spec.get("tail_risk_threshold"), 0.08),
    )
    if label_value is None:
        return None
    return features, float(label_value), _dict_or_empty(label_spec), label_exit_date.isoformat()


def _resolve_style_fit_training_dates(
    *,
    training_as_of_date: str | None,
    window_days: int,
) -> tuple[date, date]:
    raw = str(training_as_of_date or "").strip()
    if raw:
        try:
            resolved_as_of_date = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(f"invalid_training_as_of_date:{raw}:expected_yyyy_mm_dd") from exc
    else:
        resolved_as_of_date = date.today()
    return resolved_as_of_date, resolved_as_of_date - timedelta(days=int(window_days))


def _require_style_fit_research_output_paths(
    *,
    runtime_dir: Path,
    model_dir: Path,
    artifact_dir: Path | None,
    training_as_of_date: str | None,
) -> None:
    if not str(training_as_of_date or "").strip():
        raise ValueError("style_fit_v3_training_requires_explicit_training_as_of_date")
    if artifact_dir is None:
        raise ValueError("style_fit_v3_training_requires_explicit_artifact_dir")
    research_root = (runtime_dir / "research").resolve()
    resolved_model_dir = model_dir.resolve()
    resolved_artifact_dir = artifact_dir.resolve()
    if not resolved_model_dir.is_relative_to(research_root):
        raise ValueError("style_fit_v3_training_model_dir_must_be_research_isolated")
    if not resolved_artifact_dir.is_relative_to(research_root):
        raise ValueError("style_fit_v3_training_artifact_dir_must_be_research_isolated")


def _split_style_fit_train_validation_by_date(
    df: pd.DataFrame,
    *,
    validation_fraction: float = _STYLE_FIT_VALIDATION_FRACTION,
) -> tuple[pd.DataFrame, pd.DataFrame, JsonDict]:
    required_columns = {"as_of_date", "__label_exit_date"}
    missing_columns = sorted(required_columns.difference(set(df.columns)))
    if missing_columns:
        raise ValueError(f"temporal_validation_columns_missing:{','.join(missing_columns)}")

    work = df.copy()
    for column in sorted(required_columns):
        values = work[column].astype(str)
        parsed = pd.to_datetime(values, format="%Y-%m-%d", errors="coerce")
        if bool(parsed.isna().any()):
            raise ValueError(f"temporal_validation_invalid_date:{column}")
        work[column] = parsed.dt.strftime("%Y-%m-%d")

    unique_dates = sorted({str(value) for value in work["as_of_date"].tolist()})
    if len(unique_dates) <= _STYLE_FIT_MIN_VALIDATION_DATES:
        raise ValueError("insufficient_unique_dates_for_temporal_validation")
    validation_date_count = max(
        _STYLE_FIT_MIN_VALIDATION_DATES,
        int(np.ceil(float(len(unique_dates)) * float(validation_fraction))),
    )
    if validation_date_count >= len(unique_dates):
        raise ValueError("insufficient_train_dates_for_temporal_validation")

    validation_dates = unique_dates[-validation_date_count:]
    validation_start_date = validation_dates[0]
    train_candidates = work[work["as_of_date"] < validation_start_date]
    validation = work[work["as_of_date"] >= validation_start_date]
    purge_mask = train_candidates["__label_exit_date"] >= validation_start_date
    purged = train_candidates[purge_mask]
    train = train_candidates[~purge_mask]
    train_dates = sorted({str(value) for value in train["as_of_date"].tolist()})
    purged_dates = sorted({str(value) for value in purged["as_of_date"].tolist()})
    if not train_dates:
        raise ValueError("empty_train_after_temporal_validation_purge")
    if validation.empty:
        raise ValueError("empty_validation_after_temporal_split")

    split_summary: JsonDict = {
        "policy": _STYLE_FIT_VALIDATION_SPLIT_POLICY,
        "validation_fraction": float(validation_fraction),
        "all_mature_row_count": int(len(work)),
        "all_unique_date_count": int(len(unique_dates)),
        "train_start_date": train_dates[0],
        "train_end_date": train_dates[-1],
        "train_unique_date_count": int(len(train_dates)),
        "train_row_count": int(len(train)),
        "validation_start_date": validation_dates[0],
        "validation_end_date": validation_dates[-1],
        "validation_unique_date_count": int(len(validation_dates)),
        "validation_row_count": int(len(validation)),
        "purged_train_date_count": int(len(purged_dates)),
        "purged_train_row_count": int(len(purged)),
        "deployment_refit_policy": _STYLE_FIT_DEPLOYMENT_REFIT_POLICY,
        "validation_metric_scope": "internal_time_holdout_not_promotion_evidence",
    }
    return train, validation, split_summary


def _resolve_previous_shadow_metadata(previous_registry_metadata: Mapping[str, object] | None) -> dict[str, str] | None:
    meta = dict(previous_registry_metadata or {})
    source_mode = str(meta.get("style_fit_source_mode") or "").strip().lower()
    if source_mode != "supervised":
        return None
    version_id = str(meta.get("style_fit_shadow_version_id") or "").strip()
    if not version_id:
        return None
    return {
        "style_fit_source_mode": str(source_mode),
        "style_fit_shadow_version_id": version_id,
        "style_fit_shadow_label_version": str(meta.get("style_fit_shadow_label_version") or STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION),
        "style_fit_shadow_artifact_path": str(meta.get("style_fit_shadow_artifact_path") or _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH),
        "style_fit_shadow_trained_at": str(meta.get("style_fit_shadow_trained_at") or ""),
        "style_fit_shadow_status": "stale_previous_version_kept",
    }


def _apply_style_fit_sample_cap(
    *,
    trader_type: str,
    samples: Sequence[_SelectionSampleLike],
) -> tuple[list[_SelectionSampleLike], JsonDict]:
    cap = int(_STYLE_FIT_MAX_SAMPLES_PER_DAY_BY_TRADER.get(str(trader_type).strip().lower(), 0) or 0)
    if cap <= 0:
        return list(samples), {"cap_per_day": None, "days_trimmed": 0, "dropped_samples": 0}
    grouped: dict[str, list[_SelectionSampleLike]] = defaultdict(list)
    for sample in list(samples or []):
        grouped[str(getattr(sample, "as_of_date", ""))].append(sample)
    trimmed: list[_SelectionSampleLike] = []
    days_trimmed = 0
    dropped = 0
    for as_of_date in sorted(grouped.keys()):
        rows = list(grouped.get(as_of_date) or [])
        if len(rows) > cap:
            days_trimmed += 1
            dropped += len(rows) - cap
        trimmed.extend(rows[:cap])
    return trimmed, {
        "cap_per_day": int(cap),
        "days_trimmed": int(days_trimmed),
        "dropped_samples": int(dropped),
    }


def _build_success_shadow_metadata(
    *,
    selector_version_id: str,
    job_id: str,
    artifact_path: str,
    trained_at: str,
) -> dict[str, str]:
    return {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": (f"supervised_shadow::{STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION}::{selector_version_id}::{job_id}"),
        "style_fit_shadow_design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
        "style_fit_shadow_label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
        "style_fit_shadow_artifact_path": str(artifact_path),
        "style_fit_shadow_trained_at": str(trained_at),
        "style_fit_shadow_status": "supervised_shadow_trained",
    }


def update_selector_manifest_style_fit_shadow_metadata(
    *,
    manifest_path: str | Path,
    shadow_metadata: Mapping[str, object],
) -> JsonDict:
    path = Path(manifest_path)
    payload = _read_json_dict(path)
    if not payload:
        raise FileNotFoundError(f"selector_manifest_missing:{path.as_posix()}")
    payload.update(
        {
            "style_fit_source_mode": str(shadow_metadata.get("style_fit_source_mode") or payload.get("style_fit_source_mode") or ""),
            "style_fit_shadow_version_id": str(shadow_metadata.get("style_fit_shadow_version_id") or payload.get("style_fit_shadow_version_id") or ""),
            "style_fit_shadow_design_version": str(shadow_metadata.get("style_fit_shadow_design_version") or payload.get("style_fit_shadow_design_version") or ""),
            "style_fit_shadow_label_version": str(shadow_metadata.get("style_fit_shadow_label_version") or payload.get("style_fit_shadow_label_version") or ""),
            "style_fit_shadow_artifact_path": str(shadow_metadata.get("style_fit_shadow_artifact_path") or payload.get("style_fit_shadow_artifact_path") or ""),
            "style_fit_shadow_trained_at": str(shadow_metadata.get("style_fit_shadow_trained_at") or payload.get("style_fit_shadow_trained_at") or ""),
            "style_fit_shadow_status": str(shadow_metadata.get("style_fit_shadow_status") or payload.get("style_fit_shadow_status") or ""),
        }
    )
    _safe_write_json(path, payload)
    return payload


def train_style_fit_shadow_supervised(
    *,
    runtime_dir: Path,
    model_dir: Path,
    selector_manifest: Mapping[str, object],
    selector_version_id: str,
    job_id: str,
    previous_registry_metadata: Mapping[str, object] | None = None,
    artifact_dir: Path | None = None,
    training_as_of_date: str | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    min_train_rows_per_trader: int = DEFAULT_MIN_TRAIN_ROWS_PER_TRADER,
) -> JsonDict:
    _require_style_fit_research_output_paths(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        artifact_dir=artifact_dir,
        training_as_of_date=training_as_of_date,
    )
    selector_manifest_path = str(
        selector_manifest.get("manifest_path")
        or selector_manifest.get("stock_selector_manifest_path")
        or ""
    ).strip()
    if not selector_manifest_path:
        previous_shadow = _resolve_previous_shadow_metadata(previous_registry_metadata)
        status = "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current"
        error = "style_fit_requires_selector_manifest_path"
        return {
            "success": False,
            "status": status,
            "error": error,
            "resolved_shadow_metadata": previous_shadow,
            "selector_as_of_date": str(selector_manifest.get("as_of_date") or "").strip(),
            "training_as_of_date": str(training_as_of_date or "").strip(),
            "maintenance": {
                "status": status,
                "trigger_reason": "selector_manifest_identity_missing",
                "formal_use_allowed": False,
                "error": error,
            },
        }
    resolved_training_as_of_date, window_start_date = _resolve_style_fit_training_dates(
        training_as_of_date=training_as_of_date,
        window_days=int(window_days),
    )
    try:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except (ImportError, ModuleNotFoundError) as exc:  # pragma: no cover
        previous_shadow = _resolve_previous_shadow_metadata(previous_registry_metadata)
        return {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": f"sklearn_unavailable:{exc}",
            "resolved_shadow_metadata": previous_shadow,
            "maintenance": {
                "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
                "trigger_reason": "weekly_lgbm_training_completed",
                "formal_use_allowed": False,
                "error": f"sklearn_unavailable:{exc}",
            },
        }

    samples, raw_sample_stats = _load_selection_samples(
        runtime_dir=runtime_dir,
        window_days=int(window_days),
        as_of_date=resolved_training_as_of_date,
    )
    sample_stats = _dict_or_empty(raw_sample_stats)
    training_context = _resolve_style_fit_training_context(
        selector_manifest=dict(selector_manifest or {}),
        previous_registry_metadata=previous_registry_metadata,
    )
    selector_as_of_date = str(selector_manifest.get("as_of_date") or "").strip()
    selected_traders = _normalize_trader_types(training_context.get("trader_types") or [])
    horizon_days_by_trader = _dict_or_empty(training_context.get("horizon_days_by_trader"))

    per_trader_rows: dict[str, list[_SelectionSampleLike]] = {trader: [] for trader in selected_traders}
    for raw_sample in samples:
        if raw_sample.trader_type in per_trader_rows:
            per_trader_rows[raw_sample.trader_type].append(raw_sample)

    trained_models: JsonRows = []
    successful_traders: list[str] = []
    total_rows = 0
    trained_at = datetime.now().isoformat()
    out_dir = model_dir / "style_fit_shadow_supervised"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        backtest_cfg = get_backtest_config()
        commission = float(backtest_cfg.commission)
        slippage = float(backtest_cfg.slippage)
    except READONLY_STYLE_FIT_EXCEPTIONS:
        commission = 0.0
        slippage = 0.0

    for trader_type in selected_traders:
        trader_samples_raw = list(per_trader_rows.get(trader_type) or [])
        trader_samples, sample_cap_meta = _apply_style_fit_sample_cap(
            trader_type=trader_type,
            samples=trader_samples_raw,
        )
        horizon_days = _safe_int_value(
            horizon_days_by_trader.get(trader_type),
            int(_DEFAULT_HORIZON_DAYS_BY_TRADER.get(trader_type) or 5),
        )
        feature_cols = list(_BASE_STYLE_FIT_FEATURE_COLS) + list(_STYLE_FIT_EXTRA_FEATURE_COLS_BY_TRADER.get(trader_type, []))
        rows: JsonRows = []
        labels: list[float] = []
        sample_weights: list[float] = []
        drop_reasons: dict[str, int] = {}
        label_exit_dates: list[str] = []
        label_spec: JsonDict = _dict_or_empty(
            get_default_lgbm_ranker_label_spec(
                trader_type=trader_type,
                horizon_days=horizon_days,
            )
        )

        for trader_sample in trader_samples:
            built = _build_style_fit_features_and_label(
                symbol=trader_sample.symbol,
                as_of_date=trader_sample.as_of_date,
                trader_type=trader_type,
                horizon_days=horizon_days,
                lookback_days=90,
                commission=commission,
                slippage=slippage,
                label_maturity_cutoff_date=resolved_training_as_of_date,
            )
            if isinstance(built, _StyleFitLabelDrop):
                drop_reasons[built.reason] = int(drop_reasons.get(built.reason) or 0) + 1
                continue
            if built is None:
                drop_reasons["missing_data"] = int(drop_reasons.get("missing_data") or 0) + 1
                continue
            feats, label_value, label_spec, label_exit_date = built
            missing_feature = False
            for col in feature_cols:
                try:
                    value = _safe_float_value(feats.get(col), float("nan"))
                except (TypeError, ValueError, OverflowError):
                    missing_feature = True
                    break
                if not np.isfinite(value):
                    missing_feature = True
                    break
            if missing_feature:
                drop_reasons["missing_style_fit_feature"] = int(drop_reasons.get("missing_style_fit_feature") or 0) + 1
                continue
            label_exit_dates.append(str(label_exit_date))
            rows.append(
                {
                    **dict(feats),
                    "as_of_date": str(trader_sample.as_of_date),
                    "symbol": str(trader_sample.symbol),
                    "__label_exit_date": str(label_exit_date),
                }
            )
            labels.append(float(label_value))
            sample_weight, _sample_weight_diag = _compute_style_fit_sample_weight(
                trader_type=trader_type,
                features=feats,
            )
            sample_weights.append(float(sample_weight))

        if len(rows) < int(min_train_rows_per_trader):
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "insufficient_rows",
                    "row_count": int(len(rows)),
                    "required_min_rows": int(min_train_rows_per_trader),
                    "horizon_days": int(horizon_days),
                    "drop_reasons": drop_reasons,
                    "sample_cap": dict(sample_cap_meta),
                    "sample_weight_policy": str(_STYLE_FIT_SAMPLE_WEIGHT_POLICY_BY_TRADER.get(trader_type) or "uniform_v1"),
                    "sample_weight_summary": _summarise_sample_weights(sample_weights),
                    "training_as_of_date": resolved_training_as_of_date.isoformat(),
                    "window_start_date": window_start_date.isoformat(),
                    "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
                    "label_maturity_drop_count": int(drop_reasons.get("label_exit_after_training_as_of_date", 0) + drop_reasons.get("label_maturity_unproven_missing_exit_date", 0)),
                }
            )
            continue

        df = pd.DataFrame(rows)
        df["__label"] = np.asarray(labels, dtype=float)
        df["__sample_weight"] = np.asarray(sample_weights, dtype=float)
        df = df.sort_values(["as_of_date", "symbol"], ascending=[True, True])
        X = df[feature_cols].to_numpy(dtype=float)
        y = df["__label"].to_numpy(dtype=float)
        weights = df["__sample_weight"].to_numpy(dtype=float)
        if X.shape[0] != y.shape[0]:
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "shape_mismatch",
                    "row_count": int(X.shape[0]),
                    "label_count": int(y.shape[0]),
                    "horizon_days": int(horizon_days),
                }
            )
            continue

        try:
            train_df, validation_df, split_summary = _split_style_fit_train_validation_by_date(df)
        except ValueError as exc:
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": str(exc),
                    "row_count": int(len(df)),
                    "required_min_rows": int(min_train_rows_per_trader),
                    "horizon_days": int(horizon_days),
                }
            )
            continue
        if len(train_df) < int(min_train_rows_per_trader):
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "insufficient_train_rows_after_temporal_validation_purge",
                    "row_count": int(len(df)),
                    "train_count": int(len(train_df)),
                    "required_min_rows": int(min_train_rows_per_trader),
                    "horizon_days": int(horizon_days),
                    "split_summary": dict(split_summary),
                }
            )
            continue

        X_train = train_df[feature_cols].to_numpy(dtype=float)
        y_train = train_df["__label"].to_numpy(dtype=float)
        w_train = train_df["__sample_weight"].to_numpy(dtype=float)
        X_val = validation_df[feature_cols].to_numpy(dtype=float)
        y_val = validation_df["__label"].to_numpy(dtype=float)

        evaluation_pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        evaluation_pipe.fit(X_train, y_train, model__sample_weight=w_train)
        y_pred = evaluation_pipe.predict(X_val)
        corr = 0.0
        if len(y_val) >= 2:
            try:
                corr = float(np.corrcoef(y_val, y_pred)[0, 1])
            except (TypeError, ValueError, FloatingPointError):
                corr = 0.0
        if not np.isfinite(corr):
            corr = 0.0

        deployment_pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        deployment_pipe.fit(X, y, model__sample_weight=weights)
        deployment_pred = deployment_pipe.predict(X)
        score_calibration = _build_score_calibration(deployment_pred)
        model_path = out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": deployment_pipe,
                    "feature_cols": feature_cols,
                    "trader_type": trader_type,
                    "selector_version_id": selector_version_id,
                    "selector_as_of_date": selector_as_of_date,
                    "trained_at": trained_at,
                    "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
                    "feature_set_version": STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
                    "label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
                    "label_spec": dict(label_spec),
                    "horizon_days": int(horizon_days),
                    "sample_cap": dict(sample_cap_meta),
                    "sample_weight_policy": str(_STYLE_FIT_SAMPLE_WEIGHT_POLICY_BY_TRADER.get(trader_type) or "uniform_v1"),
                    "sample_weight_summary": _summarise_sample_weights(sample_weights),
                    "score_calibration": dict(score_calibration),
                    "split_summary": dict(split_summary),
                    "training_as_of_date": resolved_training_as_of_date.isoformat(),
                    "window_start_date": window_start_date.isoformat(),
                    "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
                    "label_exit_date_min": min(label_exit_dates) if label_exit_dates else None,
                    "label_exit_date_max": max(label_exit_dates) if label_exit_dates else None,
                },
                f,
            )

        total_rows += int(len(y))
        successful_traders.append(trader_type)
        trained_models.append(
            {
                "trader_type": trader_type,
                "success": True,
                "row_count": int(len(y)),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "deployment_train_count": int(len(y)),
                "validation_corr": float(corr),
                "split_summary": dict(split_summary),
                "label_mean": float(np.mean(y)) if len(y) else 0.0,
                "label_positive_rate": float(np.mean(y > 0.0)) if len(y) else 0.0,
                "feature_cols": list(feature_cols),
                "label_spec": dict(label_spec),
                "label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
                "horizon_days": int(horizon_days),
                "model_path": model_path.as_posix(),
                "drop_reasons": drop_reasons,
                "sample_cap": dict(sample_cap_meta),
                "sample_weight_policy": str(_STYLE_FIT_SAMPLE_WEIGHT_POLICY_BY_TRADER.get(trader_type) or "uniform_v1"),
                "sample_weight_summary": _summarise_sample_weights(sample_weights),
                "score_calibration": dict(score_calibration),
                "selector_as_of_date": selector_as_of_date,
                "training_as_of_date": resolved_training_as_of_date.isoformat(),
                "window_start_date": window_start_date.isoformat(),
                "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
                "label_maturity_drop_count": int(drop_reasons.get("label_exit_after_training_as_of_date", 0) + drop_reasons.get("label_maturity_unproven_missing_exit_date", 0)),
                "label_exit_date_min": min(label_exit_dates) if label_exit_dates else None,
                "label_exit_date_max": max(label_exit_dates) if label_exit_dates else None,
            }
        )

    training_scope_complete = bool(selected_traders) and set(successful_traders) == set(selected_traders)
    if not training_scope_complete:
        previous_shadow = _resolve_previous_shadow_metadata(previous_registry_metadata)
        training_error = "no_style_fit_shadow_models_trained" if not successful_traders else "incomplete_style_fit_shadow_trader_scope"
        training_status = "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current"
        return {
            "success": False,
            "status": training_status,
            "error": training_error,
            "resolved_shadow_metadata": previous_shadow,
            "sample_stats": sample_stats,
            "models": trained_models,
            "selector_as_of_date": selector_as_of_date,
            "training_as_of_date": resolved_training_as_of_date.isoformat(),
            "window_start_date": window_start_date.isoformat(),
            "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
            "label_maturity_drop_counts_by_trader": {
                str(item.get("trader_type") or ""): _safe_int_value(item.get("label_maturity_drop_count")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")
            },
            "maintenance": {
                "status": training_status,
                "trigger_reason": "weekly_lgbm_training_completed",
                "formal_use_allowed": False,
                "error": training_error,
                "window_days": int(window_days),
                "selection_record_count": _safe_int_value(sample_stats.get("selection_record_count")),
                "successful_traders": list(successful_traders),
                "failed_traders": [str(item.get("trader_type") or "") for item in trained_models if isinstance(item, dict) and not bool(item.get("success"))],
            },
        }

    resolved_artifact_dir = artifact_dir or (runtime_dir / "style_fit_shadow_supervised")
    resolved_artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact_date = resolved_training_as_of_date.isoformat() if str(training_as_of_date or "").strip() else str(selector_manifest.get("as_of_date") or "unknown")
    artifact_path = resolved_artifact_dir / f"{artifact_date}_style_fit_shadow_manifest__{job_id}.json"
    artifact_rel = _runtime_relative(artifact_path, runtime_dir=runtime_dir)
    shadow_metadata = _build_success_shadow_metadata(
        selector_version_id=selector_version_id,
        job_id=job_id,
        artifact_path=artifact_rel,
        trained_at=trained_at,
    )
    artifact_payload = {
        "timestamp": trained_at,
        "selector_version_id": str(selector_version_id),
        "selector_manifest_path": selector_manifest_path,
        "as_of_date": selector_as_of_date,
        "selector_as_of_date": selector_as_of_date,
        "job_id": str(job_id),
        "source_mode": "supervised",
        "design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": STYLE_FIT_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
        **shadow_metadata,
        "label_spec_by_trader": {str(item.get("trader_type") or ""): _dict_or_empty(item.get("label_spec")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")},
        "training_context": dict(training_context),
        "feature_cols_by_trader": {str(item.get("trader_type") or ""): _list_or_empty(item.get("feature_cols")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")},
        "score_calibration_by_trader": {
            str(item.get("trader_type") or ""): _dict_or_empty(item.get("score_calibration")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")
        },
        "sample_weight_policy_by_trader": {
            str(item.get("trader_type") or ""): str(item.get("sample_weight_policy") or "uniform_v1") for item in trained_models if isinstance(item, dict) and item.get("trader_type")
        },
        "sample_weight_summary_by_trader": {
            str(item.get("trader_type") or ""): _dict_or_empty(item.get("sample_weight_summary")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")
        },
        "split_summary_by_trader": {str(item.get("trader_type") or ""): _dict_or_empty(item.get("split_summary")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")},
        "commission": float(commission),
        "slippage": float(slippage),
        "window_days": int(window_days),
        "training_as_of_date": resolved_training_as_of_date.isoformat(),
        "window_start_date": window_start_date.isoformat(),
        "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
        "label_maturity_drop_counts_by_trader": {
            str(item.get("trader_type") or ""): _safe_int_value(item.get("label_maturity_drop_count")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")
        },
        "total_rows": int(total_rows),
        "selection_sample_stats": dict(sample_stats),
        "successful_traders": list(successful_traders),
        "models": trained_models,
    }
    _safe_write_json(artifact_path, artifact_payload)

    return {
        "success": True,
        "status": "supervised_shadow_trained",
        "error": "",
        "artifact_manifest_path": artifact_rel,
        "resolved_shadow_metadata": shadow_metadata,
        "sample_stats": sample_stats,
        "models": trained_models,
        "selector_as_of_date": selector_as_of_date,
        "training_as_of_date": resolved_training_as_of_date.isoformat(),
        "window_start_date": window_start_date.isoformat(),
        "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
        "label_maturity_drop_counts_by_trader": {
            str(item.get("trader_type") or ""): _safe_int_value(item.get("label_maturity_drop_count")) for item in trained_models if isinstance(item, dict) and item.get("trader_type")
        },
        "maintenance": {
            "status": "supervised_shadow_trained",
            "trigger_reason": "weekly_lgbm_training_completed",
            "formal_use_allowed": False,
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": str(shadow_metadata["style_fit_shadow_version_id"]),
            "style_fit_shadow_design_version": str(shadow_metadata["style_fit_shadow_design_version"]),
            "style_fit_shadow_label_version": str(shadow_metadata["style_fit_shadow_label_version"]),
            "style_fit_shadow_artifact_path": str(artifact_rel),
            "style_fit_shadow_trained_at": str(trained_at),
            "training_context_source": str(training_context.get("context_source") or ""),
            "training_trader_types": list(selected_traders),
            "selector_as_of_date": selector_as_of_date,
            "window_days": int(window_days),
            "training_as_of_date": resolved_training_as_of_date.isoformat(),
            "window_start_date": window_start_date.isoformat(),
            "label_maturity_policy": _STYLE_FIT_LABEL_MATURITY_POLICY,
            "selection_record_count": _safe_int_value(sample_stats.get("selection_record_count")),
            "successful_traders": list(successful_traders),
            "failed_traders": [str(item.get("trader_type") or "") for item in trained_models if isinstance(item, dict) and not bool(item.get("success"))],
        },
    }


__all__ = [
    "DEFAULT_MIN_TRAIN_ROWS_PER_TRADER",
    "DEFAULT_WINDOW_DAYS",
    "train_style_fit_shadow_supervised",
    "update_selector_manifest_style_fit_shadow_metadata",
]

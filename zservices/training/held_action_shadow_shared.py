"""
文件路径：zservices/training/held_action_shadow_shared.py
文件名：held_action_shadow_shared.py
文件职责：
- 统一 `held_action_score` 监督学习 shadow 的共享特征、标签、分数标定与落盘辅助；
- 让训练服务与读板服务复用同一套 held 特征/标签口径，避免脑裂；
- 只服务 shadow 训练与解释，不直接改变正式持仓裁决。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
)
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

DEFAULT_HELD_ACTION_SOURCE_MODE_RULE = "rule_shadow"
DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED = "supervised_shadow"
DEFAULT_HELD_ACTION_SHADOW_STATUS_PENDING = "supervised_shadow_pending_training"
DEFAULT_HELD_ACTION_SHADOW_TRAINING_LAST_PATH = "runtime_data/tmp/held_action_shadow_training_last.json"
DEFAULT_HELD_ACTION_SHADOW_HISTORY_DIR = "runtime_data/tmp/held_action_shadow_training_history"
HELD_ACTION_MODEL_READINESS_TRAINED = "trained"
HELD_ACTION_MODEL_READINESS_INSUFFICIENT = "insufficient_samples"
HELD_ACTION_MODEL_READINESS_PENDING = "pending_training"
HELD_ACTION_MODEL_READINESS_STALE = "stale_previous_version_kept"
HELD_ACTION_SCORE_SOURCE_RULE = "rule_shadow_baseline"
HELD_ACTION_SCORE_SOURCE_SUPERVISED = "supervised_shadow_model"
HELD_ACTION_SCORE_SOURCE_SUPERVISED_PENDING = "supervised_pending_rule_degraded_read"
_COMMON_FEATURE_COLS = [
    "confidence_0_1",
    "urgency_0_1",
    "current_position_ratio",
    "avg_cost_gap",
    "sellable_shares_log1p",
    "locked_shares_today_log1p",
    "approved_buying_power_log1p",
    "deployable_cash_log1p",
    "return_3d",
    "return_5d",
    "return_10d",
    "return_20d",
    "volatility_5d",
    "volatility_10d",
    "volatility_20d",
    "pullback_from_20d_high",
    "rebound_from_10d_low",
    "avg_volume_20d_log1p",
    "avg_amount_20d_log1p",
    "amplitude_mean_20d",
    "crash_tail_ratio_20d",
    "trend_persistence_10d",
    "repair_zone_score_20d",
    "repair_overheat_excess_20d",
    "repair_falling_knife_excess_20d",
    "volatility_contraction_ratio_5d_20d",
]
_EXTRA_FEATURE_COLS_BY_TRADER = {
    "stable": [
        "close_vs_ma20",
        "return_60d",
        "volatility_60d",
        "pullback_from_60d_high",
        "rebound_from_20d_low",
        "trend_persistence_20d",
        "signal_exit_pressure",
        "signal_target_zero_flag",
        "signal_urgency_confidence_gap",
        "signal_delta_target_position",
        "signal_strength_bridge",
    ],
    "trend": [
        "style_trend_strength",
        "style_breakout_readiness",
        "style_followthrough_bias",
        "short_return_1d",
        "short_return_2d",
        "close_vs_ma5",
        "close_vs_ma10",
        "breakdown_from_5d_high",
        "signal_exit_pressure",
        "signal_target_zero_flag",
        "signal_urgency_confidence_gap",
        "signal_delta_target_position",
        "signal_strength_bridge",
    ],
    "explorer": [
        "style_repair_bias",
        "style_reversal_readiness",
        "style_drawdown_pressure",
        "style_oversold_rebound_bias",
    ],
}
_ACTION_THRESHOLDS_BY_TRADER = {
    "trend": {"keep": 0.60, "reduce": 0.44},
    "explorer": {"keep": 0.58, "reduce": 0.42},
    "stable": {"keep": 0.62, "reduce": 0.46},
    "opportunistic": {"keep": 0.57, "reduce": 0.41},
}
_SAMPLE_WEIGHT_POLICY_BY_TRADER = {
    "trend": "trend_keep_balance_v1",
    "explorer": "explorer_hold_repair_balance_v1",
    "stable": "stable_exit_protection_v1",
    "opportunistic": "uniform_v1",
}
_SCORE_CALIBRATION_QUANTILES = [0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return float(out) if np.isfinite(out) else None


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _float_list_or_raise(value: object) -> list[float]:
    out: list[float] = []
    for item in _list_or_empty(value):
        if not isinstance(item, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            raise TypeError
        out.append(float(item))
    return out


def _integer_index_position(index: pd.Index, key: object) -> int | None:
    loc = index.get_loc(key)
    if isinstance(loc, (int, np.integer)):
        return int(loc)
    return None


def _numeric_series(frame: pd.DataFrame, column: str, fallback: pd.Series | None = None) -> pd.Series:
    if column in frame.columns:
        return pd.to_numeric(frame[column], errors="coerce").astype(float)
    if fallback is not None:
        return fallback.copy()
    return pd.Series(dtype=float)


def _clip01(value: object) -> float | None:
    out = _safe_float(value)
    if out is None:
        return None
    return float(np.clip(out, 0.0, 1.0))


def _log1p_nonneg(value: object) -> float:
    out = _safe_float(value)
    if out is None:
        return 0.0
    return float(np.log1p(max(out, 0.0)))


def required_forward_days_for_shadow_label(trader_type: str) -> int:
    trader = str(trader_type or "").strip().lower()
    if trader in {"stable", "trend"}:
        return 80
    return 45


def runtime_relative(path: Path, *, runtime_dir: Path) -> str:
    parts = list(path.parts)
    if "runtime_data" in parts:
        idx = parts.index("runtime_data")
        return Path(*parts[idx:]).as_posix()
    try:
        rel = path.relative_to(runtime_dir)
    except (RuntimeError, OSError, ValueError):
        return path.as_posix()
    runtime_parts = list(runtime_dir.parts)
    if "runtime_data" in runtime_parts:
        idx = runtime_parts.index("runtime_data")
        return (Path(*runtime_parts[idx:]) / rel).as_posix()
    return (Path("runtime_data") / rel).as_posix()


def safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prune_history_dir(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def prune_successful_shadow_artifacts(*, artifact_dir: Path, keep_successful: int) -> None:
    prune_successful_shadow_artifacts_with_protection(artifact_dir=artifact_dir, keep_successful=keep_successful)


def prune_successful_shadow_artifacts_with_protection(
    *,
    artifact_dir: Path,
    keep_successful: int,
    protect_manifest_paths: list[Path] | None = None,
) -> None:
    manifests = sorted(artifact_dir.glob("*_held_action_shadow_manifest__*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    protected = {path.resolve().as_posix() for path in list(protect_manifest_paths or []) if isinstance(path, Path)}
    deletable = [
        manifest_path
        for manifest_path in manifests[int(max(0, keep_successful)) :]
        if manifest_path.resolve().as_posix() not in protected
    ]
    for manifest_path in deletable:
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            payload = {}
        for row in list(payload.get("models") or []):
            if not isinstance(row, dict) or not bool(row.get("success")):
                continue
            model_path = Path(str(row.get("model_path") or "").strip())
            if model_path.exists():
                try:
                    model_path.unlink()
                except OSError:
                    pass
        try:
            manifest_path.unlink()
        except OSError:
            continue


def build_score_calibration(raw_scores: Iterable[object]) -> JsonDict:
    arr = np.asarray(list(raw_scores), dtype=float)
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
    quantiles = [float(item) for item in _SCORE_CALIBRATION_QUANTILES]
    raw_quantiles = np.quantile(arr, quantiles).astype(float).tolist()
    std = float(np.std(arr)) if arr.size >= 2 else 0.0
    return {
        "method": "empirical_quantile_v1",
        "sample_count": int(arr.size),
        "quantiles": quantiles,
        "raw_scores": [float(item) for item in raw_quantiles],
        "mean": float(np.mean(arr)),
        "std": float(std),
    }


def normalise_shadow_score_with_calibration(
    raw_score: float | None,
    *,
    score_calibration: JsonDict | None = None,
) -> JsonDict | None:
    if raw_score is None or not np.isfinite(float(raw_score)):
        return None
    calibration = dict(score_calibration or {})
    try:
        quantiles = _float_list_or_raise(calibration.get("quantiles"))
        raw_scores = _float_list_or_raise(calibration.get("raw_scores"))
    except (TypeError, ValueError):
        quantiles = []
        raw_scores = []
    if len(quantiles) >= 2 and len(quantiles) == len(raw_scores):
        pairs = sorted(zip(raw_scores, quantiles, strict=False), key=lambda item: item[0])
        raw_knots: list[float] = []
        quantile_knots: list[float] = []
        for raw_knot, quantile in pairs:
            if raw_knots and abs(raw_knot - raw_knots[-1]) < 1e-12:
                quantile_knots[-1] = max(quantile_knots[-1], float(quantile))
                continue
            raw_knots.append(float(raw_knot))
            quantile_knots.append(float(quantile))
        if len(raw_knots) >= 2:
            percentile = float(
                np.clip(
                    np.interp(float(raw_score), raw_knots, quantile_knots, left=quantile_knots[0], right=quantile_knots[-1]),
                    0.0,
                    1.0,
                )
            )
            return {
                "score": percentile,
                "raw_percentile": percentile,
                "calibration_mode": str(calibration.get("method") or "empirical_quantile_v1"),
            }
    return None


def held_action_hint_from_score(*, trader_type: str, score_0_1: float | None) -> str:
    if score_0_1 is None:
        return "unknown"
    thresholds = held_action_thresholds_for_trader(trader_type)
    if float(score_0_1) >= float(thresholds.get("keep") or 0.60):
        return "keep"
    if float(score_0_1) >= float(thresholds.get("reduce") or 0.44):
        return "reduce"
    return "exit"


def held_action_thresholds_for_trader(trader_type: str) -> dict[str, float]:
    thresholds = dict(
        _ACTION_THRESHOLDS_BY_TRADER.get(str(trader_type).strip().lower()) or _ACTION_THRESHOLDS_BY_TRADER["trend"]
    )
    return {
        "keep": float(thresholds.get("keep") or 0.60),
        "reduce": float(thresholds.get("reduce") or 0.44),
    }


def default_feature_cols_for_trader(trader_type: str, feature_rows: JsonRows | None = None) -> list[str]:
    trader = str(trader_type or "").strip().lower()
    cols = list(_COMMON_FEATURE_COLS) + list(_EXTRA_FEATURE_COLS_BY_TRADER.get(trader, []))
    feature_rows = list(feature_rows or [])
    style_metric_counts: dict[str, int] = {}
    for row in feature_rows:
        if not isinstance(row, dict):
            continue
        for key, value in row.items():
            if not str(key).startswith("style_"):
                continue
            if _safe_float(value) is None:
                continue
            style_metric_counts[str(key)] = int(style_metric_counts.get(str(key)) or 0) + 1
    total = max(1, len(feature_rows))
    dynamic_style_cols = [
        key
        for key, count in sorted(style_metric_counts.items(), key=lambda item: (-item[1], item[0]))
        if count >= max(6, int(total * 0.20))
    ][:8]
    return list(dict.fromkeys(cols + dynamic_style_cols))


def compute_held_action_sample_weight(*, trader_type: str, action_hint: str, label_score_0_1: float | None) -> tuple[float, JsonDict]:
    trader = str(trader_type or "").strip().lower()
    action = str(action_hint or "").strip().lower()
    policy = str(_SAMPLE_WEIGHT_POLICY_BY_TRADER.get(trader) or "uniform_v1")
    if policy == "trend_keep_balance_v1":
        base = {"keep": 0.65, "reduce": 1.35, "exit": 1.55}.get(action, 1.0)
    elif policy == "stable_exit_protection_v1":
        base = {"keep": 0.95, "reduce": 1.12, "exit": 1.20}.get(action, 1.0)
    elif policy == "explorer_hold_repair_balance_v1":
        base = {"keep": 1.00, "reduce": 1.15, "exit": 1.10}.get(action, 1.0)
    else:
        base = 1.0
    if label_score_0_1 is not None:
        extremity = abs(float(label_score_0_1) - 0.5) * 2.0
        base = float(np.clip(base * (1.0 + 0.25 * extremity), 0.25, 2.5))
    return float(base), {"policy": policy, "action_hint": action}


def load_ohlcv_df_for_shadow(*, symbol: str, as_of_date: str, lookback_days: int = 140, forward_days: int = 35) -> pd.DataFrame | None:
    base_ts = pd.Timestamp(as_of_date).normalize()
    start = (base_ts - pd.Timedelta(days=int(lookback_days))).strftime("%Y-%m-%d")
    end = (base_ts + pd.Timedelta(days=int(forward_days))).strftime("%Y-%m-%d")
    try:
        mgr = get_local_unified_data_manager()
        df = mgr.get_stock_data(str(symbol), start_date=start, end_date=end)
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
        return None
    if df is None or getattr(df, "empty", True):
        return None
    frame = df.copy().sort_index()
    return frame if not frame.empty else None


def build_held_action_feature_row(
    *,
    action_row: JsonDict,
    trader_type: str,
    as_of_date: str,
    ohlcv_df: pd.DataFrame,
) -> dict[str, float] | None:
    if ohlcv_df is None or getattr(ohlcv_df, "empty", True):
        return None
    frame = ohlcv_df.copy().sort_index()
    base_ts = pd.Timestamp(as_of_date).normalize()
    if base_ts not in frame.index:
        return None
    pos = _integer_index_position(frame.index, base_ts)
    if pos is None:
        return None
    hist = frame.iloc[: pos + 1].copy()
    if hist.empty:
        return None
    close = _numeric_series(hist, "close")
    high = _numeric_series(hist, "high", fallback=close)
    low = _numeric_series(hist, "low", fallback=close)
    volume = _numeric_series(hist, "volume")
    amount = _numeric_series(hist, "amount")
    rets = close.pct_change().replace([np.inf, -np.inf], np.nan).dropna()
    last_close = _safe_float(close.iloc[-1])
    if last_close is None or last_close <= 0.0:
        return None
    recent20_high = high.tail(20)
    recent60_high = high.tail(60)
    recent10_low = low.tail(10)
    recent20_low = low.tail(20)
    recent20_rets = rets.tail(20)
    recent60_rets = rets.tail(60)
    recent10_rets = rets.tail(10)
    recent5_rets = rets.tail(5)
    recent20_volume = volume.tail(20)
    recent20_amount = amount.tail(20)
    recent20_high_max = _safe_float(recent20_high.max())
    recent60_high_max = _safe_float(recent60_high.max())
    recent10_low_min = _safe_float(recent10_low.min())
    recent20_low_min = _safe_float(recent20_low.min())
    amplitude = ((high.tail(20) - low.tail(20)) / close.tail(20).replace(0.0, np.nan)).replace([np.inf, -np.inf], np.nan)
    ret_20d = _safe_float(close.pct_change(periods=20).iloc[-1]) if len(close) >= 21 else None
    ret_60d = _safe_float(close.pct_change(periods=60).iloc[-1]) if len(close) >= 61 else None
    vol_5d = float(recent5_rets.std(ddof=0)) if len(recent5_rets.dropna()) >= 2 else 0.0
    vol_20d = float(recent20_rets.std(ddof=0)) if len(recent20_rets.dropna()) >= 2 else 0.0
    vol_60d = float(recent60_rets.std(ddof=0)) if len(recent60_rets.dropna()) >= 2 else 0.0
    snapshot_metrics = _dict_or_empty(action_row.get("snapshot_metrics"))
    style_metrics = _dict_or_empty(snapshot_metrics.get("style_metrics"))
    signal_metrics = _dict_or_empty(action_row.get("signal_metrics"))
    avg_cost = _safe_float(snapshot_metrics.get("avg_cost"))
    ma5 = float(close.tail(5).mean()) if len(close) >= 5 else last_close
    ma10 = float(close.tail(10).mean()) if len(close) >= 10 else last_close
    ma20 = float(close.tail(20).mean()) if len(close) >= 20 else last_close
    recent5_high = _safe_float(high.tail(5).max())
    signal_action = str(signal_metrics.get("signal_action") or "").strip().lower()
    seat_action_mode = str(signal_metrics.get("seat_action_mode") or "").strip().lower()
    target_position = float(_safe_float(signal_metrics.get("target_position")) or 0.0)
    delta_target_position = float(_safe_float(signal_metrics.get("delta_target_position")) or 0.0)
    signal_strength = float(_safe_float(signal_metrics.get("signal_strength")) or 0.0)
    raw_strength = float(_safe_float(signal_metrics.get("raw_strength")) or 0.0)
    urgency_confidence_gap = float(
        (_safe_float(action_row.get("urgency_0_1")) or 0.0) - (_safe_float(action_row.get("confidence_0_1")) or 0.0)
    )
    current_position_ratio = float(_clip01(snapshot_metrics.get("current_position_ratio")) or 0.0)
    exit_pressure = 0.0
    if current_position_ratio > 0.0 and delta_target_position < 0.0:
        exit_pressure = float(min(abs(delta_target_position) / max(current_position_ratio, 1e-6), 1.0))
    if signal_action == "sell" or seat_action_mode == "held_exit":
        exit_pressure = float(max(exit_pressure, 1.0 if target_position <= 1e-9 else 0.75))
    features: dict[str, float] = {
        "confidence_0_1": float(_clip01(action_row.get("confidence_0_1")) or 0.0),
        "urgency_0_1": float(_clip01(action_row.get("urgency_0_1")) or 0.0),
        "current_position_ratio": current_position_ratio,
        "avg_cost_gap": float(last_close / avg_cost - 1.0) if avg_cost and avg_cost > 0.0 else 0.0,
        "sellable_shares_log1p": _log1p_nonneg(snapshot_metrics.get("sellable_shares")),
        "locked_shares_today_log1p": _log1p_nonneg(snapshot_metrics.get("locked_shares_today")),
        "approved_buying_power_log1p": _log1p_nonneg(snapshot_metrics.get("approved_buying_power")),
        "deployable_cash_log1p": _log1p_nonneg(snapshot_metrics.get("deployable_cash")),
        "short_return_1d": float(_safe_float(close.pct_change(periods=1).iloc[-1]) or 0.0) if len(close) >= 2 else 0.0,
        "short_return_2d": float(_safe_float(close.pct_change(periods=2).iloc[-1]) or 0.0) if len(close) >= 3 else 0.0,
        "return_3d": float(_safe_float(close.pct_change(periods=3).iloc[-1]) or 0.0) if len(close) >= 4 else 0.0,
        "return_5d": float(_safe_float(close.pct_change(periods=5).iloc[-1]) or 0.0) if len(close) >= 6 else 0.0,
        "return_10d": float(_safe_float(close.pct_change(periods=10).iloc[-1]) or 0.0) if len(close) >= 11 else 0.0,
        "return_20d": float(ret_20d or 0.0),
        "return_60d": float(ret_60d or 0.0),
        "close_vs_ma5": float(last_close / ma5 - 1.0) if ma5 > 0.0 else 0.0,
        "close_vs_ma10": float(last_close / ma10 - 1.0) if ma10 > 0.0 else 0.0,
        "close_vs_ma20": float(last_close / ma20 - 1.0) if ma20 > 0.0 else 0.0,
        "breakdown_from_5d_high": float(last_close / recent5_high - 1.0) if recent5_high and recent5_high > 0.0 else 0.0,
        "volatility_5d": float(vol_5d),
        "volatility_10d": float(recent10_rets.std(ddof=0)) if len(recent10_rets.dropna()) >= 2 else 0.0,
        "volatility_20d": float(vol_20d),
        "volatility_60d": float(vol_60d),
        "pullback_from_20d_high": float(last_close / recent20_high_max - 1.0) if recent20_high_max and recent20_high_max > 0.0 else 0.0,
        "pullback_from_60d_high": float(last_close / recent60_high_max - 1.0) if recent60_high_max and recent60_high_max > 0.0 else 0.0,
        "rebound_from_10d_low": float(last_close / recent10_low_min - 1.0) if recent10_low_min and recent10_low_min > 0.0 else 0.0,
        "rebound_from_20d_low": float(last_close / recent20_low_min - 1.0) if recent20_low_min and recent20_low_min > 0.0 else 0.0,
        "avg_volume_20d_log1p": _log1p_nonneg(recent20_volume.mean() if not recent20_volume.empty else None),
        "avg_amount_20d_log1p": _log1p_nonneg(recent20_amount.mean() if not recent20_amount.empty else None),
        "amplitude_mean_20d": float(_safe_float(amplitude.mean()) or 0.0),
        "crash_tail_ratio_20d": float((recent20_rets < -0.05).mean()) if not recent20_rets.empty else 0.0,
        "trend_persistence_10d": float((recent10_rets > 0.0).mean()) if not recent10_rets.empty else 0.0,
        "trend_persistence_20d": float((recent20_rets > 0.0).mean()) if not recent20_rets.empty else 0.0,
        "repair_zone_score_20d": float(max(1.0 - abs(float(ret_20d or 0.0) - 0.02) / 0.12, 0.0)),
        "repair_overheat_excess_20d": float(max(float(ret_20d or 0.0) - 0.12, 0.0)),
        "repair_falling_knife_excess_20d": float(max(-(float(ret_20d or 0.0)) - 0.10, 0.0)),
        "volatility_contraction_ratio_5d_20d": float(1.0 - vol_5d / max(vol_20d, 1e-6)) if vol_20d > 0.0 else 0.0,
        "signal_exit_pressure": float(exit_pressure),
        "signal_target_zero_flag": float(1.0 if target_position <= 1e-9 and (signal_action == "sell" or seat_action_mode == "held_exit") else 0.0),
        "signal_urgency_confidence_gap": float(urgency_confidence_gap),
        "signal_delta_target_position": float(delta_target_position),
        "signal_strength_bridge": float(max(abs(signal_strength), abs(raw_strength))),
    }
    if isinstance(style_metrics, dict):
        for key, value in style_metrics.items():
            out = _safe_float(value)
            if out is not None:
                features[f"style_{str(key).strip()}"] = float(out)
    return features


def _future_window_metrics(frame: pd.DataFrame, *, as_of_date: str, horizon: int) -> dict[str, float] | None:
    if frame is None or getattr(frame, "empty", True):
        return None
    base_ts = pd.Timestamp(as_of_date).normalize()
    if base_ts not in frame.index:
        return None
    pos = _integer_index_position(frame.index, base_ts)
    if pos is None:
        return None
    end_pos = pos + int(horizon)
    if end_pos >= len(frame.index):
        return None
    base_close = _safe_float(frame.iloc[pos].get("close"))
    future_slice = frame.iloc[pos + 1 : end_pos + 1]
    if base_close is None or base_close <= 0.0 or future_slice.empty or len(future_slice) < int(horizon):
        return None
    future_close = _safe_float(future_slice.iloc[-1].get("close"))
    future_low = _safe_float(_numeric_series(future_slice, "low").min()) if "low" in future_slice.columns else future_close
    if future_close is None:
        return None
    return {
        "return_close_to_close": float(future_close / base_close - 1.0),
        "max_drawdown_from_base": float((future_low / base_close - 1.0) if future_low is not None else 0.0),
    }


def build_held_action_shadow_label(
    *,
    trader_type: str,
    as_of_date: str,
    ohlcv_df: pd.DataFrame,
) -> tuple[float, JsonDict] | None:
    trader = str(trader_type or "").strip().lower()
    horizons = (3, 5, 10, 20)
    by_horizon: dict[str, dict[str, float]] = {}
    for horizon in horizons:
        metrics = _future_window_metrics(ohlcv_df, as_of_date=as_of_date, horizon=horizon)
        if metrics is not None:
            by_horizon[str(horizon)] = metrics
    required: tuple[str, ...]
    if trader == "trend":
        required = ("3", "5", "10", "20")
    elif trader == "stable":
        required = ("5", "10", "20")
    else:
        required = ("3", "5", "10")
    if any(key not in by_horizon for key in required):
        return None
    if trader == "trend":
        score_raw = (
            0.15 * by_horizon["3"]["return_close_to_close"]
            + 0.20 * by_horizon["5"]["return_close_to_close"]
            + 0.35 * by_horizon["10"]["return_close_to_close"]
            + 0.30 * by_horizon["20"]["return_close_to_close"]
        )
        risk_penalty = (
            0.22 * abs(min(by_horizon["3"]["max_drawdown_from_base"], 0.0))
            + 0.28 * abs(min(by_horizon["5"]["max_drawdown_from_base"], 0.0))
            + 0.25 * abs(min(by_horizon["10"]["max_drawdown_from_base"], 0.0))
            + 0.22 * abs(min(by_horizon["20"]["max_drawdown_from_base"], 0.0))
            + 0.28 * max(-by_horizon["3"]["return_close_to_close"], 0.0)
            + 0.42 * max(-by_horizon["5"]["return_close_to_close"], 0.0)
        )
        label_horizons = {"returns": [3, 5, 10, 20], "risks": [3, 5, 10, 20], "mode": "trend_hold_quality_frontloaded_risk_v2"}
    elif trader == "stable":
        score_raw = (
            0.18 * by_horizon["5"]["return_close_to_close"]
            + 0.34 * by_horizon["10"]["return_close_to_close"]
            + 0.48 * by_horizon["20"]["return_close_to_close"]
        )
        risk_penalty = (
            0.18 * abs(min(by_horizon["5"]["max_drawdown_from_base"], 0.0))
            + 0.30 * abs(min(by_horizon["10"]["max_drawdown_from_base"], 0.0))
            + 0.46 * abs(min(by_horizon["20"]["max_drawdown_from_base"], 0.0))
            + 0.18 * max(-by_horizon["5"]["return_close_to_close"], 0.0)
            + 0.28 * max(-by_horizon["10"]["return_close_to_close"], 0.0)
            + 0.42 * max(-by_horizon["20"]["return_close_to_close"], 0.0)
        )
        label_horizons = {"returns": [5, 10, 20], "risks": [5, 10, 20], "mode": "stable_compounding_exit_protection_v1"}
    else:
        score_raw = (
            0.45 * by_horizon["3"]["return_close_to_close"]
            + 0.35 * by_horizon["5"]["return_close_to_close"]
            + 0.20 * by_horizon["10"]["return_close_to_close"]
        )
        risk_penalty = (
            0.25 * abs(min(by_horizon["5"]["max_drawdown_from_base"], 0.0))
            + 0.20 * abs(min(by_horizon["10"]["max_drawdown_from_base"], 0.0))
            + 0.10 * abs(min((by_horizon.get("20") or {}).get("max_drawdown_from_base") or 0.0, 0.0))
        )
        label_horizons = {"returns": [3, 5, 10], "risks": [5, 10, 20], "mode": "explorer_hold_quality_v1"}
    label_score = float(np.clip(0.5 + (score_raw - risk_penalty) / 0.35, 0.0, 1.0))
    return label_score, {
        "label_horizons": label_horizons,
        "future_metrics_by_horizon": by_horizon,
        "score_raw": float(score_raw),
        "risk_penalty": float(risk_penalty),
        "design_version": HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
    }


def apply_formal_action_hint_target_shaping(
    *,
    trader_type: str,
    formal_action_hint: str,
    label_score_0_1: float,
    label_meta: JsonDict | None = None,
) -> tuple[float, JsonDict]:
    trader = str(trader_type or "").strip().lower()
    action = str(formal_action_hint or "").strip().lower()
    original_score = float(np.clip(label_score_0_1, 0.0, 1.0))
    diag: JsonDict = {
        "trader_type": trader,
        "formal_action_hint": action,
        "applied": False,
        "reason": "not_applicable",
        "short_weakness_score": 0.0,
        "weakness_mode": "",
        "weight_multiplier": 1.0,
        "cap_score_0_1": None,
        "original_label_score_0_1": original_score,
        "shaped_label_score_0_1": original_score,
    }
    if trader not in {"trend", "stable"}:
        diag["reason"] = "non_targeted_trader"
        return original_score, diag
    if action not in {"reduce", "exit"}:
        diag["reason"] = "formal_action_not_reduce_exit"
        return original_score, diag

    raw_meta = dict(label_meta or {})
    by_horizon = _dict_or_empty(raw_meta.get("future_metrics_by_horizon"))
    metrics_3 = _dict_or_empty(by_horizon.get("3"))
    metrics_5 = _dict_or_empty(by_horizon.get("5"))
    if trader == "trend":
        ret_3 = float(_safe_float(metrics_3.get("return_close_to_close")) or 0.0)
        ret_5 = float(_safe_float(metrics_5.get("return_close_to_close")) or 0.0)
        dd_3 = float(_safe_float(metrics_3.get("max_drawdown_from_base")) or 0.0)
        dd_5 = float(_safe_float(metrics_5.get("max_drawdown_from_base")) or 0.0)
        weakness_score = (
            1.00 * max(-ret_3, 0.0)
            + 0.85 * max(-ret_5, 0.0)
            + 0.55 * abs(min(dd_3, 0.0))
            + 0.45 * abs(min(dd_5, 0.0))
        )
        diag["weakness_mode"] = "short_frontloaded_3d_5d"
        diag["short_weakness_score"] = float(weakness_score)
        if weakness_score < 0.06:
            diag["reason"] = "short_weakness_below_threshold"
            return original_score, diag
        if action == "exit":
            cap = 0.12 if weakness_score >= 0.12 else 0.22
            weight_multiplier = 1.45 if weakness_score >= 0.12 else 1.30
        else:
            cap = 0.28 if weakness_score >= 0.12 else 0.40
            weight_multiplier = 1.25 if weakness_score >= 0.12 else 1.12
        reason = "trend_formal_exit_conflict_targeted_v1"
    else:
        metrics_10 = _dict_or_empty(by_horizon.get("10"))
        metrics_20 = _dict_or_empty(by_horizon.get("20"))
        ret_10 = float(_safe_float(metrics_10.get("return_close_to_close")) or 0.0)
        ret_20 = float(_safe_float(metrics_20.get("return_close_to_close")) or 0.0)
        dd_10 = float(_safe_float(metrics_10.get("max_drawdown_from_base")) or 0.0)
        dd_20 = float(_safe_float(metrics_20.get("max_drawdown_from_base")) or 0.0)
        weakness_score = (
            0.55 * max(-ret_10, 0.0)
            + 0.85 * max(-ret_20, 0.0)
            + 0.45 * abs(min(dd_10, 0.0))
            + 0.70 * abs(min(dd_20, 0.0))
        )
        diag["weakness_mode"] = "mid_term_compounding_10d_20d"
        diag["short_weakness_score"] = float(weakness_score)
        if weakness_score < 0.08:
            diag["reason"] = "medium_term_weakness_below_threshold"
            return original_score, diag
        if action == "exit":
            cap = 0.18 if weakness_score >= 0.14 else 0.30
            weight_multiplier = 1.35 if weakness_score >= 0.14 else 1.20
        else:
            cap = 0.34 if weakness_score >= 0.14 else 0.46
            weight_multiplier = 1.18 if weakness_score >= 0.14 else 1.10
        reason = "stable_exit_protection_semantics_v1"
    shaped_score = float(min(original_score, cap))
    diag.update(
        {
            "applied": bool(shaped_score < original_score or weight_multiplier > 1.0),
            "reason": reason,
            "weight_multiplier": float(weight_multiplier),
            "cap_score_0_1": float(cap),
            "shaped_label_score_0_1": shaped_score,
        }
    )
    return shaped_score, diag


def summarise_sample_weights(weights: list[float]) -> JsonDict:
    arr = np.asarray(list(weights or []), dtype=float)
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
        "mean": float(np.mean(arr)),
        "min": float(np.min(arr)),
        "p25": float(np.quantile(arr, 0.25)),
        "p50": float(np.quantile(arr, 0.50)),
        "p75": float(np.quantile(arr, 0.75)),
        "max": float(np.max(arr)),
    }


__all__ = [
    "DEFAULT_HELD_ACTION_SHADOW_HISTORY_DIR",
    "DEFAULT_HELD_ACTION_SHADOW_STATUS_PENDING",
    "DEFAULT_HELD_ACTION_SHADOW_TRAINING_LAST_PATH",
    "DEFAULT_HELD_ACTION_SOURCE_MODE_RULE",
    "DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED",
    "HELD_ACTION_MODEL_READINESS_INSUFFICIENT",
    "HELD_ACTION_MODEL_READINESS_PENDING",
    "HELD_ACTION_MODEL_READINESS_STALE",
    "HELD_ACTION_MODEL_READINESS_TRAINED",
    "HELD_ACTION_SCORE_SOURCE_RULE",
    "HELD_ACTION_SCORE_SOURCE_SUPERVISED",
    "HELD_ACTION_SCORE_SOURCE_SUPERVISED_PENDING",
    "prune_successful_shadow_artifacts_with_protection",
    "required_forward_days_for_shadow_label",
    "build_held_action_feature_row",
    "build_held_action_shadow_label",
    "apply_formal_action_hint_target_shaping",
    "build_score_calibration",
    "compute_held_action_sample_weight",
    "default_feature_cols_for_trader",
    "held_action_hint_from_score",
    "held_action_thresholds_for_trader",
    "load_ohlcv_df_for_shadow",
    "normalise_shadow_score_with_calibration",
    "prune_history_dir",
    "prune_successful_shadow_artifacts",
    "runtime_relative",
    "safe_write_json",
    "summarise_sample_weights",
]

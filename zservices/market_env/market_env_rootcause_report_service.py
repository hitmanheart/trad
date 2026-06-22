"""
文件路径：zservices/market_env/market_env_rootcause_report_service.py
文件名：market_env_rootcause_report_service.py
文件职责：
- 生成 MarketEnv `V2 vs V4` 根因诊断报告（facts-only）；
- 只读复用 validation history / model registry / 本地指数日线；
- 回答"V4 为什么没赢"更像分指数拖累、收益分层不足、聚类质量变差还是特征噪音。
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from share.contracts.market_env_contracts import build_market_env_axis_probability_read
from zcore.market_env.feature_engineering import FeatureConfig, MarketFeatureEngineer
from zcore.market_env.ml_models import KMeansTransformerModel
from zservices.market_env.model_feature_contract import (
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2,
    MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4,
    get_market_env_model_feature_names,
)
from zservices.market_env.validation_report_semantic import _build_semantic_proxy
from zservices.market_env.validation_report_service import ValidationConfig
from zservices.market_env.validation_report_utils import _load_index_daily_frame, _normalize_env_label

RUNTIME_DIR = Path("runtime_data")
MARKET_ENV_VALIDATION_LAST_PATH = RUNTIME_DIR / "market_env_validation_last.json"
MARKET_ENV_VALIDATION_HISTORY_DIR = RUNTIME_DIR / "market_env_validation_history"
MARKET_ENV_ROOTCAUSE_LAST_PATH = RUNTIME_DIR / "market_env_rootcause_last.json"
MARKET_ENV_ROOTCAUSE_HISTORY_DIR = RUNTIME_DIR / "market_env_rootcause_history"
MODEL_REGISTRY_VERSIONS_PATH = Path("models") / "registry" / "versions.json"
MARKET_ENV_ROOTCAUSE_SCHEMA_VERSION = "market_env_rootcause_v1"


@dataclass(frozen=True)
class RootcauseConfig:
    left_profile: str = MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V2
    right_profile: str = MARKET_ENV_FEATURE_PROFILE_INDEX_CORE_V4
    low_confidence_threshold: float = ValidationConfig().low_confidence_threshold
    ablation_features: tuple[str, ...] = (
        "ma20_ma60_cross",
        "ma60_slope_20d",
        "drawdown_from_60d_high",
        "rally_from_60d_low",
        "rsi_5d_change",
        "ma20_ma60_persistence_days",
        "ma20_ma60_cross_recency",
    )
    history_keep: int = 60


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _append_history(history_dir: Path, payload: dict[str, Any], *, max_keep: int) -> str:
    history_dir.mkdir(parents=True, exist_ok=True)
    run_id = str(payload.get("run_id") or uuid.uuid4().hex[:12])
    stamp = str(payload.get("generated_at_utc") or _utc_now_iso())[:10]
    out = history_dir / f"{stamp}_{run_id}_market_env_rootcause.json"
    _safe_write_json(out, payload)
    files = sorted(history_dir.glob("*_market_env_rootcause.json"), key=lambda p: p.stat().st_mtime)
    if len(files) > int(max_keep):
        for old in files[: len(files) - int(max_keep)]:
            old.unlink(missing_ok=True)
    return str(out).replace("\\", "/")


def _extract_feature_profile(payload: dict[str, Any]) -> str | None:
    inputs = payload.get("inputs") if isinstance(payload.get("inputs"), dict) else {}
    contract = inputs.get("feature_contract") if isinstance(inputs.get("feature_contract"), dict) else {}
    profile = str(contract.get("feature_profile") or "").strip()
    return profile or None


def _extract_generated_at(payload: dict[str, Any]) -> datetime:
    raw = str(payload.get("generated_at_utc") or payload.get("generated_at") or "").strip()
    if raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            pass
    return datetime.fromtimestamp(0, tz=timezone.utc)


def _resolve_validation_report_for_profile(profile: str) -> tuple[Path, dict[str, Any]]:
    candidates: list[tuple[Path, dict[str, Any]]] = []
    for path in [MARKET_ENV_VALIDATION_LAST_PATH, *sorted(MARKET_ENV_VALIDATION_HISTORY_DIR.glob("*.json"))]:
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        if _extract_feature_profile(payload) != str(profile):
            continue
        candidates.append((path, payload))
    if not candidates:
        raise FileNotFoundError(f"market_env_rootcause_missing_validation_report_for_profile:{profile}")
    candidates.sort(key=lambda item: (_extract_generated_at(item[1]), item[0].name), reverse=True)
    return candidates[0]


def _to_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        out = float(value)
        if not math.isfinite(out):
            return None
        return float(out)
    except (TypeError, ValueError):
        return None


def _metric_delta(right: object, left: object) -> float | None:
    right_f = _to_float(right)
    left_f = _to_float(left)
    if right_f is None or left_f is None:
        return None
    return float(right_f - left_f)


def _build_per_index_comparison(
    left_payload: dict[str, Any],
    right_payload: dict[str, Any],
    *,
    left_profile: str,
    right_profile: str,
) -> dict[str, Any]:
    left_map = left_payload.get("by_index_symbol") if isinstance(left_payload.get("by_index_symbol"), dict) else {}
    right_map = right_payload.get("by_index_symbol") if isinstance(right_payload.get("by_index_symbol"), dict) else {}
    shared_symbols = sorted(set(left_map.keys()) & set(right_map.keys()))
    out: dict[str, Any] = {}
    for symbol in shared_symbols:
        left_item = left_map.get(symbol) if isinstance(left_map.get(symbol), dict) else {}
        right_item = right_map.get(symbol) if isinstance(right_map.get(symbol), dict) else {}
        left_sem = (left_item.get("semantic_proxy") or {}) if isinstance(left_item.get("semantic_proxy"), dict) else {}
        right_sem = (right_item.get("semantic_proxy") or {}) if isinstance(right_item.get("semantic_proxy"), dict) else {}
        left_turn = (left_item.get("turning_points") or {}) if isinstance(left_item.get("turning_points"), dict) else {}
        right_turn = (right_item.get("turning_points") or {}) if isinstance(right_item.get("turning_points"), dict) else {}
        left_low = (left_item.get("low_confidence") or {}) if isinstance(left_item.get("low_confidence"), dict) else {}
        right_low = (right_item.get("low_confidence") or {}) if isinstance(right_item.get("low_confidence"), dict) else {}
        left_stability = (left_item.get("stability") or {}) if isinstance(left_item.get("stability"), dict) else {}
        right_stability = (right_item.get("stability") or {}) if isinstance(right_item.get("stability"), dict) else {}
        out[str(symbol)] = {
            "left_profile": {
                "profile": str(left_profile),
                "semantic_agreement_rate": _to_float(left_sem.get("agreement_rate")),
                "turn_capture_rate": _to_float(left_turn.get("capture_rate")),
                "low_confidence_rate": _to_float(left_low.get("rate")),
                "flip_rate": _to_float(left_stability.get("flip_rate")),
            },
            "right_profile": {
                "profile": str(right_profile),
                "semantic_agreement_rate": _to_float(right_sem.get("agreement_rate")),
                "turn_capture_rate": _to_float(right_turn.get("capture_rate")),
                "low_confidence_rate": _to_float(right_low.get("rate")),
                "flip_rate": _to_float(right_stability.get("flip_rate")),
            },
            "delta_right_minus_left": {
                "semantic_agreement_rate": _metric_delta(right_sem.get("agreement_rate"), left_sem.get("agreement_rate")),
                "turn_capture_rate": _metric_delta(right_turn.get("capture_rate"), left_turn.get("capture_rate")),
                "low_confidence_rate": _metric_delta(right_low.get("rate"), left_low.get("rate")),
                "flip_rate": _metric_delta(right_stability.get("flip_rate"), left_stability.get("flip_rate")),
            },
        }
    semantic_better: list[str] = []
    low_conf_worse: list[str] = []
    for sym, payload in out.items():
        delta = payload.get("delta_right_minus_left") if isinstance(payload.get("delta_right_minus_left"), dict) else {}
        semantic_delta = _to_float(delta.get("semantic_agreement_rate"))
        low_conf_delta = _to_float(delta.get("low_confidence_rate"))
        if semantic_delta is not None and semantic_delta > 0.0:
            semantic_better.append(str(sym))
        if low_conf_delta is not None and low_conf_delta > 0.0:
            low_conf_worse.append(str(sym))
    return {
        "shared_symbols": shared_symbols,
        "by_symbol": out,
        "summary": {
            "symbol_count": int(len(shared_symbols)),
            "right_profile_semantic_better_symbols": semantic_better,
            "right_profile_low_confidence_worse_symbols": low_conf_worse,
        },
    }


def _aggregate_future_stats(payload: dict[str, Any]) -> dict[str, Any]:
    by_index = payload.get("by_index_symbol") if isinstance(payload.get("by_index_symbol"), dict) else {}
    acc: dict[str, dict[str, float]] = {}
    counts: dict[str, int] = {}
    horizons = (5, 10, 20)
    metrics = ("return_mean", "max_drawdown_mean", "volatility_mean")
    for item in by_index.values():
        if not isinstance(item, dict):
            continue
        future = item.get("future_performance_by_environment") if isinstance(item.get("future_performance_by_environment"), dict) else {}
        for env, env_payload in future.items():
            if not isinstance(env_payload, dict):
                continue
            cnt = int(env_payload.get("count") or 0)
            if cnt <= 0:
                continue
            counts[str(env)] = counts.get(str(env), 0) + cnt
            bucket = acc.setdefault(str(env), {})
            for horizon in horizons:
                for metric in metrics:
                    key = f"future_{int(horizon)}d_{metric}"
                    value = _to_float(env_payload.get(key))
                    if value is None:
                        continue
                    bucket[key] = bucket.get(key, 0.0) + float(value) * float(cnt)
    out: dict[str, Any] = {}
    for env, bucket in acc.items():
        total = int(counts.get(env) or 0)
        payload_out: dict[str, Any] = {"count": total}
        for key, weighted_sum in bucket.items():
            payload_out[key] = float(weighted_sum / total) if total > 0 else None
        out[str(env)] = payload_out
    return out


def _build_future_stratification_comparison(
    left_payload: dict[str, Any],
    right_payload: dict[str, Any],
    *,
    left_profile: str,
    right_profile: str,
) -> dict[str, Any]:
    left_agg = _aggregate_future_stats(left_payload)
    right_agg = _aggregate_future_stats(right_payload)
    shared_envs = sorted(set(left_agg.keys()) & set(right_agg.keys()))
    horizons = (5, 10, 20)
    compared: dict[str, Any] = {}
    for env in shared_envs:
        left_env = left_agg.get(env) if isinstance(left_agg.get(env), dict) else {}
        right_env = right_agg.get(env) if isinstance(right_agg.get(env), dict) else {}
        delta: dict[str, Any] = {}
        for horizon in horizons:
            for metric in ("return_mean", "max_drawdown_mean", "volatility_mean"):
                key = f"future_{int(horizon)}d_{metric}"
                delta[key] = _metric_delta(right_env.get(key), left_env.get(key))
        compared[str(env)] = {
            "left_profile": {"profile": str(left_profile), **left_env},
            "right_profile": {"profile": str(right_profile), **right_env},
            "delta_right_minus_left": delta,
        }

    def _leaderboard(agg: dict[str, Any], *, horizon: int) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        key = f"future_{int(horizon)}d_return_mean"
        for env, payload in agg.items():
            if not isinstance(payload, dict):
                continue
            value = _to_float(payload.get(key))
            if value is None:
                continue
            rows.append({"probability_top1_label": str(env), "value": float(value)})
        return sorted(rows, key=lambda item: item["value"], reverse=True)

    return {
        "shared_environments": shared_envs,
        "aggregate_left_profile": left_agg,
        "aggregate_right_profile": right_agg,
        "by_environment": compared,
        "leaderboards": {
            "left_profile": {f"future_{h}d_return_mean": _leaderboard(left_agg, horizon=h) for h in horizons},
            "right_profile": {f"future_{h}d_return_mean": _leaderboard(right_agg, horizon=h) for h in horizons},
        },
    }


def _load_registry_versions() -> dict[str, Any]:
    payload = _read_json(MODEL_REGISTRY_VERSIONS_PATH)
    return payload if isinstance(payload, dict) else {}


def _build_cluster_quality_entry(report_payload: dict[str, Any], registry_versions: dict[str, Any]) -> dict[str, Any]:
    inputs = report_payload.get("inputs") if isinstance(report_payload.get("inputs"), dict) else {}
    feature_contract = inputs.get("feature_contract") if isinstance(inputs.get("feature_contract"), dict) else {}
    version_id = str(feature_contract.get("model_version_id") or inputs.get("daily_facts_model_version_id") or "").strip()
    version_payload = registry_versions.get(version_id) if isinstance(registry_versions.get(version_id), dict) else {}
    performance = version_payload.get("performance_metrics") if isinstance(version_payload.get("performance_metrics"), dict) else {}
    metrics = performance.get("metrics") if isinstance(performance.get("metrics"), dict) else {}
    cluster_stats = performance.get("cluster_stats") if isinstance(performance.get("cluster_stats"), dict) else {}
    return {
        "version_id": version_id or None,
        "feature_profile": _extract_feature_profile(report_payload),
        "silhouette_score": _to_float(metrics.get("silhouette_score")),
        "calinski_harabasz_score": _to_float(metrics.get("calinski_harabasz_score")),
        "transformer_accuracy": _to_float(metrics.get("accuracy")),
        "transformer_loss": _to_float(metrics.get("transformer_loss")),
        "cluster_stats": cluster_stats,
        "model_size_mb": _to_float(version_payload.get("model_size_mb")),
        "created_at": version_payload.get("created_at"),
    }


def _build_cluster_quality_comparison(
    left_payload: dict[str, Any],
    right_payload: dict[str, Any],
    *,
    registry_versions: dict[str, Any],
) -> dict[str, Any]:
    left_entry = _build_cluster_quality_entry(left_payload, registry_versions)
    right_entry = _build_cluster_quality_entry(right_payload, registry_versions)
    return {
        "left_profile": left_entry,
        "right_profile": right_entry,
        "delta_right_minus_left": {
            "silhouette_score": _metric_delta(right_entry.get("silhouette_score"), left_entry.get("silhouette_score")),
            "calinski_harabasz_score": _metric_delta(
                right_entry.get("calinski_harabasz_score"), left_entry.get("calinski_harabasz_score")
            ),
            "transformer_accuracy": _metric_delta(
                right_entry.get("transformer_accuracy"), left_entry.get("transformer_accuracy")
            ),
            "transformer_loss": _metric_delta(right_entry.get("transformer_loss"), left_entry.get("transformer_loss")),
        },
    }


def _predict_env_and_confidence(
    model: KMeansTransformerModel,
    feature_names: list[str],
    row_values: dict[str, float],
) -> tuple[str, float]:
    raw_vector = np.asarray([float(row_values.get(name, 0.0)) for name in feature_names], dtype=float).reshape(1, -1)
    vector = np.array(raw_vector, copy=True)
    nonfinite_mask = ~np.isfinite(vector)
    if bool(nonfinite_mask.any()):
        vector[nonfinite_mask] = 0.0
    cluster_labels, probs = model.predict(vector)
    label = int(cluster_labels[0])
    env = model.label_mapping.get(label)
    env_name = getattr(env, "value", str(env or "unknown"))
    if len(probs):
        distribution = {}
        for idx, probability in enumerate(np.asarray(probs[0], dtype=float).reshape(-1)):
            mapped_env = model.label_mapping.get(int(idx))
            key = getattr(mapped_env, "value", str(mapped_env or idx))
            distribution[str(key)] = float(probability)
        axis_read = build_market_env_axis_probability_read(distribution)
        confidence = float(axis_read.get("probability_combined_confidence") or 0.0)
    else:
        confidence = 0.0
    return _normalize_env_label(env_name), confidence


def _sanitize_feature_frame_like_training(
    frame: pd.DataFrame,
    *,
    feature_names: list[str],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    if frame.empty or not feature_names:
        return frame.copy(), {
            "strategy": "column_median_then_zero_degraded_fill",
            "rows": int(len(frame)),
            "cols": int(len(feature_names)),
            "nonfinite_total_before": 0,
            "rows_with_nonfinite": 0,
            "cols_with_nonfinite": 0,
            "fully_nonfinite_columns": 0,
            "nonfinite_total_after": 0,
        }
    numeric = frame.loc[:, feature_names].apply(pd.to_numeric, errors="coerce")
    arr = numeric.to_numpy(dtype=float, copy=True)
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
    if not bool(finite_mask.all()):
        if not bool(finite_mask.any()):
            arr[:] = 0.0
            diag["fully_nonfinite_columns"] = int(arr.shape[1]) if arr.ndim == 2 else 0
        else:
            fully_nonfinite_columns = 0
            for idx in range(int(arr.shape[1])):
                col = arr[:, idx]
                valid = col[np.isfinite(col)]
                if valid.size <= 0:
                    fill_value = 0.0
                    fully_nonfinite_columns += 1
                else:
                    fill_value = float(np.median(valid))
                bad_mask = ~np.isfinite(col)
                if bool(bad_mask.any()):
                    arr[bad_mask, idx] = float(fill_value)
            diag["fully_nonfinite_columns"] = int(fully_nonfinite_columns)
        residual_bad_mask = ~np.isfinite(arr)
        if bool(residual_bad_mask.any()):
            arr[residual_bad_mask] = 0.0
    diag["nonfinite_total_after"] = int(arr.size - int(np.isfinite(arr).sum()))
    out = frame.copy()
    out.loc[:, feature_names] = arr
    return out, diag


def _build_feature_rows_for_symbol(
    *,
    symbol: str,
    trade_date_min: str,
    trade_date_max: str,
    lookback_days: int,
    feature_names: list[str],
) -> pd.DataFrame:
    index_df = _load_index_daily_frame(symbol)
    index_df = index_df[
        (index_df["trade_date"] >= pd.Timestamp(str(trade_date_min)).normalize())
        & (index_df["trade_date"] <= pd.Timestamp(str(trade_date_max)).normalize())
    ].reset_index(drop=True)
    engineer = MarketFeatureEngineer(FeatureConfig())
    rows: list[dict[str, Any]] = []
    for idx in range(len(index_df)):
        end_idx = idx + 1
        start_idx = max(0, end_idx - max(int(lookback_days), 20))
        window = index_df.iloc[start_idx:end_idx].copy()
        if window.empty or len(window) < 20:
            continue
        features = engineer.extract_all_features(window)
        row = {"trade_date": pd.Timestamp(index_df["trade_date"].iloc[idx]).date().isoformat()}
        for name in feature_names:
            row[str(name)] = float(getattr(features, str(name), 0.0) or 0.0)
        rows.append(row)
    return pd.DataFrame(rows)


def _build_feature_ablation_comparison(
    right_payload: dict[str, Any],
    *,
    config: RootcauseConfig,
) -> dict[str, Any]:
    inputs = right_payload.get("inputs") if isinstance(right_payload.get("inputs"), dict) else {}
    feature_contract = inputs.get("feature_contract") if isinstance(inputs.get("feature_contract"), dict) else {}
    version_id = str(feature_contract.get("model_version_id") or inputs.get("daily_facts_model_version_id") or "").strip()
    model_path = str(feature_contract.get("scaler_source") or "").replace("missing:", "")
    if not version_id or not model_path or not Path(model_path).exists():
        return {
            "status": "missing_model_artifact",
            "version_id": version_id or None,
            "model_path": model_path or None,
            "facts_only": True,
        }

    feature_names = list(get_market_env_model_feature_names(profile=config.right_profile))
    model = KMeansTransformerModel()
    model.load_model(str(model_path))
    lookback_days = int(inputs.get("daily_facts_lookback_days") or 120)
    validation_cfg = ValidationConfig(low_confidence_threshold=float(config.low_confidence_threshold))
    by_index = right_payload.get("by_index_symbol") if isinstance(right_payload.get("by_index_symbol"), dict) else {}

    baseline_rows: list[dict[str, Any]] = []
    sanitization_reports: list[dict[str, Any]] = []
    for symbol, payload in by_index.items():
        if not isinstance(payload, dict):
            continue
        trade_date_min = str(payload.get("trade_date_min") or "").strip()
        trade_date_max = str(payload.get("trade_date_max") or "").strip()
        if not trade_date_min or not trade_date_max:
            continue
        feature_frame = _build_feature_rows_for_symbol(
            symbol=str(symbol),
            trade_date_min=trade_date_min,
            trade_date_max=trade_date_max,
            lookback_days=lookback_days,
            feature_names=feature_names,
        )
        if feature_frame.empty:
            continue
        feature_frame, sanitize_diag = _sanitize_feature_frame_like_training(
            feature_frame,
            feature_names=feature_names,
        )
        sanitization_reports.append(
            {
                "index_symbol": str(symbol),
                "sample_count": int(len(feature_frame)),
                **sanitize_diag,
            }
        )
        index_frame = _load_index_daily_frame(str(symbol))
        index_frame = index_frame[
            (index_frame["trade_date"] >= pd.Timestamp(trade_date_min).normalize())
            & (index_frame["trade_date"] <= pd.Timestamp(trade_date_max).normalize())
        ].reset_index(drop=True)
        semantic_proxy = _build_semantic_proxy(index_frame, validation_cfg)
        proxy_by_date = {
            str(pd.Timestamp(index_frame["trade_date"].iloc[idx]).date().isoformat()): str(semantic_proxy.iloc[idx])
            for idx in range(len(index_frame))
        }
        for _, row in feature_frame.iterrows():
            row_values = {name: float(row[name]) for name in feature_names}
            env, confidence = _predict_env_and_confidence(model, feature_names, row_values)
            baseline_rows.append(
                {
                    "index_symbol": str(symbol),
                    "trade_date": str(row["trade_date"]),
                    "predicted_env": str(env),
                    "confidence": float(confidence),
                    "semantic_proxy": str(proxy_by_date.get(str(row["trade_date"])) or "unknown"),
                    **row_values,
                }
            )

    baseline = pd.DataFrame(baseline_rows)
    if baseline.empty:
        return {
            "status": "insufficient_rows",
            "version_id": version_id,
            "facts_only": True,
        }

    baseline_semantic = float((baseline["predicted_env"] == baseline["semantic_proxy"]).mean())
    baseline_low_conf = float(
        (pd.to_numeric(baseline["confidence"], errors="coerce") < float(config.low_confidence_threshold)).mean()
    )
    medians = {
        name: float(pd.to_numeric(baseline[name], errors="coerce").median())
        for name in feature_names
        if name in baseline.columns
    }

    candidates = [name for name in config.ablation_features if name in feature_names]
    ablations: list[dict[str, Any]] = []
    for feature_name in candidates:
        rows: list[dict[str, Any]] = []
        fill_value = float(medians.get(feature_name, 0.0))
        for _, row in baseline.iterrows():
            row_values = {name: float(row[name]) for name in feature_names}
            row_values[str(feature_name)] = fill_value
            env, confidence = _predict_env_and_confidence(model, feature_names, row_values)
            rows.append(
                {
                    "predicted_env": str(env),
                    "confidence": float(confidence),
                    "semantic_proxy": str(row["semantic_proxy"]),
                    "baseline_env": str(row["predicted_env"]),
                    "baseline_confidence": float(row["confidence"]),
                }
            )
        ablated = pd.DataFrame(rows)
        semantic = float((ablated["predicted_env"] == ablated["semantic_proxy"]).mean())
        low_conf = float(
            (pd.to_numeric(ablated["confidence"], errors="coerce") < float(config.low_confidence_threshold)).mean()
        )
        ablations.append(
            {
                "feature_name": str(feature_name),
                "fill_value": fill_value,
                "semantic_agreement_rate_after_ablation": semantic,
                "semantic_agreement_delta": float(semantic - baseline_semantic),
                "low_confidence_rate_after_ablation": low_conf,
                "low_confidence_rate_delta": float(low_conf - baseline_low_conf),
                "predicted_label_change_rate": float((ablated["predicted_env"] != ablated["baseline_env"]).mean()),
                "confidence_mean_delta": float(
                    pd.to_numeric(ablated["confidence"], errors="coerce").mean()
                    - pd.to_numeric(ablated["baseline_confidence"], errors="coerce").mean()
                ),
            }
        )

    ablations.sort(
        key=lambda item: (
            -abs(float(item.get("semantic_agreement_delta") or 0.0)),
            -abs(float(item.get("low_confidence_rate_delta") or 0.0)),
            -float(item.get("predicted_label_change_rate") or 0.0),
        )
    )
    return {
        "status": "ok",
        "method": "frozen_model_single_feature_neutralization",
        "warning": "这是轻量消融（冻结已训练模型 + 单特征中位数替换），不是重训级因果证明。",
        "version_id": version_id,
        "baseline": {
            "sample_count": int(len(baseline)),
            "semantic_agreement_rate": baseline_semantic,
            "low_confidence_rate": baseline_low_conf,
            "confidence_mean": float(pd.to_numeric(baseline["confidence"], errors="coerce").mean()),
        },
        "sanitization": {
            "reports_by_symbol": sanitization_reports,
            "nonfinite_total_before": int(sum(int(item.get("nonfinite_total_before") or 0) for item in sanitization_reports)),
            "nonfinite_total_after": int(sum(int(item.get("nonfinite_total_after") or 0) for item in sanitization_reports)),
            "rows_with_nonfinite": int(sum(int(item.get("rows_with_nonfinite") or 0) for item in sanitization_reports)),
        },
        "items": ablations,
        "top_suspects": ablations[:3],
        "facts_only": True,
    }


def _build_recommendations(
    *,
    per_index_comparison: dict[str, Any],
    cluster_quality_comparison: dict[str, Any],
    feature_ablation_comparison: dict[str, Any],
) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    summary = per_index_comparison.get("summary") if isinstance(per_index_comparison.get("summary"), dict) else {}
    low_conf_worse = (
        summary.get("right_profile_low_confidence_worse_symbols")
        if isinstance(summary.get("right_profile_low_confidence_worse_symbols"), list)
        else []
    )
    if low_conf_worse:
        recommendations.append(
            {
                "priority": "P1",
                "title": "先做分指数排查，不急着全局否定 V4",
                "reason": f"当前 `V4` 在这些指数上低置信明显更差：{', '.join(map(str, low_conf_worse))}；先确认是否由特定指数拖累总体均值。",
            }
        )
    delta = cluster_quality_comparison.get("delta_right_minus_left") if isinstance(cluster_quality_comparison.get("delta_right_minus_left"), dict) else {}
    silhouette_delta = _to_float(delta.get("silhouette_score"))
    if silhouette_delta is not None and silhouette_delta < 0.0:
        recommendations.append(
            {
                "priority": "P1",
                "title": "优先核对簇结构是否变散",
                "reason": "若 `V4` 的聚类质量下降，问题更像模型/特征空间不适配，而不是单纯验证指标偏。",
            }
        )
    suspects = feature_ablation_comparison.get("top_suspects") if isinstance(feature_ablation_comparison.get("top_suspects"), list) else []
    if suspects:
        names = [str(item.get("feature_name")) for item in suspects if isinstance(item, dict) and item.get("feature_name")]
        if names:
            recommendations.append(
                {
                    "priority": "P1",
                    "title": "先做候选特征瘦身实验",
                    "reason": f"轻量消融显示这些特征值得优先怀疑：{', '.join(names)}；建议先做候选 profile 瘦身对照，而不是继续扩更多特征。",
                }
            )
    recommendations.append(
        {
            "priority": "P2",
            "title": "如需改 mapping，先做候选实验而不是直接改生产",
            "reason": "训练侧 `label_mapping` 与验证侧语义代理存在口径差异，但仍需先通过候选实验确认收益，避免把验证口径直接反写进生产主链。",
        }
    )
    return recommendations


def generate_market_env_rootcause_report(
    *,
    write: bool = True,
    config: RootcauseConfig | None = None,
) -> dict[str, Any]:
    cfg = config or RootcauseConfig()
    left_path, left_payload = _resolve_validation_report_for_profile(cfg.left_profile)
    right_path, right_payload = _resolve_validation_report_for_profile(cfg.right_profile)
    registry_versions = _load_registry_versions()

    per_index_comparison = _build_per_index_comparison(
        left_payload,
        right_payload,
        left_profile=cfg.left_profile,
        right_profile=cfg.right_profile,
    )
    future_stratification_comparison = _build_future_stratification_comparison(
        left_payload,
        right_payload,
        left_profile=cfg.left_profile,
        right_profile=cfg.right_profile,
    )
    cluster_quality_comparison = _build_cluster_quality_comparison(
        left_payload,
        right_payload,
        registry_versions=registry_versions,
    )
    feature_ablation_comparison = _build_feature_ablation_comparison(
        right_payload,
        config=cfg,
    )
    recommendations = _build_recommendations(
        per_index_comparison=per_index_comparison,
        cluster_quality_comparison=cluster_quality_comparison,
        feature_ablation_comparison=feature_ablation_comparison,
    )

    payload: dict[str, Any] = {
        "schema_version": MARKET_ENV_ROOTCAUSE_SCHEMA_VERSION,
        "generated_at_utc": _utc_now_iso(),
        "run_id": uuid.uuid4().hex[:12],
        "status": "ok",
        "inputs": {
            "left_profile": str(cfg.left_profile),
            "right_profile": str(cfg.right_profile),
            "left_validation_report_path": str(left_path).replace("\\", "/"),
            "right_validation_report_path": str(right_path).replace("\\", "/"),
            "config": asdict(cfg),
        },
        "compare_profiles": {
            "left_profile": str(cfg.left_profile),
            "right_profile": str(cfg.right_profile),
            "left_summary": left_payload.get("summary"),
            "right_summary": right_payload.get("summary"),
        },
        "per_index_comparison": per_index_comparison,
        "future_stratification_comparison": future_stratification_comparison,
        "cluster_quality_comparison": cluster_quality_comparison,
        "feature_ablation_comparison": feature_ablation_comparison,
        "recommendations": recommendations,
        "facts_only": True,
    }

    if write:
        _safe_write_json(MARKET_ENV_ROOTCAUSE_LAST_PATH, payload)
        history_path = _append_history(
            MARKET_ENV_ROOTCAUSE_HISTORY_DIR,
            payload,
            max_keep=int(cfg.history_keep),
        )
        payload["artifacts"] = {
            "market_env_rootcause_last": str(MARKET_ENV_ROOTCAUSE_LAST_PATH).replace("\\", "/"),
            "market_env_rootcause_history": history_path,
        }
        _safe_write_json(MARKET_ENV_ROOTCAUSE_LAST_PATH, payload)

    return payload

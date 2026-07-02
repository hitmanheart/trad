"""
文件路径：zservices/training/lgbm_training_runtime_shared_dataset_helpers.py
文件名：lgbm_training_runtime_shared_dataset_helpers.py
文件职责：承接 lgbm_training_runtime 中 paired-control shared dataset cache、quality snapshot merge 与 integrity 校验相关的纯 helper 逻辑。
"""

from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import pickle
import re
import shutil
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_multi_horizon_outcomes,
    is_multi_horizon_ranker_label_family,
    neutralize_labels_by_industry,
)
from zinfra.logging import get_logger

logger = get_logger(__name__)

_PAIRED_CONTROL_BASELINE_ROLE = "baseline_shared"
_PAIRED_CONTROL_ALL_TRADERS_DELTA_ROLES = {
    "shared_time_decay_half_life_42_delta",
    "shared_feature_set_delta",
}
_SHARED_DATASET_GLOBAL_CACHE_DIRNAME = "__global_content__"


def _safe_path_segment(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return "__empty__"
    sanitized = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._")
    if not sanitized:
        sanitized = "__empty__"
    suffix = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"{sanitized[:48]}__{suffix}"


def _stable_payload_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _paired_control_shared_dataset_cache_root(runtime_dir: Path) -> Path:
    del runtime_dir
    override_root = str(os.getenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", "") or "").strip()
    if override_root:
        return Path(override_root).expanduser()
    return Path("/tmp/selector_quality_repair/shared_dataset_build_cache")


def _shared_dataset_cache_run_dir(runtime_dir: Path, paired_control_run_id: str) -> Path:
    return _paired_control_shared_dataset_cache_root(runtime_dir) / _safe_path_segment(paired_control_run_id)


def _shared_dataset_global_cache_dir(runtime_dir: Path) -> Path:
    return _paired_control_shared_dataset_cache_root(runtime_dir) / _SHARED_DATASET_GLOBAL_CACHE_DIRNAME


def _safe_read_json_dict(path: Path | None) -> dict[str, Any] | None:
    candidate = Path(path) if path is not None else None
    if candidate is None or not candidate.exists():
        return None
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _resolve_runtime_artifact_path(*, runtime_dir: Path, raw_path: str | None) -> Path | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    candidate = Path(text)
    if candidate.exists():
        return candidate
    normalized = text.replace("\\", "/")
    if normalized.startswith("runtime_data/"):
        repo_root = Path(runtime_dir).parent
        repo_candidate = repo_root / normalized
        if repo_candidate.exists():
            return repo_candidate
    return candidate


def _detect_paired_control_target_traders(
    *,
    trader_types: list[str],
    feature_scope_tracking: dict[str, Any],
    normalized_label_spec_overrides_by_trader: dict[str, dict[str, Any]],
    paired_control_role: str,
) -> list[str]:
    normalized_traders = [str(item).strip() for item in list(trader_types or []) if str(item).strip()]
    role = str(paired_control_role or "").strip()
    if not normalized_traders:
        return []
    if role == _PAIRED_CONTROL_BASELINE_ROLE:
        return list(normalized_traders)
    if role in _PAIRED_CONTROL_ALL_TRADERS_DELTA_ROLES:
        return list(normalized_traders)
    targets: list[str] = []
    seen: set[str] = set()
    scope_ids = dict(feature_scope_tracking.get("feature_scope_by_trader") or {})
    scope_signatures = dict(feature_scope_tracking.get("feature_scope_signature_by_trader") or {})
    for trader_type in normalized_traders:
        scope_id = str(scope_ids.get(trader_type) or "").strip()
        scope_signature = str(scope_signatures.get(trader_type) or "").strip()
        changed_scope = (
            scope_id not in {"", str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)}
            or scope_signature not in {"", str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)}
        )
        changed_label = bool(dict(normalized_label_spec_overrides_by_trader.get(trader_type) or {}))
        if not changed_scope and not changed_label:
            continue
        if trader_type in seen:
            continue
        seen.add(trader_type)
        targets.append(trader_type)
    return targets


def _load_paired_control_baseline_bundle(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    as_of_date: str,
) -> dict[str, Any] | None:
    run_id = str(paired_control_run_id or "").strip()
    if not run_id:
        return None
    manifest_dir = Path(runtime_dir) / "stock_selection_lgbm_ranker"
    if not manifest_dir.exists():
        return None
    candidates: list[tuple[float, Path, dict[str, Any], dict[str, Any], Path]] = []
    for path in manifest_dir.glob("*_lgbm_ranker_manifest__*.json"):
        manifest = _safe_read_json_dict(path)
        if not isinstance(manifest, dict):
            continue
        if str(manifest.get("paired_control_run_id") or "").strip() != run_id:
            continue
        if str(manifest.get("paired_control_role") or "").strip() != _PAIRED_CONTROL_BASELINE_ROLE:
            continue
        manifest_as_of = str(manifest.get("as_of_date") or "").strip()
        if manifest_as_of and manifest_as_of != str(as_of_date or "").strip():
            continue
        quality_path = _resolve_runtime_artifact_path(
            runtime_dir=Path(runtime_dir),
            raw_path=(
                manifest.get("stock_selection_quality_frozen_snapshot_path")
                or manifest.get("stock_selection_quality_history_path")
                or manifest.get("stock_selection_quality_snapshot_path")
            ),
        )
        if quality_path is None:
            continue
        quality_payload = _safe_read_json_dict(quality_path)
        if not isinstance(quality_payload, dict):
            continue
        candidates.append((float(path.stat().st_mtime), path, manifest, quality_payload, quality_path))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, manifest_path, manifest_payload, quality_payload, quality_path = candidates[0]
    return {
        "manifest_path": str(manifest_path.as_posix()),
        "manifest": manifest_payload,
        "quality_path": str(quality_path.as_posix()),
        "quality_payload": quality_payload,
    }


def _quality_snapshot_payload_dict(snapshot: object) -> dict[str, Any]:
    to_dict = getattr(snapshot, "to_dict", None)
    if callable(to_dict):
        payload = to_dict()
        return dict(payload) if isinstance(payload, dict) else {}
    return dict(snapshot) if isinstance(snapshot, dict) else {}


def _merge_quality_snapshot_metadata(
    *,
    baseline_payload: dict[str, Any],
    fresh_payload: dict[str, Any],
) -> dict[str, Any]:
    metadata = dict((baseline_payload.get("metadata") if isinstance(baseline_payload.get("metadata"), dict) else {}) or {})
    metadata.update(dict((fresh_payload.get("metadata") if isinstance(fresh_payload.get("metadata"), dict) else {}) or {}))
    return metadata


def _merge_quality_snapshot_by_trader(
    *,
    baseline_quality_payload: dict[str, Any] | None,
    fresh_quality_snapshot: object,
    trader_types: list[str],
    job_id: str,
    as_of_date: str,
    feature_set_version: str,
    label_family_version: str,
    training_profile_id: str,
) -> dict[str, Any]:
    baseline_payload = dict(baseline_quality_payload or {})
    fresh_payload = _quality_snapshot_payload_dict(fresh_quality_snapshot)
    merged_by_trader = dict((baseline_payload.get("by_trader") if isinstance(baseline_payload.get("by_trader"), dict) else {}) or {})
    merged_by_trader.update(
        dict((fresh_payload.get("by_trader") if isinstance(fresh_payload.get("by_trader"), dict) else {}) or {})
    )
    ordered_by_trader = {
        str(trader_type): dict(merged_by_trader.get(str(trader_type)) or {})
        for trader_type in list(trader_types or [])
        if dict(merged_by_trader.get(str(trader_type)) or {})
    }
    metadata = _merge_quality_snapshot_metadata(
        baseline_payload=baseline_payload,
        fresh_payload=fresh_payload,
    )
    return {
        "schema_version": str(fresh_payload.get("schema_version") or baseline_payload.get("schema_version") or ""),
        "quality_run_id": str(job_id),
        "generated_at": str(datetime.utcnow().replace(microsecond=0).isoformat() + "Z"),
        "as_of_date": str(as_of_date),
        "window_start": str(fresh_payload.get("window_start") or baseline_payload.get("window_start") or ""),
        "window_end": str(fresh_payload.get("window_end") or baseline_payload.get("window_end") or ""),
        "design_version": str(fresh_payload.get("design_version") or baseline_payload.get("design_version") or ""),
        "feature_set_version": str(feature_set_version or fresh_payload.get("feature_set_version") or baseline_payload.get("feature_set_version") or ""),
        "label_family_version": str(label_family_version or fresh_payload.get("label_family_version") or baseline_payload.get("label_family_version") or ""),
        "training_profile_id": str(training_profile_id or fresh_payload.get("training_profile_id") or baseline_payload.get("training_profile_id") or ""),
        "canonical_horizons_days": list(fresh_payload.get("canonical_horizons_days") or baseline_payload.get("canonical_horizons_days") or []),
        "execution_mode": str(fresh_payload.get("execution_mode") or baseline_payload.get("execution_mode") or "training_runtime"),
        "source": str(fresh_payload.get("source") or baseline_payload.get("source") or "ssot_cross_section_ranker_groups"),
        "by_trader": ordered_by_trader,
        "metadata": metadata,
    }


def _compact_numeric_array_for_cache(arr: np.ndarray) -> np.ndarray:
    if not isinstance(arr, np.ndarray):
        return arr
    if arr.dtype.kind == "f":
        return np.asarray(arr, dtype=np.float32)
    if arr.dtype.kind in {"i", "u"}:
        try:
            min_val = int(np.min(arr))
            max_val = int(np.max(arr))
        except (TypeError, ValueError, OverflowError):
            return np.asarray(arr, dtype=np.int32)
        if 0 <= min_val and max_val <= 255:
            return np.asarray(arr, dtype=np.uint8)
        if -32768 <= min_val and max_val <= 32767:
            return np.asarray(arr, dtype=np.int16)
        return np.asarray(arr, dtype=np.int32)
    return arr


def _compact_cache_value(value: object) -> object:
    if isinstance(value, np.ndarray):
        return _compact_numeric_array_for_cache(value)
    if isinstance(value, dict):
        return {str(k): _compact_cache_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_compact_cache_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_compact_cache_value(item) for item in value)
    return value


def _serialize_shared_dataset_request_signature(req: Any) -> dict[str, Any]:
    cfg_payload = asdict(req.cfg)
    cfg_payload["feature_cols"] = list(cfg_payload.get("feature_cols") or [])
    return {
        "trader_type": str(req.trader_type),
        "cfg": cfg_payload,
        "include_splits": list(req.include_splits or ()),
        "encode_relevance": str(getattr(req.encode_relevance, "__name__", "callable")),
    }


def _build_shared_dataset_cache_group_payload(requests: list[Any]) -> tuple[str, dict[str, Any], dict[str, str]]:
    first_cfg = requests[0].cfg
    key_payload = {
        "feature_set_version": str(first_cfg.feature_set_version),
        "feature_cols": list(first_cfg.feature_cols),
        "train_month_start": int(first_cfg.train_month_start),
        "train_month_end": int(first_cfg.train_month_end),
        "val_month_start": int(first_cfg.val_month_start),
        "val_month_end": int(first_cfg.val_month_end),
        "test_month_start": int(first_cfg.test_month_start),
        "test_month_end": int(first_cfg.test_month_end),
        "start_yyyymmdd": str(first_cfg.start_yyyymmdd),
        "end_yyyymmdd": str(first_cfg.end_yyyymmdd),
        "cache_schema_version": "paired_control_shared_dataset_build_v2",
    }
    request_signatures = {
        str(req.trader_type): _stable_payload_hash(_serialize_shared_dataset_request_signature(req))
        for req in requests
    }
    return _stable_payload_hash(key_payload), key_payload, request_signatures


def _label_distribution_from_values(values_by_split: dict[str, list[float]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for split, values in dict(values_by_split or {}).items():
        arr = np.asarray([float(v) for v in list(values or []) if math.isfinite(float(v))], dtype=float)
        if arr.size <= 0:
            out[str(split)] = {
                "count": 0,
                "p01": None,
                "p50": None,
                "p99": None,
                "positive_rate": None,
                "extreme_tail_share_p01_p99": None,
                "pre_neutral_variance_mean": None,
                "post_neutral_variance_mean": None,
                "variance_ratio_post_vs_pre": None,
            }
            continue
        p01 = float(np.quantile(arr, 0.01))
        p50 = float(np.quantile(arr, 0.50))
        p99 = float(np.quantile(arr, 0.99))
        out[str(split)] = {
            "count": int(arr.size),
            "p01": float(p01),
            "p50": float(p50),
            "p99": float(p99),
            "positive_rate": float(np.mean(arr > 0.0)),
            "extreme_tail_share_p01_p99": float(np.mean((arr <= p01) | (arr >= p99))),
            "pre_neutral_variance_mean": None,
            "post_neutral_variance_mean": None,
            "variance_ratio_post_vs_pre": None,
        }
    return out


def _try_reencode_cached_multi_horizon_dataset_parts(
    *,
    request: Any,
    cached_parts: dict[str, Any],
    cached_stats: dict[str, Any],
    output_feature_cols: list[str] | tuple[str, ...] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    cfg = getattr(request, "cfg", None)
    label_family = str(getattr(cfg, "label_family", "") or "").strip()
    if not label_family or not is_multi_horizon_ranker_label_family(label_family):
        return None
    cached_feature_cols = [str(col) for col in list(cached_parts.get("feature_cols") or []) if str(col).strip()]
    requested_feature_cols = [
        str(col)
        for col in list(output_feature_cols if output_feature_cols is not None else getattr(cfg, "feature_cols", []) or [])
        if str(col).strip()
    ]
    if not requested_feature_cols:
        requested_feature_cols = list(cached_feature_cols)
    feature_index = {str(col): int(idx) for idx, col in enumerate(cached_feature_cols)}
    if not cached_feature_cols or any(str(col) not in feature_index for col in requested_feature_cols):
        return None
    feature_indices = [int(feature_index[str(col)]) for col in requested_feature_cols]
    parts_x_value = cached_parts.get("parts_X")
    parts_x: dict[str, Any] = parts_x_value if isinstance(parts_x_value, dict) else {}
    group_symbols_value = cached_parts.get("group_symbols")
    group_symbols: dict[str, Any] = group_symbols_value if isinstance(group_symbols_value, dict) else {}
    group_as_of_dates_value = cached_parts.get("group_as_of_dates")
    group_as_of_dates: dict[str, Any] = group_as_of_dates_value if isinstance(group_as_of_dates_value, dict) else {}
    future_return_parts_value = cached_parts.get("future_return_parts")
    future_return_parts: dict[str, Any] = (
        future_return_parts_value if isinstance(future_return_parts_value, dict) else {}
    )
    future_max_drawdown_parts_value = cached_parts.get("future_max_drawdown_parts")
    future_max_drawdown_parts: dict[str, Any] = (
        future_max_drawdown_parts_value if isinstance(future_max_drawdown_parts_value, dict) else {}
    )
    if not parts_x or not group_symbols or not future_return_parts or not future_max_drawdown_parts:
        return None
    industry_by_symbol = dict(cached_stats.get("industry_by_symbol") or {})
    if bool(getattr(cfg, "industry_neutral_label", False)) and not industry_by_symbol:
        return None
    new_parts: dict[str, Any] = {
        "feature_cols": list(requested_feature_cols),
        "parts_X": {"train": [], "val": [], "test": []},
        "parts_y": {"train": [], "val": [], "test": []},
        "group_symbols": {"train": [], "val": [], "test": []},
        "group_sizes": {"train": [], "val": [], "test": []},
        "group_as_of_dates": {"train": [], "val": [], "test": []},
        "future_return_parts": {split: {str(horizon): [] for horizon in dict(future_return_parts.get(split) or {}).keys()} for split in ("train", "val", "test")},
        "future_max_drawdown_parts": {split: {str(horizon): [] for horizon in dict(future_max_drawdown_parts.get(split) or {}).keys()} for split in ("train", "val", "test")},
    }
    new_stats: dict[str, Any] = {
        "cache_reencoded_from_feature_parts": True,
        "feature_cols": list(requested_feature_cols),
        "config": dict(cached_stats.get("config") or {}),
        "splits": {"train": 0, "val": 0, "test": 0},
        "dropped_rows": {"missing_label": 0},
        "dropped_groups": {"too_small": 0},
        "industry_by_symbol": dict(industry_by_symbol),
        "label_distribution_by_split": {},
    }
    new_config = new_stats["config"] if isinstance(new_stats["config"], dict) else {}
    new_config["feature_set_version"] = str(getattr(cfg, "feature_set_version", "") or "")
    new_config["label_family"] = str(getattr(cfg, "label_family", "") or "")
    new_config["label_version"] = str(getattr(cfg, "label_version", "") or "")
    new_config["industry_neutral_label"] = bool(getattr(cfg, "industry_neutral_label", False))
    new_stats["config"] = new_config
    label_values_by_split: dict[str, list[float]] = {"train": [], "val": [], "test": []}
    for split in ("train", "val", "test"):
        split_groups = list(parts_x.get(split) or [])
        split_symbols = list(group_symbols.get(split) or [])
        split_dates = list(group_as_of_dates.get(split) or [])
        split_future = dict(future_return_parts.get(split) or {})
        split_dd = dict(future_max_drawdown_parts.get(split) or {})
        for group_index, group_x in enumerate(split_groups):
            try:
                x_group = np.asarray(group_x, dtype=float)
            except (TypeError, ValueError, OverflowError):
                continue
            if x_group.ndim != 2 or group_index >= len(split_symbols) or group_index >= len(split_dates):
                continue
            symbols = [str(item) for item in list(split_symbols[group_index] or [])]
            if len(symbols) != int(x_group.shape[0]):
                continue
            kept_indices: list[int] = []
            raw_labels: list[float] = []
            for row_index, _symbol in enumerate(symbols):
                future_returns_by_horizon: dict[str | int, float] = {}
                for horizon_key, horizon_groups in dict(split_future or {}).items():
                    horizon_list = list(horizon_groups or [])
                    if group_index >= len(horizon_list):
                        continue
                    try:
                        future_returns_by_horizon[str(horizon_key)] = float(np.asarray(horizon_list[group_index], dtype=float)[row_index])
                    except (IndexError, TypeError, ValueError, OverflowError):
                        future_returns_by_horizon[str(horizon_key)] = float("nan")
                future_max_drawdowns_by_horizon: dict[str | int, float] = {}
                for horizon_key, horizon_groups in dict(split_dd or {}).items():
                    horizon_list = list(horizon_groups or [])
                    if group_index >= len(horizon_list):
                        continue
                    try:
                        future_max_drawdowns_by_horizon[str(horizon_key)] = float(np.asarray(horizon_list[group_index], dtype=float)[row_index])
                    except (IndexError, TypeError, ValueError, OverflowError):
                        future_max_drawdowns_by_horizon[str(horizon_key)] = float("nan")
                label_value = build_ranker_label_from_multi_horizon_outcomes(
                    label_family=label_family,
                    future_returns_by_horizon=future_returns_by_horizon,
                    future_max_drawdowns_by_horizon=future_max_drawdowns_by_horizon,
                )
                if label_value is None or not math.isfinite(float(label_value)):
                    new_stats["dropped_rows"]["missing_label"] += 1
                    continue
                raw_labels.append(float(label_value))
                kept_indices.append(int(row_index))
            if len(kept_indices) < 2:
                new_stats["dropped_groups"]["too_small"] += 1
                continue
            kept_symbols = [symbols[index] for index in kept_indices]
            label_values = list(raw_labels)
            if bool(getattr(cfg, "industry_neutral_label", False)):
                try:
                    labels_by_symbol = {
                        str(symbol): float(label_value)
                        for symbol, label_value in zip(kept_symbols, raw_labels, strict=True)
                    }
                    neutral = neutralize_labels_by_industry(labels=labels_by_symbol, industry_map=industry_by_symbol)
                    if neutral:
                        label_values = [
                            float(neutral.get(str(symbol), raw_value))
                            for symbol, raw_value in zip(kept_symbols, raw_labels, strict=True)
                        ]
                except (TypeError, ValueError, OverflowError):
                    label_values = list(raw_labels)
            y_int = request.encode_relevance(list(label_values))
            if len(y_int) != len(kept_indices):
                new_stats["dropped_groups"]["too_small"] += 1
                continue
            x2 = x_group[kept_indices, :][:, feature_indices]
            new_parts["parts_X"][split].append(x2)
            new_parts["parts_y"][split].append(np.asarray([int(item) for item in y_int], dtype=int))
            new_parts["group_symbols"][split].append(list(kept_symbols))
            new_parts["group_sizes"][split].append(int(x2.shape[0]))
            new_parts["group_as_of_dates"][split].append(str(split_dates[group_index]))
            for horizon_key, horizon_groups in dict(split_future or {}).items():
                horizon_list = list(horizon_groups or [])
                if group_index < len(horizon_list):
                    new_parts["future_return_parts"][split].setdefault(str(horizon_key), []).append(
                        np.asarray(horizon_list[group_index], dtype=float)[kept_indices]
                    )
            for horizon_key, horizon_groups in dict(split_dd or {}).items():
                horizon_list = list(horizon_groups or [])
                if group_index < len(horizon_list):
                    new_parts["future_max_drawdown_parts"][split].setdefault(str(horizon_key), []).append(
                        np.asarray(horizon_list[group_index], dtype=float)[kept_indices]
                    )
            label_values_by_split[split].extend(float(item) for item in label_values)
            new_stats["splits"][split] += 1
    if not any(new_parts["parts_X"][split] for split in ("train", "val", "test")):
        return None
    new_stats["label_distribution_by_split"] = _label_distribution_from_values(label_values_by_split)
    return new_parts, new_stats


def _shared_dataset_cache_payload_compatible_except_features(
    *,
    cached_key_payload: dict[str, Any],
    requested_key_payload: dict[str, Any],
    cached_feature_cols: list[str],
    requested_feature_cols: list[str],
) -> bool:
    cached_payload = dict(cached_key_payload or {})
    requested_payload = dict(requested_key_payload or {})
    for key in ("feature_set_version", "feature_cols"):
        cached_payload.pop(key, None)
        requested_payload.pop(key, None)
    if cached_payload != requested_payload:
        return False
    cached_set = {str(col) for col in list(cached_feature_cols or [])}
    return bool(requested_feature_cols) and all(str(col) in cached_set for col in list(requested_feature_cols or []))


def _extract_shared_dataset_phase_call_count(*, stats: dict[str, Any] | None, phase_name: str) -> int:
    payload = dict(stats or {})
    profile_value = payload.get("shared_dataset_build_profile")
    profile: dict[str, Any] = profile_value if isinstance(profile_value, dict) else {}
    rows = list(profile.get("phase_rows") or [])
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("phase") or "").strip() != str(phase_name or "").strip():
            continue
        try:
            calls = int(row.get("calls") or 0)
        except (TypeError, ValueError, OverflowError):
            calls = 0
        if calls > 0:
            return calls
    return 0


def _resolve_processed_snapshot_days_for_integrity(stats: dict[str, Any]) -> int:
    processed_snapshot_days = int(stats.get("snapshot_read_success_days") or 0)
    if processed_snapshot_days <= 0:
        processed_snapshot_days = _extract_shared_dataset_phase_call_count(
            stats=stats,
            phase_name="daily_snapshot_read",
        )
    if processed_snapshot_days <= 0:
        processed_snapshot_days = _extract_shared_dataset_phase_call_count(
            stats=stats,
            phase_name="group_finalize_numpy",
        )
    return int(processed_snapshot_days)


def _build_shared_dataset_integrity_invalid_row(
    *,
    trader_type: str,
    stats: dict[str, Any],
) -> dict[str, Any] | None:
    expected_snapshot_days = int(stats.get("snapshot_days") or 0)
    lookahead_days = int(stats.get("lookahead_trading_days") or 0)
    processed_snapshot_days = _resolve_processed_snapshot_days_for_integrity(stats)
    snapshot_read_failed_days = int(stats.get("snapshot_read_failed_days") or 0)
    snapshot_read_failure_samples = [
        dict(item)
        for item in list(stats.get("snapshot_read_failure_samples") or [])
        if isinstance(item, dict)
    ]
    minimum_required_snapshot_days = int(61 + max(0, lookahead_days))
    reasons: list[str] = []
    if expected_snapshot_days > 0 and processed_snapshot_days <= 0:
        reasons.append("no_snapshot_processed")
    if expected_snapshot_days > 0 and 0 < processed_snapshot_days < expected_snapshot_days:
        reasons.append("processed_snapshot_days_mismatch")
    if snapshot_read_failed_days > 0:
        reasons.append("snapshot_read_failures_present")
    if 0 < processed_snapshot_days < minimum_required_snapshot_days:
        reasons.append("processed_snapshot_days_below_feature_warmup")
    if not reasons:
        return None
    return {
        "trader_type": trader_type,
        "expected_snapshot_days": int(expected_snapshot_days),
        "processed_snapshot_days": int(processed_snapshot_days),
        "snapshot_read_failed_days": int(snapshot_read_failed_days),
        "minimum_required_snapshot_days": int(minimum_required_snapshot_days),
        "lookahead_trading_days": int(lookahead_days),
        "reasons": list(reasons),
        "snapshot_read_failure_samples": snapshot_read_failure_samples[:3],
    }


def _validate_shared_dataset_stats_integrity(
    *,
    stats_by_trader: dict[str, Any] | None,
    trader_types: list[str],
) -> dict[str, Any] | None:
    requested = [str(item or "").strip() for item in list(trader_types or []) if str(item or "").strip()]
    if not requested:
        return None
    invalid_rows: list[dict[str, Any]] = []
    for trader_type in requested:
        stats = dict((stats_by_trader or {}).get(trader_type) or {})
        if not stats:
            continue
        invalid_row = _build_shared_dataset_integrity_invalid_row(
            trader_type=trader_type,
            stats=stats,
        )
        if invalid_row is not None:
            invalid_rows.append(invalid_row)
    if not invalid_rows:
        return None
    has_snapshot_read_failure = any(int(item.get("snapshot_read_failed_days") or 0) > 0 for item in invalid_rows)
    return {
        "status": "invalid",
        "error": "shared_dataset_build_incomplete",
        "summary_line": (
            "共享备料存在日快照读取失败，实际处理交易日不足；当前不能继续训练或写入正式 cache。"
            if has_snapshot_read_failure
            else "共享备料实际处理交易日不足，不能继续训练或写入正式 cache。"
        ),
        "by_trader": invalid_rows,
    }


def _try_resolve_paired_control_shared_dataset_cache_payload(
    *,
    payload: dict[str, Any],
    cache_key: str,
    cache_path: Path,
    key_payload: dict[str, Any],
    request_signatures: dict[str, str],
    requests: list[Any],
    allow_feature_projection: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    cached_key_payload = dict(payload.get("cache_group_key_payload") or {})
    exact_key_match = cached_key_payload == dict(key_payload)
    first_cfg = requests[0].cfg
    requested_feature_cols = [str(col) for col in list(first_cfg.feature_cols or []) if str(col).strip()]
    cached_feature_cols = [str(col) for col in list(cached_key_payload.get("feature_cols") or []) if str(col).strip()]
    projected_feature_view = False
    if not exact_key_match:
        if not allow_feature_projection:
            return None
        if not _shared_dataset_cache_payload_compatible_except_features(
            cached_key_payload=cached_key_payload,
            requested_key_payload=key_payload,
            cached_feature_cols=cached_feature_cols,
            requested_feature_cols=requested_feature_cols,
        ):
            return None
        projected_feature_view = True
    cached_request_signatures = dict(payload.get("request_signatures_by_trader") or {})
    cached_parts_by_trader = dict(payload.get("parts_by_trader") or {})
    cached_stats_by_trader = dict(payload.get("stats_by_trader") or {})
    requested_traders = [str(req.trader_type) for req in requests]
    resolved_parts_by_trader: dict[str, Any] = {}
    resolved_stats_by_trader: dict[str, Any] = {}
    reencoded_traders: list[str] = []
    request_by_trader = {str(req.trader_type): req for req in requests}
    for trader_type, expected_signature in request_signatures.items():
        if trader_type not in cached_parts_by_trader or trader_type not in cached_stats_by_trader:
            return None
        if exact_key_match and str(cached_request_signatures.get(trader_type) or "") == str(expected_signature):
            resolved_parts_by_trader[trader_type] = cached_parts_by_trader[trader_type]
            resolved_stats_by_trader[trader_type] = cached_stats_by_trader[trader_type]
            continue
        reencoded = _try_reencode_cached_multi_horizon_dataset_parts(
            request=request_by_trader[trader_type],
            cached_parts=dict(cached_parts_by_trader.get(trader_type) or {}),
            cached_stats=dict(cached_stats_by_trader.get(trader_type) or {}),
            output_feature_cols=list(getattr(request_by_trader[trader_type].cfg, "feature_cols", []) or []),
        )
        if reencoded is None:
            return None
        resolved_parts_by_trader[trader_type], resolved_stats_by_trader[trader_type] = reencoded
        reencoded_traders.append(str(trader_type))
    integrity = _validate_shared_dataset_stats_integrity(
        stats_by_trader={trader_type: resolved_stats_by_trader.get(trader_type) for trader_type in requested_traders},
        trader_types=list(requested_traders),
    )
    if isinstance(integrity, dict):
        return None
    status = "hit_projected_feature_view" if projected_feature_view else ("hit_reencoded" if reencoded_traders else "hit")
    return (
        {trader_type: resolved_parts_by_trader[trader_type] for trader_type in requested_traders},
        {trader_type: resolved_stats_by_trader[trader_type] for trader_type in requested_traders},
        {
            "status": status,
            "paired_control_run_id": str(payload.get("paired_control_run_id") or ""),
            "cache_key": cache_key,
            "cache_path": str(cache_path.as_posix()),
            "requested_traders": requested_traders,
            "reencoded_traders": list(reencoded_traders),
            "projected_feature_view": bool(projected_feature_view),
            "source_feature_cols_count": int(len(cached_feature_cols)),
            "requested_feature_cols_count": int(len(requested_feature_cols)),
        },
    )


def _try_load_paired_control_shared_dataset_cache(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    requests: list[Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    run_id = str(paired_control_run_id or "").strip()
    if not run_id or not requests:
        return None
    cache_key, key_payload, request_signatures = _build_shared_dataset_cache_group_payload(requests)
    run_cache_dir = _shared_dataset_cache_run_dir(runtime_dir, run_id)
    global_cache_dir = _shared_dataset_global_cache_dir(runtime_dir)
    exact_candidates = [
        ("paired_control_run", run_cache_dir / f"{cache_key}.pkl"),
        ("global_content", global_cache_dir / f"{cache_key}.pkl"),
    ]
    for cache_scope, cache_path in exact_candidates:
        if not cache_path.exists():
            continue
        try:
            payload = pickle.loads(cache_path.read_bytes())
        except (OSError, pickle.UnpicklingError, TypeError, ValueError):
            payload = None
        if not isinstance(payload, dict):
            continue
        resolved = _try_resolve_paired_control_shared_dataset_cache_payload(
            payload=payload,
            cache_key=cache_key,
            cache_path=cache_path,
            key_payload=key_payload,
            request_signatures=request_signatures,
            requests=requests,
            allow_feature_projection=False,
        )
        if resolved is not None:
            parts_by_trader, stats_by_trader, event = resolved
            event["cache_scope"] = str(cache_scope)
            return parts_by_trader, stats_by_trader, event
    scan_dirs = [
        ("paired_control_run", run_cache_dir),
        ("global_content", global_cache_dir),
    ]
    requested_cache_path = global_cache_dir / f"{cache_key}.pkl"
    for cache_scope, cache_dir in scan_dirs:
        if not cache_dir.exists():
            continue
        for candidate_path in sorted(cache_dir.glob("*.pkl")):
            if any(candidate_path == exact_path for _scope, exact_path in exact_candidates):
                continue
            try:
                payload = pickle.loads(candidate_path.read_bytes())
            except (OSError, pickle.UnpicklingError, TypeError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            candidate_cache_key = str(payload.get("cache_group_key") or candidate_path.stem)
            resolved = _try_resolve_paired_control_shared_dataset_cache_payload(
                payload=payload,
                cache_key=candidate_cache_key,
                cache_path=candidate_path,
                key_payload=key_payload,
                request_signatures=request_signatures,
                requests=requests,
                allow_feature_projection=True,
            )
            if resolved is not None:
                parts_by_trader, stats_by_trader, event = resolved
                event["requested_cache_key"] = cache_key
                event["requested_cache_path"] = str(requested_cache_path.as_posix())
                event["cache_scope"] = str(cache_scope)
                return parts_by_trader, stats_by_trader, event
    return None


def _recover_paired_control_shared_dataset_cache_capacity(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    current_cache_path: Path,
) -> dict[str, Any]:
    cache_root = _paired_control_shared_dataset_cache_root(runtime_dir)
    cache_root.mkdir(parents=True, exist_ok=True)
    current_run_dir = _shared_dataset_cache_run_dir(runtime_dir, paired_control_run_id)
    try:
        root_resolved = cache_root.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        root_resolved = cache_root
    try:
        current_run_resolved = current_run_dir.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        current_run_resolved = current_run_dir

    released_current_cache_path = False
    try:
        current_cache_resolved = current_cache_path.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        current_cache_resolved = current_cache_path
    if current_cache_resolved.exists():
        try:
            current_cache_resolved.unlink()
            released_current_cache_path = True
        except OSError:
            released_current_cache_path = False

    pruned_run_cache_dirs: list[str] = []
    for candidate in sorted(cache_root.iterdir(), key=lambda item: item.stat().st_mtime if item.exists() else 0.0):
        if not candidate.is_dir():
            continue
        if candidate.name == _SHARED_DATASET_GLOBAL_CACHE_DIRNAME:
            continue
        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            continue
        if resolved.parent != root_resolved:
            continue
        if resolved == current_run_resolved:
            continue
        try:
            shutil.rmtree(resolved)
            pruned_run_cache_dirs.append(resolved.as_posix())
        except OSError:
            continue

    return {
        "released_current_cache_path": bool(released_current_cache_path),
        "pruned_run_cache_dirs": pruned_run_cache_dirs,
        "cache_root": str(cache_root.as_posix()),
        "kept_paired_control_run_id": str(paired_control_run_id),
    }


def _persist_paired_control_shared_dataset_cache(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    requests: list[Any],
    parts_by_trader: dict[str, Any],
    stats_by_trader: dict[str, Any],
) -> dict[str, Any] | None:
    run_id = str(paired_control_run_id or "").strip()
    if not run_id or not requests:
        return None
    cache_key, key_payload, request_signatures = _build_shared_dataset_cache_group_payload(requests)
    cache_dir = _shared_dataset_global_cache_dir(runtime_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{cache_key}.pkl"

    merged_parts_by_trader: dict[str, Any] = {}
    merged_stats_by_trader: dict[str, Any] = {}
    merged_request_signatures: dict[str, str] = {}
    if cache_path.exists():
        try:
            existing = pickle.loads(cache_path.read_bytes())
        except (OSError, pickle.UnpicklingError, TypeError, ValueError):
            existing = None
        if isinstance(existing, dict) and dict(existing.get("cache_group_key_payload") or {}) == dict(key_payload):
            merged_parts_by_trader.update(dict(existing.get("parts_by_trader") or {}))
            merged_stats_by_trader.update(dict(existing.get("stats_by_trader") or {}))
            merged_request_signatures.update({str(k): str(v) for k, v in dict(existing.get("request_signatures_by_trader") or {}).items()})

    merged_parts_by_trader.update({str(k): v for k, v in dict(parts_by_trader or {}).items()})
    merged_stats_by_trader.update({str(k): v for k, v in dict(stats_by_trader or {}).items()})
    merged_request_signatures.update({str(k): str(v) for k, v in request_signatures.items()})
    payload = {
        "cache_schema_version": "paired_control_shared_dataset_build_v2",
        "paired_control_run_id": run_id,
        "cache_scope": "global_content",
        "cache_group_key": cache_key,
        "cache_group_key_payload": key_payload,
        "request_signatures_by_trader": merged_request_signatures,
        "parts_by_trader": _compact_cache_value(merged_parts_by_trader),
        "stats_by_trader": _compact_cache_value(merged_stats_by_trader),
        "cache_storage_mode": "compact_numeric_arrays",
        "updated_at": datetime.now().isoformat(),
    }
    serialized_payload = pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL)
    cleanup_result: dict[str, Any] | None = None
    for attempt_index in range(2):
        try:
            cache_path.write_bytes(serialized_payload)
            break
        except OSError as exc:
            no_space_left = getattr(exc, "errno", None) == errno.ENOSPC or "No space left on device" in str(exc)
            if not no_space_left or attempt_index > 0:
                raise
            cleanup_result = _recover_paired_control_shared_dataset_cache_capacity(
                runtime_dir=runtime_dir,
                paired_control_run_id=run_id,
                current_cache_path=cache_path,
            )
            logger.warning(
                "paired_control_shared_dataset_cache_enospc_recovered",
                extra={
                    "paired_control_run_id": run_id,
                    "cache_path": str(cache_path.as_posix()),
                    "capacity_recovery": cleanup_result,
                },
            )
    return {
        "status": "written",
        "paired_control_run_id": run_id,
        "cache_scope": "global_content",
        "cache_key": cache_key,
        "cache_path": str(cache_path.as_posix()),
        "requested_traders": [str(req.trader_type) for req in requests],
        "capacity_recovery": dict(cleanup_result or {}),
    }

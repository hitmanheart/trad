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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields, is_dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Protocol, TypedDict, cast

import numpy as np

from config.path_manager import PathManager
from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
from share.utils.stock_selection_supervised_features import (
    build_ranker_label_from_multi_horizon_outcomes,
    is_multi_horizon_ranker_label_family,
    neutralize_labels_by_industry,
)
from share.utils.utc_time import utc_now
from zinfra.logging import get_logger

logger = get_logger(__name__)

_PAIRED_CONTROL_BASELINE_ROLE = "baseline_shared"
_PAIRED_CONTROL_ALL_TRADERS_DELTA_ROLES = {
    "shared_time_decay_half_life_42_delta",
    "shared_feature_set_delta",
}
_SHARED_DATASET_GLOBAL_CACHE_DIRNAME = "__global_content__"
_SHARED_DATASET_CACHE_SCHEMA_VERSION = "paired_control_shared_dataset_build_v7_price_input_identity"
_PRICE_INPUT_IDENTITY_SCHEMA_VERSION = "price_input_file_metadata_v1"
_RAW_PRICE_ADJUSTMENT_SEMANTICS = "raw_ohlcv_v1"

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _SharedDatasetRequestLike(Protocol):
    @property
    def trader_type(self) -> str: ...

    @property
    def cfg(self) -> object: ...

    @property
    def encode_relevance(self) -> Callable[[list[float]], Sequence[int]]: ...

    @property
    def include_splits(self) -> tuple[str, ...] | list[str] | None: ...


class _SSOTRankerDatasetConfigUpdates(TypedDict, total=False):
    label_version: str
    label_family: str
    entry_delay_days: int
    horizon_days: int
    commission: float
    slippage: float
    risk_adjusted_label: bool
    risk_adjusted_epsilon: float
    industry_neutral_label: bool
    tail_risk_threshold: float
    allow_experimental_multi_horizon_label: bool
    feature_cols: tuple[str, ...]
    feature_set_version: str


def _safe_path_segment(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return "__empty__"
    sanitized = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._")
    if not sanitized:
        sanitized = "__empty__"
    suffix = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"{sanitized[:48]}__{suffix}"


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list | tuple) else []


def _int_or_zero(value: object) -> int:
    if not isinstance(value, int | float | str):
        return 0
    try:
        return int(value) if str(value).strip() else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _stable_payload_hash(payload: JsonDict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


def _stable_payload_sha256(payload: object) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _normalize_price_adjustment_semantics(cfg: object) -> str:
    if isinstance(cfg, Mapping):
        raw_value = cfg.get("price_adjustment_semantics")
    else:
        raw_value = getattr(cfg, "price_adjustment_semantics", None)
    return str(raw_value or "").strip() or _RAW_PRICE_ADJUSTMENT_SEMANTICS


def _resolve_price_input_daily_dirs() -> tuple[Path, Path]:
    raw_root = PathManager().get_data_dir("raw")
    return (
        raw_root / "stock" / "stock_daily" / "daily",
        raw_root / "stock" / "adj_factor" / "daily",
    )


def _price_input_file_metadata(
    *,
    daily_dir: Path,
    filename_suffix: str,
    start_yyyymmdd: str,
    end_yyyymmdd: str,
) -> JsonRows:
    start = str(start_yyyymmdd or "").replace("-", "")[:8]
    end = str(end_yyyymmdd or "").replace("-", "")[:8]
    if not daily_dir.exists():
        return []
    rows: JsonRows = []
    for path in sorted(daily_dir.glob(f"*{filename_suffix}"), key=lambda item: item.name):
        trade_date = path.name[:8]
        if len(trade_date) != 8 or not trade_date.isdigit():
            continue
        if start and trade_date < start:
            continue
        if end and trade_date > end:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        rows.append(
            {
                "filename": path.name,
                "size": int(stat.st_size),
                "mtime_ns": int(stat.st_mtime_ns),
            }
        )
    return rows


def _price_input_source_identity(files: JsonRows) -> JsonDict:
    return {
        "file_count": int(len(files)),
        "metadata_sha256": _stable_payload_sha256(files),
        "files": files,
    }


def build_price_input_identity(cfg: object) -> JsonDict:
    semantics = _normalize_price_adjustment_semantics(cfg)
    if isinstance(cfg, Mapping):
        start_yyyymmdd = str(cfg.get("start_yyyymmdd") or "")
        end_yyyymmdd = str(cfg.get("end_yyyymmdd") or "")
    else:
        start_yyyymmdd = str(getattr(cfg, "start_yyyymmdd", "") or "")
        end_yyyymmdd = str(getattr(cfg, "end_yyyymmdd", "") or "")
    stock_daily_dir, adj_factor_dir = _resolve_price_input_daily_dirs()
    included_sources = ["stock_daily"]
    identity: JsonDict = {
        "schema_version": _PRICE_INPUT_IDENTITY_SCHEMA_VERSION,
        "range_start_yyyymmdd": start_yyyymmdd,
        "range_end_yyyymmdd": end_yyyymmdd,
        "included_sources": included_sources,
        "stock_daily": _price_input_source_identity(
            _price_input_file_metadata(
                daily_dir=stock_daily_dir,
                filename_suffix="_stock_daily.csv",
                start_yyyymmdd=start_yyyymmdd,
                end_yyyymmdd=end_yyyymmdd,
            )
        ),
    }
    if semantics != _RAW_PRICE_ADJUSTMENT_SEMANTICS:
        included_sources.append("adj_factor")
        identity["adj_factor"] = _price_input_source_identity(
            _price_input_file_metadata(
                daily_dir=adj_factor_dir,
                filename_suffix="_adj_factor.csv",
                start_yyyymmdd=start_yyyymmdd,
                end_yyyymmdd=end_yyyymmdd,
            )
        )
    return identity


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


def _safe_read_json_dict(path: Path | None) -> JsonDict | None:
    candidate = Path(path) if path is not None else None
    if candidate is None or not candidate.exists():
        return None
    try:
        payload = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None
    return _as_dict(payload) if isinstance(payload, dict) else None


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
    feature_scope_tracking: JsonDict,
    normalized_label_spec_overrides_by_trader: dict[str, JsonDict],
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
    scope_ids = _as_dict(feature_scope_tracking.get("feature_scope_by_trader"))
    scope_signatures = _as_dict(feature_scope_tracking.get("feature_scope_signature_by_trader"))
    for trader_type in normalized_traders:
        scope_id = str(scope_ids.get(trader_type) or "").strip()
        scope_signature = str(scope_signatures.get(trader_type) or "").strip()
        changed_scope = (
            scope_id not in {"", str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)}
            or scope_signature not in {"", str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)}
        )
        changed_label = bool(_as_dict(normalized_label_spec_overrides_by_trader.get(trader_type)))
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
) -> JsonDict | None:
    run_id = str(paired_control_run_id or "").strip()
    if not run_id:
        return None
    manifest_dir = Path(runtime_dir) / "stock_selection_lgbm_ranker"
    if not manifest_dir.exists():
        return None
    candidates: list[tuple[float, Path, JsonDict, JsonDict, Path]] = []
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
            raw_path=str(
                manifest.get("stock_selection_quality_frozen_snapshot_path")
                or manifest.get("stock_selection_quality_history_path")
                or manifest.get("stock_selection_quality_snapshot_path")
                or ""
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


def _quality_snapshot_payload_dict(snapshot: object) -> JsonDict:
    to_dict = getattr(snapshot, "to_dict", None)
    if callable(to_dict):
        payload = to_dict()
        return dict(payload) if isinstance(payload, dict) else {}
    return dict(snapshot) if isinstance(snapshot, dict) else {}


def _merge_quality_snapshot_metadata(
    *,
    baseline_payload: JsonDict,
    fresh_payload: JsonDict,
) -> JsonDict:
    metadata = _as_dict(baseline_payload.get("metadata"))
    metadata.update(_as_dict(fresh_payload.get("metadata")))
    return metadata


def _merge_quality_snapshot_by_trader(
    *,
    baseline_quality_payload: JsonDict | None,
    fresh_quality_snapshot: object,
    trader_types: list[str],
    job_id: str,
    as_of_date: str,
    feature_set_version: str,
    label_family_version: str,
    training_profile_id: str,
) -> JsonDict:
    baseline_payload = dict(baseline_quality_payload or {})
    fresh_payload = _quality_snapshot_payload_dict(fresh_quality_snapshot)
    merged_by_trader = _as_dict(baseline_payload.get("by_trader"))
    merged_by_trader.update(_as_dict(fresh_payload.get("by_trader")))
    ordered_by_trader = {
        str(trader_type): _as_dict(merged_by_trader.get(str(trader_type)))
        for trader_type in list(trader_types or [])
        if _as_dict(merged_by_trader.get(str(trader_type)))
    }
    metadata = _merge_quality_snapshot_metadata(
        baseline_payload=baseline_payload,
        fresh_payload=fresh_payload,
    )
    return {
        "schema_version": str(fresh_payload.get("schema_version") or baseline_payload.get("schema_version") or ""),
        "quality_run_id": str(job_id),
        "generated_at": str(utc_now().replace(microsecond=0).isoformat().replace("+00:00", "Z")),
        "as_of_date": str(as_of_date),
        "window_start": str(fresh_payload.get("window_start") or baseline_payload.get("window_start") or ""),
        "window_end": str(fresh_payload.get("window_end") or baseline_payload.get("window_end") or ""),
        "design_version": str(fresh_payload.get("design_version") or baseline_payload.get("design_version") or ""),
        "feature_set_version": str(feature_set_version or fresh_payload.get("feature_set_version") or baseline_payload.get("feature_set_version") or ""),
        "label_family_version": str(label_family_version or fresh_payload.get("label_family_version") or baseline_payload.get("label_family_version") or ""),
        "training_profile_id": str(training_profile_id or fresh_payload.get("training_profile_id") or baseline_payload.get("training_profile_id") or ""),
        "canonical_horizons_days": _as_list(
            fresh_payload.get("canonical_horizons_days") or baseline_payload.get("canonical_horizons_days")
        ),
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


def _shared_dataset_config_payload(cfg: object) -> JsonDict:
    if not is_dataclass(cfg) or isinstance(cfg, type):
        cfg_payload: JsonDict = {}
    else:
        cfg_payload = {str(field.name): getattr(cfg, field.name) for field in fields(cfg)}
    cfg_payload["feature_cols"] = _as_list(cfg_payload.get("feature_cols"))
    cfg_payload["price_adjustment_semantics"] = _normalize_price_adjustment_semantics(cfg)
    return cfg_payload


def _serialize_shared_dataset_request_signature(req: _SharedDatasetRequestLike) -> JsonDict:
    cfg_payload = _shared_dataset_config_payload(req.cfg)
    exact_range_fields = (
        "train_date_start",
        "train_date_end",
        "val_date_start",
        "val_date_end",
        "test_date_start",
        "test_date_end",
    )
    if all(str(cfg_payload.get(field) or "").strip() for field in exact_range_fields):
        # OOS fixes these dates for both recipes. The nominal rolling-window
        # knobs no longer affect the rows or label boundaries in this mode.
        for field in (
            "train_month_start",
            "train_month_end",
            "val_month_start",
            "val_month_end",
            "test_month_start",
            "test_month_end",
            "train_window_months",
            "val_window_months",
            "test_window_months",
        ):
            cfg_payload.pop(field, None)
    return {
        "trader_type": str(req.trader_type),
        "cfg": cfg_payload,
        "include_splits": list(req.include_splits or ()),
        "target_encoding": str(
            getattr(req.cfg, "target_encoding", "per_group_quantile_0_4")
            or "per_group_quantile_0_4"
        ),
    }


def _build_shared_dataset_cache_group_payload(
    requests: Sequence[_SharedDatasetRequestLike],
    *,
    market_env_model_version_id: str = "",
) -> tuple[str, JsonDict, dict[str, str]]:
    first_cfg = requests[0].cfg
    price_adjustment_semantics = _normalize_price_adjustment_semantics(first_cfg)
    key_payload: JsonDict = {
        "feature_set_version": str(getattr(first_cfg, "feature_set_version", "") or ""),
        "feature_cols": _as_list(getattr(first_cfg, "feature_cols", [])),
        "price_adjustment_semantics": price_adjustment_semantics,
        "price_input_identity": build_price_input_identity(first_cfg),
        "start_yyyymmdd": str(getattr(first_cfg, "start_yyyymmdd", "") or ""),
        "end_yyyymmdd": str(getattr(first_cfg, "end_yyyymmdd", "") or ""),
        "feature_warmup_trading_days": _int_or_zero(
            getattr(first_cfg, "feature_warmup_trading_days", 0)
        ),
        "market_env_model_version_id": str(market_env_model_version_id or "").strip(),
        # Calendar alignment is part of label semantics. Never reuse older
        # cache entries whose per-symbol windows could cross missing days.
        "cache_schema_version": _SHARED_DATASET_CACHE_SCHEMA_VERSION,
        "raw_posterior_horizons": [5, 10, 12, 20, 60],
    }
    exact_ranges = {
        split: {
            "start": str(getattr(first_cfg, f"{split}_date_start", "") or ""),
            "end": str(getattr(first_cfg, f"{split}_date_end", "") or ""),
        }
        for split in ("train", "val", "test")
    }
    if all(bounds["start"] and bounds["end"] for bounds in exact_ranges.values()):
        # OOS fixes these dates for both recipes. Their nominal 6/1/1 or 18/4/4
        # window knobs no longer alter the rows read, so retaining them here
        # would force a duplicate scan of an identical dataset.
        key_payload["split_protocol"] = "exact_date_ranges_v1"
        key_payload["exact_date_ranges"] = exact_ranges
    else:
        key_payload.update(
            {
                "split_protocol": "month_window_v1",
                "train_month_start": _int_or_zero(getattr(first_cfg, "train_month_start", 0)),
                "train_month_end": _int_or_zero(getattr(first_cfg, "train_month_end", 0)),
                "val_month_start": _int_or_zero(getattr(first_cfg, "val_month_start", 0)),
                "val_month_end": _int_or_zero(getattr(first_cfg, "val_month_end", 0)),
                "test_month_start": _int_or_zero(getattr(first_cfg, "test_month_start", 0)),
                "test_month_end": _int_or_zero(getattr(first_cfg, "test_month_end", 0)),
            }
        )
    request_signatures = {
        str(req.trader_type): _stable_payload_hash(_serialize_shared_dataset_request_signature(req))
        for req in requests
    }
    return _stable_payload_hash(key_payload), key_payload, request_signatures


def _label_distribution_from_values(values_by_split: dict[str, list[float]]) -> JsonDict:
    out: JsonDict = {}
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


def _price_input_identity_exact_slice_compatible(
    *,
    cached_identity: JsonDict,
    requested_identity: JsonDict,
) -> bool:
    if cached_identity == requested_identity:
        return True
    if (
        str(cached_identity.get("schema_version") or "")
        != str(requested_identity.get("schema_version") or "")
        or _as_list(cached_identity.get("included_sources"))
        != _as_list(requested_identity.get("included_sources"))
    ):
        return False
    cached_start = str(cached_identity.get("range_start_yyyymmdd") or "")
    cached_end = str(cached_identity.get("range_end_yyyymmdd") or "")
    requested_start = str(requested_identity.get("range_start_yyyymmdd") or "")
    requested_end = str(requested_identity.get("range_end_yyyymmdd") or "")
    if (
        not cached_start
        or not cached_end
        or not requested_start
        or not requested_end
        or cached_start > requested_start
        or requested_end > cached_end
    ):
        return False
    for source_name in [str(item) for item in _as_list(requested_identity.get("included_sources"))]:
        cached_source = _as_dict(cached_identity.get(source_name))
        requested_source = _as_dict(requested_identity.get(source_name))
        cached_files = _as_list(cached_source.get("files"))
        requested_files = _as_list(requested_source.get("files"))
        cached_files_in_range = [
            item
            for item in cached_files
            if isinstance(item, dict)
            and requested_start <= str(item.get("filename") or "")[:8] <= requested_end
        ]
        if (
            _int_or_zero(requested_source.get("file_count")) != len(requested_files)
            or sorted(cached_files_in_range, key=lambda item: str(_as_dict(item).get("filename") or ""))
            != sorted(requested_files, key=lambda item: str(_as_dict(item).get("filename") or ""))
        ):
            return False
    return True


def _try_reencode_cached_multi_horizon_dataset_parts(
    *,
    request: _SharedDatasetRequestLike,
    cached_parts: JsonDict,
    cached_stats: JsonDict,
    output_feature_cols: list[str] | tuple[str, ...] | None = None,
) -> tuple[JsonDict, JsonDict] | None:
    cfg = getattr(request, "cfg", None)
    label_family = str(getattr(cfg, "label_family", "") or "").strip()
    if not label_family or not is_multi_horizon_ranker_label_family(label_family):
        return None
    cached_feature_cols = [str(col) for col in _as_list(cached_parts.get("feature_cols")) if str(col).strip()]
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
    parts_x = _as_dict(cached_parts.get("parts_X"))
    group_symbols = _as_dict(cached_parts.get("group_symbols"))
    group_as_of_dates = _as_dict(cached_parts.get("group_as_of_dates"))
    future_return_parts = _as_dict(cached_parts.get("future_return_parts"))
    future_max_drawdown_parts = _as_dict(cached_parts.get("future_max_drawdown_parts"))
    if not parts_x or not group_symbols or not future_return_parts or not future_max_drawdown_parts:
        return None
    industry_by_symbol = {str(k): str(v) for k, v in _as_dict(cached_stats.get("industry_by_symbol")).items()}
    # With no industry facts, the original label builder also leaves every
    # label unchanged. Replaying that no-op is equivalent and needs no rescan.
    parts_x_out: dict[str, list[np.ndarray]] = {"train": [], "val": [], "test": []}
    parts_y_out: dict[str, list[np.ndarray]] = {"train": [], "val": [], "test": []}
    group_symbols_out: dict[str, list[list[str]]] = {"train": [], "val": [], "test": []}
    group_sizes_out: dict[str, list[int]] = {"train": [], "val": [], "test": []}
    group_as_of_dates_out: dict[str, list[str]] = {"train": [], "val": [], "test": []}
    future_return_out: dict[str, dict[str, list[np.ndarray]]] = {
        split: {str(horizon): [] for horizon in _as_dict(future_return_parts.get(split)).keys()}
        for split in ("train", "val", "test")
    }
    future_max_drawdown_out: dict[str, dict[str, list[np.ndarray]]] = {
        split: {str(horizon): [] for horizon in _as_dict(future_max_drawdown_parts.get(split)).keys()}
        for split in ("train", "val", "test")
    }
    new_parts: JsonDict = {
        "feature_cols": list(requested_feature_cols),
        "parts_X": parts_x_out,
        "parts_y": parts_y_out,
        "group_symbols": group_symbols_out,
        "group_sizes": group_sizes_out,
        "group_as_of_dates": group_as_of_dates_out,
        "future_return_parts": future_return_out,
        "future_max_drawdown_parts": future_max_drawdown_out,
    }
    new_config = _as_dict(cached_stats.get("config"))
    splits_out: dict[str, int] = {"train": 0, "val": 0, "test": 0}
    dropped_rows_out: dict[str, int] = {"missing_label": 0}
    dropped_groups_out: dict[str, int] = {"too_small": 0}
    new_stats: JsonDict = {
        "cache_reencoded_from_feature_parts": True,
        "feature_cols": list(requested_feature_cols),
        "config": new_config,
        "splits": splits_out,
        "dropped_rows": dropped_rows_out,
        "dropped_groups": dropped_groups_out,
        "industry_by_symbol": dict(industry_by_symbol),
        "label_distribution_by_split": {},
    }
    new_config["feature_set_version"] = str(getattr(cfg, "feature_set_version", "") or "")
    new_config["label_family"] = str(getattr(cfg, "label_family", "") or "")
    new_config["label_version"] = str(getattr(cfg, "label_version", "") or "")
    new_config["industry_neutral_label"] = bool(getattr(cfg, "industry_neutral_label", False))
    new_config["target_encoding"] = str(
        getattr(cfg, "target_encoding", "per_group_quantile_0_4")
        or "per_group_quantile_0_4"
    )
    label_values_by_split: dict[str, list[float]] = {"train": [], "val": [], "test": []}
    for split in ("train", "val", "test"):
        split_groups = _as_list(parts_x.get(split))
        split_symbols = _as_list(group_symbols.get(split))
        split_dates = _as_list(group_as_of_dates.get(split))
        split_future = _as_dict(future_return_parts.get(split))
        split_dd = _as_dict(future_max_drawdown_parts.get(split))
        for group_index, group_x in enumerate(split_groups):
            try:
                x_group = np.asarray(group_x, dtype=float)
            except (TypeError, ValueError, OverflowError):
                continue
            if x_group.ndim != 2 or group_index >= len(split_symbols) or group_index >= len(split_dates):
                continue
            symbols = [str(item) for item in _as_list(split_symbols[group_index])]
            if len(symbols) != int(x_group.shape[0]):
                continue
            kept_indices: list[int] = []
            raw_labels: list[float] = []
            for row_index, _symbol in enumerate(symbols):
                future_returns_by_horizon: dict[str | int, float] = {}
                for horizon_key, horizon_groups in dict(split_future or {}).items():
                    horizon_list = _as_list(horizon_groups)
                    if group_index >= len(horizon_list):
                        continue
                    try:
                        future_returns_by_horizon[str(horizon_key)] = float(np.asarray(horizon_list[group_index], dtype=float)[row_index])
                    except (IndexError, TypeError, ValueError, OverflowError):
                        future_returns_by_horizon[str(horizon_key)] = float("nan")
                future_max_drawdowns_by_horizon: dict[str | int, float] = {}
                for horizon_key, horizon_groups in dict(split_dd or {}).items():
                    horizon_list = _as_list(horizon_groups)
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
                    dropped_rows_out["missing_label"] += 1
                    continue
                raw_labels.append(float(label_value))
                kept_indices.append(int(row_index))
            if len(kept_indices) < 2:
                dropped_groups_out["too_small"] += 1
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
                dropped_groups_out["too_small"] += 1
                continue
            x2 = x_group[kept_indices, :][:, feature_indices]
            parts_x_out[split].append(x2)
            parts_y_out[split].append(np.asarray([int(item) for item in y_int], dtype=int))
            group_symbols_out[split].append(list(kept_symbols))
            group_sizes_out[split].append(int(x2.shape[0]))
            group_as_of_dates_out[split].append(str(split_dates[group_index]))
            for horizon_key, horizon_groups in dict(split_future or {}).items():
                horizon_list = _as_list(horizon_groups)
                if group_index < len(horizon_list):
                    future_return_out[split].setdefault(str(horizon_key), []).append(
                        np.asarray(horizon_list[group_index], dtype=float)[kept_indices]
                    )
            for horizon_key, horizon_groups in dict(split_dd or {}).items():
                horizon_list = _as_list(horizon_groups)
                if group_index < len(horizon_list):
                    future_max_drawdown_out[split].setdefault(str(horizon_key), []).append(
                        np.asarray(horizon_list[group_index], dtype=float)[kept_indices]
                    )
            label_values_by_split[split].extend(float(item) for item in label_values)
            splits_out[split] += 1
    if not any(parts_x_out[split] for split in ("train", "val", "test")):
        return None
    new_stats["label_distribution_by_split"] = _label_distribution_from_values(label_values_by_split)
    return new_parts, new_stats


def _try_reencode_cached_raw_label_dataset_parts(
    *,
    request: _SharedDatasetRequestLike,
    cached_parts: JsonDict,
    cached_stats: JsonDict,
    output_feature_cols: list[str] | tuple[str, ...] | None = None,
) -> tuple[JsonDict, JsonDict] | None:
    """Re-encode cached scalar labels from persisted pre-neutral raw facts."""
    cfg = getattr(request, "cfg", None)
    label_family = str(getattr(cfg, "label_family", "raw_return_v1") or "raw_return_v1").strip()
    if not label_family or is_multi_horizon_ranker_label_family(label_family):
        return None
    cached_feature_cols = [str(col) for col in _as_list(cached_parts.get("feature_cols")) if str(col).strip()]
    requested_feature_cols = [
        str(col)
        for col in list(output_feature_cols if output_feature_cols is not None else getattr(cfg, "feature_cols", []) or [])
        if str(col).strip()
    ] or list(cached_feature_cols)
    feature_index = {str(col): int(idx) for idx, col in enumerate(cached_feature_cols)}
    if not cached_feature_cols or any(col not in feature_index for col in requested_feature_cols):
        return None
    parts_x = _as_dict(cached_parts.get("parts_X"))
    raw_labels = _as_dict(cached_parts.get("raw_label_parts"))
    group_symbols = _as_dict(cached_parts.get("group_symbols"))
    group_dates = _as_dict(cached_parts.get("group_as_of_dates"))
    if not parts_x or not raw_labels or not group_symbols or not group_dates:
        return None
    industry_by_symbol = {str(k): str(v) for k, v in _as_dict(cached_stats.get("industry_by_symbol")).items()}
    parts_out: JsonDict = {
        "feature_cols": list(requested_feature_cols),
        "parts_X": {split: [] for split in ("train", "val", "test")},
        "parts_y": {split: [] for split in ("train", "val", "test")},
        "raw_label_parts": {split: [] for split in ("train", "val", "test")},
        "group_symbols": {split: [] for split in ("train", "val", "test")},
        "group_sizes": {split: [] for split in ("train", "val", "test")},
        "group_as_of_dates": {split: [] for split in ("train", "val", "test")},
    }
    for key in ("future_return_parts", "future_max_drawdown_parts"):
        source_nested = _as_dict(cached_parts.get(key))
        parts_out[key] = {
            split: {
                str(horizon): [] for horizon in _as_dict(source_nested.get(split)).keys()
            }
            for split in ("train", "val", "test")
        }
    stats_out = dict(cached_stats)
    config_out = dict(_as_dict(cached_stats.get("config")))
    config_out.update(
        {
            "feature_cols": list(requested_feature_cols),
            "feature_set_version": str(getattr(cfg, "feature_set_version", "") or ""),
            "label_family": label_family,
            "label_version": str(getattr(cfg, "label_version", "") or ""),
            "industry_neutral_label": bool(getattr(cfg, "industry_neutral_label", False)),
            "target_encoding": str(getattr(cfg, "target_encoding", "per_group_quantile_0_4") or "per_group_quantile_0_4"),
        }
    )
    stats_out.update(
        {
            "cache_reencoded_from_feature_parts": True,
            "cache_reencoded_from_raw_label_parts": True,
            "feature_cols": list(requested_feature_cols),
            "config": config_out,
        }
    )
    feature_indices = [int(feature_index[col]) for col in requested_feature_cols]
    label_values_by_split: dict[str, list[float]] = {"train": [], "val": [], "test": []}
    parts_x_out = cast(dict[str, list[object]], parts_out["parts_X"])
    parts_y_out = cast(dict[str, list[object]], parts_out["parts_y"])
    raw_label_parts_out = cast(dict[str, list[object]], parts_out["raw_label_parts"])
    group_symbols_out = cast(dict[str, list[object]], parts_out["group_symbols"])
    group_sizes_out = cast(dict[str, list[object]], parts_out["group_sizes"])
    group_dates_out = cast(dict[str, list[object]], parts_out["group_as_of_dates"])
    for split in ("train", "val", "test"):
        x_groups = _as_list(parts_x.get(split))
        label_groups = _as_list(raw_labels.get(split))
        symbol_groups = _as_list(group_symbols.get(split))
        date_groups = _as_list(group_dates.get(split))
        if not (len(x_groups) == len(label_groups) == len(symbol_groups) == len(date_groups)):
            return None
        for index, (x_value, labels_value, symbols_value, date_value) in enumerate(
            zip(x_groups, label_groups, symbol_groups, date_groups, strict=True)
        ):
            try:
                x_group = np.asarray(x_value, dtype=float)
                labels = np.asarray(labels_value, dtype=float)
            except (TypeError, ValueError, OverflowError):
                return None
            symbols = [str(value) for value in _as_list(symbols_value)]
            if x_group.ndim != 2 or labels.shape != (x_group.shape[0],) or len(symbols) != x_group.shape[0]:
                return None
            label_values = [float(value) for value in labels.tolist()]
            if bool(getattr(cfg, "industry_neutral_label", False)):
                try:
                    neutral = neutralize_labels_by_industry(
                        labels={symbol: value for symbol, value in zip(symbols, label_values, strict=True)},
                        industry_map=industry_by_symbol,
                    )
                    if neutral:
                        label_values = [float(neutral.get(symbol, value)) for symbol, value in zip(symbols, label_values, strict=True)]
                except (TypeError, ValueError, OverflowError):
                    pass
            y_int = request.encode_relevance(label_values)
            if len(y_int) != len(symbols):
                return None
            parts_x_out[split].append(x_group[:, feature_indices])
            parts_y_out[split].append(
                np.asarray([int(value) for value in y_int], dtype=int)
            )
            raw_label_parts_out[split].append(labels)
            group_symbols_out[split].append(symbols)
            group_sizes_out[split].append(int(x_group.shape[0]))
            group_dates_out[split].append(str(date_value))
            label_values_by_split[split].extend(label_values)
            for key in ("future_return_parts", "future_max_drawdown_parts"):
                source_nested = _as_dict(cached_parts.get(key))
                for horizon, groups in _as_dict(source_nested.get(split)).items():
                    values = _as_list(groups)
                    if index >= len(values):
                        return None
                    nested_parts = cast(dict[str, object], parts_out[key])
                    nested_split = _as_dict(nested_parts.get(split))
                    nested_parts[split] = nested_split
                    cast(list[object], nested_split[str(horizon)]).append(
                        np.asarray(values[index], dtype=float)
                    )
    stats_out["label_distribution_by_split"] = _label_distribution_from_values(label_values_by_split)
    return parts_out, stats_out


def _try_slice_cached_exact_split_fact_parts(
    *,
    cached_key_payload: JsonDict,
    requested_key_payload: JsonDict,
    cached_parts_by_trader: JsonDict,
    cached_stats_by_trader: JsonDict,
    requests: Sequence[_SharedDatasetRequestLike],
) -> tuple[dict[str, object], dict[str, object]] | None:
    """Reuse a broader exact-OOS fact scan without carrying its fold labels forward."""
    cached_payload = dict(cached_key_payload)
    requested_payload = dict(requested_key_payload)
    if not _price_input_identity_exact_slice_compatible(
        cached_identity=_as_dict(cached_payload.get("price_input_identity")),
        requested_identity=_as_dict(requested_payload.get("price_input_identity")),
    ):
        return None
    source_ranges = _as_dict(cached_payload.pop("exact_date_ranges", None))
    target_ranges = _as_dict(requested_payload.pop("exact_date_ranges", None))
    cached_feature_cols = [str(col) for col in _as_list(cached_payload.pop("feature_cols", None)) if str(col).strip()]
    requested_feature_cols = [
        str(col) for col in _as_list(requested_payload.pop("feature_cols", None)) if str(col).strip()
    ]
    cached_payload.pop("feature_set_version", None)
    requested_payload.pop("feature_set_version", None)
    # Exact split containment below is the authoritative time-boundary check.
    # A prequential fact seed may start earlier and end later than a fold, so
    # retaining either derived scan bound would force a duplicate all-market
    # scan despite compatible immutable facts.
    cached_payload.pop("start_yyyymmdd", None)
    requested_payload.pop("start_yyyymmdd", None)
    cached_payload.pop("end_yyyymmdd", None)
    requested_payload.pop("end_yyyymmdd", None)
    cached_payload.pop("price_input_identity", None)
    requested_payload.pop("price_input_identity", None)
    cached_payload.pop("target_encoding", None)
    requested_payload.pop("target_encoding", None)
    if (
        not source_ranges
        or not target_ranges
        or cached_payload != requested_payload
        or not requested_feature_cols
        or not set(requested_feature_cols).issubset(set(cached_feature_cols))
    ):
        return None
    for split in ("train", "val", "test"):
        source = _as_dict(source_ranges.get(split))
        target = _as_dict(target_ranges.get(split))
        source_start = str(source.get("start") or "")
        source_end = str(source.get("end") or "")
        target_start = str(target.get("start") or "")
        target_end = str(target.get("end") or "")
        if not source_start or not source_end or not target_start or not target_end:
            return None
        if source_start > target_start or target_end > source_end:
            return None
    try:
        from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
            SharedTraderDatasetRequest,
            slice_shared_ranker_dataset_parts_to_exact_request,
        )
    except (ImportError, AttributeError):
        return None
    resolved_parts: dict[str, object] = {}
    resolved_stats: dict[str, object] = {}
    for raw_request in requests:
        if not isinstance(raw_request, SharedTraderDatasetRequest):
            return None
        trader_type = str(raw_request.trader_type)
        source_parts = _as_dict(cached_parts_by_trader.get(trader_type))
        source_stats = _as_dict(cached_stats_by_trader.get(trader_type))
        if not source_parts or not source_stats:
            return None
        source_config = _as_dict(source_stats.get("config"))
        source_label_family = str(source_config.get("label_family") or "").strip()
        target_label_family = str(getattr(raw_request.cfg, "label_family", "") or "").strip()
        source_target_encoding = str(source_config.get("target_encoding") or "per_group_quantile_0_4")
        target_target_encoding = str(
            getattr(raw_request.cfg, "target_encoding", "per_group_quantile_0_4")
            or "per_group_quantile_0_4"
        )
        label_reencode_required = source_label_family != target_label_family
        target_encoding_reencode_required = source_target_encoding != target_target_encoding
        source_feature_cols = [str(col) for col in _as_list(source_parts.get("feature_cols")) if str(col).strip()]
        requested_feature_cols = [
            str(col) for col in _as_list(getattr(raw_request.cfg, "feature_cols", [])) if str(col).strip()
        ]
        feature_projection_required = source_feature_cols != requested_feature_cols
        source_cfg_updates = {
            key: source_config[key]
            for key in (
                "label_version",
                "label_family",
                "entry_delay_days",
                "horizon_days",
                "commission",
                "slippage",
                "risk_adjusted_label",
                "risk_adjusted_epsilon",
                "industry_neutral_label",
                "tail_risk_threshold",
                "allow_experimental_multi_horizon_label",
            )
            if key in source_config
        }
        if feature_projection_required:
            source_cfg_updates["feature_cols"] = tuple(source_feature_cols)
            source_cfg_updates["feature_set_version"] = str(source_config.get("feature_set_version") or "")
        slice_request = raw_request
        if label_reencode_required or feature_projection_required:
            if not (
                not label_reencode_required
                or (
                    is_multi_horizon_ranker_label_family(source_label_family)
                    and is_multi_horizon_ranker_label_family(target_label_family)
                )
            ):
                return None
            if not source_cfg_updates:
                return None
            slice_request = SharedTraderDatasetRequest(
                trader_type=str(raw_request.trader_type),
                cfg=replace(
                    raw_request.cfg,
                    **cast(_SSOTRankerDatasetConfigUpdates, source_cfg_updates),
                ),
                encode_relevance=raw_request.encode_relevance,
                include_splits=raw_request.include_splits,
            )
        sliced = slice_shared_ranker_dataset_parts_to_exact_request(
            source_parts=source_parts,
            source_stats=source_stats,
            request=slice_request,
        )
        if sliced is None:
            return None
        parts, stats = sliced
        if label_reencode_required:
            reencoded = _try_reencode_cached_multi_horizon_dataset_parts(
                request=raw_request,
                cached_parts=parts,
                cached_stats=stats,
            )
            if reencoded is None:
                reencoded = _try_reencode_cached_raw_label_dataset_parts(
                    request=raw_request,
                    cached_parts=parts,
                    cached_stats=stats,
                )
            if reencoded is None:
                return None
            parts, stats = reencoded
            stats["cache_exact_split_fact_slice"] = True
            stats["cache_exact_split_label_reencoded"] = True
        elif target_encoding_reencode_required:
            stats["cache_exact_split_fact_slice"] = True
            stats["cache_exact_split_label_reencoded"] = True
        elif feature_projection_required:
            projected = _try_project_cached_features_with_existing_labels(
                request=raw_request,
                cached_parts=parts,
                cached_stats=stats,
            )
            if projected is None:
                return None
            parts, stats = projected
            stats["cache_exact_split_feature_projected"] = True
        resolved_parts[trader_type] = parts
        resolved_stats[trader_type] = stats
    return resolved_parts, resolved_stats


def _try_project_cached_features_with_existing_labels(
    *,
    request: _SharedDatasetRequestLike,
    cached_parts: JsonDict,
    cached_stats: JsonDict,
    output_feature_cols: list[str] | tuple[str, ...] | None = None,
) -> tuple[JsonDict, JsonDict] | None:
    """Project a feature-only delta when the cached labels are provably unchanged."""
    cfg = getattr(request, "cfg", None)
    if str(
        getattr(cfg, "target_encoding", "per_group_quantile_0_4")
        or "per_group_quantile_0_4"
    ) != "per_group_quantile_0_4":
        return None

    cached_config = _as_dict(cached_stats.get("config"))
    if (
        "price_adjustment_semantics" in cached_config
        or hasattr(cfg, "price_adjustment_semantics")
    ) and _normalize_price_adjustment_semantics(cached_config) != _normalize_price_adjustment_semantics(cfg):
        return None
    label_semantic_fields = (
        "label_version",
        "label_family",
        "entry_delay_days",
        "horizon_days",
        "risk_adjusted_label",
        "risk_adjusted_epsilon",
        "industry_neutral_label",
        "tail_risk_threshold",
        "allow_experimental_multi_horizon_label",
        "embargo_trading_days",
    )
    if any(cached_config.get(field) != getattr(cfg, field, None) for field in label_semantic_fields):
        return None

    cached_feature_cols = [str(col) for col in _as_list(cached_parts.get("feature_cols")) if str(col).strip()]
    requested_feature_cols = [
        str(col)
        for col in list(output_feature_cols if output_feature_cols is not None else getattr(cfg, "feature_cols", []) or [])
        if str(col).strip()
    ]
    feature_index = {str(col): int(index) for index, col in enumerate(cached_feature_cols)}
    if not requested_feature_cols or any(col not in feature_index for col in requested_feature_cols):
        return None

    projected_x: JsonDict = {}
    feature_indices = [feature_index[col] for col in requested_feature_cols]
    for split, groups in _as_dict(cached_parts.get("parts_X")).items():
        projected_groups: list[np.ndarray] = []
        for group in _as_list(groups):
            try:
                matrix = np.asarray(group)
            except (TypeError, ValueError, OverflowError):
                return None
            if matrix.ndim != 2:
                return None
            projected_groups.append(np.asarray(matrix[:, feature_indices]).copy())
        projected_x[str(split)] = projected_groups

    projected_parts = dict(cached_parts)
    projected_parts["feature_cols"] = list(requested_feature_cols)
    projected_parts["parts_X"] = projected_x
    projected_stats = dict(cached_stats)
    projected_config = dict(cached_config)
    projected_config["feature_cols"] = list(requested_feature_cols)
    projected_config["feature_set_version"] = str(getattr(cfg, "feature_set_version", "") or "")
    projected_stats["feature_cols"] = list(requested_feature_cols)
    projected_stats["config"] = projected_config
    projected_stats["cache_projected_features_with_existing_labels"] = True
    return projected_parts, projected_stats


def _shared_dataset_cache_payload_compatible_except_features(
    *,
    cached_key_payload: JsonDict,
    requested_key_payload: JsonDict,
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


def _extract_shared_dataset_phase_call_count(*, stats: JsonDict | None, phase_name: str) -> int:
    payload = dict(stats or {})
    profile_value = payload.get("shared_dataset_build_profile")
    profile = _as_dict(profile_value)
    rows = _as_list(profile.get("phase_rows"))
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


def _resolve_processed_snapshot_days_for_integrity(stats: JsonDict) -> int:
    processed_snapshot_days = _int_or_zero(stats.get("snapshot_read_success_days"))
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
    stats: JsonDict,
) -> JsonDict | None:
    expected_snapshot_days = _int_or_zero(stats.get("snapshot_days"))
    lookahead_days = _int_or_zero(stats.get("lookahead_trading_days"))
    processed_snapshot_days = _resolve_processed_snapshot_days_for_integrity(stats)
    snapshot_read_failed_days = _int_or_zero(stats.get("snapshot_read_failed_days"))
    snapshot_read_failure_samples = [
        dict(item)
        for item in _as_list(stats.get("snapshot_read_failure_samples"))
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
    stats_by_trader: JsonDict | None,
    trader_types: list[str],
) -> JsonDict | None:
    requested = [str(item or "").strip() for item in list(trader_types or []) if str(item or "").strip()]
    if not requested:
        return None
    invalid_rows: JsonRows = []
    for trader_type in requested:
        stats = _as_dict((stats_by_trader or {}).get(trader_type))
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
    has_snapshot_read_failure = any(_int_or_zero(item.get("snapshot_read_failed_days")) > 0 for item in invalid_rows)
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
    payload: JsonDict,
    cache_key: str,
    cache_path: Path,
    key_payload: JsonDict,
    request_signatures: dict[str, str],
    requests: Sequence[_SharedDatasetRequestLike],
    allow_feature_projection: bool = False,
) -> tuple[dict[str, object], dict[str, object], JsonDict] | None:
    cached_key_payload = _as_dict(payload.get("cache_group_key_payload"))
    exact_key_match = cached_key_payload == dict(key_payload)
    first_cfg = requests[0].cfg
    requested_feature_cols = [str(col) for col in _as_list(getattr(first_cfg, "feature_cols", [])) if str(col).strip()]
    cached_feature_cols = [str(col) for col in _as_list(cached_key_payload.get("feature_cols")) if str(col).strip()]
    projected_feature_view = False
    if not exact_key_match:
        if not allow_feature_projection:
            return None
    cached_request_signatures = _as_dict(payload.get("request_signatures_by_trader"))
    cached_parts_by_trader = _as_dict(payload.get("parts_by_trader"))
    cached_stats_by_trader = _as_dict(payload.get("stats_by_trader"))
    requested_traders = [str(req.trader_type) for req in requests]
    if not exact_key_match:
        sliced = _try_slice_cached_exact_split_fact_parts(
            cached_key_payload=cached_key_payload,
            requested_key_payload=key_payload,
            cached_parts_by_trader=cached_parts_by_trader,
            cached_stats_by_trader=cached_stats_by_trader,
            requests=requests,
        )
        if sliced is not None:
            resolved_parts, resolved_stats = sliced
            integrity = _validate_shared_dataset_stats_integrity(
                stats_by_trader={trader_type: resolved_stats.get(trader_type) for trader_type in requested_traders},
                trader_types=list(requested_traders),
            )
            if integrity is None:
                return (
                    {trader_type: resolved_parts[trader_type] for trader_type in requested_traders},
                    {trader_type: resolved_stats[trader_type] for trader_type in requested_traders},
                    {
                        "status": "hit_exact_split_fact_slice",
                        "paired_control_run_id": str(payload.get("paired_control_run_id") or ""),
                        "cache_key": cache_key,
                        "cache_path": str(cache_path.as_posix()),
                        "requested_traders": requested_traders,
                        "source_exact_split_ranges": cached_key_payload.get("exact_date_ranges"),
                        "target_exact_split_ranges": key_payload.get("exact_date_ranges"),
                    },
                )
        payload_compatible_except_features = _shared_dataset_cache_payload_compatible_except_features(
            cached_key_payload=cached_key_payload,
            requested_key_payload=key_payload,
            cached_feature_cols=cached_feature_cols,
            requested_feature_cols=requested_feature_cols,
        )
        if not payload_compatible_except_features:
            cached_without_target_encoding = dict(cached_key_payload)
            requested_without_target_encoding = dict(key_payload)
            cached_without_target_encoding.pop("target_encoding", None)
            requested_without_target_encoding.pop("target_encoding", None)
            target_encoding_only_delta = (
                cached_without_target_encoding == requested_without_target_encoding
                and cached_key_payload.get("target_encoding") != key_payload.get("target_encoding")
            )
            if not target_encoding_only_delta:
                return None
        projected_feature_view = cached_feature_cols != requested_feature_cols
    resolved_parts_by_trader: dict[str, object] = {}
    resolved_stats_by_trader: dict[str, object] = {}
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
            cached_parts=_as_dict(cached_parts_by_trader.get(trader_type)),
            cached_stats=_as_dict(cached_stats_by_trader.get(trader_type)),
            output_feature_cols=list(getattr(request_by_trader[trader_type].cfg, "feature_cols", []) or []),
        )
        if reencoded is None:
            reencoded = _try_reencode_cached_raw_label_dataset_parts(
                request=request_by_trader[trader_type],
                cached_parts=_as_dict(cached_parts_by_trader.get(trader_type)),
                cached_stats=_as_dict(cached_stats_by_trader.get(trader_type)),
                output_feature_cols=list(getattr(request_by_trader[trader_type].cfg, "feature_cols", []) or []),
            )
        if reencoded is None and not exact_key_match:
            reencoded = _try_project_cached_features_with_existing_labels(
                request=request_by_trader[trader_type],
                cached_parts=_as_dict(cached_parts_by_trader.get(trader_type)),
                cached_stats=_as_dict(cached_stats_by_trader.get(trader_type)),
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
    requests: Sequence[_SharedDatasetRequestLike],
    market_env_model_version_id: str = "",
) -> tuple[dict[str, object], dict[str, object], JsonDict] | None:
    run_id = str(paired_control_run_id or "").strip()
    if not run_id or not requests:
        return None
    cache_key, key_payload, request_signatures = _build_shared_dataset_cache_group_payload(
        requests,
        market_env_model_version_id=market_env_model_version_id,
    )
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
) -> JsonDict:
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


def release_prequential_fold_shared_dataset_cache(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    cache_events: Sequence[Mapping[str, object]],
) -> JsonDict:
    """Release only rebuildable cache files owned by a completed OOS fold.

    A global-content entry may be reused across unrelated paired runs.  This
    lifecycle hook therefore refuses to remove entries unless both the event
    and serialized payload identify the current fold's cache run id.
    """
    run_id = str(paired_control_run_id or "").strip()
    cache_root = _paired_control_shared_dataset_cache_root(runtime_dir)
    global_cache_dir = _shared_dataset_global_cache_dir(runtime_dir)
    try:
        global_resolved = global_cache_dir.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        global_resolved = global_cache_dir

    released_paths: list[str] = []
    skipped: list[JsonDict] = []
    seen_paths: set[Path] = set()
    for raw_event in cache_events:
        event = _as_dict(raw_event)
        event_path = str(event.get("cache_path") or "").strip()
        if not run_id or str(event.get("cache_scope") or "") != "global_content" or not event_path:
            continue
        if str(event.get("paired_control_run_id") or "") != run_id:
            skipped.append({"path": event_path, "reason": "foreign_or_missing_run_id"})
            continue
        path = Path(event_path)
        try:
            resolved = path.resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            skipped.append({"path": event_path, "reason": "path_unresolvable"})
            continue
        if resolved in seen_paths:
            continue
        seen_paths.add(resolved)
        if resolved.parent != global_resolved or resolved.suffix != ".pkl":
            skipped.append({"path": resolved.as_posix(), "reason": "outside_global_cache"})
            continue
        if not resolved.exists():
            skipped.append({"path": resolved.as_posix(), "reason": "already_absent"})
            continue
        try:
            payload = pickle.loads(resolved.read_bytes())
        except (OSError, pickle.UnpicklingError, TypeError, ValueError):
            skipped.append({"path": resolved.as_posix(), "reason": "payload_unreadable"})
            continue
        payload_dict = _as_dict(payload)
        if (
            str(payload_dict.get("cache_scope") or "") != "global_content"
            or str(payload_dict.get("paired_control_run_id") or "") != run_id
        ):
            skipped.append({"path": resolved.as_posix(), "reason": "payload_owner_mismatch"})
            continue
        try:
            resolved.unlink()
            released_paths.append(resolved.as_posix())
        except OSError as exc:
            skipped.append({"path": resolved.as_posix(), "reason": f"unlink_failed:{exc}"})

    return {
        "status": "released" if released_paths else "skipped",
        "paired_control_run_id": run_id,
        "cache_root": str(cache_root.as_posix()),
        "released_paths": released_paths,
        "skipped": skipped,
    }


def _persist_paired_control_shared_dataset_cache(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    requests: Sequence[_SharedDatasetRequestLike],
    parts_by_trader: dict[str, object],
    stats_by_trader: dict[str, object],
    market_env_model_version_id: str = "",
) -> JsonDict | None:
    run_id = str(paired_control_run_id or "").strip()
    if not run_id or not requests:
        return None
    cache_key, key_payload, request_signatures = _build_shared_dataset_cache_group_payload(
        requests,
        market_env_model_version_id=market_env_model_version_id,
    )
    cache_dir = _shared_dataset_global_cache_dir(runtime_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / f"{cache_key}.pkl"

    merged_parts_by_trader: dict[str, object] = {}
    merged_stats_by_trader: dict[str, object] = {}
    merged_request_signatures: dict[str, str] = {}
    if cache_path.exists():
        try:
            existing = pickle.loads(cache_path.read_bytes())
        except (OSError, pickle.UnpicklingError, TypeError, ValueError):
            existing = None
        if isinstance(existing, dict) and _as_dict(existing.get("cache_group_key_payload")) == dict(key_payload):
            merged_parts_by_trader.update(_as_dict(existing.get("parts_by_trader")))
            merged_stats_by_trader.update(_as_dict(existing.get("stats_by_trader")))
            merged_request_signatures.update(
                {str(k): str(v) for k, v in _as_dict(existing.get("request_signatures_by_trader")).items()}
            )

    merged_parts_by_trader.update({str(k): v for k, v in dict(parts_by_trader or {}).items()})
    merged_stats_by_trader.update({str(k): v for k, v in dict(stats_by_trader or {}).items()})
    merged_request_signatures.update({str(k): str(v) for k, v in request_signatures.items()})
    payload: JsonDict = {
        "cache_schema_version": _SHARED_DATASET_CACHE_SCHEMA_VERSION,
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
    cleanup_result: JsonDict | None = None
    for attempt_index in range(2):
        try:
            cache_path.write_bytes(serialized_payload)
            break
        except OSError as exc:
            no_space_left = getattr(exc, "errno", None) == errno.ENOSPC or "No space left on device" in str(exc)
            if not no_space_left:
                raise
            cleanup_result = _recover_paired_control_shared_dataset_cache_capacity(
                runtime_dir=runtime_dir,
                paired_control_run_id=run_id,
                current_cache_path=cache_path,
            )
            if attempt_index > 0:
                # This cache is a rebuildable accelerator, never training evidence.
                # A full tmpfs must not discard an otherwise valid OOS result.
                logger.warning(
                    "paired_control_shared_dataset_cache_capacity_skipped",
                    extra={
                        "paired_control_run_id": run_id,
                        "cache_path": str(cache_path.as_posix()),
                        "capacity_recovery": cleanup_result,
                    },
                )
                return {
                    "status": "skipped_capacity",
                    "paired_control_run_id": run_id,
                    "cache_scope": "global_content",
                    "cache_key": cache_key,
                    "cache_path": str(cache_path.as_posix()),
                    "requested_traders": [str(req.trader_type) for req in requests],
                    "capacity_recovery": dict(cleanup_result or {}),
                }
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

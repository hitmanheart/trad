"""
文件路径：zservices/training/lgbm_training_runtime.py
文件名：lgbm_training_runtime.py
主要功能/职责：LGBM / supervised baseline 训练 runtime 的 canonical 入口（供正式周训与手动工具复用）。

约束：
- 严禁任何模拟/假数据进入训练样本、评估与落盘事实；
- 缺数据要么丢弃样本并计数，要么 fail-fast（明确错误）；
- 落盘仅写入轻量 manifest/history（不写入大体量中间数据）。
"""

from __future__ import annotations

import hashlib
import json
import math
import pickle
import time
from calendar import monthrange
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, TypedDict, cast

import numpy as np
import pandas as pd

import zservices.training.lgbm_training_runtime_shared_dataset_helpers as _shared_dataset_helpers
from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEPLOYMENT_REFIT_WEIGHT_ANCHOR_POLICY,
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
    STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
    STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
    STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER,
    STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK,
    STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
    STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
    STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
    get_stock_selection_price_contract,
    validate_stock_selection_lgbm_formal_recipe,
)
from share.utils.stock_selection_feature_builders import (
    ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES,  # noqa: F401 - legacy test/import surface
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
    build_stock_selection_features_v2,
)
from share.utils.stock_selection_supervised_features import (
    build_open_to_open_return_label,
    build_supervised_features,
    get_default_lgbm_ranker_label_spec,
    requires_experimental_multi_horizon_label_gate,
    resolve_ranker_label_lookahead_trading_days,
    resolve_ranker_label_maturity_horizon_days,
)
from zinfra.logging import get_logger
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.training.lgbm_training_runtime_output_helpers import (
    finalize_ssot_ranker_training_outputs,
)
from zservices.training.lgbm_training_runtime_ranker_config import (
    LGBM_TARGET_ENCODING_DEFAULT,
    _base_v2_lgbm_ranker_feature_cols,  # noqa: F401 - legacy test/import surface
    _build_feature_scope_signature,  # noqa: F401 - legacy test/import surface
    _build_feature_scope_tracking_by_trader,  # noqa: F401 - legacy test/import surface
    _build_lgbm_ranker_failure_payload,
    _build_lgbm_ranker_model_artifact_payload,
    _build_lgbm_ranker_model_result_payload,
    _build_lgbm_training_parameter_snapshot,
    _build_sample_weights_for_ranker,  # noqa: F401 - legacy test/import surface
    _calc_market_state_multiplier,  # noqa: F401 - legacy test/import surface
    _calc_time_decay_multiplier,  # noqa: F401 - legacy test/import surface
    _compute_lgbm_ranker_post_fit_diagnostics,
    _default_formal_v11_feature_scope_spec_by_trader,
    _default_lgbm_ranker_feature_cols,  # noqa: F401 - legacy test/import surface
    _default_lgbm_trader_horizon_days,
    _emit_lgbm_ranker_progress,
    _extract_group_market_state,  # noqa: F401 - legacy test/import surface
    _merge_feature_scope_spec_with_formal_baseline,
    _normalize_feature_scope_items,  # noqa: F401 - legacy test/import surface
    _normalize_feature_scope_spec_by_trader,  # noqa: F401 - legacy test/import surface
    _prepare_lgbm_ranker_training_inputs,
    _RankerDatasetConfigLike,
    _resolve_anchor_market_state,  # noqa: F401 - legacy test/import surface
    _resolve_feature_scope_for_lgbm_training,  # noqa: F401 - legacy test/import surface
    _resolve_feature_scope_plan_for_traders,
    _resolve_lgbm_ranker_feature_contract,
    _resolve_lgbm_train_window,
    _resolve_lgbm_training_profile_id,
    _run_lgbm_stock_behavior_preflight_if_needed,
    _safe_market_code,  # noqa: F401 - legacy test/import surface
    _shift_yyyymm,  # noqa: F401 - legacy test/import surface
    _yyyymm_to_first_day,  # noqa: F401 - legacy test/import surface
    build_lgbm_recipe_identity,
    encode_rank_labels_legacy_0_4,
    resolve_lgbm_target_encoder,
)
from zservices.training.lgbm_training_runtime_shared_dataset_helpers import (
    _detect_paired_control_target_traders,
    _load_paired_control_baseline_bundle,
    _merge_quality_snapshot_by_trader,
    _paired_control_shared_dataset_cache_root,
    _persist_paired_control_shared_dataset_cache,
    _try_load_paired_control_shared_dataset_cache,
    _validate_shared_dataset_stats_integrity,
    release_prequential_fold_shared_dataset_cache as _release_prequential_fold_shared_dataset_cache,
)

logger = get_logger(__name__)


def release_prequential_fold_shared_dataset_cache(
    *,
    runtime_dir: Path,
    paired_control_run_id: str,
    cache_events: Sequence[Mapping[str, object]],
) -> JsonDict:
    """Compatibility entry point for explicit cache-maintenance callers.

    Prequential OOS no longer invokes this automatically because semantic global
    fact caches must survive later folds and controlled retries.
    """
    return _release_prequential_fold_shared_dataset_cache(
        runtime_dir=runtime_dir,
        paired_control_run_id=paired_control_run_id,
        cache_events=cache_events,
    )


_SHARED_DATASET_GLOBAL_CACHE_DIRNAME = _shared_dataset_helpers._SHARED_DATASET_GLOBAL_CACHE_DIRNAME
_recover_paired_control_shared_dataset_cache_capacity = _shared_dataset_helpers._recover_paired_control_shared_dataset_cache_capacity
_safe_path_segment = _shared_dataset_helpers._safe_path_segment

LGBM_RUNTIME_PROGRESS_EMIT_EXCEPTIONS = (TypeError, ValueError)
LGBM_RUNTIME_JSON_READ_EXCEPTIONS = (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError)
LGBM_RUNTIME_PICKLE_READ_EXCEPTIONS = (OSError, pickle.UnpicklingError, TypeError, ValueError)
LGBM_RUNTIME_PATH_RESOLVE_EXCEPTIONS = (OSError, RuntimeError, ValueError)
LGBM_RUNTIME_LOCAL_SCAN_EXCEPTIONS = (
    AttributeError,
    OSError,
    UnicodeDecodeError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
)
LGBM_RUNTIME_COST_CONFIG_EXCEPTIONS = (
    AttributeError,
    ImportError,
    ModuleNotFoundError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RUNTIME_OPTIONAL_IMPORT_EXCEPTIONS = (ImportError, ModuleNotFoundError)
LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS = (
    AttributeError,
    FloatingPointError,
    RuntimeError,
    TypeError,
    ValueError,
)


class LGBMCostAssumptionError(RuntimeError):
    """Raised when LGBM training cannot resolve the formal cost assumptions."""


LGBM_RUNTIME_MARKET_ENV_HELPER_EXCEPTIONS = (
    AttributeError,
    IndexError,
    KeyError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RUNTIME_TIMESTAMP_PARSE_EXCEPTIONS = (TypeError, ValueError)
LGBM_RUNTIME_DATASET_SERVICE_IMPORT_EXCEPTIONS = (ImportError, ModuleNotFoundError)
LGBM_RUNTIME_ARGUMENT_VALIDATION_EXCEPTIONS = (
    AttributeError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RUNTIME_DATA_MANAGER_READ_EXCEPTIONS = (
    AttributeError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS = (
    AttributeError,
    FloatingPointError,
    RuntimeError,
    TypeError,
    ValueError,
)

_PAIRED_CONTROL_BASELINE_ROLE = "baseline_shared"
_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH = "runtime_data/tmp/style_fit_shadow_report_last.json"
_STYLE_FIT_SHADOW_PENDING_STATUS = "supervised_shadow_pending_refresh"
_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES = ("relative_strength_20d", "volume_ratio_10d")
_PREQUENTIAL_OOS_CHECKPOINT_SCHEMA_VERSION = "prequential_oos_run_checkpoint_v1"
_PREQUENTIAL_OOS_CHECKPOINT_FILENAME = "run_state.json"

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


@dataclass(frozen=True)
class PrequentialMarketEnvInputBinding:
    frame: pd.DataFrame
    identity: JsonDict


class _FutureReturnSliceBucket(TypedDict):
    future_returns: list[float]
    future_excess_returns: list[float]
    valid_group_count: int


class _SharedDatasetRequestLike(Protocol):
    trader_type: str
    cfg: object
    include_splits: tuple[str, ...] | list[str] | None

    def encode_relevance(self, values: list[float]) -> np.ndarray: ...


class _EnsureStockBehaviorRangeReady(Protocol):
    def __call__(self, *, start_date: str, end_date: str) -> JsonDict: ...


def _dict_or_empty(value: object) -> JsonDict:
    return {str(k): v for k, v in value.items()} if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _float_or_default(value: object, default: float) -> float:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)


def _int_or_default(value: object, default: int) -> int:
    if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _coerce_required_float(value: object, *, error_key: str) -> float:
    if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
        raise ValueError(f"invalid_lgbm_ranker_override:{error_key}")
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid_lgbm_ranker_override:{error_key}") from exc


def _coerce_required_int(value: object, *, error_key: str) -> int:
    if not isinstance(value, (str, bytes, bytearray, SupportsInt, SupportsIndex)):
        raise ValueError(f"invalid_lgbm_ranker_override:{error_key}")
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"invalid_lgbm_ranker_override:{error_key}") from exc


def _array_parts_or_empty(value: object) -> dict[str, list[np.ndarray]]:
    if isinstance(value, dict):
        return cast(dict[str, list[np.ndarray]], value)
    return {"train": [], "val": [], "test": []}


def _int_list_parts_or_empty(value: object) -> dict[str, list[int]]:
    if isinstance(value, dict):
        return cast(dict[str, list[int]], value)
    return {"train": [], "val": [], "test": []}


def _str_list_parts_or_empty(value: object) -> dict[str, list[str]]:
    if isinstance(value, dict):
        return cast(dict[str, list[str]], value)
    return {"train": [], "val": [], "test": []}


def _prequential_oos_stable_sha256(payload: object) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _prequential_oos_shared_scan_checkpoint_path(
    *, evidence_root: Path, phase_id: str
) -> Path:
    """Return the durable checkpoint for one run-local shared scan phase.

    The run checkpoint and its day-level scan checkpoint must share the same
    evidence root.  Keeping the latter under the process temp directory made
    an interrupted Docker run restart from day zero after the tmpfs vanished.
    """
    identity_digest = _prequential_oos_stable_sha256(
        {"phase_id": str(phase_id)}
    )
    return Path(evidence_root) / "checkpoints" / identity_digest / "shared_dataset_checkpoint.pkl"


def _prequential_oos_snapshot_generation_key(identity: Mapping[str, object]) -> str:
    if (
        str(identity.get("status") or "") != "ready"
        or str(identity.get("schema_version") or "") != "trad_data_snapshot_generation_v1"
    ):
        return ""
    generation_id = str(identity.get("generation_id") or "").strip()
    if not generation_id:
        return ""
    return _prequential_oos_stable_sha256(
        {
            "schema_version": str(identity.get("schema_version") or ""),
            "generation_id": generation_id,
        }
    )[:16]


def _prequential_oos_run_checkpoint_path(
    *, evidence_root: Path, snapshot_generation: Mapping[str, object]
) -> Path:
    key = _prequential_oos_snapshot_generation_key(snapshot_generation)
    if not key:
        raise ValueError("prequential_oos_snapshot_generation_unavailable")
    return evidence_root / f"run_state__snapshot_{key}.json"
def _prequential_oos_read_checkpoint(path: Path) -> JsonDict | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except LGBM_RUNTIME_JSON_READ_EXCEPTIONS:
        return None
    return _dict_or_empty(payload) if isinstance(payload, Mapping) else None


def _prequential_oos_write_checkpoint(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _prequential_oos_collect_artifact_paths(value: object, *, key_hint: str = "") -> list[str]:
    paths: list[str] = []
    if isinstance(value, Mapping):
        for key, item in value.items():
            paths.extend(
                _prequential_oos_collect_artifact_paths(
                    item,
                    key_hint=str(key),
                )
            )
    elif isinstance(value, list):
        for item in value:
            paths.extend(_prequential_oos_collect_artifact_paths(item, key_hint=key_hint))
    elif isinstance(value, str):
        text = value.strip()
        lowered_key = key_hint.lower()
        if (
            text
            and ("path" in lowered_key or text.endswith((".json", ".pkl", ".pickle")))
            and not text.startswith(("http://", "https://"))
        ):
            paths.append(text)
    return sorted(set(paths))


def _prequential_oos_phase_artifact_paths(
    result: Mapping[str, object],
    *,
    require_dataset_cache: bool,
    indexed_paths: object = None,
) -> list[str]:
    paths: set[str] = set()
    if isinstance(indexed_paths, list):
        paths.update(str(path) for path in indexed_paths if str(path).strip())
    if require_dataset_cache:
        paths.update(_prequential_oos_collect_artifact_paths(result))
    else:
        # A finished fold consumes its saved metrics. Its cache hits and writes
        # describe how it ran, including cache keys that may never have existed.
        paths.difference_update(_prequential_oos_collect_artifact_paths(result.get("shared_dataset_build_reuse")))
        durable_result = {key: value for key, value in result.items() if key != "shared_dataset_build_reuse"}
        paths.update(_prequential_oos_collect_artifact_paths(durable_result))
    return sorted(paths)


def _prequential_oos_checkpoint_result(
    phase: Mapping[str, object], *, expected_job_id: str, require_dataset_cache: bool = True,
) -> JsonDict | None:
    if not bool(phase.get("success", phase.get("completed", False))):
        return None
    result_path = str(phase.get("result_path") or "").strip()
    if not result_path:
        return None
    result = _prequential_oos_read_checkpoint(Path(result_path))
    if not result or result.get("job_id") != expected_job_id or not bool(result.get("success")):
        return None
    paths = _prequential_oos_phase_artifact_paths(
        result, require_dataset_cache=require_dataset_cache, indexed_paths=phase.get("artifact_paths"),
    )
    if any(not Path(path).is_file() for path in paths):
        return None
    return result


def _read_prequential_snapshot_generation_identity() -> JsonDict:
    from zservices.data.trad_data_snapshot_runtime import read_snapshot_generation_marker

    try:
        return read_snapshot_generation_marker(unified_root=get_path_manager().get_data_dir())
    except (OSError, RuntimeError, TypeError, ValueError):
        return {"status": "unavailable"}


def _compute_ranker_future_return_diagnostics(
    *,
    scores: np.ndarray,
    group_sizes: list[int],
    future_return_parts: dict[str, list[np.ndarray]] | None,
    future_max_drawdown_parts: dict[str, list[np.ndarray]] | None = None,
    group_symbols_parts: list[object] | None = None,
    group_as_of_dates: list[str] | None = None,
    runtime_dir: str | Path | None = None,
    selection_ratio: float = 0.2,
) -> JsonDict:
    if scores is None or not isinstance(scores, np.ndarray) or not group_sizes:
        return {}
    parts = dict(future_return_parts or {})
    drawdown_parts = dict(future_max_drawdown_parts or {})
    symbol_groups = list(group_symbols_parts or [])
    out: JsonDict = {
        "selection_policy": "pred_top20pct_vs_equal_weight_group_mean",
        "selection_ratio": float(selection_ratio),
    }
    promotion_by_horizon: JsonDict = {}
    market_state_lookup = _load_market_state_slice_lookup(
        runtime_dir=runtime_dir,
        group_as_of_dates=list(group_as_of_dates or []),
    )
    for horizon_key, arrays in parts.items():
        if not isinstance(arrays, list) or not arrays:
            continue
        picked_returns: list[float] = []
        picked_excess_returns: list[float] = []
        promotion_returns: list[float] = []
        promotion_excess_returns: list[float] = []
        promotion_drawdowns: list[float] = []
        promotion_symbol_sets: list[set[str]] = []
        slice_acc: dict[str, dict[str, _FutureReturnSliceBucket]] = {
            "market_env_probability_top1": {},
            "market_env_probability_confidence_bucket": {},
        }
        valid_groups = 0
        promotion_valid_groups = 0
        local_idx = 0
        for group_index, group_size in enumerate(group_sizes):
            sz = int(group_size)
            if sz <= 0 or local_idx + sz > int(scores.size):
                local_idx += max(sz, 0)
                continue
            if group_index >= len(arrays):
                local_idx += sz
                continue
            group_scores = np.asarray(scores[local_idx : local_idx + sz], dtype=float)
            local_idx += sz
            group_future = np.asarray(arrays[group_index], dtype=float)
            if group_future.size != sz:
                continue
            valid_mask = np.isfinite(group_future)
            if int(valid_mask.sum()) <= 0:
                continue
            group_mean = float(np.nanmean(group_future))
            top_n = max(1, int(math.ceil(float(sz) * float(selection_ratio))))
            top_idx = np.argsort(-group_scores)[:top_n]
            selected = group_future[top_idx]
            selected = selected[np.isfinite(selected)]
            promotion_top_n = min(int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK), sz)
            promotion_idx = np.argsort(-group_scores)[:promotion_top_n]
            promotion_selected = group_future[promotion_idx]
            promotion_selected = promotion_selected[np.isfinite(promotion_selected)]
            if promotion_selected.size > 0:
                promotion_valid_groups += 1
                promotion_returns.extend(float(x) for x in promotion_selected.tolist())
                promotion_excess_returns.extend(float(x - group_mean) for x in promotion_selected.tolist())
                horizon_drawdown_groups = drawdown_parts.get(str(horizon_key))
                if (
                    isinstance(horizon_drawdown_groups, list)
                    and group_index < len(horizon_drawdown_groups)
                ):
                    group_drawdowns = np.asarray(
                        horizon_drawdown_groups[group_index],
                        dtype=float,
                    )
                    if int(group_drawdowns.size) == sz:
                        selected_drawdowns = group_drawdowns[promotion_idx]
                        selected_drawdowns = selected_drawdowns[
                            np.isfinite(selected_drawdowns)
                        ]
                        promotion_drawdowns.extend(
                            float(x) for x in selected_drawdowns.tolist()
                        )
                if group_index < len(symbol_groups):
                    raw_symbols = symbol_groups[group_index]
                    if isinstance(raw_symbols, list) and len(raw_symbols) == sz:
                        selected_symbols = {
                            str(raw_symbols[int(idx)])
                            for idx in promotion_idx.tolist()
                            if np.isfinite(group_future[int(idx)])
                            and str(raw_symbols[int(idx)]).strip()
                        }
                        if selected_symbols:
                            promotion_symbol_sets.append(selected_symbols)
            if selected.size <= 0:
                continue
            valid_groups += 1
            picked_returns.extend(float(x) for x in selected.tolist())
            picked_excess_returns.extend(float(x - group_mean) for x in selected.tolist())
            as_of_date = str(group_as_of_dates[group_index] or "") if isinstance(group_as_of_dates, list) and group_index < len(group_as_of_dates) else ""
            slice_values = dict(market_state_lookup.get(as_of_date) or {})
            if slice_values:
                for slice_kind in tuple(slice_acc.keys()):
                    slice_value = str(slice_values.get(slice_kind) or "unknown")
                    bucket = slice_acc[slice_kind].setdefault(
                        slice_value,
                        {
                            "future_returns": [],
                            "future_excess_returns": [],
                            "valid_group_count": 0,
                        },
                    )
                    bucket["valid_group_count"] = int(bucket.get("valid_group_count") or 0) + 1
                    bucket["future_returns"].extend(float(x) for x in selected.tolist())
                    bucket["future_excess_returns"].extend(float(x - group_mean) for x in selected.tolist())
        if picked_returns:
            horizon_payload: JsonDict = {
                "future_return_mean": float(sum(picked_returns) / len(picked_returns)),
                "future_return_count": int(len(picked_returns)),
                "future_excess_return_vs_equal_weight_mean": float(sum(picked_excess_returns) / len(picked_excess_returns)),
                "valid_group_count": int(valid_groups),
            }
            for slice_kind, grouped in slice_acc.items():
                rows: JsonRows = []
                for slice_value, bucket in grouped.items():
                    future_vals = np.asarray(bucket.get("future_returns") or [], dtype=float)
                    excess_vals = np.asarray(bucket.get("future_excess_returns") or [], dtype=float)
                    future_vals = future_vals[np.isfinite(future_vals)]
                    excess_vals = excess_vals[np.isfinite(excess_vals)]
                    if future_vals.size <= 0:
                        continue
                    rows.append(
                        {
                            "slice_value": str(slice_value),
                            "future_return_mean": float(np.mean(future_vals)),
                            "future_return_count": int(future_vals.size),
                            "future_excess_return_vs_equal_weight_mean": float(np.mean(excess_vals)) if excess_vals.size > 0 else None,
                            "positive_rate": float(np.mean(future_vals > 0.0)),
                            "q10_return": float(np.quantile(future_vals, 0.10)),
                            "max_loss": float(np.min(future_vals)),
                            "valid_group_count": int(bucket.get("valid_group_count") or 0),
                        }
                    )
                rows.sort(key=lambda item: str(item.get("slice_value") or ""))
                horizon_payload[f"by_{slice_kind}"] = rows
            out[str(horizon_key)] = horizon_payload
        if promotion_returns:
            promotion_arr = np.asarray(promotion_returns, dtype=float)
            drawdown_arr = np.asarray(promotion_drawdowns, dtype=float)
            turnover_values: list[float] = []
            if len(promotion_symbol_sets) > 1:
                previous = promotion_symbol_sets[0]
                for current in promotion_symbol_sets[1:]:
                    denominator = max(1, len(previous), len(current))
                    turnover_values.append(
                        float(
                            1.0
                            - len(previous.intersection(current)) / denominator
                        )
                    )
                    previous = current
            promotion_by_horizon[str(horizon_key)] = {
                "future_return_mean": float(sum(promotion_returns) / len(promotion_returns)),
                "future_return_count": int(len(promotion_returns)),
                "future_excess_return_vs_equal_weight_mean": float(sum(promotion_excess_returns) / len(promotion_excess_returns)),
                "positive_rate": float(np.mean(promotion_arr > 0.0)),
                "q10_return": float(np.quantile(promotion_arr, 0.10)),
                "max_loss": float(np.min(promotion_arr)),
                "avg_max_drawdown": (
                    float(np.mean(drawdown_arr))
                    if drawdown_arr.size > 0
                    else None
                ),
                "worst_max_drawdown": (
                    float(np.max(drawdown_arr))
                    if drawdown_arr.size > 0
                    else None
                ),
                "drawdown_count": int(drawdown_arr.size),
                "turnover_rate": (
                    float(np.mean(np.asarray(turnover_values, dtype=float)))
                    if turnover_values
                    else (0.0 if promotion_symbol_sets else None)
                ),
                "turnover_transition_count": int(len(turnover_values)),
                "valid_group_count": int(promotion_valid_groups),
                "evaluation_group_count": int(len(group_sizes)),
                "coverage_ratio": float(
                    promotion_valid_groups / max(1, len(group_sizes))
                ),
            }
    out["promotion_metric"] = {
        "selection_policy": "pred_topk_vs_equal_weight_group_mean",
        "topk": int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK),
        "by_horizon": promotion_by_horizon,
    }
    return out


def _load_market_state_slice_lookup(
    *,
    runtime_dir: str | Path | None,
    group_as_of_dates: list[str],
) -> dict[str, dict[str, str]]:
    dates = [str(x or "") for x in list(group_as_of_dates or []) if str(x or "").strip()]
    if not dates or runtime_dir is None:
        return {}
    try:
        from zservices.training.stock_selection_quality_regime_slice_service import (
            _load_market_env_frame,
            _slice_values_from_env_row,
        )

        env_frame, _meta = _load_market_env_frame(Path(runtime_dir))
        if not isinstance(env_frame, pd.DataFrame) or env_frame.empty:
            return {}
        env_index = env_frame.set_index("trade_date", drop=False).sort_index()
        env_dates = env_index.index
        lookup: dict[str, dict[str, str]] = {}
        for raw_date in dates:
            try:
                anchor_date = pd.Timestamp(str(raw_date)).normalize()
            except LGBM_RUNTIME_TIMESTAMP_PARSE_EXCEPTIONS:
                continue
            eligible = env_dates[env_dates <= anchor_date]
            if len(eligible) <= 0:
                continue
            env_row = env_index.loc[pd.Timestamp(eligible[-1]).normalize()]
            if isinstance(env_row, pd.DataFrame):
                env_row = env_row.iloc[-1]
            lookup[str(raw_date)] = {str(k): str(v) for k, v in dict(_slice_values_from_env_row(env_row)).items() if str(k).strip()}
        return lookup
    except LGBM_RUNTIME_MARKET_ENV_HELPER_EXCEPTIONS:
        return {}


def _split_scores_by_group_sizes(*, scores: np.ndarray, group_sizes: list[int]) -> list[np.ndarray]:
    if scores is None or not isinstance(scores, np.ndarray) or not group_sizes:
        return []
    out: list[np.ndarray] = []
    local_idx = 0
    for raw_size in list(group_sizes or []):
        size = int(raw_size or 0)
        if size <= 0:
            out.append(np.asarray([], dtype=float))
            continue
        if local_idx + size > int(scores.size):
            break
        out.append(np.asarray(scores[local_idx : local_idx + size], dtype=float))
        local_idx += size
    return out


def _extract_label_distribution_by_trader(ds_by_trader: Mapping[str, object]) -> JsonDict:
    out: JsonDict = {}
    for trader_type, payload in dict(ds_by_trader or {}).items():
        if not isinstance(payload, Mapping):
            continue
        out[str(trader_type)] = _dict_or_empty(payload.get("label_distribution_by_split"))
    return out


def _extract_market_state_slice_diagnostics_by_trader(models: Sequence[Mapping[str, object]]) -> JsonDict:
    out: JsonDict = {}
    for item in list(models or []):
        if not isinstance(item, Mapping):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        if not trader_type:
            continue
        future_diag = _dict_or_empty(item.get("future_return_diagnostics"))
        trader_out: JsonDict = {}
        for split, split_payload in future_diag.items():
            if not isinstance(split_payload, Mapping):
                continue
            split_out: JsonDict = {}
            for horizon_key, horizon_payload in split_payload.items():
                if not isinstance(horizon_payload, Mapping):
                    continue
                slice_payload = {str(k): v for k, v in horizon_payload.items() if str(k).startswith("by_market_")}
                if slice_payload:
                    split_out[str(horizon_key)] = slice_payload
            if split_out:
                trader_out[str(split)] = split_out
        out[trader_type] = trader_out
    return out


def _build_data_quality_alerts(models: Sequence[Mapping[str, object]]) -> JsonRows:
    """Summarize soft-dropped features without mixing this readout with training."""
    alerts: JsonRows = []
    for model_entry in models:
        data_quality = model_entry.get("data_quality")
        if not isinstance(data_quality, Mapping):
            continue
        soft_dropped_features = [
            str(item)
            for item in list(data_quality.get("soft_dropped_features") or [])
            if str(item).strip()
        ]
        if not soft_dropped_features:
            continue
        alerts.append(
            {
                "alert_code": "repair_soft_drop_applied",
                "severity": "warning",
                "trader_type": str(model_entry.get("trader_type") or ""),
                "reason": str(
                    data_quality.get("soft_drop_reason")
                    or "new_features_insufficient_coverage"
                ),
                "soft_dropped_features": list(soft_dropped_features),
                "action_required": "review_missing_feature_coverage_before_adopt_or_rerun",
            }
        )
    return alerts


@dataclass(frozen=True)
class _SelectionSample:
    as_of_date: str
    trader_type: str
    symbol: str
    used_moe: bool
    trace_id: str | None


def _try_get_local_stock_daily_max_date_yyyymmdd(*, runtime_dir: Path) -> str | None:
    """Best-effort derive max_date_global from local preflight SSOT; fallback to scanning snapshot filenames."""
    p = Path(runtime_dir) / "local_market_data_preflight_last.json"
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                mx = raw.get("max_date_global")
                if isinstance(mx, str) and len(mx) >= 8 and mx[:8].isdigit():
                    return mx[:8]
        except LGBM_RUNTIME_JSON_READ_EXCEPTIONS:
            pass

    # Fallback: scan raw daily snapshot dir (facts-only; local filesystem only).
    try:
        pm = get_path_manager()
        raw_root = pm.get_data_dir("raw")
        daily_dir = Path(raw_root) / "stock" / "stock_daily" / "daily"
        if not daily_dir.exists():
            return None
        snaps = sorted([p for p in daily_dir.glob("*_stock_daily.csv") if p.name[:8].isdigit()], key=lambda x: x.name)
        if not snaps:
            return None
        return snaps[-1].name[:8]
    except LGBM_RUNTIME_LOCAL_SCAN_EXCEPTIONS:
        return None


def _normalize_lgbm_trader_types(trader_types: list[str] | None) -> list[str]:
    raw = ["stable", "trend", "opportunistic", "explorer"] if trader_types is None else list(trader_types or [])
    normalized = [str(x).lower().strip() for x in raw if str(x).strip()]
    seen: set[str] = set()
    out: list[str] = []
    for item in normalized:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out or ["stable"]


def _resolve_lgbm_training_max_date(
    *,
    runtime_dir: Path,
    max_date_yyyymmdd_override: str | None,
) -> tuple[str | None, str, str | None]:
    max_date = str(max_date_yyyymmdd_override or "").strip().replace("-", "")
    source = "override" if max_date else "local_runtime_data"
    if max_date and (len(max_date) < 8 or not max_date[:8].isdigit()):
        return None, source, f"invalid_max_date_override:{max_date_yyyymmdd_override}"
    if not max_date:
        max_date = _try_get_local_stock_daily_max_date_yyyymmdd(runtime_dir=runtime_dir) or ""
    if not max_date:
        return None, source, "local_max_date_unknown"
    return str(max_date), source, None


def _default_lgbm_ranker_hyperparams() -> JsonDict:
    return {
        "objective": "lambdarank",
        "n_estimators": 400,
        "learning_rate": 0.05,
        "num_leaves": 63,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "random_state": 42,
        # Paired selector evidence needs repeatable rankings for identical inputs.
        "deterministic": True,
        "force_col_wise": True,
    }


def _resolve_lgbm_ranker_hyperparams(raw_overrides: Mapping[str, object] | None = None) -> JsonDict:
    params = _default_lgbm_ranker_hyperparams()
    overrides = dict(raw_overrides or {})
    normalized: JsonDict = {}

    def _read_float(key: str, *, min_inclusive: float | None = None, max_inclusive: float | None = None) -> None:
        if key not in overrides:
            return
        try:
            value = _coerce_required_float(overrides.get(key), error_key=key)
        except ValueError as exc:
            raise exc
        if min_inclusive is not None and value < float(min_inclusive):
            raise ValueError(f"invalid_lgbm_ranker_override_range:{key}")
        if max_inclusive is not None and value > float(max_inclusive):
            raise ValueError(f"invalid_lgbm_ranker_override_range:{key}")
        normalized[key] = value

    def _read_int(key: str, *, min_inclusive: int | None = None, allow_negative_one: bool = False) -> None:
        if key not in overrides:
            return
        try:
            value = _coerce_required_int(overrides.get(key), error_key=key)
        except ValueError as exc:
            raise exc
        if allow_negative_one and value == -1:
            normalized[key] = value
            return
        if min_inclusive is not None and value < int(min_inclusive):
            raise ValueError(f"invalid_lgbm_ranker_override_range:{key}")
        normalized[key] = value

    _read_float("learning_rate", min_inclusive=1e-6, max_inclusive=1.0)
    _read_int("num_leaves", min_inclusive=2)
    _read_int("max_depth", min_inclusive=1, allow_negative_one=True)
    _read_int("min_child_samples", min_inclusive=1)
    _read_float("feature_fraction", min_inclusive=0.05, max_inclusive=1.0)

    if "feature_fraction" in normalized:
        params["colsample_bytree"] = _float_or_default(normalized.get("feature_fraction"), 0.9)
    for key in ("learning_rate", "num_leaves", "max_depth", "min_child_samples"):
        if key in normalized:
            params[key] = normalized[key]
    return params


def _resolve_lgbm_ranker_hyperparams_by_trader(
    *,
    trader_types: Sequence[str],
    shared_overrides: Mapping[str, object] | None,
    overrides_by_trader: Mapping[str, object] | None,
) -> tuple[dict[str, JsonDict], dict[str, JsonDict]]:
    requested_by_trader: dict[str, JsonDict] = {}
    resolved_by_trader: dict[str, JsonDict] = {}
    shared = _dict_or_empty(shared_overrides)
    per_trader = _dict_or_empty(overrides_by_trader)
    for trader_type in trader_types:
        trader_key = str(trader_type)
        merged = dict(shared)
        merged.update(_dict_or_empty(per_trader.get(trader_key)))
        requested_by_trader[trader_key] = merged
        resolved_by_trader[trader_key] = _resolve_lgbm_ranker_hyperparams(merged)
    return requested_by_trader, resolved_by_trader


def _apply_lgbm_label_spec_overrides(
    *,
    label_spec: JsonDict,
    raw_label_overrides: Mapping[str, object],
) -> JsonDict:
    normalized_label_overrides: JsonDict = {}
    label_family_override = str(raw_label_overrides.get("label_family") or "").strip()
    if label_family_override:
        label_spec["label_family"] = label_family_override
        normalized_label_overrides["label_family"] = label_family_override
    if "industry_neutral_label" in raw_label_overrides:
        industry_neutral_label = bool(raw_label_overrides.get("industry_neutral_label"))
        label_spec["industry_neutral_label"] = industry_neutral_label
        normalized_label_overrides["industry_neutral_label"] = industry_neutral_label
    for raw_key, target_key in (
        ("label_epsilon", "label_epsilon"),
        ("tail_risk_threshold", "tail_risk_threshold"),
    ):
        if raw_key not in raw_label_overrides:
            continue
        try:
            value = _coerce_required_float(raw_label_overrides.get(raw_key), error_key=raw_key)
        except ValueError:
            continue
        label_spec[target_key] = value
        normalized_label_overrides[target_key] = value
    return normalized_label_overrides


def _effective_lgbm_label_spec_override_delta(
    *,
    label_spec: JsonDict,
    raw_label_overrides: Mapping[str, object],
) -> JsonDict:
    """Apply overrides and return only changes to the effective label semantics."""
    semantic_keys = (
        "label_family",
        "industry_neutral_label",
        "label_epsilon",
        "tail_risk_threshold",
    )
    before = {key: label_spec.get(key) for key in semantic_keys}
    requested = _apply_lgbm_label_spec_overrides(
        label_spec=label_spec,
        raw_label_overrides=raw_label_overrides,
    )
    return {key: value for key, value in requested.items() if label_spec.get(key) != before.get(key)}


def _resolve_lgbm_cost_assumptions() -> tuple[float, float, str]:
    # 成本口径（SSOT）：优先读取统一配置 config.backtest，避免训练/回测口径漂移。
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        return float(bt.commission), float(bt.slippage), "ssot(config.backtest)"
    except LGBM_RUNTIME_COST_CONFIG_EXCEPTIONS as exc:
        raise LGBMCostAssumptionError(f"lgbm_cost_assumptions_missing:{exc}") from exc


def _build_lgbm_ranker_formal_context() -> JsonDict:
    feature_contract = _resolve_lgbm_ranker_feature_contract()
    trader_horizons = _default_lgbm_trader_horizon_days()
    trader_label_maturity_horizons = {
        str(trader_type): int(
            resolve_ranker_label_maturity_horizon_days(
                label_family=str(
                    get_default_lgbm_ranker_label_spec(
                        trader_type=str(trader_type),
                        horizon_days=int(horizon_days),
                    ).get("label_family")
                    or "raw_return_v1"
                ),
                fallback_horizon_days=int(horizon_days),
            )
        )
        for trader_type, horizon_days in trader_horizons.items()
    }
    return {
        "entry_delay_days": 1,
        "trader_horizon_days": trader_horizons,
        "trader_label_maturity_horizon_days": trader_label_maturity_horizons,
        "target_encoding": "per_group_quantile_0_4",
        "design_version": STOCK_SELECTION_LGBM_DESIGN_VERSION,
        "feature_set_version": str(feature_contract["feature_set_version"]),
        "label_family_version": STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
        "feature_cols": list(feature_contract["feature_cols"]),
        "feature_contract_source": str(feature_contract["feature_contract_source"]),
        "base_v2_feature_cols": _base_v2_lgbm_ranker_feature_cols(),
        "min_new_feature_non_nan_ratio": 0.50,
    }


def _normalize_exact_split_date_ranges(
    value: Mapping[str, object] | None,
    *,
    allow_overlapping_for_fact_cache_seed: bool = False,
) -> JsonDict:
    if value is None:
        return {}
    raw = _dict_or_empty(value)
    if not raw:
        return {}
    normalized: JsonDict = {}
    for split in ("train", "val", "test"):
        section = _dict_or_empty(raw.get(split))
        start = str(section.get("start") or "").strip()
        end = str(section.get("end") or "").strip()
        if not start or not end:
            raise ValueError("exact_split_date_ranges_require_train_val_test_start_end")
        try:
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
        except ValueError as exc:
            raise ValueError("exact_split_date_ranges_require_iso_dates") from exc
        if start_date > end_date:
            raise ValueError("exact_split_date_ranges_start_after_end")
        normalized[split] = {"start": start_date.isoformat(), "end": end_date.isoformat()}
    train = _dict_or_empty(normalized.get("train"))
    val = _dict_or_empty(normalized.get("val"))
    test = _dict_or_empty(normalized.get("test"))
    if not allow_overlapping_for_fact_cache_seed and (str(train.get("end") or "") >= str(val.get("start") or "") or str(val.get("end") or "") >= str(test.get("start") or "")):
        raise ValueError("exact_split_date_ranges_must_be_strictly_ordered")
    return normalized


def _normalize_exact_split_date_ranges_by_trader(
    value: Mapping[str, object] | None,
    *,
    trader_types: Sequence[str],
) -> JsonDict:
    """Validate a complete per-trader deployment split map without changing legacy callers."""
    raw = _dict_or_empty(value)
    if not raw:
        return {}
    expected = {str(trader).strip().lower() for trader in trader_types if str(trader).strip()}
    normalized: JsonDict = {}
    for raw_trader, raw_ranges in raw.items():
        trader = str(raw_trader).strip().lower()
        if not trader or trader not in expected:
            raise ValueError("exact_split_date_ranges_by_trader_unknown_trader")
        if not isinstance(raw_ranges, Mapping):
            raise ValueError("exact_split_date_ranges_by_trader_requires_mapping")
        normalized[trader] = _normalize_exact_split_date_ranges(raw_ranges)
    if set(normalized) != expected:
        raise ValueError("exact_split_date_ranges_by_trader_must_cover_requested_traders")
    return normalized


def _apply_exact_split_date_ranges_to_window(
    *,
    window_cfg: Mapping[str, object],
    exact_split_date_ranges: Mapping[str, object],
    allow_overlapping_for_fact_cache_seed: bool = False,
) -> JsonDict:
    out = _dict_or_empty(window_cfg)
    normalized = _normalize_exact_split_date_ranges(
        exact_split_date_ranges,
        allow_overlapping_for_fact_cache_seed=allow_overlapping_for_fact_cache_seed,
    )
    if not normalized:
        return out
    for split in ("train", "val", "test"):
        section = _dict_or_empty(normalized.get(split))
        start = str(section.get("start") or "")
        end = str(section.get("end") or "")
        out[f"{split}_month_start"] = int(start[:7].replace("-", ""))
        out[f"{split}_month_end"] = int(end[:7].replace("-", ""))
    train = _dict_or_empty(normalized.get("train"))
    out["start_yyyymmdd"] = str(train.get("start") or "").replace("-", "")
    # Keep the source-data end at the local latest date so labels for the
    # exact test split can consume their required forward trading days.
    return out


def _resolve_dataset_embargo_trading_days(
    *,
    embargo_days: int,
    exact_split_date_ranges: Mapping[str, object],
    allow_overlapping_for_fact_cache_seed: bool = False,
) -> int:
    """Avoid purging the already-separated validation week a second time."""
    return (
        0
        if _normalize_exact_split_date_ranges(
            exact_split_date_ranges,
            allow_overlapping_for_fact_cache_seed=allow_overlapping_for_fact_cache_seed,
        )
        else max(0, int(embargo_days))
    )


def _shift_calendar_months(value: date, months: int) -> date:
    month_index = int(value.year * 12 + value.month - 1 + months)
    year = month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(value.day, monthrange(year, month)[1]))


def _parse_trading_day(value: str) -> date:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        return datetime.strptime(raw, "%Y%m%d").date()
    return date.fromisoformat(raw)


def _build_prequential_weekly_fold_plan(
    *,
    trading_days: Sequence[str],
    label_lookahead_trading_days: int,
    train_window_months: int,
    validation_trading_days: int = 5,
    fold_count: int = 4,
    embargo_trading_days: int | None = None,
) -> list[JsonDict]:
    """Build purged weekly OOS folds without assuming Friday is a trading day."""
    parsed_days = sorted({_parse_trading_day(value) for value in trading_days})
    lookahead = int(label_lookahead_trading_days)
    required_validation_days = int(validation_trading_days)
    required_folds = int(fold_count)
    embargo = int(embargo_trading_days) if embargo_trading_days is not None else lookahead
    if lookahead <= 0 or required_validation_days <= 0 or required_folds <= 0 or embargo <= 0:
        raise ValueError("prequential_fold_plan_invalid_positive_parameters")
    if len(parsed_days) <= lookahead:
        raise ValueError("prequential_fold_plan_insufficient_mature_calendar")

    mature_cutoff = parsed_days[-1 - lookahead]
    weeks: dict[tuple[int, int], list[date]] = {}
    for day in parsed_days:
        iso = day.isocalendar()
        weeks.setdefault((int(iso.year), int(iso.week)), []).append(day)
    completed_weeks = [days for days in weeks.values() if days and days[-1] <= mature_cutoff]
    selected_weeks = sorted(completed_weeks, key=lambda days: days[-1])[-required_folds:]
    if len(selected_weeks) < required_folds:
        raise ValueError("prequential_fold_plan_insufficient_completed_weeks")

    day_index = {day: idx for idx, day in enumerate(parsed_days)}
    folds: list[JsonDict] = []
    for fold_number, test_days in enumerate(selected_weeks, start=1):
        test_start = test_days[0]
        test_end = test_days[-1]
        test_start_index = day_index[test_start]
        val_end_index = test_start_index - embargo - 1
        val_start_index = val_end_index - required_validation_days + 1
        if val_start_index <= 0:
            raise ValueError("prequential_fold_plan_insufficient_validation_history")
        train_end_index = val_start_index - embargo - 1
        if train_end_index < 0:
            raise ValueError("prequential_fold_plan_insufficient_train_history")
        train_end = parsed_days[train_end_index]
        # The two embargoes already place the train cutoff before validation and
        # test. Anchor the rolling learning window at that cutoff, otherwise a
        # long multi-horizon label can make the requested train range empty.
        nominal_train_start = _shift_calendar_months(train_end, -int(train_window_months))
        train_candidates = [day for day in parsed_days if nominal_train_start <= day <= train_end]
        if not train_candidates:
            raise ValueError("prequential_fold_plan_insufficient_train_history")
        folds.append(
            {
                "fold_number": int(fold_number),
                "label_mature_cutoff": mature_cutoff.isoformat(),
                "embargo_trading_days": int(embargo),
                "test_week": {
                    "start": test_start.isoformat(),
                    "end": test_end.isoformat(),
                    "trading_days": [day.isoformat() for day in test_days],
                },
                "exact_split_date_ranges": {
                    "train": {"start": train_candidates[0].isoformat(), "end": train_end.isoformat()},
                    "val": {
                        "start": parsed_days[val_start_index].isoformat(),
                        "end": parsed_days[val_end_index].isoformat(),
                    },
                    "test": {"start": test_start.isoformat(), "end": test_end.isoformat()},
                },
            }
        )
    return folds


def build_post_oos_deployment_split_ranges(
    *,
    trading_days: Sequence[str],
    label_lookahead_trading_days: int,
    train_window_months: int,
    validation_trading_days: int = 5,
    test_trading_days: int = 5,
) -> JsonDict:
    """Build the latest-mature split used only for the post-OOS deployment refit.

    Prequential folds are the promotion examination. This contiguous split is
    not a second examination: it lets the final deployment model consume every
    currently mature row in its six-month window after that examination passes.
    """
    parsed_days = sorted({_parse_trading_day(value) for value in trading_days})
    lookahead = int(label_lookahead_trading_days)
    validation_days = int(validation_trading_days)
    test_days = int(test_trading_days)
    if lookahead <= 0 or validation_days <= 0 or test_days <= 0:
        raise ValueError("post_oos_deployment_split_invalid_positive_parameters")
    if len(parsed_days) <= lookahead + validation_days + test_days:
        raise ValueError("post_oos_deployment_split_insufficient_mature_calendar")

    mature_days = parsed_days[: len(parsed_days) - lookahead]
    test_start_index = len(mature_days) - test_days
    val_start_index = test_start_index - validation_days
    if val_start_index <= 0:
        raise ValueError("post_oos_deployment_split_insufficient_validation_history")
    test_start = mature_days[test_start_index]
    nominal_train_start = _shift_calendar_months(test_start, -int(train_window_months))
    train_days = [day for day in mature_days[:val_start_index] if day >= nominal_train_start]
    if not train_days:
        raise ValueError("post_oos_deployment_split_insufficient_train_history")
    return {
        "train": {"start": train_days[0].isoformat(), "end": train_days[-1].isoformat()},
        "val": {
            "start": mature_days[val_start_index].isoformat(),
            "end": mature_days[test_start_index - 1].isoformat(),
        },
        "test": {"start": test_start.isoformat(), "end": mature_days[-1].isoformat()},
    }


_PREQUENTIAL_RECIPE_KEYS: tuple[str, ...] = (
    "target_encoding",
    "risk_adjusted_label",
    "risk_adjusted_epsilon",
    "industry_neutral_label",
    "train_window_months",
    "val_window_months",
    "test_window_months",
    "sample_time_decay_enabled",
    "sample_time_decay_half_life_days",
    "sample_time_decay_weight_min",
    "sample_time_decay_weight_max",
    "market_state_weight_enabled",
    "market_state_weight_profile",
    "training_profile_id",
    "excluded_feature_groups",
    "excluded_features",
    "feature_scope_spec_by_trader",
    "label_spec_overrides_by_trader",
    "new_feature_coverage_gate_mode",
    "allow_experimental_research_label_families",
    "feature_set_version_override",
    "feature_cols_override",
    "lgbm_ranker_overrides",
    "lgbm_ranker_overrides_by_trader",
)


def _prequential_recipe_from_snapshot(snapshot: Mapping[str, object] | None) -> JsonDict:
    """Keep only runtime-supported recipe fields when replaying a historical recipe."""
    raw = _dict_or_empty(snapshot)
    if "feature_scope_spec_by_trader" not in raw:
        raw["feature_scope_spec_by_trader"] = _dict_or_empty(
            raw.get("feature_scope_by_trader")
        )
    return {key: raw[key] for key in _PREQUENTIAL_RECIPE_KEYS if key in raw}


def _prequential_effective_recipe_signature(recipe: Mapping[str, object]) -> str:
    """Canonicalize runtime-relevant defaults before deciding whether an OOS pair differs."""
    raw = _dict_or_empty(recipe)
    defaults: JsonDict = {
        "target_encoding": LGBM_TARGET_ENCODING_DEFAULT,
        "risk_adjusted_label": False,
        "risk_adjusted_epsilon": 0.005,
        "industry_neutral_label": True,
        "train_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
        "val_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS),
        "test_window_months": int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS),
        "sample_time_decay_enabled": bool(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED),
        "sample_time_decay_half_life_days": int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS),
        "sample_time_decay_weight_min": float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN),
        "sample_time_decay_weight_max": float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX),
        "market_state_weight_enabled": bool(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED),
        "market_state_weight_profile": str(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE),
        "excluded_feature_groups": [],
        "excluded_features": [],
        "feature_scope_spec_by_trader": {},
        "label_spec_overrides_by_trader": {},
        "new_feature_coverage_gate_mode": "strict",
        "allow_experimental_research_label_families": False,
        "feature_set_version_override": None,
        "feature_cols_override": None,
        "lgbm_ranker_overrides": {},
        "lgbm_ranker_overrides_by_trader": {},
    }
    # training_profile_id is audit metadata; the runner derives it from the effective inputs.
    effective = {key: raw.get(key, default) for key, default in defaults.items()}
    return json.dumps(effective, ensure_ascii=True, sort_keys=True, separators=(",", ":"), default=str)


_PREQUENTIAL_COMPARISON_MODE_RECIPE_DELTA = "recipe_delta_paired_v1"
_PREQUENTIAL_COMPARISON_MODE_WEEKLY_REFRESH = "weekly_refresh_vs_prior_week_hold_v1"
_PREQUENTIAL_COMPARISON_MODES = {
    _PREQUENTIAL_COMPARISON_MODE_RECIPE_DELTA,
    _PREQUENTIAL_COMPARISON_MODE_WEEKLY_REFRESH,
}


def _build_prior_week_hold_split_ranges(
    *,
    prior_fold: Mapping[str, object],
    candidate_fold: Mapping[str, object],
) -> JsonDict:
    """Hold the prior weekly model while preserving the candidate's exam window."""
    prior_ranges = _dict_or_empty(prior_fold.get("exact_split_date_ranges"))
    candidate_ranges = _dict_or_empty(candidate_fold.get("exact_split_date_ranges"))
    train = _dict_or_empty(prior_ranges.get("train"))
    val = _dict_or_empty(candidate_ranges.get("val"))
    test = _dict_or_empty(candidate_ranges.get("test"))
    if not train or not val or not test:
        raise ValueError("prequential_oos_prior_week_hold_split_missing")
    return _normalize_exact_split_date_ranges({"train": train, "val": val, "test": test})


def _prequential_test_metric_by_trader(result: Mapping[str, object]) -> JsonDict:
    """Extract only the fixed-TopK raw-selector metric used for promotion."""
    metrics: JsonDict = {}
    for raw_model in _list_or_empty(result.get("models")):
        model = _dict_or_empty(raw_model)
        trader_type = str(model.get("trader_type") or "").strip().lower()
        if not trader_type or not bool(model.get("success")):
            continue
        model_horizon_days = _int_or_default(model.get("horizon_days"), 0)
        promotion_horizon_days = int(
            STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER.get(
                trader_type,
                model_horizon_days,
            )
        )
        horizon_key = f"{promotion_horizon_days}d"
        test = _dict_or_empty(_dict_or_empty(model.get("future_return_diagnostics")).get("test"))
        promotion_metric = _dict_or_empty(test.get("promotion_metric"))
        if _int_or_default(promotion_metric.get("topk"), 0) != int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK):
            continue
        horizon = _dict_or_empty(_dict_or_empty(promotion_metric.get("by_horizon")).get(horizon_key))
        future_return = horizon.get("future_return_mean")
        future_excess = horizon.get("future_excess_return_vs_equal_weight_mean")
        count = _int_or_default(horizon.get("future_return_count"), 0)
        groups = _int_or_default(horizon.get("valid_group_count"), 0)
        if not isinstance(future_return, (int, float)) or not isinstance(future_excess, (int, float)):
            continue
        metric_payload: JsonDict = {
            "horizon_days": int(promotion_horizon_days),
            "model_horizon_days": int(model_horizon_days),
            "future_return_mean": float(future_return),
            "future_excess_return_vs_equal_weight_mean": float(future_excess),
            "future_return_count": int(count),
            "valid_group_count": int(groups),
        }
        for diagnostic_key in (
            "positive_rate",
            "q10_return",
            "max_loss",
            "avg_max_drawdown",
            "worst_max_drawdown",
            "drawdown_count",
            "turnover_rate",
            "turnover_transition_count",
            "evaluation_group_count",
            "coverage_ratio",
        ):
            diagnostic_value = horizon.get(diagnostic_key)
            if isinstance(diagnostic_value, (int, float)):
                metric_payload[diagnostic_key] = (
                    float(diagnostic_value)
                    if diagnostic_key
                    not in {
                        "drawdown_count",
                        "turnover_transition_count",
                        "evaluation_group_count",
                    }
                    else int(diagnostic_value)
                )
        metrics[trader_type] = metric_payload
    return metrics


def _prequential_missing_test_metric_reasons(
    result: Mapping[str, object],
    *,
    trader_types: Sequence[str],
) -> JsonDict:
    """Describe absent raw-selector test metrics without inventing a performance result."""
    models_by_trader = {
        str(model.get("trader_type") or "").strip().lower(): model
        for raw_model in _list_or_empty(result.get("models"))
        for model in [_dict_or_empty(raw_model)]
        if str(model.get("trader_type") or "").strip()
    }
    missing: JsonDict = {}
    for raw_trader_type in trader_types:
        trader_type = str(raw_trader_type).strip().lower()
        if not trader_type:
            continue
        model = _dict_or_empty(models_by_trader.get(trader_type))
        if not model or not bool(model.get("success")):
            missing[trader_type] = "model_not_successful"
            continue
        diagnostics = _dict_or_empty(model.get("future_return_diagnostics"))
        test = _dict_or_empty(diagnostics.get("test"))
        if not test:
            missing[trader_type] = "missing_test_diagnostics"
            continue
        promotion_metric = _dict_or_empty(test.get("promotion_metric"))
        if not promotion_metric:
            missing[trader_type] = "missing_promotion_topk_metric"
            continue
        if _int_or_default(promotion_metric.get("topk"), 0) != int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK):
            missing[trader_type] = "promotion_topk_mismatch"
            continue
        model_horizon_days = _int_or_default(model.get("horizon_days"), 0)
        promotion_horizon_days = int(
            STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER.get(
                trader_type,
                model_horizon_days,
            )
        )
        horizon_key = f"{promotion_horizon_days}d"
        horizon = _dict_or_empty(_dict_or_empty(promotion_metric.get("by_horizon")).get(horizon_key))
        if not horizon:
            missing[trader_type] = f"missing_test_promotion_horizon_diagnostics:{promotion_horizon_days}d"
            continue
        if not isinstance(horizon.get("future_return_mean"), (int, float)) or not isinstance(
            horizon.get("future_excess_return_vs_equal_weight_mean"),
            (int, float),
        ):
            missing[trader_type] = "missing_test_metrics"
    return missing


def _build_prequential_weekly_oos_fold_context(
    *,
    trading_days: Sequence[str],
    label_lookahead_trading_days: int,
    candidate_train_months: int,
    incumbent_train_months: int,
    comparison_mode: str,
) -> tuple[list[JsonDict], list[JsonDict], JsonDict, str] | JsonDict:
    """Resolve one OOS group's strict folds plus its broader reusable fact range."""

    try:
        if comparison_mode == _PREQUENTIAL_COMPARISON_MODE_WEEKLY_REFRESH:
            refresh_plan = _build_prequential_weekly_fold_plan(
                trading_days=trading_days,
                label_lookahead_trading_days=int(label_lookahead_trading_days),
                train_window_months=int(candidate_train_months),
                fold_count=5,
            )
            candidate_fold_plan: list[JsonDict] = []
            incumbent_fold_plan: list[JsonDict] = []
            for fold_number, (prior_fold, raw_candidate_fold) in enumerate(
                zip(refresh_plan[:-1], refresh_plan[1:], strict=True),
                start=1,
            ):
                candidate_fold = dict(raw_candidate_fold)
                candidate_fold["fold_number"] = int(fold_number)
                candidate_fold_plan.append(candidate_fold)
                held_fold = dict(candidate_fold)
                held_fold["exact_split_date_ranges"] = _build_prior_week_hold_split_ranges(
                    prior_fold=prior_fold,
                    candidate_fold=candidate_fold,
                )
                held_fold["held_training_anchor"] = {
                    "fold_number": _int_or_default(prior_fold.get("fold_number"), 0),
                    "train_end": str(_dict_or_empty(_dict_or_empty(prior_fold.get("exact_split_date_ranges")).get("train")).get("end") or ""),
                }
                incumbent_fold_plan.append(held_fold)
        else:
            candidate_fold_plan = _build_prequential_weekly_fold_plan(
                trading_days=trading_days,
                label_lookahead_trading_days=int(label_lookahead_trading_days),
                train_window_months=int(candidate_train_months),
            )
            incumbent_fold_plan = _build_prequential_weekly_fold_plan(
                trading_days=trading_days,
                label_lookahead_trading_days=int(label_lookahead_trading_days),
                train_window_months=int(incumbent_train_months),
            )
    except (TypeError, ValueError) as exc:
        return {"status": "blocked", "reason": f"prequential_oos_fold_plan_invalid:{exc}"}
    if len(candidate_fold_plan) != len(incumbent_fold_plan):
        return {"status": "blocked", "reason": "prequential_oos_fold_count_mismatch"}

    canonical_split_ranges_by_fold: list[JsonDict] = []
    for candidate_fold, incumbent_fold in zip(candidate_fold_plan, incumbent_fold_plan, strict=True):
        candidate_split_ranges = _dict_or_empty(candidate_fold.get("exact_split_date_ranges"))
        incumbent_split_ranges = _dict_or_empty(incumbent_fold.get("exact_split_date_ranges"))
        if not candidate_split_ranges or not incumbent_split_ranges:
            return {"status": "blocked", "reason": "prequential_oos_fold_payload_invalid"}
        candidate_val = _dict_or_empty(candidate_split_ranges.get("val"))
        incumbent_val = _dict_or_empty(incumbent_split_ranges.get("val"))
        candidate_test = _dict_or_empty(candidate_split_ranges.get("test"))
        incumbent_test = _dict_or_empty(incumbent_split_ranges.get("test"))
        same_exam_ranges = candidate_val == incumbent_val and candidate_test == incumbent_test
        same_training_ranges = _dict_or_empty(candidate_split_ranges.get("train")) == _dict_or_empty(incumbent_split_ranges.get("train"))
        if not same_exam_ranges or (comparison_mode == _PREQUENTIAL_COMPARISON_MODE_RECIPE_DELTA and not same_training_ranges):
            return {"status": "blocked", "reason": "prequential_oos_exam_window_mismatch"}
        canonical_split_ranges_by_fold.extend([dict(candidate_split_ranges), dict(incumbent_split_ranges)])

    prequential_fact_ranges: JsonDict = {}
    for split in ("train", "val", "test"):
        boundaries = [_dict_or_empty(ranges.get(split)) for ranges in canonical_split_ranges_by_fold]
        starts = [str(boundary.get("start") or "") for boundary in boundaries]
        ends = [str(boundary.get("end") or "") for boundary in boundaries]
        if not starts or not ends or any(not value for value in [*starts, *ends]):
            return {"status": "blocked", "reason": "prequential_oos_fold_payload_invalid"}
        prequential_fact_ranges[split] = {"start": min(starts), "end": max(ends)}
    shared_dataset_source_start = str(_dict_or_empty(prequential_fact_ranges.get("train")).get("start") or "")
    if not shared_dataset_source_start:
        return {"status": "blocked", "reason": "prequential_oos_shared_source_start_missing"}
    return candidate_fold_plan, incumbent_fold_plan, prequential_fact_ranges, shared_dataset_source_start


def prepare_prequential_oos_market_env_input_binding(
    *,
    trading_days: Sequence[str],
    label_lookahead_trading_days: Sequence[int],
    candidate_recipe: Mapping[str, object],
    incumbent_recipe: Mapping[str, object],
    comparison_mode: str,
    market_env_source_scope: str = "formal_registry",
    market_env_shadow_binding: Mapping[str, object] | None = None,
    evidence_id: str = "",
    pinned_market_env_model_version_id: str = "",
) -> tuple[PrequentialMarketEnvInputBinding | None, JsonDict]:
    """Freeze one PIT MarketEnv facts frame shared by every maturity group."""
    candidate = _prequential_recipe_from_snapshot(candidate_recipe)
    incumbent = _prequential_recipe_from_snapshot(incumbent_recipe)
    candidate_train_months = _int_or_default(
        candidate.get("train_window_months"),
        int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
    )
    incumbent_train_months = _int_or_default(
        incumbent.get("train_window_months"),
        int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
    )
    all_fold_ranges: list[JsonDict] = []
    train_cutoffs: list[str] = []
    for lookahead in sorted({int(value) for value in label_lookahead_trading_days if int(value) > 0}):
        fold_context = _build_prequential_weekly_oos_fold_context(
            trading_days=trading_days,
            label_lookahead_trading_days=lookahead,
            candidate_train_months=candidate_train_months,
            incumbent_train_months=incumbent_train_months,
            comparison_mode=str(comparison_mode),
        )
        if isinstance(fold_context, dict):
            return None, {
                "status": "blocked",
                "reason": str(fold_context.get("reason") or "prequential_oos_fold_plan_invalid"),
            }
        candidate_folds, incumbent_folds, _, _ = fold_context
        for candidate_fold, incumbent_fold in zip(candidate_folds, incumbent_folds, strict=True):
            candidate_ranges = _dict_or_empty(candidate_fold.get("exact_split_date_ranges"))
            incumbent_ranges = _dict_or_empty(incumbent_fold.get("exact_split_date_ranges"))
            all_fold_ranges.extend([candidate_ranges, incumbent_ranges])
            for ranges in (candidate_ranges, incumbent_ranges):
                train_end = str(_dict_or_empty(ranges.get("train")).get("end") or "")
                if not train_end:
                    return None, {"status": "blocked", "reason": "prequential_oos_train_cutoff_missing"}
                train_cutoffs.append(train_end)
    if not all_fold_ranges or not train_cutoffs:
        return None, {"status": "blocked", "reason": "prequential_oos_fold_ranges_missing"}

    split_boundaries = [
        _dict_or_empty(raw_ranges.get(split))
        for raw_ranges in all_fold_ranges
        for split in ("train", "val", "test")
    ]
    required_start = min(str(item.get("start") or "") for item in split_boundaries)
    required_oos_end = max(str(item.get("end") or "") for item in split_boundaries)
    if not trading_days:
        return None, {"status": "blocked", "reason": "prequential_oos_trading_days_missing"}
    # The shared dataset scan reads every frozen snapshot before applying fold splits.
    # Bind facts through that frozen source end; fold plans still constrain model samples.
    frozen_data_end = max(_parse_trading_day(str(value)) for value in trading_days).isoformat()
    required_end = max(required_oos_end, frozen_data_end)
    pit_cutoff = min(train_cutoffs)
    if not required_start or not required_end or required_start > pit_cutoff:
        return None, {"status": "blocked", "reason": "prequential_oos_market_env_range_invalid"}

    from zservices.market_env.daily_facts_runtime import (
        build_market_env_daily_facts_frame_for_model_version,
        build_market_env_daily_facts_frame_for_shadow_manifest,
        resolve_market_env_model_context_for_as_of,
    )

    source_scope = str(market_env_source_scope or "").strip()
    if source_scope not in {"formal_registry", "research_only_shadow"}:
        return None, {"status": "blocked", "reason": "prequential_oos_market_env_source_scope_invalid"}
    shadow_identity: JsonDict = {}
    model_identity: JsonDict = {}
    if source_scope == "formal_registry":
        if market_env_shadow_binding is not None:
            return None, {"status": "blocked", "reason": "formal_oos_shadow_binding_forbidden"}
        pinned_version_id = str(pinned_market_env_model_version_id or "").strip()
        if pinned_version_id:
            from zservices.market_env.daily_facts_runtime import resolve_market_env_model_context

            model_context = resolve_market_env_model_context(pinned_version_id)
            fit_end = str(model_context.get("model_training_sample_end_date") or "").strip()
            try:
                if str(model_context.get("status") or "") == "ready" and (
                    not fit_end or date.fromisoformat(fit_end) > date.fromisoformat(pit_cutoff)
                ):
                    model_context = {
                        "status": "market_env_pit_model_unavailable",
                        "reason": "pinned_market_env_fit_end_after_pit_cutoff",
                    }
            except ValueError:
                model_context = {
                    "status": "market_env_pit_model_unavailable",
                    "reason": "pinned_market_env_fit_end_invalid",
                }
        else:
            model_context = resolve_market_env_model_context_for_as_of(pit_cutoff)
        if str(model_context.get("status") or "") != "ready":
            return None, {
                "status": "blocked",
                "reason": "prequential_oos_pit_market_env_model_unavailable",
                "pit_cutoff": pit_cutoff,
                "model_context_status": str(model_context.get("status") or "missing_status"),
            }
        model_identity = {
            "model_created_at": str(model_context.get("model_created_at") or ""),
            "model_content_sha256": str(model_context.get("model_content_sha256") or ""),
        }
        model_version_id = str(model_context.get("model_version_id") or "").strip()
        fit_end = str(model_context.get("model_training_sample_end_date") or "").strip()
        try:
            if not model_version_id or not fit_end or date.fromisoformat(fit_end) > date.fromisoformat(pit_cutoff):
                raise ValueError("market_env_fit_cutoff_invalid")
            frame, facts_meta = build_market_env_daily_facts_frame_for_model_version(
                model_version_id=model_version_id,
                index_symbol="000001.SH",
                as_of_date=required_end,
                lookback_days=120,
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            return None, {
                "status": "blocked",
                "reason": f"prequential_oos_market_env_facts_build_failed:{exc}",
                "market_env_model_version_id": model_version_id,
            }
    else:
        binding = dict(market_env_shadow_binding or {})
        manifest_path = str(binding.get("manifest_path") or "").strip()
        manifest_sha256 = str(binding.get("manifest_sha256") or "").strip().lower()
        model_sha256 = str(binding.get("model_sha256") or "").strip().lower()
        index_sha256 = str(binding.get("index_sha256") or "").strip().lower()
        digests = (manifest_sha256, model_sha256, index_sha256)
        try:
            if not evidence_id or not manifest_path or any(len(value) != 64 for value in digests):
                raise ValueError("research_only_oos_shadow_binding_incomplete")
            for value in digests:
                int(value, 16)
            frame, facts_meta = build_market_env_daily_facts_frame_for_shadow_manifest(
                evidence_id=evidence_id,
                manifest_path=manifest_path,
                expected_manifest_sha256=manifest_sha256,
                expected_model_sha256=model_sha256,
                expected_index_sha256=index_sha256,
                pit_cutoff_date=pit_cutoff,
                index_symbol="000001.SH",
                as_of_date=required_end,
                lookback_days=120,
            )
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            return None, {
                "status": "blocked",
                "reason": f"prequential_oos_shadow_market_env_facts_build_failed:{exc}",
                "pit_cutoff": pit_cutoff,
            }
        model_version_id = str(facts_meta.get("model_version_id") or "").strip()
        fit_end = str(facts_meta.get("model_fit_end_date") or "").strip()
        shadow_identity = {
            "shadow_manifest_sha256": manifest_sha256,
            "shadow_model_sha256": model_sha256,
            "source_index_sha256": index_sha256,
            "model_feature_profile": str(facts_meta.get("model_feature_profile") or ""),
        }
        try:
            if (
                str(facts_meta.get("model_source_scope") or "") != "research_only_shadow"
                or not model_version_id
                or not fit_end
                or date.fromisoformat(fit_end) > date.fromisoformat(pit_cutoff)
                or not shadow_identity["model_feature_profile"]
                or str(facts_meta.get("shadow_manifest_sha256") or "").lower() != manifest_sha256
                or str(facts_meta.get("shadow_model_sha256") or "").lower() != model_sha256
                or str(facts_meta.get("source_index_sha256") or "").lower() != index_sha256
            ):
                raise ValueError("research_only_oos_shadow_identity_invalid")
        except (TypeError, ValueError) as exc:
            return None, {
                "status": "blocked",
                "reason": f"prequential_oos_shadow_market_env_identity_invalid:{exc}",
                "pit_cutoff": pit_cutoff,
            }
    if str(facts_meta.get("status") or "") != "ready" or frame.empty:
        return None, {
            "status": "blocked",
            "reason": "prequential_oos_market_env_facts_unavailable",
            "facts_status": str(facts_meta.get("status") or "missing_status"),
            "market_env_model_version_id": model_version_id,
        }
    if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.name != "trade_date":
        return None, {"status": "blocked", "reason": "prequential_oos_market_env_trade_date_index_invalid"}
    if "market_env_model_version_id" not in frame.columns:
        return None, {"status": "blocked", "reason": "prequential_oos_market_env_version_column_missing"}

    normalized_frame = frame.copy(deep=True).sort_index()
    normalized_frame.index = pd.to_datetime(normalized_frame.index, errors="coerce").normalize()
    normalized_frame = normalized_frame.loc[normalized_frame.index.notna()]
    actual_versions = {
        str(value).strip()
        for value in normalized_frame["market_env_model_version_id"].dropna().tolist()
        if str(value).strip()
    }
    if actual_versions != {model_version_id}:
        return None, {
            "status": "blocked",
            "reason": "prequential_oos_market_env_model_version_mismatch",
            "market_env_model_version_id": model_version_id,
            "actual_model_version_ids": sorted(actual_versions),
        }
    required_dates = sorted(
        day.isoformat()
        for day in {_parse_trading_day(value) for value in trading_days}
        if required_start <= day.isoformat() <= required_end
    )
    available_dates = {pd.Timestamp(value).date().isoformat() for value in normalized_frame.index}
    missing_dates = [value for value in required_dates if value not in available_dates]
    if missing_dates:
        return None, {
            "status": "blocked",
            "reason": "prequential_oos_market_env_facts_date_gap",
            "missing_required_date_count": len(missing_dates),
            "first_missing_required_date": missing_dates[0],
            "last_missing_required_date": missing_dates[-1],
            "market_env_model_version_id": model_version_id,
        }
    actual_start = pd.Timestamp(normalized_frame.index.min()).date().isoformat()
    actual_end = pd.Timestamp(normalized_frame.index.max()).date().isoformat()
    if actual_start > required_start or actual_end < required_end:
        return None, {
            "status": "blocked",
            "reason": "prequential_oos_market_env_facts_range_not_covered",
            "required_start_date": required_start,
            "required_end_date": required_end,
            "actual_start_date": actual_start,
            "actual_end_date": actual_end,
        }
    canonical_csv = normalized_frame.to_csv(
        index=True,
        date_format="%Y-%m-%d",
        float_format="%.17g",
        lineterminator="\n",
    )
    identity: JsonDict = {
        "identity_schema": "selector_prequential_market_env_input_v2_source_scope",
        "model_source_scope": source_scope,
        "market_env_model_version_id": model_version_id,
        "model_fit_end_date": fit_end,
        "pit_training_cutoff_date": pit_cutoff,
        "index_symbol": "000001.SH",
        "required_range_start_date": required_start,
        "required_range_end_date": required_end,
        "facts_range_start_date": actual_start,
        "facts_range_end_date": actual_end,
        "facts_lookback_days": 120,
        "required_trading_date_count": len(required_dates),
        "covered_required_trading_date_count": len(required_dates),
        "content_sha256": hashlib.sha256(canonical_csv.encode("utf-8")).hexdigest(),
        **model_identity,
        **shadow_identity,
    }
    return PrequentialMarketEnvInputBinding(frame=normalized_frame, identity=identity), {
        "status": "ready",
        **identity,
    }


def build_prequential_weekly_oos_evidence(
    *,
    runtime_dir: Path,
    model_dir: Path,
    evidence_id: str,
    trading_days: Sequence[str],
    label_lookahead_trading_days: int,
    candidate_recipe: Mapping[str, object],
    incumbent_recipe: Mapping[str, object],
    trader_types: Sequence[str],
    max_date_yyyymmdd: str,
    train_runner: Callable[..., JsonDict] | None = None,
    comparison_mode: str = _PREQUENTIAL_COMPARISON_MODE_RECIPE_DELTA,
    market_env_model_version_id: str = "",
    market_env_input_binding: PrequentialMarketEnvInputBinding | None = None,
) -> JsonDict:
    """Run isolated, paired weekly OOS comparisons before deployment training.

    This is a selector-only raw posterior check. It neither reads nor writes the
    selector registry and cannot be presented as an end-to-end RL promotion.
    Recipe research compares two locked formal recipes. The weekly production
    path instead compares a latest-mature retrain with the prior-week hold
    under one locked recipe; legacy manifests are read-only evidence.
    """
    requested_traders = [str(value).strip().lower() for value in trader_types if str(value).strip()]
    if not requested_traders:
        return {"status": "blocked", "reason": "prequential_oos_trader_scope_missing"}
    candidate = _prequential_recipe_from_snapshot(candidate_recipe)
    incumbent = _prequential_recipe_from_snapshot(incumbent_recipe)
    formal_horizons = _default_lgbm_trader_horizon_days()
    expected_lookahead_by_trader: dict[str, int] = {}
    for trader in requested_traders:
        horizon_days = int(formal_horizons.get(trader, 0))
        if horizon_days <= 0:
            return {
                "status": "blocked",
                "reason": f"prequential_oos_unknown_trader:{trader}",
            }
        recipe_lookaheads = [
            resolve_ranker_label_lookahead_trading_days(
                trader_type=trader,
                horizon_days=horizon_days,
                entry_delay_days=1,
                label_spec_overrides=_dict_or_empty(_dict_or_empty(recipe.get("label_spec_overrides_by_trader")).get(trader)),
            )
            for recipe in (candidate, incumbent)
        ]
        expected_lookahead_by_trader[trader] = max(recipe_lookaheads)
    expected_lookahead = max(expected_lookahead_by_trader.values())
    if int(label_lookahead_trading_days) != expected_lookahead:
        scope = ",".join(requested_traders)
        return {
            "status": "blocked",
            "reason": (f"prequential_oos_label_lookahead_contract_mismatch:{scope}:expected={expected_lookahead}:actual={int(label_lookahead_trading_days)}"),
            "expected_label_lookahead_trading_days_by_trader": expected_lookahead_by_trader,
        }
    resolved_comparison_mode = str(comparison_mode or "").strip()
    if resolved_comparison_mode not in _PREQUENTIAL_COMPARISON_MODES:
        return {"status": "blocked", "reason": "prequential_oos_comparison_mode_invalid"}
    if not incumbent:
        return {"status": "blocked", "reason": "prequential_oos_incumbent_recipe_missing"}
    for role, recipe in (("candidate", candidate), ("incumbent", incumbent)):
        recipe_deviation = validate_stock_selection_lgbm_formal_recipe(recipe)
        if recipe_deviation:
            return {
                "status": "blocked",
                "reason": f"prequential_oos_{role}_{recipe_deviation}",
                "scope": "selector_raw_posterior_only",
                "candidate_recipe": dict(candidate),
                "incumbent_recipe": dict(incumbent),
            }
    recipes_identical = _prequential_effective_recipe_signature(candidate) == _prequential_effective_recipe_signature(incumbent)
    if resolved_comparison_mode == _PREQUENTIAL_COMPARISON_MODE_RECIPE_DELTA and recipes_identical:
        return {
            "status": "blocked",
            "reason": "prequential_oos_recipe_identical",
            "scope": "selector_raw_posterior_only",
            "candidate_recipe": dict(candidate),
            "incumbent_recipe": dict(incumbent),
        }
    if resolved_comparison_mode == _PREQUENTIAL_COMPARISON_MODE_WEEKLY_REFRESH and not recipes_identical:
        return {
            "status": "blocked",
            "reason": "prequential_oos_weekly_refresh_requires_identical_recipe",
            "scope": "selector_raw_posterior_only",
            "candidate_recipe": dict(candidate),
            "incumbent_recipe": dict(incumbent),
        }
    candidate_train_months = _int_or_default(
        candidate.get("train_window_months"),
        int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
    )
    incumbent_train_months = _int_or_default(
        incumbent.get("train_window_months"),
        int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS),
    )
    fold_context = _build_prequential_weekly_oos_fold_context(
        trading_days=trading_days,
        label_lookahead_trading_days=int(label_lookahead_trading_days),
        candidate_train_months=int(candidate_train_months),
        incumbent_train_months=int(incumbent_train_months),
        comparison_mode=resolved_comparison_mode,
    )
    if isinstance(fold_context, dict):
        return fold_context
    candidate_fold_plan, incumbent_fold_plan, prequential_fact_ranges, shared_dataset_source_start = fold_context

    binding = market_env_input_binding
    if binding is None:
        binding, binding_result = prepare_prequential_oos_market_env_input_binding(
            trading_days=trading_days,
            label_lookahead_trading_days=[int(label_lookahead_trading_days)],
            candidate_recipe=candidate,
            incumbent_recipe=incumbent,
            comparison_mode=resolved_comparison_mode,
        )
        if binding is None:
            return {
                "status": "blocked",
                "reason": str(binding_result.get("reason") or "prequential_oos_market_env_input_unavailable"),
                "market_env_input_preflight": dict(binding_result),
                "scope": "selector_raw_posterior_only",
            }
    market_env_identity = dict(binding.identity)
    bound_market_env_version_id = str(market_env_identity.get("market_env_model_version_id") or "").strip()
    try:
        fit_end = date.fromisoformat(str(market_env_identity.get("model_fit_end_date") or ""))
        required_start = date.fromisoformat(str(market_env_identity.get("required_range_start_date") or ""))
        required_end = date.fromisoformat(str(market_env_identity.get("required_range_end_date") or ""))
        actual_start = date.fromisoformat(str(market_env_identity.get("facts_range_start_date") or ""))
        actual_end = date.fromisoformat(str(market_env_identity.get("facts_range_end_date") or ""))
        group_start = min(
            date.fromisoformat(str(_dict_or_empty(prequential_fact_ranges.get(split)).get("start") or ""))
            for split in ("train", "val", "test")
        )
        group_end = max(
            date.fromisoformat(str(_dict_or_empty(prequential_fact_ranges.get(split)).get("end") or ""))
            for split in ("train", "val", "test")
        )
        fold_train_cutoffs = [
            date.fromisoformat(
                str(_dict_or_empty(_dict_or_empty(fold.get("exact_split_date_ranges")).get("train")).get("end") or "")
            )
            for fold in [*candidate_fold_plan, *incumbent_fold_plan]
        ]
    except (TypeError, ValueError):
        return {
            "status": "blocked",
            "reason": "prequential_oos_market_env_input_identity_invalid",
            "scope": "selector_raw_posterior_only",
        }
    frame_versions = (
        {
            str(value).strip()
            for value in binding.frame["market_env_model_version_id"].dropna().tolist()
            if str(value).strip()
        }
        if "market_env_model_version_id" in binding.frame.columns
        else set()
    )
    binding_digest = hashlib.sha256(
        binding.frame.sort_index()
        .to_csv(
            index=True,
            date_format="%Y-%m-%d",
            float_format="%.17g",
            lineterminator="\n",
        )
        .encode("utf-8")
    ).hexdigest()
    required_group_dates = {
        day.isoformat()
        for day in {_parse_trading_day(value) for value in trading_days}
        if group_start <= day <= group_end
    }
    frame_dates = {
        pd.Timestamp(value).date().isoformat()
        for value in binding.frame.index
        if not pd.isna(value)
    }
    if (
        not bound_market_env_version_id
        or market_env_identity.get("identity_schema") != "selector_prequential_market_env_input_v2_source_scope"
        or market_env_identity.get("index_symbol") != "000001.SH"
        or frame_versions != {bound_market_env_version_id}
        or not fold_train_cutoffs
        or fit_end > min(fold_train_cutoffs)
        or required_start > group_start
        or required_end < group_end
        or actual_start > group_start
        or actual_end < group_end
        or not required_group_dates.issubset(frame_dates)
        or len(str(market_env_identity.get("content_sha256") or "")) != 64
        or binding_digest != str(market_env_identity.get("content_sha256") or "")
    ):
        return {
            "status": "blocked",
            "reason": "prequential_oos_market_env_input_binding_invalid",
            "scope": "selector_raw_posterior_only",
        }
    _ = market_env_model_version_id
    runner_impl: Callable[..., JsonDict] = train_runner or _train_lgbm_ranker_models_from_ssot_daily_snapshots
    from zservices.market_env.daily_facts_runtime import use_bound_market_env_daily_facts_frames

    def _run_with_bound_market_env_facts(**kwargs: object) -> JsonDict:
        with use_bound_market_env_daily_facts_frames(
            frames={("000001.SH", bound_market_env_version_id): binding.frame},
        ):
            return runner_impl(**kwargs)

    runner: Callable[..., JsonDict] = _run_with_bound_market_env_facts
    evidence_root = Path(runtime_dir) / "stock_selector_prequential_oos" / str(evidence_id)
    evidence_root.mkdir(parents=True, exist_ok=True)
    binding_digest = str(market_env_identity.get("content_sha256") or "")
    snapshot_generation = _read_prequential_snapshot_generation_identity()
    checkpoint_identity: JsonDict = {
        "identity_schema": "selector_prequential_oos_run_v1",
        "evidence_id": str(evidence_id),
        "candidate_recipe_signature": _prequential_effective_recipe_signature(candidate),
        "incumbent_recipe_signature": _prequential_effective_recipe_signature(incumbent),
        "trader_types": list(requested_traders),
        "trading_days": [str(value) for value in trading_days],
        "label_lookahead_trading_days": int(label_lookahead_trading_days),
        "max_date_yyyymmdd": str(max_date_yyyymmdd),
        "comparison_mode": resolved_comparison_mode,
        "snapshot_generation": dict(snapshot_generation),
        "market_env_input_identity": dict(market_env_identity),
        "market_env_binding_digest": binding_digest,
        "candidate_fold_plan": [dict(item) for item in candidate_fold_plan],
        "incumbent_fold_plan": [dict(item) for item in incumbent_fold_plan],
        "prequential_fact_ranges": dict(prequential_fact_ranges),
        "shared_dataset_source_start": str(shared_dataset_source_start),
    }
    snapshot_generation_key = _prequential_oos_snapshot_generation_key(snapshot_generation)
    if not snapshot_generation_key:
        return {
            "status": "blocked",
            "reason": "prequential_oos_snapshot_generation_unavailable",
            "snapshot_generation": dict(snapshot_generation),
            "scope": "selector_raw_posterior_only",
        }
    checkpoint_path = _prequential_oos_run_checkpoint_path(
        evidence_root=evidence_root,
        snapshot_generation=snapshot_generation,
    )
    existing_checkpoint = (
        _prequential_oos_read_checkpoint(checkpoint_path)
        if checkpoint_path.is_file()
        else None
    )
    if checkpoint_path.is_file() and existing_checkpoint is None:
        return {
            "status": "blocked",
            "reason": "prequential_oos_checkpoint_corrupt",
            "checkpoint_path": str(checkpoint_path.as_posix()),
            "scope": "selector_raw_posterior_only",
        }
    checkpoint_digest = _prequential_oos_stable_sha256(checkpoint_identity)
    if existing_checkpoint is not None:
        if (
            existing_checkpoint.get("schema_version") != _PREQUENTIAL_OOS_CHECKPOINT_SCHEMA_VERSION
            or str(existing_checkpoint.get("identity_digest") or "") != checkpoint_digest
        ):
            return {
                "status": "blocked",
                "reason": "prequential_oos_checkpoint_identity_mismatch",
                "checkpoint_path": str(checkpoint_path.as_posix()),
                "scope": "selector_raw_posterior_only",
            }
        completed_evidence_path = str(existing_checkpoint.get("evidence_path") or "").strip()
        if str(existing_checkpoint.get("status") or "") == "completed" and completed_evidence_path:
            completed_evidence = _prequential_oos_read_checkpoint(Path(completed_evidence_path))
            if completed_evidence and str(completed_evidence.get("evidence_id") or "") == str(evidence_id):
                completed_evidence["evidence_path"] = completed_evidence_path
                completed_evidence["resumed_from_checkpoint"] = True
                return completed_evidence
        checkpoint = dict(existing_checkpoint)
        if str(checkpoint.get("status") or "").lower() == "blocked":
            checkpoint["status"] = "running"
            checkpoint.pop("terminal_reason", None)
            checkpoint.pop("terminalized_at_utc", None)
            checkpoint.pop("terminal_source", None)
    else:
        checkpoint = {
            "schema_version": _PREQUENTIAL_OOS_CHECKPOINT_SCHEMA_VERSION,
            "identity_digest": checkpoint_digest,
            "identity": checkpoint_identity,
            "status": "running",
            "fact_cache_seed": {},
            "folds": {},
        }

    def _persist_checkpoint() -> None:
        _prequential_oos_write_checkpoint(checkpoint_path, checkpoint)

    def _finish_blocked_checkpoint(*, reason: str) -> None:
        checkpoint["status"] = "blocked"
        checkpoint["terminal_reason"] = str(reason)
        _persist_checkpoint()

    def _persist_runner_result(
        *,
        result: Mapping[str, object],
        result_path: Path,
        require_dataset_cache: bool,
    ) -> JsonDict:
        payload = _dict_or_empty(result)
        if not bool(payload.get("success")):
            return payload
        _prequential_oos_write_checkpoint(result_path, payload)
        artifact_paths = _prequential_oos_phase_artifact_paths(
            payload, require_dataset_cache=require_dataset_cache, indexed_paths=[str(result_path)],
        )
        return {
            "success": True,
            "completed": True,
            "result_path": str(result_path.as_posix()),
            "artifact_paths": artifact_paths,
        }

    def _run_prequential_phase(**kwargs: object) -> JsonDict:
        try:
            return _dict_or_empty(runner(**kwargs))
        except (OSError, ValueError) as exc:
            return {"success": False, "error": str(exc)}

    _persist_checkpoint()
    incumbent_encoding_kwargs: JsonDict = (
        {"research_only_target_encoding_enabled": True}
        if str(incumbent.get("target_encoding") or LGBM_TARGET_ENCODING_DEFAULT)
        != LGBM_TARGET_ENCODING_DEFAULT
        else {}
    )
    candidate_encoding_kwargs: JsonDict = (
        {"research_only_target_encoding_enabled": True}
        if str(candidate.get("target_encoding") or LGBM_TARGET_ENCODING_DEFAULT)
        != LGBM_TARGET_ENCODING_DEFAULT
        else {}
    )
    fact_cache_seed_specs: list[tuple[str, JsonDict, JsonDict]] = [
        ("incumbent", incumbent, incumbent_encoding_kwargs),
    ]
    if not recipes_identical:
        fact_cache_seed_specs.append(("candidate", candidate, candidate_encoding_kwargs))
    fact_cache_seed_jobs: JsonRows = []
    for recipe_role, seed_recipe, seed_encoding_kwargs in fact_cache_seed_specs:
        fact_cache_seed_run_id = f"{evidence_id}__fact_cache_seed__{recipe_role}"
        fact_cache_state = _dict_or_empty(
            _dict_or_empty(checkpoint.get("fact_cache_seed")).get(recipe_role)
        )
        fact_cache_seed_result = _prequential_oos_checkpoint_result(
            fact_cache_state, expected_job_id=fact_cache_seed_run_id,
        )
        resumed_from_checkpoint = fact_cache_seed_result is not None
        if fact_cache_seed_result is None:
            fact_cache_seed_result = _run_prequential_phase(
                runtime_dir=evidence_root / f"fact_cache_seed_{recipe_role}_runtime",
                model_dir=evidence_root / f"fact_cache_seed_{recipe_role}_models",
                job_id=fact_cache_seed_run_id,
                as_of_date=str(_dict_or_empty(prequential_fact_ranges.get("test")).get("end") or ""),
                trader_types=list(requested_traders),
                max_date_yyyymmdd_override=str(max_date_yyyymmdd),
                stock_behavior_allow_refresh=False,
                exact_split_date_ranges=dict(prequential_fact_ranges),
                shared_dataset_cache_run_id=fact_cache_seed_run_id,
                shared_dataset_checkpoint_path=_prequential_oos_shared_scan_checkpoint_path(
                    evidence_root=evidence_root,
                    phase_id=f"fact_cache_seed:{recipe_role}:snapshot:{snapshot_generation_key}",
                ),
                shared_dataset_source_start_yyyymmdd=shared_dataset_source_start.replace("-", ""),
                allow_overlapping_exact_split_ranges_for_fact_cache_seed=True,
                market_env_model_version_id=bound_market_env_version_id,
                **seed_encoding_kwargs,
                **seed_recipe,
            )
            if bool(fact_cache_seed_result.get("success")):
                phase = _persist_runner_result(
                    result=fact_cache_seed_result,
                    result_path=evidence_root / f"fact_cache_seed_{recipe_role}_result.json",
                    require_dataset_cache=True,
                )
                fact_cache_states = checkpoint.setdefault("fact_cache_seed", {})
                if isinstance(fact_cache_states, dict):
                    fact_cache_states[recipe_role] = phase
                _persist_checkpoint()
        fact_cache_seed_job = {
            "job_id": fact_cache_seed_run_id,
            "recipe_role": recipe_role,
            "success": bool(fact_cache_seed_result.get("success")),
            "resumed_from_checkpoint": bool(resumed_from_checkpoint),
        }
        fact_cache_seed_jobs.append(fact_cache_seed_job)
        if not bool(fact_cache_seed_result.get("success")):
            checkpoint["last_error"] = {
                "phase": "fact_cache_seed",
                "recipe_role": recipe_role,
                "error": str(fact_cache_seed_result.get("error") or "fact_cache_seed_failed"),
            }
            fact_cache_seed_error = str(
                fact_cache_seed_result.get("error") or "fact_cache_seed_failed"
            )
            _finish_blocked_checkpoint(
                reason="prequential_oos_fact_cache_seed_failed",
            )
            return {
                "status": "blocked",
                "reason": "prequential_oos_fact_cache_seed_failed",
                "scope": "selector_raw_posterior_only",
                "fact_cache_seed": {
                    **fact_cache_seed_job,
                    "exact_split_date_ranges": dict(prequential_fact_ranges),
                    "shared_dataset_source_start": shared_dataset_source_start,
                    "error": fact_cache_seed_error,
                },
                "checkpoint_path": str(checkpoint_path.as_posix()),
            }
    fold_rows: JsonRows = []
    aggregate: dict[str, dict[str, float]] = {
        trader: {
            "candidate_return_sum": 0.0,
            "incumbent_return_sum": 0.0,
            "candidate_excess_sum": 0.0,
            "incumbent_excess_sum": 0.0,
            "fold_count": 0.0,
        }
        for trader in requested_traders
    }
    for candidate_fold, incumbent_fold in zip(candidate_fold_plan, incumbent_fold_plan, strict=True):
        fold_number = _int_or_default(candidate_fold.get("fold_number"), 0)
        incumbent_fold_number = _int_or_default(incumbent_fold.get("fold_number"), 0)
        candidate_split_ranges = _dict_or_empty(candidate_fold.get("exact_split_date_ranges"))
        incumbent_split_ranges = _dict_or_empty(incumbent_fold.get("exact_split_date_ranges"))
        test_week = _dict_or_empty(candidate_fold.get("test_week"))
        incumbent_test_week = _dict_or_empty(incumbent_fold.get("test_week"))
        test_end = str(test_week.get("end") or "")
        candidate_val = _dict_or_empty(candidate_split_ranges.get("val"))
        incumbent_val = _dict_or_empty(incumbent_split_ranges.get("val"))
        candidate_test = _dict_or_empty(candidate_split_ranges.get("test"))
        incumbent_test = _dict_or_empty(incumbent_split_ranges.get("test"))
        candidate_embargo = _int_or_default(candidate_fold.get("embargo_trading_days"), 0)
        incumbent_embargo = _int_or_default(incumbent_fold.get("embargo_trading_days"), 0)
        same_exam_window = (
            fold_number == incumbent_fold_number
            and candidate_embargo > 0
            and candidate_embargo == incumbent_embargo
            and dict(test_week) == dict(incumbent_test_week)
            and dict(candidate_val) == dict(incumbent_val)
            and dict(candidate_test) == dict(incumbent_test)
            and str(candidate_fold.get("label_mature_cutoff") or "") == str(incumbent_fold.get("label_mature_cutoff") or "")
        )
        if not test_end or not candidate_split_ranges or not incumbent_split_ranges:
            _finish_blocked_checkpoint(reason="prequential_oos_fold_payload_invalid")
            return {"status": "blocked", "reason": "prequential_oos_fold_payload_invalid"}
        if not same_exam_window:
            _finish_blocked_checkpoint(reason="prequential_oos_exam_window_mismatch")
            return {"status": "blocked", "reason": "prequential_oos_exam_window_mismatch"}
        fold_root = evidence_root / f"fold_{fold_number:02d}"
        shared_dataset_cache_run_id = f"{evidence_id}__fold_{fold_number:02d}__shared_dataset"
        shared = {
            "as_of_date": test_end,
            "trader_types": list(requested_traders),
            "max_date_yyyymmdd_override": str(max_date_yyyymmdd),
            # OOS must only consume the already-frozen fact snapshot. The
            # writable scheduler prepares missing derived facts beforehand.
            "stock_behavior_allow_refresh": False,
            "market_env_model_version_id": bound_market_env_version_id,
        }
        fold_states = checkpoint.setdefault("folds", {})
        fold_state = _dict_or_empty(fold_states.get(str(fold_number))) if isinstance(fold_states, dict) else {}
        incumbent_job_id = f"{evidence_id}__fold_{fold_number:02d}__incumbent"
        incumbent_result = _prequential_oos_checkpoint_result(
            _dict_or_empty(fold_state.get("incumbent")), expected_job_id=incumbent_job_id,
            require_dataset_cache=False,
        )
        incumbent_resumed = incumbent_result is not None
        if incumbent_result is None:
            incumbent_result = _run_prequential_phase(
                runtime_dir=fold_root / "incumbent_runtime",
                model_dir=fold_root / "incumbent_models",
                job_id=incumbent_job_id,
                **shared,
                exact_split_date_ranges=dict(incumbent_split_ranges),
                shared_dataset_cache_run_id=shared_dataset_cache_run_id,
                shared_dataset_checkpoint_path=_prequential_oos_shared_scan_checkpoint_path(
                    evidence_root=evidence_root,
                    phase_id=f"fold:{fold_number}:incumbent:snapshot:{snapshot_generation_key}",
                ),
                shared_dataset_source_start_yyyymmdd=shared_dataset_source_start.replace("-", ""),
                **incumbent_encoding_kwargs,
                **incumbent,
            )
            if bool(incumbent_result.get("success")):
                incumbent_phase = _persist_runner_result(
                    result=incumbent_result,
                    result_path=fold_root / "incumbent_result.json",
                    require_dataset_cache=False,
                )
                if isinstance(fold_states, dict):
                    fold_state["incumbent"] = incumbent_phase
                    fold_states[str(fold_number)] = fold_state
                _persist_checkpoint()
        if not bool(incumbent_result.get("success")):
            checkpoint["last_error"] = {
                "phase": "fold_incumbent",
                "fold_number": int(fold_number),
                "error": str(incumbent_result.get("error") or "incumbent_runner_failed"),
            }
            _finish_blocked_checkpoint(
                reason="prequential_oos_incumbent_runner_failed",
            )
            return {
                "status": "blocked",
                "reason": "prequential_oos_incumbent_runner_failed",
                "fold_number": int(fold_number),
                "checkpoint_path": str(checkpoint_path.as_posix()),
                "scope": "selector_raw_posterior_only",
            }
        candidate_job_id = f"{evidence_id}__fold_{fold_number:02d}__candidate"
        candidate_result = _prequential_oos_checkpoint_result(
            _dict_or_empty(fold_state.get("candidate")), expected_job_id=candidate_job_id,
            require_dataset_cache=False,
        )
        candidate_resumed = candidate_result is not None
        if candidate_result is None:
            candidate_result = _run_prequential_phase(
                runtime_dir=fold_root / "candidate_runtime",
                model_dir=fold_root / "candidate_models",
                job_id=candidate_job_id,
                **shared,
                exact_split_date_ranges=dict(candidate_split_ranges),
                shared_dataset_cache_run_id=shared_dataset_cache_run_id,
                shared_dataset_checkpoint_path=_prequential_oos_shared_scan_checkpoint_path(
                    evidence_root=evidence_root,
                    phase_id=f"fold:{fold_number}:candidate:snapshot:{snapshot_generation_key}",
                ),
                shared_dataset_source_start_yyyymmdd=shared_dataset_source_start.replace("-", ""),
                **candidate_encoding_kwargs,
                **candidate,
            )
            if bool(candidate_result.get("success")):
                candidate_phase = _persist_runner_result(
                    result=candidate_result,
                    result_path=fold_root / "candidate_result.json",
                    require_dataset_cache=False,
                )
                if isinstance(fold_states, dict):
                    fold_state["candidate"] = candidate_phase
                    fold_states[str(fold_number)] = fold_state
                _persist_checkpoint()
        if not bool(candidate_result.get("success")):
            checkpoint["last_error"] = {
                "phase": "fold_candidate",
                "fold_number": int(fold_number),
                "error": str(candidate_result.get("error") or "candidate_runner_failed"),
            }
            _finish_blocked_checkpoint(
                reason="prequential_oos_candidate_runner_failed",
            )
            return {
                "status": "blocked",
                "reason": "prequential_oos_candidate_runner_failed",
                "fold_number": int(fold_number),
                "checkpoint_path": str(checkpoint_path.as_posix()),
                "scope": "selector_raw_posterior_only",
            }
        candidate_reuse = _dict_or_empty(candidate_result.get("shared_dataset_build_reuse"))
        # The global cache key already includes the immutable fact semantics.  Keeping
        # a validated entry lets later OOS folds and interrupted retries reuse the
        # expensive all-market scan; it is never promotion evidence.
        cache_release: JsonDict = {
            "status": "preserved_global_content",
            "paired_control_run_id": shared_dataset_cache_run_id,
            "reason": "semantic_global_cache_reused_across_prequential_folds_and_retries",
            "group_hits": len(_list_or_empty(candidate_reuse.get("group_hits"))),
            "group_writes": len(_list_or_empty(candidate_reuse.get("group_writes"))),
        }
        candidate_metrics = _prequential_test_metric_by_trader(candidate_result)
        incumbent_metrics = _prequential_test_metric_by_trader(incumbent_result)
        candidate_missing_test_metrics = _prequential_missing_test_metric_reasons(
            candidate_result,
            trader_types=requested_traders,
        )
        incumbent_missing_test_metrics = _prequential_missing_test_metric_reasons(
            incumbent_result,
            trader_types=requested_traders,
        )
        comparable = all(trader in candidate_metrics and trader in incumbent_metrics for trader in requested_traders)
        fold_market_env_identity = {
            **market_env_identity,
            "candidate_train_cutoff_date": str(_dict_or_empty(candidate_split_ranges.get("train")).get("end") or ""),
            "incumbent_train_cutoff_date": str(_dict_or_empty(incumbent_split_ranges.get("train")).get("end") or ""),
        }
        fold_row: JsonDict = {
                "fold_number": int(fold_number),
                "shared_dataset_cache_run_id": shared_dataset_cache_run_id,
                "shared_dataset_cache_run_ids": {
                    "candidate": shared_dataset_cache_run_id,
                    "incumbent": shared_dataset_cache_run_id,
                },
                "shared_dataset_cache_release": dict(cache_release),
                "shared_dataset_source_start": shared_dataset_source_start,
                "test_week": dict(test_week),
                "embargo_trading_days": int(candidate_embargo),
                "candidate_exact_split_date_ranges": dict(candidate_split_ranges),
                "incumbent_exact_split_date_ranges": dict(incumbent_split_ranges),
                "market_env_input_identity": fold_market_env_identity,
                "comparison_mode": resolved_comparison_mode,
                "exam_window_semantics": (
                    "same_test_val_and_maturity_cutoff_candidate_refresh_vs_prior_week_hold_v1"
                    if resolved_comparison_mode == _PREQUENTIAL_COMPARISON_MODE_WEEKLY_REFRESH
                    else "same_test_val_and_maturity_cutoff_recipe_specific_train_v1"
                ),
                "incumbent_held_training_anchor": _dict_or_empty(incumbent_fold.get("held_training_anchor")),
                "candidate_success": bool(candidate_result.get("success")),
                "incumbent_success": bool(incumbent_result.get("success")),
                "candidate_resumed_from_checkpoint": bool(candidate_resumed),
                "incumbent_resumed_from_checkpoint": bool(incumbent_resumed),
                "candidate_by_trader": dict(candidate_metrics),
                "incumbent_by_trader": dict(incumbent_metrics),
                "candidate_missing_test_metrics_by_trader": dict(candidate_missing_test_metrics),
                "incumbent_missing_test_metrics_by_trader": dict(incumbent_missing_test_metrics),
                "comparable": bool(comparable),
            }
        fold_rows.append(fold_row)
        if isinstance(fold_states, dict):
            fold_state["row"] = dict(fold_row)
            fold_state["completed"] = True
            fold_states[str(fold_number)] = fold_state
        _persist_checkpoint()
        if not comparable:
            continue
        for trader in requested_traders:
            candidate_metric = _dict_or_empty(candidate_metrics.get(trader))
            incumbent_metric = _dict_or_empty(incumbent_metrics.get(trader))
            bucket = aggregate[trader]
            bucket["candidate_return_sum"] += _float_or_default(
                candidate_metric.get("future_return_mean"),
                0.0,
            )
            bucket["incumbent_return_sum"] += _float_or_default(
                incumbent_metric.get("future_return_mean"),
                0.0,
            )
            bucket["candidate_excess_sum"] += _float_or_default(
                candidate_metric.get("future_excess_return_vs_equal_weight_mean"),
                0.0,
            )
            bucket["incumbent_excess_sum"] += _float_or_default(
                incumbent_metric.get("future_excess_return_vs_equal_weight_mean"),
                0.0,
            )
            bucket["fold_count"] += 1.0

    summary: JsonDict = {}
    required_fold_count = int(len(candidate_fold_plan))
    for trader in requested_traders:
        bucket = aggregate[trader]
        count = int(bucket["fold_count"])
        if count <= 0:
            candidate_reasons = sorted(
                {
                    str(_dict_or_empty(row.get("candidate_missing_test_metrics_by_trader")).get(trader) or "")
                    for row in fold_rows
                    if str(_dict_or_empty(row.get("candidate_missing_test_metrics_by_trader")).get(trader) or "")
                }
            )
            incumbent_reasons = sorted(
                {
                    str(_dict_or_empty(row.get("incumbent_missing_test_metrics_by_trader")).get(trader) or "")
                    for row in fold_rows
                    if str(_dict_or_empty(row.get("incumbent_missing_test_metrics_by_trader")).get(trader) or "")
                }
            )
            summary[trader] = {
                "status": "missing_test_metrics",
                "candidate_missing_test_metric_reasons": candidate_reasons,
                "incumbent_missing_test_metric_reasons": incumbent_reasons,
            }
            continue
        if count != required_fold_count:
            missing_fold_numbers = [_int_or_default(_dict_or_empty(row).get("fold_number"), 0) for row in fold_rows if not bool(_dict_or_empty(row).get("comparable"))]
            summary[trader] = {
                "status": "insufficient_comparable_folds",
                "fold_count": int(count),
                "required_fold_count": int(required_fold_count),
                "missing_fold_numbers": missing_fold_numbers,
            }
            continue
        candidate_return = bucket["candidate_return_sum"] / count
        incumbent_return = bucket["incumbent_return_sum"] / count
        candidate_excess = bucket["candidate_excess_sum"] / count
        incumbent_excess = bucket["incumbent_excess_sum"] / count
        fold_deltas: JsonRows = []
        promotion_horizon_days = 0
        for raw_fold in fold_rows:
            fold = _dict_or_empty(raw_fold)
            if not bool(fold.get("comparable")):
                continue
            candidate_metric = _dict_or_empty(_dict_or_empty(fold.get("candidate_by_trader")).get(trader))
            incumbent_metric = _dict_or_empty(_dict_or_empty(fold.get("incumbent_by_trader")).get(trader))
            if not candidate_metric or not incumbent_metric:
                continue
            if promotion_horizon_days <= 0:
                promotion_horizon_days = _int_or_default(
                    candidate_metric.get("horizon_days"),
                    0,
                )
            return_delta = _float_or_default(
                candidate_metric.get("future_return_mean"),
                0.0,
            ) - _float_or_default(
                incumbent_metric.get("future_return_mean"),
                0.0,
            )
            excess_delta = _float_or_default(
                candidate_metric.get("future_excess_return_vs_equal_weight_mean"),
                0.0,
            ) - _float_or_default(
                incumbent_metric.get("future_excess_return_vs_equal_weight_mean"),
                0.0,
            )
            fold_deltas.append(
                {
                    "fold_number": _int_or_default(fold.get("fold_number"), 0),
                    "test_week": dict(_dict_or_empty(fold.get("test_week"))),
                    "future_return_delta": float(return_delta),
                    "future_excess_delta": float(excess_delta),
                    "both_not_below_incumbent": bool(return_delta >= 0.0 and excess_delta >= 0.0),
                }
            )
        latest_fold = next(
            (dict(fold_delta) for fold_delta in fold_deltas if _int_or_default(fold_delta.get("fold_number"), 0) == required_fold_count),
            {},
        )
        fold_win_count = sum(1 for fold_delta in fold_deltas if bool(fold_delta["both_not_below_incumbent"]))
        diagnostic_means: JsonDict = {}
        for diagnostic_key in (
            "positive_rate",
            "q10_return",
            "max_loss",
            "avg_max_drawdown",
            "worst_max_drawdown",
            "turnover_rate",
            "coverage_ratio",
        ):
            candidate_values: list[float] = []
            incumbent_values: list[float] = []
            for raw_fold in fold_rows:
                fold = _dict_or_empty(raw_fold)
                if not bool(fold.get("comparable")):
                    continue
                candidate_metric = _dict_or_empty(
                    _dict_or_empty(fold.get("candidate_by_trader")).get(trader)
                )
                incumbent_metric = _dict_or_empty(
                    _dict_or_empty(fold.get("incumbent_by_trader")).get(trader)
                )
                candidate_value = candidate_metric.get(diagnostic_key)
                incumbent_value = incumbent_metric.get(diagnostic_key)
                if isinstance(candidate_value, (int, float)):
                    candidate_values.append(float(candidate_value))
                if isinstance(incumbent_value, (int, float)):
                    incumbent_values.append(float(incumbent_value))
            if candidate_values and incumbent_values:
                candidate_mean = float(np.mean(np.asarray(candidate_values)))
                incumbent_mean = float(np.mean(np.asarray(incumbent_values)))
                diagnostic_means[diagnostic_key] = {
                    "candidate_mean": candidate_mean,
                    "incumbent_mean": incumbent_mean,
                    "candidate_minus_incumbent": float(
                        candidate_mean - incumbent_mean
                    ),
                    "fold_count": int(
                        min(len(candidate_values), len(incumbent_values))
                    ),
                }
        summary[trader] = {
            "status": "ready",
            "fold_count": int(count),
            "promotion_horizon_days": int(promotion_horizon_days),
            "candidate_future_return_mean": float(candidate_return),
            "incumbent_future_return_mean": float(incumbent_return),
            "future_return_delta": float(candidate_return - incumbent_return),
            "candidate_future_excess_return_mean": float(candidate_excess),
            "incumbent_future_excess_return_mean": float(incumbent_excess),
            "future_excess_delta": float(candidate_excess - incumbent_excess),
            "fold_win_count": int(fold_win_count),
            "fold_loss_count": int(len(fold_deltas) - fold_win_count),
            "latest_fold": latest_fold,
            "fold_deltas": list(fold_deltas),
            "same_window_diagnostic_means": diagnostic_means,
        }
    all_comparable = all(_dict_or_empty(summary.get(trader)).get("status") == "ready" for trader in requested_traders)
    promotion_eligible_traders = [
        trader
        for trader in requested_traders
        if _dict_or_empty(summary.get(trader)).get("status") == "ready"
        and _float_or_default(
            _dict_or_empty(summary.get(trader)).get("future_return_delta"),
            0.0,
        )
        >= 0.0
        and _float_or_default(
            _dict_or_empty(summary.get(trader)).get("future_excess_delta"),
            0.0,
        )
        >= 0.0
        and bool(_dict_or_empty(_dict_or_empty(summary.get(trader)).get("latest_fold")).get("both_not_below_incumbent"))
    ]
    rejected_traders = [trader for trader in requested_traders if trader not in promotion_eligible_traders]
    all_non_degraded = bool(all_comparable and len(promotion_eligible_traders) == len(requested_traders))
    status = "passed" if all_non_degraded else ("partial_passed" if promotion_eligible_traders else "failed")
    research_only_target_encoding = any(str(recipe.get("target_encoding") or LGBM_TARGET_ENCODING_DEFAULT) != LGBM_TARGET_ENCODING_DEFAULT for recipe in (candidate, incumbent))
    evidence: JsonDict = {
        "schema_version": STOCK_SELECTION_LGBM_PREQUENTIAL_OOS_SCHEMA_VERSION,
        "sample_weight_anchor_policy": STOCK_SELECTION_LGBM_EVALUATION_WEIGHT_ANCHOR_POLICY,
        "evidence_id": str(evidence_id),
        "status": status,
        "scope": "selector_raw_posterior_only",
        "release_lane": "research_only" if research_only_target_encoding else "formal_candidate",
        **({"registry_write_enabled": False} if research_only_target_encoding else {}),
        "promotion_metric_policy": "all_tradable_raw_lgbm_trader_horizon_topk20_v2",
        "promotion_topk": int(STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_TOPK),
        "promotion_horizon_days_by_trader": {
            trader: int(
                STOCK_SELECTION_LGBM_PREQUENTIAL_PROMOTION_HORIZON_DAYS_BY_TRADER.get(
                    trader,
                    0,
                )
            )
            for trader in requested_traders
        },
        "comparison_mode": resolved_comparison_mode,
        "fold_count": int(len(candidate_fold_plan)),
        "label_lookahead_trading_days": int(label_lookahead_trading_days),
        "market_env_model_version_id": bound_market_env_version_id,
        "market_env_input_identity": dict(market_env_identity),
        "candidate_recipe": dict(candidate),
        "incumbent_recipe": dict(incumbent),
            "prequential_fact_cache_seed": {
                "success": True,
                "exact_split_date_ranges": dict(prequential_fact_ranges),
                "shared_dataset_source_start": shared_dataset_source_start,
                "jobs": list(fact_cache_seed_jobs),
            },
        "folds": list(fold_rows),
        "summary_by_trader": dict(summary),
        "promotion_eligible_traders": list(promotion_eligible_traders),
        "rejected_traders": list(rejected_traders),
        "pass_rule": ("per_trader_mean_and_latest_fold_candidate_return_and_excess_not_below_incumbent"),
    }
    evidence_path = evidence_root / "prequential_oos_evidence.json"
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    evidence["evidence_path"] = str(evidence_path.as_posix())
    checkpoint["status"] = "completed"
    checkpoint["evidence_path"] = str(evidence_path.as_posix())
    checkpoint["completed_fold_count"] = int(len(fold_rows))
    checkpoint.pop("last_error", None)
    _persist_checkpoint()
    return evidence


def _train_lgbm_ranker_models_from_ssot_daily_snapshots(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    job_id: str,
    trader_types: list[str] | None = None,
    risk_adjusted_label: bool = False,
    risk_adjusted_epsilon: float = 0.005,
    industry_neutral_label: bool = True,
    train_window_months: int = STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    val_window_months: int = STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    test_window_months: int = STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    feature_warmup_trading_days: int = 80,
    sample_time_decay_enabled: bool = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
    sample_time_decay_half_life_days: int = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    sample_time_decay_weight_min: float = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
    sample_time_decay_weight_max: float = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
    market_state_weight_enabled: bool = STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
    market_state_weight_profile: str = STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    training_profile_id: str | None = None,
    excluded_feature_groups: list[str] | None = None,
    excluded_features: list[str] | None = None,
    feature_scope_spec_by_trader: Mapping[str, object] | None = None,
    label_spec_overrides_by_trader: Mapping[str, object] | None = None,
    new_feature_coverage_gate_mode: str = "strict",
    allow_experimental_research_label_families: bool = False,
    target_encoding: str = LGBM_TARGET_ENCODING_DEFAULT,
    research_only_target_encoding_enabled: bool = False,
    max_date_yyyymmdd_override: str | None = None,
    feature_set_version_override: str | None = None,
    feature_cols_override: list[str] | tuple[str, ...] | None = None,
    lgbm_ranker_overrides: Mapping[str, object] | None = None,
    lgbm_ranker_overrides_by_trader: Mapping[str, object] | None = None,
    exact_split_date_ranges: Mapping[str, object] | None = None,
    exact_split_date_ranges_by_trader: Mapping[str, object] | None = None,
    deployment_refit_all_mature_splits: bool = False,
    shared_dataset_cache_run_id: str | None = None,
    shared_dataset_checkpoint_path: str | Path | None = None,
    shared_dataset_source_start_yyyymmdd: str | None = None,
    allow_overlapping_exact_split_ranges_for_fact_cache_seed: bool = False,
    stock_behavior_allow_refresh: bool = True,
    market_env_model_version_id: str = "",
) -> JsonDict:
    """从 stock_daily/daily SSOT 以唯一正式 6m 配方重建历史截面并训练 LGBMRanker。"""
    recipe_deviation = validate_stock_selection_lgbm_formal_recipe(
        {
            "train_window_months": int(train_window_months),
            "val_window_months": int(val_window_months),
            "test_window_months": int(test_window_months),
            "feature_warmup_trading_days": int(feature_warmup_trading_days),
            "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
            "training_profile_id": training_profile_id,
        }
    )
    if recipe_deviation:
        return {"success": False, "error": recipe_deviation, "models": []}
    try:
        from lightgbm.sklearn import LGBMRanker
    except LGBM_RUNTIME_OPTIONAL_IMPORT_EXCEPTIONS as exc:  # pragma: no cover
        return {"success": False, "error": f"lightgbm_unavailable:{exc}", "models": []}

    try:
        from share.contracts.stock_selection_feature_supply_registry import get_stock_selection_feature_supply_registry
        from zservices.data.stock_behavior_runtime import (
            STOCK_BEHAVIOR_FEATURE_COLUMNS,
            ensure_stock_behavior_range_ready,
        )
        from zservices.training.stock_selection_factor_governance_service import (
            generate_stock_selection_factor_governance,
        )
        from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
            SharedTraderDatasetRequest,
            SSOTRankerDatasetConfig,
            build_ssot_ranker_datasets_shared_scan,
            evaluate_new_feature_coverage_gate,
        )
        from zservices.training.stock_selection_quality_regime_slice_service import (
            generate_stock_selection_quality_regime_slice,
        )
        from zservices.training.stock_selection_quality_service import (
            build_stock_selection_quality_snapshot_from_ranker_parts,
            build_trader_quality_manifest_summary,
            persist_stock_selection_quality_snapshot,
        )
        from zservices.training.stock_selection_quality_weekly_rollup_service import (
            generate_stock_selection_quality_weekly_rollup,
        )
    except LGBM_RUNTIME_DATASET_SERVICE_IMPORT_EXCEPTIONS as exc:
        return {"success": False, "error": f"dataset_service_unavailable:{exc}", "models": []}

    try:
        commission, slippage, cost_source = _resolve_lgbm_cost_assumptions()
    except LGBMCostAssumptionError as exc:
        return {"success": False, "error": str(exc), "models": []}
    formal_context = _build_lgbm_ranker_formal_context()
    entry_delay_days = _int_or_default(formal_context.get("entry_delay_days"), 1)
    TRADER_HORIZON = {str(k): _int_or_default(v, 5) for k, v in _dict_or_empty(formal_context.get("trader_horizon_days")).items()}
    resolved_target_encoding = str(target_encoding or formal_context["target_encoding"]).strip()
    try:
        encode_relevance = resolve_lgbm_target_encoder(resolved_target_encoding)
    except ValueError as exc:
        return {"success": False, "error": str(exc), "models": []}
    if resolved_target_encoding != LGBM_TARGET_ENCODING_DEFAULT and not bool(research_only_target_encoding_enabled):
        return {
            "success": False,
            "error": f"research_only_target_encoding_blocked:{resolved_target_encoding}",
            "models": [],
        }
    target_encoding = resolved_target_encoding
    design_version = str(formal_context["design_version"])
    try:
        feature_contract = _resolve_lgbm_ranker_feature_contract(
            requested_feature_set_version=feature_set_version_override,
            requested_feature_cols=feature_cols_override,
        )
    except LGBM_RUNTIME_ARGUMENT_VALIDATION_EXCEPTIONS as exc:
        return {"success": False, "error": f"invalid_feature_contract:{exc}", "models": []}
    feature_set_version = str(feature_contract["feature_set_version"])
    price_contract = get_stock_selection_price_contract(feature_set_version)
    price_adjustment_semantics = str(price_contract["price_adjustment_semantics"])
    label_family_version = str(price_contract["label_family_version"])
    feature_cols = list(feature_contract["feature_cols"])
    feature_contract_source = str(feature_contract["feature_contract_source"])
    _BASE_V2_FEATURE_COLS: tuple[str, ...] = tuple(str(x) for x in _list_or_empty(formal_context.get("base_v2_feature_cols")))
    _MIN_NEW_FEATURE_NON_NAN_RATIO = _float_or_default(formal_context.get("min_new_feature_non_nan_ratio"), 0.50)

    trader_types = _normalize_lgbm_trader_types(trader_types)

    mx, max_date_source, max_date_error = _resolve_lgbm_training_max_date(
        runtime_dir=runtime_dir,
        max_date_yyyymmdd_override=max_date_yyyymmdd_override,
    )
    if max_date_error:
        return {"success": False, "error": max_date_error, "models": []}
    if mx is None:
        return {"success": False, "error": "lgbm_training_max_date_missing", "models": []}
    try:
        normalized_exact_split_ranges = _normalize_exact_split_date_ranges(
            exact_split_date_ranges,
            allow_overlapping_for_fact_cache_seed=bool(allow_overlapping_exact_split_ranges_for_fact_cache_seed),
        )
        normalized_exact_split_ranges_by_trader = _normalize_exact_split_date_ranges_by_trader(
            exact_split_date_ranges_by_trader,
            trader_types=trader_types,
        )
        if normalized_exact_split_ranges and normalized_exact_split_ranges_by_trader:
            raise ValueError("exact_split_date_ranges_and_by_trader_are_mutually_exclusive")
        window_cfg: JsonDict = dict(
            _resolve_lgbm_train_window(
                max_month=int(mx[:6]),
                max_date_yyyymmdd=str(mx),
                train_window_months=int(train_window_months),
                val_window_months=int(val_window_months),
                test_window_months=int(test_window_months),
            )
        )
        if normalized_exact_split_ranges:
            window_cfg = _apply_exact_split_date_ranges_to_window(
                window_cfg=window_cfg,
                exact_split_date_ranges=normalized_exact_split_ranges,
                allow_overlapping_for_fact_cache_seed=bool(allow_overlapping_exact_split_ranges_for_fact_cache_seed),
            )
        source_start = str(shared_dataset_source_start_yyyymmdd or "").strip()
        if source_start:
            if not normalized_exact_split_ranges or normalized_exact_split_ranges_by_trader or len(source_start) != 8 or not source_start.isdigit():
                raise ValueError("shared_dataset_source_start_requires_exact_split_and_yyyymmdd")
            source_start_iso = date(int(source_start[:4]), int(source_start[4:6]), int(source_start[6:8])).isoformat()
            train_start = str(_dict_or_empty(normalized_exact_split_ranges.get("train")).get("start") or "")
            if not train_start or source_start_iso > train_start:
                raise ValueError("shared_dataset_source_start_must_cover_exact_train_start")
            window_cfg["start_yyyymmdd"] = source_start
    except LGBM_RUNTIME_ARGUMENT_VALIDATION_EXCEPTIONS as exc:
        return {"success": False, "error": f"invalid_train_window:{exc}", "models": []}
    feature_supply_registry = get_stock_selection_feature_supply_registry(
        feature_set_version=feature_set_version,
    )
    effective_feature_scope_spec_by_trader: Mapping[str, object] | None = feature_scope_spec_by_trader
    scope_delta_base = str(_dict_or_empty(feature_scope_spec_by_trader).get("scope_delta_base") if isinstance(feature_scope_spec_by_trader, Mapping) else "").strip()
    if (
        feature_set_version
        in {
            STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
            STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
            STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
            STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
        }
        and not excluded_feature_groups
        and not excluded_features
        and (not feature_scope_spec_by_trader or scope_delta_base == "formal_current")
    ):
        formal_feature_scope = _default_formal_v11_feature_scope_spec_by_trader(
            trader_types=list(trader_types),
            feature_set_version=str(feature_set_version),
        )
        effective_feature_scope_spec_by_trader = (
            _merge_feature_scope_spec_with_formal_baseline(
                trader_types=list(trader_types),
                formal_baseline=formal_feature_scope,
                experiment_overlay=feature_scope_spec_by_trader or {},
            )
            if scope_delta_base == "formal_current"
            else formal_feature_scope
        )
    try:
        feature_scope_tracking = _resolve_feature_scope_plan_for_traders(
            trader_types=list(trader_types),
            base_feature_cols=list(feature_cols),
            feature_supply_registry=feature_supply_registry,
            excluded_feature_groups=excluded_feature_groups,
            excluded_features=excluded_features,
            feature_scope_spec_by_trader=effective_feature_scope_spec_by_trader,
        )
    except LGBM_RUNTIME_ARGUMENT_VALIDATION_EXCEPTIONS as exc:
        return {"success": False, "error": f"invalid_feature_scope:{exc}", "models": []}
    resolved_training_profile_id, training_profile_source = _resolve_lgbm_training_profile_id(
        explicit_profile_id=training_profile_id,
        design_version=design_version,
        train_window_months=int(train_window_months),
        val_window_months=int(val_window_months),
        test_window_months=int(test_window_months),
        sample_time_decay_enabled=bool(sample_time_decay_enabled),
        sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
        sample_time_decay_weight_min=float(sample_time_decay_weight_min),
        sample_time_decay_weight_max=float(sample_time_decay_weight_max),
        market_state_weight_enabled=bool(market_state_weight_enabled),
        market_state_weight_profile=str(market_state_weight_profile or ""),
        feature_scope_signature="",
    )
    normalized_label_spec_overrides_by_trader: dict[str, JsonDict] = {}
    training_parameter_snapshot = _build_lgbm_training_parameter_snapshot(
        resolved_training_profile_id=str(resolved_training_profile_id),
        training_profile_source=str(training_profile_source),
        train_window_months=int(train_window_months),
        val_window_months=int(val_window_months),
        test_window_months=int(test_window_months),
        feature_warmup_trading_days=max(0, int(feature_warmup_trading_days)),
        sample_time_decay_enabled=bool(sample_time_decay_enabled),
        sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
        sample_time_decay_weight_min=float(sample_time_decay_weight_min),
        sample_time_decay_weight_max=float(sample_time_decay_weight_max),
        market_state_weight_enabled=bool(market_state_weight_enabled),
        market_state_weight_profile=str(market_state_weight_profile or ""),
        max_date_yyyymmdd=str(mx),
        max_date_source=str(max_date_source),
        new_feature_coverage_gate_mode=str(new_feature_coverage_gate_mode or "strict"),
        allow_experimental_research_label_families=bool(allow_experimental_research_label_families),
        target_encoding=str(target_encoding),
        excluded_feature_groups=excluded_feature_groups,
        excluded_features=excluded_features,
        feature_scope_tracking=feature_scope_tracking,
        lgbm_ranker_overrides=lgbm_ranker_overrides,
        lgbm_ranker_overrides_by_trader=lgbm_ranker_overrides_by_trader,
    )
    resolved_lgbm_ranker_params = _resolve_lgbm_ranker_hyperparams(lgbm_ranker_overrides)
    (
        requested_lgbm_ranker_params_by_trader,
        resolved_lgbm_ranker_params_by_trader,
    ) = _resolve_lgbm_ranker_hyperparams_by_trader(
        trader_types=trader_types,
        shared_overrides=lgbm_ranker_overrides,
        overrides_by_trader=lgbm_ranker_overrides_by_trader,
    )
    training_parameter_snapshot["lgbm_execution_policy"] = "deterministic_colwise_v1"
    training_parameter_snapshot["resolved_lgbm_ranker_params"] = dict(resolved_lgbm_ranker_params)
    training_parameter_snapshot["resolved_lgbm_ranker_params_by_trader"] = {trader_type: dict(params) for trader_type, params in resolved_lgbm_ranker_params_by_trader.items()}
    training_parameter_snapshot["feature_set_version"] = str(feature_set_version)
    # Preserve the requested feature-contract override as part of the recipe
    # identity.  The resolved feature_set_version above describes what was
    # loaded, while the override identifies the research recipe that OOS
    # authorized.  Raw/incumbent calls keep the canonical null defaults.
    training_parameter_snapshot["feature_set_version_override"] = (
        str(feature_set_version_override)
        if feature_set_version_override is not None
        else None
    )
    training_parameter_snapshot["feature_cols_override"] = (
        list(feature_cols_override)
        if feature_cols_override is not None
        else None
    )
    training_parameter_snapshot["price_adjustment_semantics"] = str(price_adjustment_semantics)
    training_parameter_snapshot["feature_contract_source"] = str(feature_contract_source)
    training_parameter_snapshot["feature_cols"] = list(feature_cols)
    training_parameter_snapshot["market_env_model_version_id"] = str(
        market_env_model_version_id or ""
    ).strip()
    training_parameter_snapshot["split_protocol"] = (
        "exact_date_ranges_by_trader_v1" if normalized_exact_split_ranges_by_trader else ("exact_date_ranges_v1" if normalized_exact_split_ranges else "month_window_v1")
    )
    if normalized_exact_split_ranges:
        training_parameter_snapshot["exact_split_date_ranges"] = dict(normalized_exact_split_ranges)
    if normalized_exact_split_ranges_by_trader:
        training_parameter_snapshot["exact_split_date_ranges_by_trader"] = dict(normalized_exact_split_ranges_by_trader)
    if str(shared_dataset_source_start_yyyymmdd or "").strip():
        training_parameter_snapshot["shared_dataset_source_start_yyyymmdd"] = str(shared_dataset_source_start_yyyymmdd)
    training_parameter_snapshot["deployment_refit_all_mature_splits"] = bool(deployment_refit_all_mature_splits)
    if (normalized_exact_split_ranges or normalized_exact_split_ranges_by_trader) and bool(deployment_refit_all_mature_splits):
        training_parameter_snapshot["deployment_split_role"] = "post_oos_latest_mature_refit"

    out_dir = model_dir / "stock_selection_lgbm_ranker"
    out_dir.mkdir(parents=True, exist_ok=True)
    total_traders = int(len(trader_types))
    total_started_at = time.time()
    paired_control_run_id = str(feature_scope_tracking.get("paired_control_run_id") or "").strip()
    paired_control_role = str(feature_scope_tracking.get("paired_control_role") or "").strip()
    resolved_shared_dataset_cache_run_id = str(shared_dataset_cache_run_id or "").strip() or paired_control_run_id
    shared_dataset_cache_identity_source = "prequential_oos" if str(shared_dataset_cache_run_id or "").strip() else ("paired_control" if paired_control_run_id else "disabled")
    training_parameter_snapshot["shared_dataset_cache_run_id"] = resolved_shared_dataset_cache_run_id
    training_parameter_snapshot["shared_dataset_cache_identity_source"] = shared_dataset_cache_identity_source
    shared_dataset_group_hits: JsonRows = []
    shared_dataset_group_misses: JsonRows = []
    shared_dataset_group_writes: JsonRows = []
    shared_dataset_build_reuse: JsonDict = {
        "enabled": bool(resolved_shared_dataset_cache_run_id),
        "paired_control_run_id": paired_control_run_id,
        "cache_run_id": resolved_shared_dataset_cache_run_id,
        "cache_identity_source": shared_dataset_cache_identity_source,
        "cache_root": (str(_paired_control_shared_dataset_cache_root(runtime_dir).as_posix()) if resolved_shared_dataset_cache_run_id else ""),
        "group_hits": shared_dataset_group_hits,
        "group_misses": shared_dataset_group_misses,
        "group_writes": shared_dataset_group_writes,
    }

    def _failure_payload(
        error: str,
        *,
        stock_behavior_preflight: JsonDict | None = None,
        extra: JsonDict | None = None,
    ) -> JsonDict:
        return _build_lgbm_ranker_failure_payload(
            error=error,
            design_version=design_version,
            feature_set_version=feature_set_version,
            label_family_version=label_family_version,
            training_profile_id=str(resolved_training_profile_id),
            training_profile_source=str(training_profile_source),
            training_parameter_snapshot=training_parameter_snapshot,
            label_spec_overrides_by_trader=normalized_label_spec_overrides_by_trader,
            feature_scope_tracking=feature_scope_tracking,
            paired_control_run_id=paired_control_run_id,
            paired_control_role=paired_control_role,
            shared_dataset_build_reuse=shared_dataset_build_reuse,
            stock_behavior_preflight=stock_behavior_preflight,
            extra=extra,
        )

    effective_label_change_hints_by_trader: dict[str, JsonDict] = {}
    for trader_type in list(trader_types or []):
        tt = str(trader_type or "").lower().strip()
        if not tt:
            continue
        raw_label_overrides = _dict_or_empty((label_spec_overrides_by_trader or {}).get(tt)) if isinstance(label_spec_overrides_by_trader, Mapping) else {}
        if not raw_label_overrides:
            continue
        default_label_spec = get_default_lgbm_ranker_label_spec(
            trader_type=tt,
            horizon_days=int(TRADER_HORIZON.get(tt, 5)),
            industry_neutral_label=bool(industry_neutral_label),
            epsilon=float(risk_adjusted_epsilon),
        )
        effective_delta = _effective_lgbm_label_spec_override_delta(
            label_spec=default_label_spec,
            raw_label_overrides=raw_label_overrides,
        )
        if effective_delta:
            effective_label_change_hints_by_trader[tt] = effective_delta
    training_parameter_snapshot["effective_label_spec_delta_by_trader"] = dict(effective_label_change_hints_by_trader)
    paired_control_target_traders = _detect_paired_control_target_traders(
        trader_types=list(trader_types),
        feature_scope_tracking=dict(feature_scope_tracking),
        normalized_label_spec_overrides_by_trader=effective_label_change_hints_by_trader,
        paired_control_role=paired_control_role,
    )
    paired_role_text = str(paired_control_role or "").strip()
    if paired_control_run_id and "label" in paired_role_text and "delta" in paired_role_text and not paired_control_target_traders:
        return _failure_payload(
            "paired_control_no_effective_label_delta",
            extra={
                "requested_label_spec_overrides_by_trader": {
                    str(trader_type): _dict_or_empty((label_spec_overrides_by_trader or {}).get(trader_type)) for trader_type in list(trader_types or []) if str(trader_type or "").strip()
                },
                "effective_label_spec_delta_by_trader": dict(effective_label_change_hints_by_trader),
            },
        )
    paired_control_frozen_traders = (
        [str(trader_type) for trader_type in list(trader_types) if str(trader_type) not in set(paired_control_target_traders)]
        if paired_control_run_id and paired_control_role and paired_control_role != _PAIRED_CONTROL_BASELINE_ROLE
        else []
    )
    baseline_bundle = (
        _load_paired_control_baseline_bundle(
            runtime_dir=Path(runtime_dir),
            paired_control_run_id=paired_control_run_id,
            as_of_date=str(as_of_date),
        )
        if paired_control_frozen_traders
        else None
    )
    if paired_control_frozen_traders and not baseline_bundle:
        return _failure_payload("paired_control_baseline_missing")
    baseline_manifest = _dict_or_empty((baseline_bundle or {}).get("manifest"))
    baseline_quality_payload = _dict_or_empty((baseline_bundle or {}).get("quality_payload"))
    baseline_models_by_trader = {
        str(item.get("trader_type") or ""): dict(item) for item in _list_or_empty(baseline_manifest.get("models")) if isinstance(item, Mapping) and str(item.get("trader_type") or "").strip()
    }
    baseline_ds_by_trader = _dict_or_empty(baseline_manifest.get("dataset_stats_by_trader"))
    baseline_quality_by_trader = _dict_or_empty(baseline_quality_payload.get("by_trader"))
    missing_frozen_traders = [trader_type for trader_type in paired_control_frozen_traders if trader_type not in baseline_models_by_trader or trader_type not in baseline_quality_by_trader]
    if missing_frozen_traders:
        return _failure_payload(f"paired_control_baseline_incomplete:{','.join(missing_frozen_traders)}")

    trader_runtime_specs: dict[str, JsonDict] = {}
    shared_request_groups: dict[tuple[str, str, str, str, int], JsonDict] = {}
    for tt in list(trader_types):
        tt = str(tt or "").lower().strip() or "stable"
        horizon_days = int(TRADER_HORIZON.get(tt, 5))
        label_spec = get_default_lgbm_ranker_label_spec(
            trader_type=tt,
            horizon_days=int(horizon_days),
            industry_neutral_label=bool(industry_neutral_label),
            epsilon=float(risk_adjusted_epsilon),
        )
        raw_label_overrides = _dict_or_empty((label_spec_overrides_by_trader or {}).get(tt)) if isinstance(label_spec_overrides_by_trader, Mapping) else {}
        normalized_label_overrides = _apply_lgbm_label_spec_overrides(
            label_spec=label_spec,
            raw_label_overrides=raw_label_overrides,
        )
        resolved_label_family = str(label_spec.get("label_family") or "raw_return_v1").strip() or "raw_return_v1"
        resolved_industry_neutral = bool(label_spec.get("industry_neutral_label", industry_neutral_label))
        label_prefix = "industry_neutral_" if resolved_industry_neutral else ""
        label_spec["label_version"] = f"{STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION}_{label_prefix}{resolved_label_family}_h{int(horizon_days)}"
        if normalized_label_overrides:
            normalized_label_spec_overrides_by_trader[str(tt)] = dict(normalized_label_overrides)
        label_version = str(label_spec.get("label_version") or f"{STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION}_raw_return_v1_h{horizon_days}")
        label_family = str(label_spec.get("label_family") or "raw_return_v1")
        label_epsilon = _float_or_default(label_spec.get("label_epsilon"), float(risk_adjusted_epsilon))
        tail_risk_threshold = _float_or_default(label_spec.get("tail_risk_threshold"), 0.08)
        requires_experimental_label_gate = requires_experimental_multi_horizon_label_gate(label_family)
        if requires_experimental_label_gate and not bool(allow_experimental_research_label_families):
            return _failure_payload(
                f"research_only_multi_horizon_label_family_blocked:{tt}:{label_family}",
                extra={
                    "blocked_trader_type": str(tt),
                    "blocked_label_family": str(label_family),
                    "allow_experimental_research_label_families": False,
                },
            )

        # Gate TS1: multi-horizon labels must wait for their longest realized outcome.
        label_maturity_horizon_days = resolve_ranker_label_maturity_horizon_days(
            label_family=label_family,
            fallback_horizon_days=int(horizon_days),
        )
        effective_label_lookahead_days = int(entry_delay_days + label_maturity_horizon_days)
        embargo_days = int(effective_label_lookahead_days)

        trader_exact_split_ranges = _dict_or_empty(normalized_exact_split_ranges_by_trader.get(str(tt))) or dict(normalized_exact_split_ranges)
        trader_window_cfg = dict(window_cfg)
        if trader_exact_split_ranges:
            trader_window_cfg = _apply_exact_split_date_ranges_to_window(
                window_cfg=trader_window_cfg,
                exact_split_date_ranges=trader_exact_split_ranges,
                allow_overlapping_for_fact_cache_seed=bool(allow_overlapping_exact_split_ranges_for_fact_cache_seed),
            )

        # K7 windows (month-based) + test end clamped to local max date.
        feature_scope_details_by_trader = feature_scope_tracking.get("feature_scope_details_by_trader") or {}
        trader_scope = dict(feature_scope_details_by_trader.get(tt) or {})
        trader_feature_cols_value = trader_scope.get("feature_cols")
        trader_feature_cols = [str(item) for item in trader_feature_cols_value] if isinstance(trader_feature_cols_value, (list, tuple)) else list(feature_cols)
        cfg = SSOTRankerDatasetConfig(
            label_version=label_version,
            label_family=label_family,
            entry_delay_days=entry_delay_days,
            horizon_days=horizon_days,
            commission=float(commission),
            slippage=float(slippage),
            risk_adjusted_label=bool(risk_adjusted_label),
            risk_adjusted_epsilon=float(label_epsilon),
            industry_neutral_label=bool(label_spec.get("industry_neutral_label", industry_neutral_label)),
            tail_risk_threshold=float(tail_risk_threshold),
            allow_experimental_multi_horizon_label=bool(allow_experimental_research_label_families),
            feature_set_version=feature_set_version,
            price_adjustment_semantics=price_adjustment_semantics,
            feature_cols=tuple(trader_feature_cols),
            train_month_start=_int_or_default(trader_window_cfg.get("train_month_start"), 0),
            train_month_end=_int_or_default(trader_window_cfg.get("train_month_end"), 0),
            val_month_start=_int_or_default(trader_window_cfg.get("val_month_start"), 0),
            val_month_end=_int_or_default(trader_window_cfg.get("val_month_end"), 0),
            test_month_start=_int_or_default(trader_window_cfg.get("test_month_start"), 0),
            test_month_end=_int_or_default(trader_window_cfg.get("test_month_end"), 0),
            train_window_months=_int_or_default(trader_window_cfg.get("train_window_months"), 0),
            val_window_months=_int_or_default(trader_window_cfg.get("val_window_months"), 0),
            test_window_months=_int_or_default(trader_window_cfg.get("test_window_months"), 0),
            train_date_start=str(_dict_or_empty(trader_exact_split_ranges.get("train")).get("start") or ""),
            train_date_end=str(_dict_or_empty(trader_exact_split_ranges.get("train")).get("end") or ""),
            val_date_start=str(_dict_or_empty(trader_exact_split_ranges.get("val")).get("start") or ""),
            val_date_end=str(_dict_or_empty(trader_exact_split_ranges.get("val")).get("end") or ""),
            test_date_start=str(_dict_or_empty(trader_exact_split_ranges.get("test")).get("start") or ""),
            test_date_end=str(_dict_or_empty(trader_exact_split_ranges.get("test")).get("end") or ""),
            allow_overlapping_exact_split_ranges_for_fact_cache_seed=bool(allow_overlapping_exact_split_ranges_for_fact_cache_seed),
            feature_warmup_trading_days=max(0, int(feature_warmup_trading_days)),
            embargo_trading_days=_resolve_dataset_embargo_trading_days(
                embargo_days=int(embargo_days),
                exact_split_date_ranges=trader_exact_split_ranges,
                allow_overlapping_for_fact_cache_seed=bool(allow_overlapping_exact_split_ranges_for_fact_cache_seed),
            ),
            start_yyyymmdd=str(trader_window_cfg["start_yyyymmdd"]),
            end_yyyymmdd=str(trader_window_cfg["end_yyyymmdd"]),
            target_encoding=str(target_encoding),
        )
        trader_runtime_specs[tt] = {
            "cfg": cfg,
            "label_version": label_version,
            "label_family": label_family,
            "label_epsilon": float(label_epsilon),
            "tail_risk_threshold": float(tail_risk_threshold),
            "horizon_days": int(horizon_days),
            "label_maturity_horizon_days": int(label_maturity_horizon_days),
            "effective_label_lookahead_trading_days": int(effective_label_lookahead_days),
            "exact_split_date_ranges": dict(trader_exact_split_ranges),
            "allow_experimental_multi_horizon_label": bool(allow_experimental_research_label_families),
            "requires_experimental_multi_horizon_label_gate": bool(requires_experimental_label_gate),
            "label_spec": dict(label_spec),
            "feature_scope": dict(trader_scope),
        }
        # Feature scopes only select columns from the same point-in-time row.
        # Group by the shared fact-build boundary so per-trader scopes do not
        # trigger duplicate historical scans.
        group_key = (
            str(cfg.feature_set_version),
            str(cfg.start_yyyymmdd),
            str(cfg.end_yyyymmdd),
            str(cfg.universe_policy_id),
            int(cfg.feature_warmup_trading_days),
        )
        group_payload = shared_request_groups.setdefault(
            group_key,
            {
                "requests": [],
            },
        )
        group_requests = group_payload.get("requests")
        if not isinstance(group_requests, list):
            group_requests = []
            group_payload["requests"] = group_requests
        group_requests.append(
            SharedTraderDatasetRequest(
                trader_type=str(tt),
                cfg=cfg,
                encode_relevance=encode_relevance,
            )
        )
    training_parameter_snapshot["label_spec_overrides_by_trader"] = dict(normalized_label_spec_overrides_by_trader)

    exact_test_end_dates = []
    for spec in trader_runtime_specs.values():
        if not isinstance(spec, Mapping):
            continue
        exact_ranges = _dict_or_empty(spec.get("exact_split_date_ranges"))
        test_range = _dict_or_empty(exact_ranges.get("test"))
        exact_test_end_dates.append(str(test_range.get("end") or ""))
    required_test_end_date = max((value for value in exact_test_end_dates if value), default="")
    stock_behavior_preflight = _run_lgbm_stock_behavior_preflight_if_needed(
        job_id=str(job_id),
        as_of_date=str(as_of_date),
        total_traders=int(total_traders),
        total_started_at=float(total_started_at),
        feature_scope_tracking=feature_scope_tracking,
        trader_runtime_specs=trader_runtime_specs,
        stock_behavior_feature_columns=(() if feature_set_version == STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION else STOCK_BEHAVIOR_FEATURE_COLUMNS),
        ensure_stock_behavior_range_ready=ensure_stock_behavior_range_ready,
        allow_refresh=bool(stock_behavior_allow_refresh),
        required_end_date_override=required_test_end_date,
    )
    if stock_behavior_preflight and not bool(stock_behavior_preflight.get("success")):
        return _failure_payload(
            "stock_behavior_preflight_failed",
            stock_behavior_preflight=stock_behavior_preflight,
        )

    def _shared_progress_cb(evt: Mapping[str, object]) -> None:
        phase_pct = _float_or_default(evt.get("phase_progress_pct"), 0.0)
        total_elapsed = max(0.0, float(time.time() - total_started_at))
        overall_completion = max(0.0, min(0.70, float(phase_pct / 100.0 * 0.70)))
        total_eta = float(total_elapsed / overall_completion * (1.0 - overall_completion)) if overall_completion > 1e-6 else None
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": "shared",
                "trader_index": 0,
                "trader_total": int(total_traders),
                "phase": str(evt.get("phase") or "shared_dataset_build"),
                "snapshot_day_index": _int_or_default(evt.get("snapshot_day_index"), 0),
                "snapshot_day_total": _int_or_default(evt.get("snapshot_day_total"), 0),
                "snapshot_date": str(evt.get("snapshot_date") or ""),
                "groups_emitted": _int_or_default(evt.get("groups_emitted"), 0),
                "phase_progress_pct": round(float(phase_pct), 2),
                "overall_progress_pct_est": round(float(overall_completion * 100.0), 2),
                "elapsed_min": round(float(total_elapsed / 60.0), 2),
                "eta_min_est": round(float(total_eta / 60.0), 2) if total_eta is not None else None,
            }
        )

    _emit_lgbm_ranker_progress(
        {
            "job_id": str(job_id),
            "as_of_date": str(as_of_date),
            "trader_type": "shared",
            "trader_index": 0,
            "trader_total": int(total_traders),
            "phase": "shared_dataset_build_start",
            "phase_progress_pct": 0.0,
            "overall_progress_pct_est": 0.0,
            "elapsed_min": 0.0,
            "eta_min_est": None,
        }
    )
    shared_parts_by_trader: dict[str, object] = {}
    shared_stats_by_trader: dict[str, object] = {}
    total_scope_groups = max(1, int(len(shared_request_groups)))

    def _make_group_progress_cb(group_index_snapshot: int) -> Callable[[Mapping[str, object]], None]:
        def _group_progress_cb(evt: Mapping[str, object]) -> None:
            evt_payload = dict(evt or {})
            base_pct = _float_or_default(evt_payload.get("phase_progress_pct"), 0.0)
            group_completion = (float(group_index_snapshot) - 1.0 + float(base_pct / 100.0)) / max(1.0, float(total_scope_groups))
            evt_payload["phase_progress_pct"] = float(group_completion * 100.0)
            _shared_progress_cb(evt_payload)

        return _group_progress_cb

    for group_index, group_payload in enumerate(list(shared_request_groups.values()), start=1):
        raw_group_requests = group_payload.get("requests")
        group_requests = [item for item in (raw_group_requests if isinstance(raw_group_requests, list) else []) if isinstance(item, SharedTraderDatasetRequest)]
        group_progress_cb = _make_group_progress_cb(int(group_index))

        cache_hit = _try_load_paired_control_shared_dataset_cache(
            runtime_dir=Path(runtime_dir),
            paired_control_run_id=resolved_shared_dataset_cache_run_id,
            requests=group_requests,
            market_env_model_version_id=str(market_env_model_version_id or "").strip(),
        )
        group_parts: Mapping[str, object]
        group_stats: dict[str, object]
        if cache_hit is not None:
            cached_group_parts, cached_group_stats, cache_event = cache_hit
            group_parts = dict(cached_group_parts or {})
            group_stats = dict(cached_group_stats or {})
            shared_dataset_group_hits.append(dict(cache_event))
            _shared_progress_cb(
                {
                    "phase": "shared_dataset_build_reuse_hit",
                    "phase_progress_pct": float(group_index / max(1, total_scope_groups) * 100.0),
                    "snapshot_day_index": 0,
                    "snapshot_day_total": 0,
                    "snapshot_date": "",
                    "groups_emitted": 0,
                }
            )
        else:
            group_checkpoint_path = None
            if shared_dataset_checkpoint_path is not None:
                raw_checkpoint_path = Path(shared_dataset_checkpoint_path)
                group_checkpoint_path = raw_checkpoint_path.with_name(
                    f"{raw_checkpoint_path.stem}.group_{group_index:02d}{raw_checkpoint_path.suffix or '.pkl'}"
                )
            built_group_parts, built_group_stats = build_ssot_ranker_datasets_shared_scan(
                requests=group_requests,
                progress_callback=group_progress_cb,
                market_env_model_version_id=str(market_env_model_version_id or "").strip(),
                checkpoint_path=group_checkpoint_path,
            )
            group_parts = dict(built_group_parts or {})
            group_stats = dict(built_group_stats or {})
            integrity = _validate_shared_dataset_stats_integrity(
                stats_by_trader=dict(group_stats or {}),
                trader_types=[str(req.trader_type) for req in group_requests],
            )
            if isinstance(integrity, dict):
                integrity_rows = integrity.get("by_trader")
                invalid_map = {
                    str(item.get("trader_type") or ""): dict(item)
                    for item in (list(integrity_rows) if isinstance(integrity_rows, list) else [])
                    if isinstance(item, dict) and str(item.get("trader_type") or "").strip()
                }
                for trader_key in [str(req.trader_type) for req in group_requests]:
                    node = _dict_or_empty((group_stats or {}).get(trader_key))
                    node["success"] = False
                    node["error"] = str(integrity.get("error") or "shared_dataset_build_incomplete")
                    node["shared_dataset_build_validation"] = dict(invalid_map.get(trader_key) or {})
                    group_stats[trader_key] = node
            expected_market_env_version_id = str(
                market_env_model_version_id or ""
            ).strip()
            if expected_market_env_version_id:
                for req in group_requests:
                    trader_key = str(req.trader_type)
                    node = _dict_or_empty(group_stats.get(trader_key))
                    binding = _dict_or_empty(
                        node.get("market_env_daily_facts_binding")
                    )
                    if (
                        str(binding.get("status") or "") != "ready"
                        or str(binding.get("model_version_id") or "")
                        != expected_market_env_version_id
                    ):
                        node["success"] = False
                        node["error"] = (
                            "market_env_model_version_binding_mismatch:"
                            f"expected={expected_market_env_version_id}:"
                            f"actual={binding.get('model_version_id')}:"
                            f"status={binding.get('status')}"
                        )
                        group_stats[trader_key] = node
            market_env_binding_valid = all(
                bool(_dict_or_empty(group_stats.get(str(req.trader_type))).get("success", True))
                for req in group_requests
            )
            if resolved_shared_dataset_cache_run_id:
                shared_dataset_group_misses.append(
                    {
                        "status": "miss_rebuilt",
                        "paired_control_run_id": paired_control_run_id,
                        "cache_run_id": resolved_shared_dataset_cache_run_id,
                        "requested_traders": [str(req.trader_type) for req in group_requests],
                    }
                )
                if not isinstance(integrity, dict) and market_env_binding_valid:
                    cache_write = _persist_paired_control_shared_dataset_cache(
                        runtime_dir=Path(runtime_dir),
                        paired_control_run_id=resolved_shared_dataset_cache_run_id,
                        requests=group_requests,
                        parts_by_trader=dict(group_parts),
                        stats_by_trader=dict(group_stats),
                        market_env_model_version_id=str(
                            market_env_model_version_id or ""
                        ).strip(),
                    )
                    if isinstance(cache_write, dict):
                        shared_dataset_group_writes.append(dict(cache_write))
        expected_market_env_version_id = str(market_env_model_version_id or "").strip()
        if expected_market_env_version_id and cache_hit is not None:
            for req in group_requests:
                trader_key = str(req.trader_type)
                node = _dict_or_empty(group_stats.get(trader_key))
                binding = _dict_or_empty(node.get("market_env_daily_facts_binding"))
                if (
                    str(binding.get("status") or "") != "ready"
                    or str(binding.get("model_version_id") or "")
                    != expected_market_env_version_id
                ):
                    node["success"] = False
                    node["error"] = (
                        "market_env_model_version_binding_mismatch:"
                        f"expected={expected_market_env_version_id}:"
                        f"actual={binding.get('model_version_id')}:"
                        f"status={binding.get('status')}"
                    )
                    group_stats[trader_key] = node
        shared_parts_by_trader.update(dict(group_parts or {}))
        shared_stats_by_trader.update(dict(group_stats or {}))
    shared_dataset_build_reuse["hit_group_count"] = int(len(shared_dataset_group_hits))
    shared_dataset_build_reuse["miss_group_count"] = int(len(shared_dataset_group_misses))
    shared_dataset_build_reuse["written_group_count"] = int(len(shared_dataset_group_writes))

    def _train_one(*, trader_type: str, trader_index: int) -> tuple[JsonDict, JsonDict | None, JsonDict]:
        tt = str(trader_type or "").lower().strip() or "stable"
        spec = _dict_or_empty(trader_runtime_specs.get(tt))
        trader_exact_split_ranges = _dict_or_empty(spec.get("exact_split_date_ranges"))
        cfg = cast(_RankerDatasetConfigLike, spec.get("cfg"))
        label_version = str(spec.get("label_version") or "")
        label_family = str(spec.get("label_family") or "raw_return_v1")
        label_epsilon = _float_or_default(spec.get("label_epsilon"), float(risk_adjusted_epsilon))
        tail_risk_threshold = _float_or_default(spec.get("tail_risk_threshold"), 0.08)
        horizon_days = _int_or_default(spec.get("horizon_days"), int(TRADER_HORIZON.get(tt, 5)))
        label_spec = _dict_or_empty(spec.get("label_spec"))
        ds_stats = _dict_or_empty(shared_stats_by_trader.get(tt))
        shared_parts = _dict_or_empty(shared_parts_by_trader.get(tt))
        parts_X = _array_parts_or_empty(shared_parts.get("parts_X"))
        parts_y = _array_parts_or_empty(shared_parts.get("parts_y"))
        group_sizes = _int_list_parts_or_empty(shared_parts.get("group_sizes"))
        group_as_of_dates = _str_list_parts_or_empty(shared_parts.get("group_as_of_dates"))
        future_return_parts = _dict_or_empty(shared_parts.get("future_return_parts"))
        if not bool(ds_stats.get("success", True)):
            return (
                {
                    "trader_type": tt,
                    "success": False,
                    "error": str(ds_stats.get("error") or "dataset_build_failed"),
                    "label_version": label_version,
                    "label_family": label_family,
                    "horizon_days": int(horizon_days),
                },
                ds_stats,
                {},
            )

        prepared_inputs = _prepare_lgbm_ranker_training_inputs(
            trader_type=str(tt),
            cfg=cfg,
            parts_X=parts_X,
            parts_y=parts_y,
            group_sizes=group_sizes,
            group_as_of_dates=group_as_of_dates,
            label_version=str(label_version),
            label_family=str(label_family),
            horizon_days=int(horizon_days),
            ds_stats=_dict_or_empty(ds_stats) if isinstance(ds_stats, Mapping) else None,
            sample_time_decay_enabled=bool(sample_time_decay_enabled),
            sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
            sample_time_decay_weight_min=float(sample_time_decay_weight_min),
            sample_time_decay_weight_max=float(sample_time_decay_weight_max),
            market_state_weight_enabled=bool(market_state_weight_enabled),
            market_state_weight_profile=str(market_state_weight_profile or ""),
            evaluate_new_feature_coverage_gate=evaluate_new_feature_coverage_gate,
            base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
            min_new_feature_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
            feature_supply_registry=feature_supply_registry,
            new_feature_coverage_gate_mode=str(new_feature_coverage_gate_mode or "strict"),
        )
        if not bool(prepared_inputs.get("success")):
            return (
                _dict_or_empty(prepared_inputs.get("model")),
                _dict_or_empty(prepared_inputs.get("ds_stats")) if isinstance(prepared_inputs.get("ds_stats"), Mapping) else None,
                {},
            )
        X_train = np.asarray(prepared_inputs["X_train"], dtype=float)
        y_train = np.asarray(prepared_inputs["y_train"], dtype=int)
        g_train = [_int_or_default(x, 0) for x in _list_or_empty(prepared_inputs.get("g_train"))]
        X_val = np.asarray(prepared_inputs["X_val"], dtype=float)
        y_val = np.asarray(prepared_inputs["y_val"], dtype=int)
        g_val = [_int_or_default(x, 0) for x in _list_or_empty(prepared_inputs.get("g_val"))]
        effective_feature_cols = [str(x) for x in _list_or_empty(prepared_inputs.get("effective_feature_cols"))]
        effective_parts_X = _array_parts_or_empty(prepared_inputs.get("effective_parts_X"))
        w_train = prepared_inputs.get("w_train")
        w_val = prepared_inputs.get("w_val")
        dataset_weight_summary = _dict_or_empty(prepared_inputs.get("dataset_weight_summary"))
        data_quality = _dict_or_empty(prepared_inputs.get("data_quality"))
        if not isinstance(w_train, np.ndarray) or w_train.size != y_train.size or not isinstance(w_val, np.ndarray) or w_val.size != y_val.size:
            raise ValueError("prepared_sample_weight_row_count_mismatch")

        fit_started_at = time.time()
        total_elapsed_before_fit = max(0.0, float(fit_started_at - total_started_at))
        fit_start_completion = 0.70 + (float(trader_index) - 1.0) / max(1.0, float(total_traders)) * 0.25
        fit_start_completion = max(0.0, min(0.999, fit_start_completion))
        fit_start_eta = float(total_elapsed_before_fit / fit_start_completion * (1.0 - fit_start_completion)) if fit_start_completion > 1e-6 else None
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": str(tt),
                "trader_index": int(trader_index),
                "trader_total": int(total_traders),
                "phase": "model_fit_start",
                "phase_progress_pct": 0.0,
                "overall_progress_pct_est": round(float(fit_start_completion * 100.0), 2),
                "elapsed_min": round(float(total_elapsed_before_fit / 60.0), 2),
                "eta_min_est": round(float(fit_start_eta / 60.0), 2) if fit_start_eta is not None else None,
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
            }
        )
        ranker_params = dict(resolved_lgbm_ranker_params_by_trader.get(str(tt)) or resolved_lgbm_ranker_params)
        model = LGBMRanker(
            objective=str(ranker_params.get("objective") or "lambdarank"),
            n_estimators=_int_or_default(ranker_params.get("n_estimators"), 400),
            learning_rate=_float_or_default(ranker_params.get("learning_rate"), 0.05),
            num_leaves=_int_or_default(ranker_params.get("num_leaves"), 63),
            subsample=_float_or_default(ranker_params.get("subsample"), 0.9),
            colsample_bytree=_float_or_default(ranker_params.get("colsample_bytree"), 0.9),
            random_state=_int_or_default(ranker_params.get("random_state"), 42),
            deterministic=bool(ranker_params.get("deterministic", True)),
            force_col_wise=bool(ranker_params.get("force_col_wise", True)),
            max_depth=_int_or_default(ranker_params.get("max_depth"), -1),
            min_child_samples=_int_or_default(ranker_params.get("min_child_samples"), 20),
        )
        model.fit(
            X_train,
            y_train,
            group=g_train,
            sample_weight=w_train,
            eval_set=[(X_val, y_val)],
            eval_group=[g_val],
            eval_sample_weight=[w_val],
            eval_at=[5, 10],
        )
        fit_elapsed = max(0.0, float(time.time() - fit_started_at))
        total_elapsed_after_fit = max(0.0, float(time.time() - total_started_at))
        fit_done_completion = 0.70 + float(trader_index) / max(1.0, float(total_traders)) * 0.25
        fit_done_completion = max(0.0, min(0.999, fit_done_completion))
        fit_done_eta = float(total_elapsed_after_fit / fit_done_completion * (1.0 - fit_done_completion)) if fit_done_completion > 1e-6 else None
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": str(tt),
                "trader_index": int(trader_index),
                "trader_total": int(total_traders),
                "phase": "model_fit_done",
                "phase_progress_pct": 100.0,
                "overall_progress_pct_est": round(float(fit_done_completion * 100.0), 2),
                "elapsed_min": round(float(total_elapsed_after_fit / 60.0), 2),
                "eta_min_est": round(float(fit_done_eta / 60.0), 2) if fit_done_eta is not None else None,
                "fit_elapsed_min": round(float(fit_elapsed / 60.0), 2),
            }
        )

        diagnostics = _compute_lgbm_ranker_post_fit_diagnostics(
            model=model,
            X_val=X_val,
            y_val=y_val,
            g_val=list(g_val),
            group_sizes=group_sizes,
            group_as_of_dates=group_as_of_dates,
            future_return_parts=future_return_parts,
            shared_parts=shared_parts,
            effective_feature_cols=list(effective_feature_cols),
            effective_parts_X=effective_parts_X,
            runtime_dir=runtime_dir,
            compute_future_return_diagnostics_fn=_compute_ranker_future_return_diagnostics,
            model_diagnostic_exceptions=LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS,
        )
        ranking_metrics = _dict_or_empty(diagnostics.get("ranking_metrics"))
        future_return_diagnostics = _dict_or_empty(diagnostics.get("future_return_diagnostics"))
        quality_payload = _dict_or_empty(diagnostics.get("quality_payload"))

        def _deployment_refit_failure(
            *,
            error: str,
            weight_summary: Mapping[str, object] | None = None,
        ) -> tuple[JsonDict, JsonDict | None, JsonDict]:
            return (
                {
                    "trader_type": str(tt),
                    "success": False,
                    "error": str(error),
                    "label_version": str(label_version),
                    "label_family": str(label_family),
                    "horizon_days": int(horizon_days),
                    "train_group_count": int(len(g_train)),
                    "val_group_count": int(len(g_val)),
                    "test_group_count": int(len(group_sizes["test"])),
                    "dataset_weight_summary": dict(weight_summary or {}),
                    "deployment_refit": {
                        "requested": True,
                        "applied": False,
                        "group_count": 0,
                    },
                },
                _dict_or_empty(ds_stats) if isinstance(ds_stats, Mapping) else None,
                dict(quality_payload),
            )

        deployment_refit_applied = False
        deployment_refit_group_count = 0
        deployment_refit_dataset_weight_summary: JsonDict = {}
        if bool(deployment_refit_all_mature_splits):
            refit_parts_x_by_split = {split: list(effective_parts_X.get(split) or []) for split in ("train", "val", "test")}
            refit_parts_y_by_split = {split: list(parts_y.get(split) or []) for split in ("train", "val", "test")}
            refit_groups_by_split = {split: [_int_or_default(value, 0) for value in _list_or_empty(group_sizes.get(split))] for split in ("train", "val", "test")}
            refit_group_alignment_valid = True
            for split in ("train", "val", "test"):
                split_x = refit_parts_x_by_split[split]
                split_y = refit_parts_y_by_split[split]
                split_groups = refit_groups_by_split[split]
                if not split_x or not split_y or not split_groups or len(split_x) != len(split_y) or len(split_y) != len(split_groups):
                    refit_group_alignment_valid = False
                    break
                for x_group, y_group, group_size in zip(
                    split_x,
                    split_y,
                    split_groups,
                    strict=True,
                ):
                    if group_size <= 0 or int(getattr(x_group, "shape", (0,))[0]) != group_size or int(np.asarray(y_group).size) != group_size:
                        refit_group_alignment_valid = False
                        break
                if not refit_group_alignment_valid:
                    break
            if not refit_group_alignment_valid:
                return _deployment_refit_failure(error="deployment_refit_mature_split_alignment_invalid")

            refit_parts_x = [item for split in ("train", "val", "test") for item in refit_parts_x_by_split[split]]
            refit_parts_y = [item for split in ("train", "val", "test") for item in refit_parts_y_by_split[split]]
            refit_groups = [item for split in ("train", "val", "test") for item in refit_groups_by_split[split]]
            X_refit = np.vstack(refit_parts_x).astype(float, copy=False)
            y_refit = np.concatenate(refit_parts_y).astype(int, copy=False)
            refit_group_as_of_dates = {
                "train": [
                    *list(group_as_of_dates.get("train") or []),
                    *list(group_as_of_dates.get("val") or []),
                    *list(group_as_of_dates.get("test") or []),
                ],
                "val": [],
                "test": [],
            }
            refit_weight_parts_x = {
                "train": [
                    *list(parts_X.get("train") or []),
                    *list(parts_X.get("val") or []),
                    *list(parts_X.get("test") or []),
                ],
                "val": [],
                "test": [],
            }
            refit_group_sizes = {
                "train": list(refit_groups),
                "val": [],
                "test": [],
            }
            refit_weights_by_split, deployment_refit_dataset_weight_summary = _build_sample_weights_for_ranker(
                group_as_of_dates=refit_group_as_of_dates,
                parts_X=refit_weight_parts_x,
                group_sizes=refit_group_sizes,
                feature_cols=list(cfg.feature_cols),
                sample_time_decay_enabled=bool(sample_time_decay_enabled),
                sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
                sample_time_decay_weight_min=float(sample_time_decay_weight_min),
                sample_time_decay_weight_max=float(sample_time_decay_weight_max),
                market_state_weight_enabled=bool(market_state_weight_enabled),
                market_state_weight_profile=str(market_state_weight_profile or ""),
                anchor_splits=("train",),
                anchor_policy=STOCK_SELECTION_LGBM_DEPLOYMENT_REFIT_WEIGHT_ANCHOR_POLICY,
            )
            deployment_refit_dataset_weight_summary["market_env_daily_facts_binding"] = _dict_or_empty(dataset_weight_summary.get("market_env_daily_facts_binding"))
            refit_market_state_total = _int_or_default(
                deployment_refit_dataset_weight_summary.get("market_state_total_group_count"),
                0,
            )
            refit_market_state_effective = _int_or_default(
                deployment_refit_dataset_weight_summary.get("market_state_effective_group_count"),
                0,
            )
            if bool(market_state_weight_enabled) and (refit_market_state_total != len(refit_groups) or refit_market_state_effective != refit_market_state_total):
                return _deployment_refit_failure(
                    error="deployment_refit_market_state_coverage_incomplete",
                    weight_summary=deployment_refit_dataset_weight_summary,
                )
            if bool(sample_time_decay_enabled) and not str(deployment_refit_dataset_weight_summary.get("time_decay_anchor_as_of_date") or ""):
                return _deployment_refit_failure(
                    error="deployment_refit_time_decay_anchor_missing",
                    weight_summary=deployment_refit_dataset_weight_summary,
                )
            raw_refit_weights = refit_weights_by_split.get("train")
            if not isinstance(raw_refit_weights, np.ndarray) or raw_refit_weights.size != y_refit.size:
                return _deployment_refit_failure(
                    error="deployment_refit_sample_weight_row_count_mismatch",
                    weight_summary=deployment_refit_dataset_weight_summary,
                )
            w_refit: np.ndarray = raw_refit_weights.astype(float, copy=False)
            deployment_model = LGBMRanker(
                objective=str(ranker_params.get("objective") or "lambdarank"),
                n_estimators=_int_or_default(ranker_params.get("n_estimators"), 400),
                learning_rate=_float_or_default(ranker_params.get("learning_rate"), 0.05),
                num_leaves=_int_or_default(ranker_params.get("num_leaves"), 63),
                subsample=_float_or_default(ranker_params.get("subsample"), 0.9),
                colsample_bytree=_float_or_default(ranker_params.get("colsample_bytree"), 0.9),
                random_state=_int_or_default(ranker_params.get("random_state"), 42),
                deterministic=bool(ranker_params.get("deterministic", True)),
                force_col_wise=bool(ranker_params.get("force_col_wise", True)),
                max_depth=_int_or_default(ranker_params.get("max_depth"), -1),
                min_child_samples=_int_or_default(ranker_params.get("min_child_samples"), 20),
            )
            deployment_model.fit(
                X_refit,
                y_refit,
                group=refit_groups,
                sample_weight=w_refit,
            )
            model = deployment_model
            deployment_refit_applied = True
            deployment_refit_group_count = int(len(refit_groups))

        model_dataset_weight_summary = dict(deployment_refit_dataset_weight_summary) if deployment_refit_applied else dict(dataset_weight_summary)

        model_path = out_dir / f"{tt}__{job_id}.pkl"
        trader_training_parameter_snapshot = dict(training_parameter_snapshot)
        trader_training_parameter_snapshot["lgbm_ranker_overrides"] = dict(requested_lgbm_ranker_params_by_trader.get(str(tt)) or {})
        trader_training_parameter_snapshot["resolved_lgbm_ranker_params"] = dict(ranker_params)
        artifact_payload = _build_lgbm_ranker_model_artifact_payload(
            model=model,
            trader_type=str(tt),
            effective_feature_cols=list(effective_feature_cols),
            design_version=str(design_version),
            feature_set_version=str(feature_set_version),
            label_family_version=str(label_family_version),
            resolved_training_profile_id=str(resolved_training_profile_id),
            training_profile_source=str(training_profile_source),
            training_parameter_snapshot=trader_training_parameter_snapshot,
            ds_stats=_dict_or_empty(ds_stats) if isinstance(ds_stats, Mapping) else None,
            label_version=str(label_version),
            label_family=str(label_family),
            risk_adjusted_label=bool(risk_adjusted_label),
            label_epsilon=float(label_epsilon),
            tail_risk_threshold=float(tail_risk_threshold),
            entry_delay_days=int(entry_delay_days),
            horizon_days=int(horizon_days),
            commission=float(commission),
            slippage=float(slippage),
            cost_source=str(cost_source),
            target_encoding=str(target_encoding),
            train_group_count=int(len(g_train)),
            val_group_count=int(len(g_val)),
            test_group_count=int(len(group_sizes["test"])),
            ranking_metrics=dict(ranking_metrics),
            future_return_diagnostics=dict(future_return_diagnostics),
            data_quality=dict(data_quality) if isinstance(data_quality, Mapping) else {},
            dataset_weight_summary=model_dataset_weight_summary,
            price_input_identity=_shared_dataset_helpers.build_price_input_identity(
                {
                    "start_yyyymmdd": str(trader_window_cfg["start_yyyymmdd"]),
                    "end_yyyymmdd": str(trader_window_cfg["end_yyyymmdd"]),
                    "price_adjustment_semantics": str(price_adjustment_semantics),
                }
            ),
        )
        evaluation_model_source = (
            "pre_refit_deployment_diagnostic_not_promotion_evidence" if trader_exact_split_ranges and bool(deployment_refit_all_mature_splits) else "pre_refit_internal_validation"
        )
        artifact_payload["deployment_refit"] = {
            "requested": bool(deployment_refit_all_mature_splits),
            "applied": bool(deployment_refit_applied),
            "group_count": int(deployment_refit_group_count),
            "evaluation_model_source": evaluation_model_source,
            "evaluation_dataset_weight_summary": (dict(dataset_weight_summary) if deployment_refit_applied else {}),
        }
        if trader_exact_split_ranges:
            artifact_payload["exact_split_date_ranges"] = dict(trader_exact_split_ranges)
        with model_path.open("wb") as f:
            pickle.dump(artifact_payload, f)

        model_result = _build_lgbm_ranker_model_result_payload(
            trader_type=str(tt),
            model_path=model_path,
            label_version=str(label_version),
            label_family=str(label_family),
            risk_adjusted_label=bool(risk_adjusted_label),
            label_epsilon=float(label_epsilon),
            industry_neutral_label=bool(label_spec.get("industry_neutral_label", industry_neutral_label)),
            tail_risk_threshold=float(tail_risk_threshold),
            entry_delay_days=int(entry_delay_days),
            horizon_days=int(horizon_days),
            commission=float(commission),
            slippage=float(slippage),
            cost_source=str(cost_source),
            target_encoding=str(target_encoding),
            design_version=str(design_version),
            feature_set_version=str(feature_set_version),
            feature_contract_source=str(feature_contract_source),
            label_family_version=str(label_family_version),
            resolved_training_profile_id=str(resolved_training_profile_id),
            training_profile_source=str(training_profile_source),
            train_window_months=int(train_window_months),
            val_window_months=int(val_window_months),
            test_window_months=int(test_window_months),
            sample_time_decay_enabled=bool(sample_time_decay_enabled),
            sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
            sample_time_decay_weight_min=float(sample_time_decay_weight_min),
            sample_time_decay_weight_max=float(sample_time_decay_weight_max),
            market_state_weight_enabled=bool(market_state_weight_enabled),
            market_state_weight_profile=str(market_state_weight_profile or ""),
            train_group_count=int(len(g_train)),
            val_group_count=int(len(g_val)),
            test_group_count=int(len(group_sizes["test"])),
            ranking_metrics=dict(ranking_metrics),
            future_return_diagnostics=dict(future_return_diagnostics),
            data_quality=dict(data_quality) if isinstance(data_quality, dict) else {},
            dataset_weight_summary=model_dataset_weight_summary,
            effective_feature_cols=list(effective_feature_cols),
        )
        model_result["price_input_identity"] = dict(_dict_or_empty(artifact_payload.get("price_input_identity")))
        model_result["recipe_identity"] = dict(
            build_lgbm_recipe_identity(
                {
                    **dict(trader_training_parameter_snapshot),
                    "risk_adjusted_label": bool(risk_adjusted_label),
                    "risk_adjusted_epsilon": float(risk_adjusted_epsilon),
                    "industry_neutral_label": bool(industry_neutral_label),
                }
            )
        )
        deployment_refit_payload = _dict_or_empty(artifact_payload.get("deployment_refit"))
        model_result["deployment_refit"] = deployment_refit_payload
        if trader_exact_split_ranges:
            model_result["exact_split_date_ranges"] = dict(trader_exact_split_ranges)
        return (
            model_result,
            _dict_or_empty(ds_stats) if isinstance(ds_stats, Mapping) else None,
            quality_payload,
        )

    models: JsonRows = []
    ds_by_trader: dict[str, JsonDict] = {}
    quality_inputs_by_trader: dict[str, JsonDict] = {}
    for idx, tt in enumerate(list(trader_types), start=1):
        if str(tt) in set(paired_control_frozen_traders):
            models.append(_dict_or_empty(baseline_models_by_trader.get(str(tt))))
            if isinstance(baseline_ds_by_trader.get(str(tt)), Mapping):
                ds_by_trader[str(tt)] = _dict_or_empty(baseline_ds_by_trader.get(str(tt)))
            continue
        m, ds_stats, quality_inputs = _train_one(trader_type=str(tt), trader_index=int(idx))
        models.append(dict(m))
        if isinstance(ds_stats, Mapping):
            ds_by_trader[str(tt)] = ds_stats
        if isinstance(quality_inputs, Mapping) and quality_inputs:
            quality_inputs_by_trader[str(tt)] = dict(quality_inputs)
    label_distribution_by_trader = _extract_label_distribution_by_trader(ds_by_trader)
    market_state_slice_diagnostics_by_trader = _extract_market_state_slice_diagnostics_by_trader(models)
    data_quality_alerts = _build_data_quality_alerts(models)

    return finalize_ssot_ranker_training_outputs(
        runtime_dir=Path(runtime_dir),
        as_of_date=str(as_of_date),
        job_id=str(job_id),
        design_version=str(design_version),
        feature_set_version=str(feature_set_version),
        feature_contract_source=str(feature_contract_source),
        label_family_version=str(label_family_version),
        resolved_training_profile_id=str(resolved_training_profile_id),
        training_profile_source=str(training_profile_source),
        style_fit_shadow_label_version=str(STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION),
        style_fit_shadow_artifact_path=str(_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH),
        style_fit_shadow_pending_status=str(_STYLE_FIT_SHADOW_PENDING_STATUS),
        models=models,
        trader_types=list(trader_types),
        feature_cols=list(feature_cols),
        risk_adjusted_label=bool(risk_adjusted_label),
        risk_adjusted_epsilon=float(risk_adjusted_epsilon),
        industry_neutral_label=bool(industry_neutral_label),
        train_window_months=int(train_window_months),
        val_window_months=int(val_window_months),
        test_window_months=int(test_window_months),
        sample_time_decay_enabled=bool(sample_time_decay_enabled),
        sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
        sample_time_decay_weight_min=float(sample_time_decay_weight_min),
        sample_time_decay_weight_max=float(sample_time_decay_weight_max),
        market_state_weight_enabled=bool(market_state_weight_enabled),
        market_state_weight_profile=str(market_state_weight_profile or ""),
        window_cfg=dict(window_cfg),
        training_parameter_snapshot=dict(training_parameter_snapshot),
        stock_behavior_preflight=dict(stock_behavior_preflight),
        ds_by_trader=cast(JsonDict, dict(ds_by_trader)),
        label_distribution_by_trader=dict(label_distribution_by_trader),
        market_state_slice_diagnostics_by_trader=dict(market_state_slice_diagnostics_by_trader),
        feature_scope_tracking=dict(feature_scope_tracking),
        shared_dataset_build_reuse=dict(shared_dataset_build_reuse),
        normalized_label_spec_overrides_by_trader=dict(normalized_label_spec_overrides_by_trader),
        quality_inputs_by_trader=cast(JsonDict, dict(quality_inputs_by_trader)),
        quality_include_splits=("test",) if (normalized_exact_split_ranges or normalized_exact_split_ranges_by_trader) else ("val",),
        baseline_quality_by_trader=cast(JsonDict, dict(baseline_quality_by_trader)),
        baseline_quality_payload=baseline_quality_payload,
        data_quality_alerts=list(data_quality_alerts),
        build_quality_snapshot_from_ranker_parts=build_stock_selection_quality_snapshot_from_ranker_parts,
        persist_quality_snapshot=persist_stock_selection_quality_snapshot,
        generate_quality_weekly_rollup=generate_stock_selection_quality_weekly_rollup,
        generate_quality_regime_slice=generate_stock_selection_quality_regime_slice,
        generate_factor_governance=generate_stock_selection_factor_governance,
        build_trader_quality_manifest_summary=build_trader_quality_manifest_summary,
        merge_quality_snapshot_by_trader=_merge_quality_snapshot_by_trader,
        validate_shared_dataset_stats_integrity=_validate_shared_dataset_stats_integrity,
        quality_gate_exceptions=LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS,
    )


def _new_lgbm_job_id() -> str:
    return datetime.now().strftime("lgbm_train_%Y%m%d_%H%M%S")


def _iter_selection_snapshot_paths(runtime_dir: Path) -> list[Path]:
    """Return canonical stock-selection snapshots from the runtime SSOT."""
    runtime_history = runtime_dir / "stock_selection_history"
    if not runtime_history.exists() or not runtime_history.is_dir():
        return []
    return sorted(runtime_history.glob("*_stock_selection_by_trader.json"))


_SELECTION_SNAPSHOT_CONTENT_HASH_STRATEGY = "sha256_v1_sorted_filename_len_u32be_content_len_u64be_raw_bytes"


def _load_selection_samples(
    *,
    runtime_dir: Path,
    window_days: int,
    as_of_date: date | None = None,
) -> tuple[list[_SelectionSample], JsonDict]:
    """从历史快照中构造训练样本列表（仅使用真实落盘的选股结果）。"""
    resolved_as_of_date = as_of_date or date.today()
    cutoff = resolved_as_of_date - timedelta(days=int(window_days))

    samples: list[_SelectionSample] = []
    by_trader_counts: dict[str, int] = {}
    symbols: set[str] = set()
    snapshot_file_count = 0
    snapshot_content_digest = hashlib.sha256()

    for path in _iter_selection_snapshot_paths(runtime_dir):
        # 文件名以 YYYY-MM-DD_ 开头
        as_of = path.name.split("_", 1)[0]
        try:
            as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        except ValueError:
            continue
        if as_of_dt < cutoff or as_of_dt > resolved_as_of_date:
            continue

        try:
            raw_content = path.read_bytes()
            payload = json.loads(raw_content.decode("utf-8"))
        except LGBM_RUNTIME_JSON_READ_EXCEPTIONS:
            continue

        filename_bytes = path.name.encode("utf-8")
        snapshot_content_digest.update(len(filename_bytes).to_bytes(4, "big"))
        snapshot_content_digest.update(filename_bytes)
        snapshot_content_digest.update(len(raw_content).to_bytes(8, "big"))
        snapshot_content_digest.update(raw_content)
        snapshot_file_count += 1

        if not isinstance(payload, dict):
            continue
        by_trader = payload.get("stock_selection_by_trader")
        if not isinstance(by_trader, dict):
            continue

        for trader_type, item in by_trader.items():
            tt = str(trader_type).lower()
            if not isinstance(item, dict):
                continue
            selected = item.get("selected_symbols")
            if not isinstance(selected, list):
                continue
            used_moe = bool(item.get("used_moe", False))
            trace_id = item.get("trace_id")
            trace_id_str = str(trace_id) if trace_id is not None else None

            for sym in selected:
                symbol = str(sym).strip()
                if not symbol:
                    continue
                samples.append(
                    _SelectionSample(
                        as_of_date=as_of,
                        trader_type=tt,
                        symbol=symbol,
                        used_moe=used_moe,
                        trace_id=trace_id_str,
                    )
                )
                symbols.add(symbol)
                by_trader_counts[tt] = by_trader_counts.get(tt, 0) + 1

    stats = {
        "selection_record_count": len(samples),
        "unique_symbols": len(symbols),
        "by_trader_counts": by_trader_counts,
        "window_start_date": cutoff.isoformat(),
        "window_end_date": resolved_as_of_date.isoformat(),
        "selection_snapshot_file_count": snapshot_file_count,
        "selection_snapshot_content_sha256": snapshot_content_digest.hexdigest(),
        "selection_snapshot_content_hash_strategy": _SELECTION_SNAPSHOT_CONTENT_HASH_STRATEGY,
    }
    return samples, stats


def _build_features_and_label(
    *,
    symbol: str,
    as_of_date: str,
    horizon_days: int,
    lookback_days: int,
    commission: float,
    slippage: float,
) -> tuple[dict[str, float], float] | None:
    """从真实行情构造 (features, label)。返回 None 表示缺数据应丢弃。"""
    mgr = get_local_unified_data_manager()
    base_dt = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    start = (base_dt - timedelta(days=lookback_days + 20)).isoformat()
    end = (base_dt + timedelta(days=horizon_days + 30)).isoformat()

    raw = mgr.get_stock_data(symbol=symbol, start_date=start, end_date=end)
    if not isinstance(raw, pd.DataFrame) or raw.empty:
        return None
    feats = build_supervised_features(ohlcv_df=raw, as_of_date=as_of_date)
    if feats is None:
        return None
    # SSOT label (stage-1): executable open->open (T+1 entry).
    y = build_open_to_open_return_label(
        ohlcv_df=raw,
        as_of_date=as_of_date,
        entry_delay_days=1,
        horizon_days=int(horizon_days),
        commission=float(commission),
        slippage=float(slippage),
    )
    if y is None:
        return None
    return feats, float(y)


def _train_supervised_baseline_models(
    *,
    samples: list[_SelectionSample],
    model_dir: Path,
    as_of_date: str,
    job_id: str,
) -> JsonDict:
    """训练每个 trader_type 一套可解释 baseline（Ridge）。"""
    if not samples:
        return {"success": False, "error": "no_selection_samples", "models": []}

    try:
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import Pipeline
        from sklearn.preprocessing import StandardScaler
    except LGBM_RUNTIME_OPTIONAL_IMPORT_EXCEPTIONS as exc:  # pragma: no cover
        return {"success": False, "error": f"sklearn_unavailable:{exc}", "models": []}

    try:
        commission, slippage, _cost_source = _resolve_lgbm_cost_assumptions()
    except LGBMCostAssumptionError as exc:
        return {"success": False, "error": str(exc), "models": []}
    horizon_days = 5
    lookback_days = 90

    by_trader: dict[str, list[_SelectionSample]] = {}
    for s in samples:
        by_trader.setdefault(s.trader_type, []).append(s)

    trained: JsonRows = []
    total_samples = 0

    for trader_type, items in sorted(by_trader.items()):
        rows: JsonRows = []
        y_list: list[float] = []

        drop_reasons: dict[str, int] = {}
        for it in items:
            built = _build_features_and_label(
                symbol=it.symbol,
                as_of_date=it.as_of_date,
                horizon_days=horizon_days,
                lookback_days=lookback_days,
                commission=commission,
                slippage=slippage,
            )
            if built is None:
                drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
                continue
            feats, y = built
            row: JsonDict = dict(feats)
            row["as_of_date"] = str(it.as_of_date)
            row["symbol"] = str(it.symbol)
            rows.append(row)
            y_list.append(float(y))

        if not rows:
            trained.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "no_trainable_rows",
                    "drop_reasons": drop_reasons,
                }
            )
            continue

        df = pd.DataFrame(rows)
        # 时间切分：最后 20% 作为验证
        df = df.sort_values(["as_of_date", "symbol"], ascending=[True, True])
        y_arr = np.asarray(y_list, dtype=float)

        feature_cols = ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]
        X = df[feature_cols].to_numpy(dtype=float)
        if X.shape[0] != y_arr.shape[0]:
            trained.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "error": "shape_mismatch",
                    "row_count": int(X.shape[0]),
                    "label_count": int(y_arr.shape[0]),
                }
            )
            continue

        n = int(X.shape[0])
        split = max(1, int(n * 0.8))
        X_train, y_train = X[:split], y_arr[:split]
        X_val, y_val = X[split:], y_arr[split:]

        pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        pipe.fit(X_train, y_train)

        # 评估（轻量）
        y_pred = pipe.predict(X_val) if len(y_val) > 0 else np.asarray([], dtype=float)
        r2 = float(np.corrcoef(y_val, y_pred)[0, 1] ** 2) if len(y_val) >= 2 else 0.0

        out_dir = model_dir / "stock_selection_supervised"
        out_dir.mkdir(parents=True, exist_ok=True)
        model_path = out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": pipe,
                    "feature_cols": feature_cols,
                    "trained_at": datetime.now().isoformat(),
                    "trader_type": trader_type,
                    "horizon_days": horizon_days,
                    "commission": commission,
                    "slippage": slippage,
                },
                f,
            )

        trained.append(
            {
                "trader_type": trader_type,
                "success": True,
                "row_count": int(n),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "r2_proxy": float(r2),
                "feature_cols": feature_cols,
                "model_path": str(model_path.as_posix()),
                "drop_reasons": drop_reasons,
            }
        )
        total_samples += int(n)

    # 写入轻量 manifest（便于回放/审计）
    pm = get_path_manager()
    runtime_dir = pm.get_runtime_dir()
    manifest_dir = runtime_dir / "stock_selection_supervised"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_supervised_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "design_version": STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
                "feature_set_version": STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
                "label_version": STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "total_samples": total_samples,
                "models": trained,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    any_ok = any(bool(m.get("success")) for m in trained)
    return {
        "success": any_ok,
        "error": "" if any_ok else "no_models_trained",
        "total_samples": total_samples,
        "manifest_path": str(manifest_path.as_posix()),
        "models": trained,
    }


def _encode_rank_labels_0_4(vals: list[float]) -> list[int]:
    """Encode float labels into integer bins [0..4] preserving ordering.

    Motivation: LightGBM Ranker (lambdarank) requires integer relevance labels.
    We intentionally keep the bin count small to avoid having to configure label_gain.
    """
    return encode_rank_labels_legacy_0_4(vals)


def _train_lgbm_ranker_models_from_selection_history(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    job_id: str,
    window_days: int,
) -> JsonDict:
    """从 stock_selection_history 快照训练 LGBMRanker（截面排序，按交易日分组）。"""
    try:
        from lightgbm.sklearn import LGBMRanker
    except LGBM_RUNTIME_OPTIONAL_IMPORT_EXCEPTIONS as exc:  # pragma: no cover
        return {"success": False, "error": f"lightgbm_unavailable:{exc}", "models": []}

    try:
        commission, slippage, _cost_source = _resolve_lgbm_cost_assumptions()
    except LGBMCostAssumptionError as exc:
        return {"success": False, "error": str(exc), "models": []}

    entry_delay_days = 1
    horizon_days = 5
    label_version = "label_v2_open_open_h5"
    # LightGBM ranking objective expects integer relevance labels (>=0).
    # We compute float returns (open->open, net of costs) as the "true" label,
    # then encode per-day (group) into small integer bins [0..4] (facts-only encoding).
    target_encoding = "per_group_quantile_0_4"

    # 近似 embargo（按 group 数做薄保护；更严格的 purged split/embargo 口径见 `docs/architecture/STOCK_SELECTION_TRAINING_GOVERNANCE.md`）
    embargo_groups = int(entry_delay_days + horizon_days)

    cutoff = date.today() - timedelta(days=int(window_days))
    mgr = get_local_unified_data_manager()

    # --- Build groups by as_of_date (each day is one query group) ---
    groups: list[tuple[str, list[str]]] = []
    for path in _iter_selection_snapshot_paths(runtime_dir):
        as_of = path.name.split("_", 1)[0]
        try:
            as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        except LGBM_RUNTIME_TIMESTAMP_PARSE_EXCEPTIONS:
            continue
        if as_of_dt < cutoff:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except LGBM_RUNTIME_JSON_READ_EXCEPTIONS:
            continue
        if not isinstance(payload, dict):
            continue
        cand = payload.get("candidate_universe_tradable") or payload.get("candidate_universe")
        if not isinstance(cand, list):
            continue
        syms = [str(x).strip() for x in cand if str(x).strip()]
        if len(syms) < 2:
            continue
        groups.append((as_of, syms[:200]))  # cap for tractability

    if not groups:
        return {"success": False, "error": "no_candidate_universe_groups", "models": []}

    groups.sort(key=lambda x: x[0])

    rows: JsonRows = []
    y_list: list[int] = []
    group_sizes: list[int] = []
    drop_reasons: dict[str, int] = {}

    for as_of, syms in groups:
        n0 = 0
        tmp_rows: JsonRows = []
        tmp_y_float: list[float] = []
        base_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        start = (base_dt - timedelta(days=120)).isoformat()
        end = (base_dt + timedelta(days=horizon_days + entry_delay_days + 30)).isoformat()

        for sym in syms:
            try:
                raw = mgr.get_stock_data(symbol=str(sym), start_date=start, end_date=end)
            except LGBM_RUNTIME_DATA_MANAGER_READ_EXCEPTIONS:
                raw = None
            if raw is None or getattr(raw, "empty", True):
                drop_reasons["missing_data"] = drop_reasons.get("missing_data", 0) + 1
                continue

            feats = build_stock_selection_features_v2(ohlcv_df=raw, as_of_date=as_of)
            if feats is None:
                drop_reasons["missing_features"] = drop_reasons.get("missing_features", 0) + 1
                continue

            y = build_open_to_open_return_label(
                ohlcv_df=raw,
                as_of_date=as_of,
                entry_delay_days=entry_delay_days,
                horizon_days=horizon_days,
                commission=float(commission),
                slippage=float(slippage),
            )
            if y is None:
                drop_reasons["missing_label"] = drop_reasons.get("missing_label", 0) + 1
                continue

            row: JsonDict = dict(feats)
            row["as_of_date"] = str(as_of)
            row["symbol"] = str(sym)
            tmp_rows.append(row)
            tmp_y_float.append(float(y))
            n0 += 1

        # Ranker needs group size >= 2
        if n0 >= 2:
            rows.extend(tmp_rows)
            y_list.extend(_encode_rank_labels_0_4(tmp_y_float))
            group_sizes.append(int(n0))
        else:
            drop_reasons["group_too_small"] = drop_reasons.get("group_too_small", 0) + 1

    if not group_sizes:
        return {"success": False, "error": "no_trainable_groups", "models": [], "drop_reasons": drop_reasons}

    df = pd.DataFrame(rows)
    y_arr = np.asarray(y_list, dtype=int)

    feature_cols = sorted([c for c in df.columns if c not in {"as_of_date", "symbol"}])
    X_all = df[feature_cols].to_numpy(dtype=float)
    if X_all.shape[0] != y_arr.shape[0]:
        return {"success": False, "error": "shape_mismatch", "models": []}

    n_groups = int(len(group_sizes))
    split = max(1, int(n_groups * 0.8))
    train_groups = max(0, split - embargo_groups)
    if train_groups <= 0:
        train_groups = max(1, split)
    if split >= n_groups:
        split = max(1, n_groups - 1)

    # cumulative offsets
    offsets = [0]
    for g in group_sizes:
        offsets.append(offsets[-1] + int(g))

    train_end = offsets[train_groups]
    val_start = offsets[split]
    val_end = offsets[-1]

    X_train = X_all[:train_end]
    y_train = y_arr[:train_end]
    g_train = group_sizes[:train_groups]

    X_val = X_all[val_start:val_end]
    y_val = y_arr[val_start:val_end]
    g_val = group_sizes[split:]

    if len(g_train) < 1 or len(g_val) < 1:
        return {"success": False, "error": "insufficient_groups_for_split", "models": [], "group_count": n_groups}

    model = LGBMRanker(
        objective="lambdarank",
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=63,
        subsample=0.9,
        colsample_bytree=0.9,
        random_state=42,
    )
    # LightGBM sklearn API signature varies across versions; do not pass unsupported kwargs (e.g. verbose).
    # We keep eval_set so training can early-diagnose obvious issues, but rely on default logging behavior.
    model.fit(
        X_train,
        y_train,
        group=g_train,
        eval_set=[(X_val, y_val)],
        eval_group=[g_val],
        eval_at=[5, 10],
    )

    out_dir = model_dir / "stock_selection_lgbm_ranker"
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = out_dir / f"default__{job_id}.pkl"
    with model_path.open("wb") as f:
        pickle.dump(
            {
                "model": model,
                "feature_cols": feature_cols,
                "trained_at": datetime.now().isoformat(),
                "label_version": label_version,
                "entry_delay_days": entry_delay_days,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "target_encoding": target_encoding,
                "group_key": "as_of_date",
                "group_count": int(n_groups),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "drop_reasons": drop_reasons,
            },
            f,
        )

    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_lgbm_ranker_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "training_env_ready": True,
                "training_env_status": "ready",
                "label_version": label_version,
                "entry_delay_days": entry_delay_days,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "target_encoding": target_encoding,
                "group_key": "as_of_date",
                "group_count": int(n_groups),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "feature_cols": feature_cols,
                "model_path": str(model_path.as_posix()),
                "drop_reasons": drop_reasons,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    return {
        "success": True,
        "error": "",
        "models": [
            {
                "trader_type": "default",
                "success": True,
                "model_path": str(model_path.as_posix()),
                "label_version": label_version,
                "feature_cols": feature_cols,
                "group_key": "as_of_date",
                "group_count": int(n_groups),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "drop_reasons": drop_reasons,
            }
        ],
        "manifest_path": str(manifest_path.as_posix()),
    }

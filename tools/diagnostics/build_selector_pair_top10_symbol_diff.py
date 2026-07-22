#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_selector_pair_top10_symbol_diff.py
文件名：build_selector_pair_top10_symbol_diff.py
文件职责：只读生成 selector paired-control 前排换票 symbol 级差异报告。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pickle
import re
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, SupportsFloat, SupportsIndex, cast

import numpy as np

if TYPE_CHECKING:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import SSOTRankerDatasetConfig

_DIAGNOSTIC_VERSION = "selector_pair_top10_symbol_diff_v1"
_DEFAULT_PROFILE_FEATURES = (
    "avg_amount_60d",
    "total_mv_log",
    "circ_mv_log",
    "return_5d",
    "return_10d",
    "return_20d",
    "return_60d",
    "volatility_20d",
    "pullback_from_20d_high",
    "sector_heat_strength",
    "industry_flow_balance_ratio",
    "market_env_probability_top2_margin",
    "crash_tail_ratio_20d",
)


class _PredictModel(Protocol):
    def predict(self, feature_matrix: np.ndarray) -> object: ...


class _RankerRequest(Protocol):
    cfg: SSOTRankerDatasetConfig

    encode_relevance: Callable[[list[float]], list[int]]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_payload_not_object:{Path(path).as_posix()}")
    return payload


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _safe_float(value: object) -> float | None:
    if value is None or not isinstance(
        value,
        str | bytes | bytearray | SupportsFloat | SupportsIndex,
    ):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_mean(values: list[float | None]) -> float | None:
    clean_values = [float(item) for item in values if item is not None and math.isfinite(float(item))]
    if not clean_values:
        return None
    return float(sum(clean_values) / len(clean_values))


def _normalize_horizon_map(raw_map: object, row_index: int) -> dict[str, float | None]:
    if not isinstance(raw_map, dict):
        return {}
    output: dict[str, float | None] = {}
    for horizon_key, horizon_values in raw_map.items():
        try:
            output[str(horizon_key)] = _safe_float(horizon_values[row_index])
        except (IndexError, TypeError, KeyError):
            output[str(horizon_key)] = None
    return output


def _resolve_model_path(raw_path: str, *, manifest_path: Path) -> Path:
    model_path = Path(str(raw_path))
    if model_path.exists():
        return model_path
    cwd_path = Path.cwd() / model_path
    if cwd_path.exists():
        return cwd_path
    manifest_relative_path = manifest_path.parent / model_path
    if manifest_relative_path.exists():
        return manifest_relative_path
    raise FileNotFoundError(f"model_path_not_found:{raw_path}")


def _extract_model(bundle: object) -> _PredictModel:
    if isinstance(bundle, dict):
        for key in ("model", "ranker", "estimator"):
            model = bundle.get(key)
            if model is not None and hasattr(model, "predict"):
                return cast(_PredictModel, model)
    if hasattr(bundle, "predict"):
        return cast(_PredictModel, bundle)
    raise ValueError("invalid_model_bundle_missing_predict")


def _load_model(model_path: Path) -> _PredictModel:
    return _extract_model(pickle.loads(Path(model_path).read_bytes()))


def _safe_path_segment(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return "__empty__"
    sanitized = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._")
    if not sanitized:
        sanitized = "__empty__"
    suffix = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]
    return f"{sanitized[:48]}__{suffix}"


def _shared_dataset_cache_root() -> Path:
    override_root = str(os.getenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", "") or "").strip()
    if override_root:
        return Path(override_root).expanduser()
    return Path("/tmp/selector_quality_repair/shared_dataset_build_cache")


def _build_request_from_manifest(
    *,
    manifest: dict[str, Any],
    trader_type: str,
    split: str,
) -> tuple[Any, list[str], dict[str, Any]]:
    from zservices.training.stock_selection_quality_service import _build_shared_requests_from_manifest

    requests, model_entry_by_trader, feature_cols = _build_shared_requests_from_manifest(
        manifest=manifest,
        trader_filter={str(trader_type).strip().lower()},
    )
    if not requests:
        raise ValueError(f"manifest_has_no_request_for_trader:{trader_type}")
    request = cast(_RankerRequest, requests[0])
    return request, list(feature_cols), dict(model_entry_by_trader[str(trader_type).strip().lower()])


def _iter_ranker_groups(
    *,
    request: _RankerRequest,
    split: str,
    max_groups: int | None,
    max_symbols_per_day: int | None,
) -> tuple[Any, dict[str, Any]]:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import iter_ssot_cross_section_ranker_groups

    return iter_ssot_cross_section_ranker_groups(
        cfg=request.cfg,
        encode_relevance=request.encode_relevance,
        include_splits=(str(split),),
        max_groups=max_groups,
        max_symbols_per_day=max_symbols_per_day,
    )


def _iter_cached_ranker_groups_from_parts(
    *,
    cached_parts: dict[str, Any],
    split: str,
    max_groups: int | None,
    expected_window_start: str = "",
    expected_window_end: str = "",
) -> tuple[Any, dict[str, Any]] | None:
    parts_X = _as_dict(cached_parts.get("parts_X"))
    group_symbols = _as_dict(cached_parts.get("group_symbols"))
    group_as_of_dates = _as_dict(cached_parts.get("group_as_of_dates"))
    future_return_parts = _as_dict(cached_parts.get("future_return_parts"))
    future_max_drawdown_parts = _as_dict(cached_parts.get("future_max_drawdown_parts"))
    split_key = str(split)
    split_X = list(parts_X.get(split_key) or [])
    split_symbols = list(group_symbols.get(split_key) or [])
    split_dates = [str(item) for item in list(group_as_of_dates.get(split_key) or [])]
    if not split_X or not split_symbols or not split_dates:
        return None
    group_count = min(len(split_X), len(split_symbols), len(split_dates))
    group_indices = list(range(group_count))
    if expected_window_start or expected_window_end:
        group_indices = [
            index
            for index in group_indices
            if (not expected_window_start or split_dates[index] >= expected_window_start)
            and (not expected_window_end or split_dates[index] <= expected_window_end)
        ]
        if not group_indices:
            return None
    if max_groups is not None:
        group_indices = group_indices[: max(0, int(max_groups))]
    groups: list[dict[str, Any]] = []
    for group_index in group_indices:
        feature_matrix = np.asarray(split_X[group_index], dtype=float)
        symbols = [str(item) for item in list(split_symbols[group_index] or [])]
        if feature_matrix.ndim != 2 or feature_matrix.shape[0] != len(symbols):
            return None
        future_returns_by_horizon = {}
        split_future_parts = _as_dict(future_return_parts.get(split_key))
        for horizon_key, horizon_groups in dict(split_future_parts or {}).items():
            horizon_list = list(horizon_groups or [])
            if group_index < len(horizon_list):
                future_returns_by_horizon[str(horizon_key)] = np.asarray(horizon_list[group_index], dtype=float)
        future_max_drawdowns_by_horizon = {}
        split_dd_parts = _as_dict(future_max_drawdown_parts.get(split_key))
        for horizon_key, horizon_groups in dict(split_dd_parts or {}).items():
            horizon_list = list(horizon_groups or [])
            if group_index < len(horizon_list):
                future_max_drawdowns_by_horizon[str(horizon_key)] = np.asarray(horizon_list[group_index], dtype=float)
        groups.append(
            {
                "as_of_date": str(split_dates[group_index]),
                "split": str(split_key),
                "X": feature_matrix,
                "symbols": symbols,
                "future_returns_by_horizon": future_returns_by_horizon,
                "future_max_drawdowns_by_horizon": future_max_drawdowns_by_horizon,
            }
        )
    return iter(groups), {
        "success": True,
        "source": "paired_control_shared_dataset_cache",
        "group_count": int(len(group_indices)),
        "requires_ssot_rebuild": False,
    }


def _manifest_exact_split_window(
    *,
    manifest: dict[str, Any],
    trader_type: str,
) -> tuple[str, str]:
    metadata = _as_dict(manifest.get("metadata"))
    summaries = _as_dict(metadata.get("ic_ir_summary"))
    summary = _as_dict(summaries.get(str(trader_type).strip().lower()))
    start = str(summary.get("window_start") or "").strip()
    end = str(summary.get("window_end") or "").strip()
    return start, end


def _try_iter_ranker_groups_from_shared_dataset_cache(
    *,
    baseline_manifest: dict[str, Any],
    candidate_manifest: dict[str, Any],
    trader_type: str,
    split: str,
    feature_cols: list[str],
    max_groups: int | None,
    max_symbols_per_day: int | None,
) -> tuple[Any, dict[str, Any]] | None:
    if max_symbols_per_day is not None:
        return None
    baseline_pair_id = str(baseline_manifest.get("paired_control_run_id") or "").strip()
    candidate_pair_id = str(candidate_manifest.get("paired_control_run_id") or "").strip()
    paired_control_run_id = candidate_pair_id or baseline_pair_id
    baseline_window = _manifest_exact_split_window(
        manifest=baseline_manifest,
        trader_type=trader_type,
    )
    candidate_window = _manifest_exact_split_window(
        manifest=candidate_manifest,
        trader_type=trader_type,
    )
    if baseline_window != candidate_window:
        return None
    cache_paths: list[Path] = []
    cache_source = ""
    if paired_control_run_id and not (
        baseline_pair_id and candidate_pair_id and baseline_pair_id != candidate_pair_id
    ):
        cache_dir = _shared_dataset_cache_root() / _safe_path_segment(paired_control_run_id)
        if cache_dir.exists():
            cache_paths = sorted(cache_dir.glob("*.pkl"), key=lambda item: item.stat().st_mtime, reverse=True)
            cache_source = "paired_control_shared_dataset_cache"
    else:
        baseline_reuse = _as_dict(baseline_manifest.get("shared_dataset_build_reuse"))
        candidate_reuse = _as_dict(candidate_manifest.get("shared_dataset_build_reuse"))
        baseline_run_id = str(baseline_reuse.get("cache_run_id") or "").strip()
        candidate_run_id = str(candidate_reuse.get("cache_run_id") or "").strip()
        baseline_source = str(baseline_reuse.get("cache_identity_source") or "").strip()
        candidate_source = str(candidate_reuse.get("cache_identity_source") or "").strip()
        if (
            baseline_run_id
            and baseline_run_id == candidate_run_id
            and baseline_source == "prequential_oos"
            and candidate_source == "prequential_oos"
        ):
            def _recorded_global_content_paths(reuse: dict[str, Any]) -> set[Path]:
                root = _shared_dataset_cache_root().resolve()
                paths: set[Path] = set()
                for hit in list(reuse.get("group_hits") or []):
                    raw_path = str(_as_dict(hit).get("cache_path") or "").strip()
                    if not raw_path:
                        continue
                    path = Path(raw_path)
                    try:
                        resolved = path.resolve()
                    except OSError:
                        continue
                    if resolved.is_file() and root in resolved.parents:
                        paths.add(resolved)
                return paths

            cache_paths = sorted(
                _recorded_global_content_paths(baseline_reuse)
                & _recorded_global_content_paths(candidate_reuse),
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
            cache_source = "manifest_recorded_prequential_global_content"
            paired_control_run_id = baseline_run_id
    if not cache_paths:
        return None
    trader_key = str(trader_type).strip().lower()
    for cache_path in cache_paths:
        try:
            payload = pickle.loads(cache_path.read_bytes())
        except (OSError, pickle.PickleError, EOFError, AttributeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        cached_parts_by_trader = dict(payload.get("parts_by_trader") or {})
        cached_parts = cached_parts_by_trader.get(trader_key)
        if not isinstance(cached_parts, dict):
            continue
        cached_feature_cols = [str(item) for item in list(cached_parts.get("feature_cols") or [])]
        if cached_feature_cols and cached_feature_cols != [str(item) for item in list(feature_cols or [])]:
            continue
        cached_groups = _iter_cached_ranker_groups_from_parts(
            cached_parts=cached_parts,
            split=str(split),
            max_groups=max_groups,
            expected_window_start=baseline_window[0],
            expected_window_end=baseline_window[1],
        )
        if cached_groups is None:
            continue
        group_iter, stats = cached_groups
        stats = dict(stats)
        stats["paired_control_run_id"] = paired_control_run_id
        stats["cache_path"] = cache_path.as_posix()
        stats["source"] = cache_source
        stats["exact_split_window"] = {
            "start": baseline_window[0],
            "end": baseline_window[1],
        }
        return group_iter, stats
    return None


def _projection_indices(*, source_feature_cols: list[str], target_feature_cols: list[str], label: str) -> list[int]:
    position_by_feature = {str(feature_name): index for index, feature_name in enumerate(source_feature_cols)}
    missing = [str(feature_name) for feature_name in target_feature_cols if str(feature_name) not in position_by_feature]
    if missing:
        raise ValueError(f"{label}_feature_cols_not_projectable:{','.join(missing[:8])}")
    return [int(position_by_feature[str(feature_name)]) for feature_name in target_feature_cols]


def _feature_snapshot(
    *,
    feature_matrix: np.ndarray,
    row_index: int,
    feature_cols: list[str],
    profile_feature_cols: tuple[str, ...],
) -> dict[str, float | None]:
    if not profile_feature_cols:
        return {}
    position_by_feature = {str(feature_name): feature_index for feature_index, feature_name in enumerate(feature_cols)}
    snapshot: dict[str, float | None] = {}
    for feature_name in profile_feature_cols:
        feature_index = position_by_feature.get(str(feature_name))
        if feature_index is None:
            continue
        try:
            snapshot[str(feature_name)] = _safe_float(feature_matrix[row_index, feature_index])
        except (IndexError, TypeError):
            snapshot[str(feature_name)] = None
    return snapshot


def _resolve_profile_feature_positions(
    *,
    feature_cols: list[str],
    profile_feature_cols: tuple[str, ...],
) -> tuple[tuple[str, int], ...]:
    if not profile_feature_cols:
        return ()
    position_by_feature = {str(feature_name): feature_index for feature_index, feature_name in enumerate(feature_cols)}
    resolved: list[tuple[str, int]] = []
    for feature_name in profile_feature_cols:
        feature_index = position_by_feature.get(str(feature_name))
        if feature_index is None:
            continue
        resolved.append((str(feature_name), int(feature_index)))
    return tuple(resolved)


def _build_row_payload(
    *,
    as_of_date: str,
    symbol: str,
    row_index: int,
    baseline_score: float,
    candidate_score: float,
    future_returns_by_horizon: dict[str, Any],
    future_max_drawdowns_by_horizon: dict[str, Any],
    feature_matrix: np.ndarray,
    feature_cols: list[str],
    profile_feature_cols: tuple[str, ...],
) -> dict[str, Any]:
    return {
        "as_of_date": str(as_of_date),
        "symbol": str(symbol),
        "row_index": int(row_index),
        "baseline_score": _safe_float(baseline_score),
        "candidate_score": _safe_float(candidate_score),
        "score_delta": _safe_float(float(candidate_score) - float(baseline_score)),
        "future_returns_by_horizon": _normalize_horizon_map(future_returns_by_horizon, row_index),
        "future_max_drawdowns_by_horizon": _normalize_horizon_map(future_max_drawdowns_by_horizon, row_index),
        "profile_features": _feature_snapshot(
            feature_matrix=feature_matrix,
            row_index=int(row_index),
            feature_cols=feature_cols,
            profile_feature_cols=profile_feature_cols,
        ),
    }


def _make_summary_accumulator(*, profile_feature_positions: tuple[tuple[str, int], ...]) -> dict[str, Any]:
    return {
        "row_count": 0,
        "return_sum_by_horizon": {},
        "return_count_by_horizon": {},
        "drawdown_sum_by_horizon": {},
        "drawdown_count_by_horizon": {},
        "profile_sum_by_feature": {feature_name: 0.0 for feature_name, _idx in profile_feature_positions},
        "profile_count_by_feature": {feature_name: 0 for feature_name, _idx in profile_feature_positions},
    }


def _accumulate_summary_row(
    *,
    summary_acc: dict[str, Any],
    row_index: int,
    future_returns_by_horizon: dict[str, Any],
    future_max_drawdowns_by_horizon: dict[str, Any],
    feature_matrix: np.ndarray,
    profile_feature_positions: tuple[tuple[str, int], ...],
) -> None:
    summary_acc["row_count"] = int(summary_acc.get("row_count", 0)) + 1

    return_sum_by_horizon = summary_acc["return_sum_by_horizon"]
    return_count_by_horizon = summary_acc["return_count_by_horizon"]
    for horizon_key, horizon_values in future_returns_by_horizon.items():
        try:
            value = _safe_float(horizon_values[row_index])
        except (IndexError, TypeError, KeyError):
            value = None
        if value is None:
            continue
        key = str(horizon_key)
        return_sum_by_horizon[key] = float(return_sum_by_horizon.get(key, 0.0)) + float(value)
        return_count_by_horizon[key] = int(return_count_by_horizon.get(key, 0)) + 1

    drawdown_sum_by_horizon = summary_acc["drawdown_sum_by_horizon"]
    drawdown_count_by_horizon = summary_acc["drawdown_count_by_horizon"]
    for horizon_key, horizon_values in future_max_drawdowns_by_horizon.items():
        try:
            value = _safe_float(horizon_values[row_index])
        except (IndexError, TypeError, KeyError):
            value = None
        if value is None:
            continue
        key = str(horizon_key)
        drawdown_sum_by_horizon[key] = float(drawdown_sum_by_horizon.get(key, 0.0)) + float(value)
        drawdown_count_by_horizon[key] = int(drawdown_count_by_horizon.get(key, 0)) + 1

    profile_sum_by_feature = summary_acc["profile_sum_by_feature"]
    profile_count_by_feature = summary_acc["profile_count_by_feature"]
    for feature_name, feature_index in profile_feature_positions:
        try:
            value = _safe_float(feature_matrix[row_index, feature_index])
        except (IndexError, TypeError):
            value = None
        if value is None:
            continue
        profile_sum_by_feature[feature_name] = float(profile_sum_by_feature.get(feature_name, 0.0)) + float(value)
        profile_count_by_feature[feature_name] = int(profile_count_by_feature.get(feature_name, 0)) + 1


def _finalize_summary_accumulator(summary_acc: dict[str, Any]) -> dict[str, Any]:
    return_sum_by_horizon = dict(summary_acc.get("return_sum_by_horizon") or {})
    return_count_by_horizon = dict(summary_acc.get("return_count_by_horizon") or {})
    drawdown_sum_by_horizon = dict(summary_acc.get("drawdown_sum_by_horizon") or {})
    drawdown_count_by_horizon = dict(summary_acc.get("drawdown_count_by_horizon") or {})
    profile_sum_by_feature = dict(summary_acc.get("profile_sum_by_feature") or {})
    profile_count_by_feature = dict(summary_acc.get("profile_count_by_feature") or {})

    return {
        "row_count": int(summary_acc.get("row_count", 0)),
        "avg_return_by_horizon": {
            key: (
                float(return_sum_by_horizon[key]) / float(return_count_by_horizon[key])
                if int(return_count_by_horizon.get(key, 0)) > 0
                else None
            )
            for key in sorted(return_sum_by_horizon.keys())
        },
        "avg_max_drawdown_by_horizon": {
            key: (
                float(drawdown_sum_by_horizon[key]) / float(drawdown_count_by_horizon[key])
                if int(drawdown_count_by_horizon.get(key, 0)) > 0
                else None
            )
            for key in sorted(drawdown_sum_by_horizon.keys())
        },
        "avg_profile_features": {
            key: (
                float(profile_sum_by_feature[key]) / float(profile_count_by_feature[key])
                if int(profile_count_by_feature.get(key, 0)) > 0
                else None
            )
            for key in sorted(profile_sum_by_feature.keys())
        },
    }


def _top_indices(scores: np.ndarray, *, top_k: int) -> list[int]:
    if scores.size == 0:
        return []
    limit = min(int(top_k), int(scores.size))
    ranked_indices = np.argsort(-np.asarray(scores, dtype=float), kind="mergesort")
    return [int(item) for item in ranked_indices[:limit]]


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    horizon_keys = sorted(
        {
            str(horizon_key)
            for row in rows
            for horizon_key in (row.get("future_returns_by_horizon") or {}).keys()
        }
    )
    feature_keys = sorted(
        {
            str(feature_key)
            for row in rows
            for feature_key in (row.get("profile_features") or {}).keys()
        }
    )
    return {
        "row_count": int(len(rows)),
        "avg_return_by_horizon": {
            horizon_key: _safe_mean(
                [
                    (row.get("future_returns_by_horizon") or {}).get(horizon_key)
                    for row in rows
                ]
            )
            for horizon_key in horizon_keys
        },
        "avg_max_drawdown_by_horizon": {
            horizon_key: _safe_mean(
                [
                    (row.get("future_max_drawdowns_by_horizon") or {}).get(horizon_key)
                    for row in rows
                ]
            )
            for horizon_key in horizon_keys
        },
        "avg_profile_features": {
            feature_key: _safe_mean(
                [
                    (row.get("profile_features") or {}).get(feature_key)
                    for row in rows
                ]
            )
            for feature_key in feature_keys
        },
    }


def _diff_numeric_maps(left: dict[str, Any], right: dict[str, Any]) -> dict[str, float | None]:
    keys = sorted(set(left.keys()) | set(right.keys()))
    output: dict[str, float | None] = {}
    for key in keys:
        left_value = _safe_float(left.get(key))
        right_value = _safe_float(right.get(key))
        if left_value is None or right_value is None:
            output[key] = None
        else:
            output[key] = float(left_value - right_value)
    return output


def _trim_rows(rows: list[dict[str, Any]], *, max_rows: int) -> list[dict[str, Any]]:
    if int(max_rows) <= 0:
        return []
    return list(rows[: int(max_rows)])


def _sort_rows_by_return(rows: list[dict[str, Any]], *, horizon: str, reverse: bool, limit: int) -> list[dict[str, Any]]:
    def _row_sort_key(row: dict[str, Any]) -> float:
        value = _safe_float((row.get("future_returns_by_horizon") or {}).get(horizon))
        if value is None:
            return float("-inf") if reverse else float("inf")
        return float(value)

    return list(sorted(rows, key=_row_sort_key, reverse=bool(reverse))[: int(limit)])


def build_selector_pair_topk_symbol_diff(
    *,
    baseline_manifest_path: Path,
    candidate_manifest_path: Path,
    trader_type: str,
    split: str = "val",
    top_k: int = 10,
    max_groups: int | None = None,
    max_symbols_per_day: int | None = None,
    profile_feature_cols: tuple[str, ...] = _DEFAULT_PROFILE_FEATURES,
    max_output_rows_per_side: int = 1000,
    summary_only: bool = False,
) -> dict[str, Any]:
    baseline_manifest = _read_json(Path(baseline_manifest_path))
    candidate_manifest = _read_json(Path(candidate_manifest_path))
    baseline_request, baseline_feature_cols, baseline_model_entry = _build_request_from_manifest(
        manifest=baseline_manifest,
        trader_type=trader_type,
        split=split,
    )
    _, candidate_feature_cols, candidate_model_entry = _build_request_from_manifest(
        manifest=candidate_manifest,
        trader_type=trader_type,
        split=split,
    )
    if baseline_feature_cols == candidate_feature_cols:
        source_request = baseline_request
        source_feature_cols = list(baseline_feature_cols)
        feature_matrix_source = "shared_feature_cols"
    elif set(baseline_feature_cols).issubset(set(candidate_feature_cols)):
        source_request, source_feature_cols = _build_request_from_manifest(
            manifest=candidate_manifest,
            trader_type=trader_type,
            split=split,
        )[:2]
        feature_matrix_source = "candidate_feature_superset"
    elif set(candidate_feature_cols).issubset(set(baseline_feature_cols)):
        source_request = baseline_request
        source_feature_cols = list(baseline_feature_cols)
        feature_matrix_source = "baseline_feature_superset"
    else:
        raise ValueError("manifest_feature_cols_mismatch_for_symbol_diff")
    baseline_projection = _projection_indices(
        source_feature_cols=source_feature_cols,
        target_feature_cols=baseline_feature_cols,
        label="baseline",
    )
    candidate_projection = _projection_indices(
        source_feature_cols=source_feature_cols,
        target_feature_cols=candidate_feature_cols,
        label="candidate",
    )

    baseline_model_path = _resolve_model_path(str(baseline_model_entry.get("model_path") or ""), manifest_path=Path(baseline_manifest_path))
    candidate_model_path = _resolve_model_path(str(candidate_model_entry.get("model_path") or ""), manifest_path=Path(candidate_manifest_path))
    baseline_model = _load_model(baseline_model_path)
    candidate_model = _load_model(candidate_model_path)

    cached_groups = _try_iter_ranker_groups_from_shared_dataset_cache(
        baseline_manifest=baseline_manifest,
        candidate_manifest=candidate_manifest,
        trader_type=trader_type,
        split=split,
        feature_cols=source_feature_cols,
        max_groups=max_groups,
        max_symbols_per_day=max_symbols_per_day,
    )
    if cached_groups is not None:
        group_iterator, dataset_stats = cached_groups
    else:
        group_iterator, dataset_stats = _iter_ranker_groups(
            request=source_request,
            split=split,
            max_groups=max_groups,
            max_symbols_per_day=max_symbols_per_day,
        )
    if isinstance(dataset_stats, dict) and dataset_stats.get("success") is False:
        raise ValueError(f"dataset_rebuild_failed:{dataset_stats.get('error')}")

    group_count = 0
    overlap_counts: list[int] = []
    candidate_added_rows: list[dict[str, Any]] = []
    baseline_removed_rows: list[dict[str, Any]] = []
    per_group: list[dict[str, Any]] = []
    collect_detail_rows = not bool(summary_only)
    profile_feature_positions = _resolve_profile_feature_positions(
        feature_cols=source_feature_cols,
        profile_feature_cols=profile_feature_cols,
    )
    candidate_added_summary_acc = _make_summary_accumulator(profile_feature_positions=profile_feature_positions)
    baseline_removed_summary_acc = _make_summary_accumulator(profile_feature_positions=profile_feature_positions)
    candidate_added_row_count = 0
    baseline_removed_row_count = 0

    for group in group_iterator:
        if str(group.get("split") or "") != str(split):
            continue
        feature_matrix = np.asarray(group.get("X"), dtype=float)
        symbols = [str(item) for item in list(group.get("symbols") or [])]
        if feature_matrix.ndim != 2 or feature_matrix.shape[0] != len(symbols):
            raise ValueError(f"group_shape_symbol_mismatch:{group.get('as_of_date')}")
        baseline_input = np.asarray(feature_matrix[:, baseline_projection], dtype=float)
        candidate_input = np.asarray(feature_matrix[:, candidate_projection], dtype=float)
        baseline_scores = np.asarray(baseline_model.predict(baseline_input), dtype=float)
        candidate_scores = np.asarray(candidate_model.predict(candidate_input), dtype=float)
        if baseline_scores.shape[0] != len(symbols) or candidate_scores.shape[0] != len(symbols):
            raise ValueError(f"model_score_symbol_mismatch:{group.get('as_of_date')}")

        baseline_top_indices = _top_indices(baseline_scores, top_k=top_k)
        candidate_top_indices = _top_indices(candidate_scores, top_k=top_k)
        baseline_top_set = set(baseline_top_indices)
        candidate_top_set = set(candidate_top_indices)
        candidate_added_indices = [row_index for row_index in candidate_top_indices if row_index not in baseline_top_set]
        baseline_removed_indices = [row_index for row_index in baseline_top_indices if row_index not in candidate_top_set]
        overlap_count = len(baseline_top_set & candidate_top_set)
        overlap_counts.append(int(overlap_count))
        group_count += 1

        future_returns_by_horizon = (
            group.get("future_returns_by_horizon") if isinstance(group.get("future_returns_by_horizon"), dict) else {}
        )
        future_max_drawdowns_by_horizon = (
            group.get("future_max_drawdowns_by_horizon")
            if isinstance(group.get("future_max_drawdowns_by_horizon"), dict)
            else {}
        )
        common_payload = {
            "as_of_date": str(group.get("as_of_date") or ""),
            "future_returns_by_horizon": future_returns_by_horizon,
            "future_max_drawdowns_by_horizon": future_max_drawdowns_by_horizon,
            "feature_matrix": feature_matrix,
            "feature_cols": source_feature_cols,
            "profile_feature_cols": profile_feature_cols,
        }
        for row_index in candidate_added_indices:
            candidate_added_row_count += 1
            if bool(summary_only):
                _accumulate_summary_row(
                    summary_acc=candidate_added_summary_acc,
                    row_index=row_index,
                    future_returns_by_horizon=future_returns_by_horizon,
                    future_max_drawdowns_by_horizon=future_max_drawdowns_by_horizon,
                    feature_matrix=feature_matrix,
                    profile_feature_positions=profile_feature_positions,
                )
            else:
                candidate_added_rows.append(
                    _build_row_payload(
                        as_of_date=str(common_payload["as_of_date"]),
                        future_returns_by_horizon=future_returns_by_horizon,
                        future_max_drawdowns_by_horizon=future_max_drawdowns_by_horizon,
                        feature_matrix=feature_matrix,
                        feature_cols=source_feature_cols,
                        profile_feature_cols=profile_feature_cols,
                        symbol=symbols[row_index],
                        row_index=row_index,
                        baseline_score=float(baseline_scores[row_index]),
                        candidate_score=float(candidate_scores[row_index]),
                    )
                )
        for row_index in baseline_removed_indices:
            baseline_removed_row_count += 1
            if bool(summary_only):
                _accumulate_summary_row(
                    summary_acc=baseline_removed_summary_acc,
                    row_index=row_index,
                    future_returns_by_horizon=future_returns_by_horizon,
                    future_max_drawdowns_by_horizon=future_max_drawdowns_by_horizon,
                    feature_matrix=feature_matrix,
                    profile_feature_positions=profile_feature_positions,
                )
            else:
                baseline_removed_rows.append(
                    _build_row_payload(
                        as_of_date=str(common_payload["as_of_date"]),
                        future_returns_by_horizon=future_returns_by_horizon,
                        future_max_drawdowns_by_horizon=future_max_drawdowns_by_horizon,
                        feature_matrix=feature_matrix,
                        feature_cols=source_feature_cols,
                        profile_feature_cols=profile_feature_cols,
                        symbol=symbols[row_index],
                        row_index=row_index,
                        baseline_score=float(baseline_scores[row_index]),
                        candidate_score=float(candidate_scores[row_index]),
                    )
                )
        if collect_detail_rows:
            per_group.append(
                {
                    "as_of_date": str(group.get("as_of_date") or ""),
                    "baseline_top_symbols": [symbols[row_index] for row_index in baseline_top_indices],
                    "candidate_top_symbols": [symbols[row_index] for row_index in candidate_top_indices],
                    "candidate_added_symbols": [symbols[row_index] for row_index in candidate_added_indices],
                    "baseline_removed_symbols": [symbols[row_index] for row_index in baseline_removed_indices],
                    "topk_overlap_count": int(overlap_count),
                }
            )

    if bool(summary_only):
        candidate_added_summary = _finalize_summary_accumulator(candidate_added_summary_acc)
        baseline_removed_summary = _finalize_summary_accumulator(baseline_removed_summary_acc)
    else:
        candidate_added_summary = _summarize_rows(candidate_added_rows)
        baseline_removed_summary = _summarize_rows(baseline_removed_rows)
    return {
        "metadata": {
            "diagnostic_version": _DIAGNOSTIC_VERSION,
            "generated_at": _utc_now_iso(),
            "diagnostic_scope": "readonly_selector_paired_control_explanation",
            "formal_use_allowed": False,
            "adoption_decision_source": False,
            "trader_type": str(trader_type).strip().lower(),
            "split": str(split),
            "top_k": int(top_k),
            "max_groups": max_groups,
            "max_symbols_per_day": max_symbols_per_day,
            "baseline_manifest_path": Path(baseline_manifest_path).as_posix(),
            "candidate_manifest_path": Path(candidate_manifest_path).as_posix(),
            "baseline_model_path": baseline_model_path.as_posix(),
            "candidate_model_path": candidate_model_path.as_posix(),
            "baseline_version_id": str(baseline_manifest.get("version_id") or ""),
            "candidate_version_id": str(candidate_manifest.get("version_id") or ""),
            "profile_feature_cols": list(profile_feature_cols),
            "baseline_feature_count": int(len(baseline_feature_cols)),
            "candidate_feature_count": int(len(candidate_feature_cols)),
            "feature_matrix_source": feature_matrix_source,
            "summary_only": bool(summary_only),
        },
        "contract": {
            "data_sources": [
                "baseline_lgbm_manifest",
                "candidate_lgbm_manifest",
                "baseline_model_pickle",
                "candidate_model_pickle",
                "ssot_ranker_dataset_rebuild",
            ],
            "consumers": ["research_diagnostics", "paired_control_review", "manual_selector_repair_review"],
            "writes_formal_latest_or_history": False,
            "changes_selector_registry": False,
            "changes_orders_team_gate_or_held_decision": False,
        },
        "dataset_stats": dataset_stats if isinstance(dataset_stats, dict) else {},
        "summary": {
            "group_count": int(group_count),
            "candidate_added_row_count": int(candidate_added_row_count),
            "baseline_removed_row_count": int(baseline_removed_row_count),
            "avg_topk_overlap_count": _safe_mean([float(item) for item in overlap_counts]),
            "avg_topk_overlap_ratio": (
                _safe_mean([float(item) / float(top_k) for item in overlap_counts]) if int(top_k) > 0 else None
            ),
            "candidate_added_summary": candidate_added_summary,
            "baseline_removed_summary": baseline_removed_summary,
            "delta_added_minus_removed": {
                "avg_return_by_horizon": _diff_numeric_maps(
                    dict(candidate_added_summary.get("avg_return_by_horizon") or {}),
                    dict(baseline_removed_summary.get("avg_return_by_horizon") or {}),
                ),
                "avg_max_drawdown_by_horizon": _diff_numeric_maps(
                    dict(candidate_added_summary.get("avg_max_drawdown_by_horizon") or {}),
                    dict(baseline_removed_summary.get("avg_max_drawdown_by_horizon") or {}),
                ),
                "avg_profile_features": _diff_numeric_maps(
                    dict(candidate_added_summary.get("avg_profile_features") or {}),
                    dict(baseline_removed_summary.get("avg_profile_features") or {}),
                ),
            },
        },
        "examples": (
            {}
            if bool(summary_only)
            else {
                "worst_candidate_added_by_10d": _sort_rows_by_return(candidate_added_rows, horizon="10d", reverse=False, limit=20),
                "best_baseline_removed_by_10d": _sort_rows_by_return(baseline_removed_rows, horizon="10d", reverse=True, limit=20),
            }
        ),
        "candidate_added_rows": [] if bool(summary_only) else _trim_rows(candidate_added_rows, max_rows=max_output_rows_per_side),
        "baseline_removed_rows": [] if bool(summary_only) else _trim_rows(baseline_removed_rows, max_rows=max_output_rows_per_side),
        "per_group": [] if bool(summary_only) else per_group,
    }


def _parse_profile_feature_cols(raw_value: str) -> tuple[str, ...]:
    value = str(raw_value or "").strip()
    if not value:
        return _DEFAULT_PROFILE_FEATURES
    if value.lower() in {"none", "off", "false"}:
        return ()
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 selector paired-control topK symbol 级换票差异只读报告")
    parser.add_argument("--baseline-manifest", required=True, help="baseline LGBM manifest 路径")
    parser.add_argument("--candidate-manifest", required=True, help="candidate LGBM manifest 路径")
    parser.add_argument("--trader-type", required=True, help="trader 类型：stable/trend/opportunistic/explorer")
    parser.add_argument("--split", default="val", choices=("train", "val", "test"), help="重放 split，默认 val")
    parser.add_argument("--top-k", type=int, default=10, help="比较每日前 K 名，默认 10")
    parser.add_argument("--max-groups", type=int, default=None, help="最多重建多少个交易日分组；默认全量")
    parser.add_argument("--max-symbols-per-day", type=int, default=None, help="每个交易日最多纳入多少只股票；默认全量")
    parser.add_argument("--profile-feature-cols", default=",".join(_DEFAULT_PROFILE_FEATURES), help="画像特征列，逗号分隔；none 表示不输出")
    parser.add_argument("--max-output-rows-per-side", type=int, default=1000, help="每侧最多输出多少条明细；默认 1000")
    parser.add_argument("--summary-only", action="store_true", help="仅输出 summary，不写 examples / rows / per_group 明细")
    parser.add_argument("--output", required=True, help="输出 JSON 路径；建议 temp/<name>.json")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = build_selector_pair_topk_symbol_diff(
        baseline_manifest_path=Path(args.baseline_manifest),
        candidate_manifest_path=Path(args.candidate_manifest),
        trader_type=str(args.trader_type),
        split=str(args.split),
        top_k=int(args.top_k),
        max_groups=args.max_groups,
        max_symbols_per_day=args.max_symbols_per_day,
        profile_feature_cols=_parse_profile_feature_cols(str(args.profile_feature_cols)),
        max_output_rows_per_side=int(args.max_output_rows_per_side),
        summary_only=bool(args.summary_only),
    )
    output_path = Path(args.output)
    _write_json(output_path, payload)
    summary = _as_dict(payload.get("summary"))
    metadata = _as_dict(payload.get("metadata"))
    print(f"build_selector_pair_top10_symbol_diff wrote {output_path.as_posix()}")
    print(f"diagnostic_version {str(metadata.get('diagnostic_version') or '')}")
    print(f"trader_type {str(metadata.get('trader_type') or '')}")
    print(f"split {str(metadata.get('split') or '')}")
    print(f"group_count {int(summary.get('group_count') or 0)}")
    print(f"candidate_added_row_count {int(summary.get('candidate_added_row_count') or 0)}")
    print(f"baseline_removed_row_count {int(summary.get('baseline_removed_row_count') or 0)}")
    print(f"avg_topk_overlap_count {summary.get('avg_topk_overlap_count')}")
    print("只读诊断：不写正式 latest/history，不改 selector registry、订单、Team Gate 或 held 主裁决。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

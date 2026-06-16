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

import errno
import hashlib
import json
import logging
import math
import os
import pickle
import re
import shutil
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import pandas as pd

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
    STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
    STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS,
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
    STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
    STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
    STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
)
from share.utils.stock_selection_feature_builders import (
    ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES,
    LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES,
    SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES,
    STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE,
    STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE,
    STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
    STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
    STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES,
    build_stock_selection_features_v2,
)
from share.utils.stock_selection_supervised_features import (
    build_open_to_open_return_label,
    build_ranker_label_from_multi_horizon_outcomes,
    build_supervised_features,
    get_default_lgbm_ranker_label_spec,
    is_multi_horizon_ranker_label_family,
    neutralize_labels_by_industry,
    requires_experimental_multi_horizon_label_gate,
)
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

logger = logging.getLogger(__name__)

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
_PAIRED_CONTROL_ALL_TRADERS_DELTA_ROLES = {
    "shared_time_decay_half_life_42_delta",
    "shared_feature_set_delta",
}
_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH = "runtime_data/tmp/style_fit_shadow_report_last.json"
_STYLE_FIT_SHADOW_PENDING_STATUS = "supervised_shadow_pending_refresh"
_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES = ("relative_strength_20d", "volume_ratio_10d")


class _SharedDatasetRequestLike(Protocol):
    trader_type: str
    cfg: object
    include_splits: tuple[str, ...] | list[str] | None

    def encode_relevance(self, values: list[float]) -> np.ndarray: ...


class _EnsureStockBehaviorRangeReady(Protocol):
    def __call__(self, *, start_date: str, end_date: str) -> dict[str, Any]: ...


def _default_lgbm_trader_horizon_days() -> dict[str, int]:
    return {"stable": 12, "trend": 10, "opportunistic": 5, "explorer": 5}


def _default_lgbm_ranker_feature_cols() -> list[str]:
    return [
        # v2 (OHLCV)
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
        # A1: fundamental (daily_basic snapshot)
        "pe_ttm",
        "pb",
        "ps_ttm",
        "dv_ttm",
        "turnover_rate_f",
        "total_mv_log",
        "circ_mv_log",
        # A2: industry
        "industry_code",
        # A3: margin
        "margin_balance_ratio",
        "margin_buy_chg_5d",
        # A4: fina_indicator (quarterly PIT)
        "roe",
        "gross_margin",
        "debt_to_assets",
        "ocf_to_or",
        "current_ratio",
        # v5: 趋势结构 / 风险收益比
        "ma_spread_5_20",
        "ma_spread_20_60",
        "trend_persistence_10d",
        "pullback_from_20d_high",
        "upside_capture_5d",
        "downside_capture_5d",
        "mfe_5d",
        "mae_5d",
        "profit_loss_asymmetry_5d",
        # v6: 板块热度 / Top3 资金流
        "sector_pct_change",
        "sector_turnover_rate",
        "sector_count",
        "industry_net_amount",
        "industry_flow_balance_ratio",
        "industry_net_amount_per_company",
        "concept_net_amount",
        "concept_flow_balance_ratio",
        "sector_heat_strength",
        "sector_heat_persistence",
        "sector_breadth_ratio",
        "sector_concentration_hhi",
        # v7: MarketEnv 概率市场表达（只保留概率核心；五轴候选字段已降级为诊断专用）
        "market_env_prob_high_volatility",
        "market_env_prob_low_volatility",
        "market_env_prob_trend_up",
        "market_env_prob_trend_down",
        "market_env_prob_neutral",
        "market_env_probability_top1",
        "market_env_probability_top2_margin",
        "market_env_probability_entropy",
        "market_env_probability_missing_flag",
        # v5: 股性
        "amplitude_mean_20d",
        "gap_up_freq_20d",
        "limit_up_like_freq_60d",
        "long_upper_shadow_freq_20d",
        "long_lower_shadow_freq_20d",
        "turnover_spike_freq_20d",
        "return_skew_20d",
        "crash_tail_ratio_20d",
    ]


def _resolve_lgbm_ranker_feature_contract(
    *,
    requested_feature_set_version: str | None = None,
    requested_feature_cols: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    base_feature_cols = _default_lgbm_ranker_feature_cols()
    feature_set_version = str(requested_feature_set_version or STOCK_SELECTION_LGBM_FEATURE_SET_VERSION).strip()
    if not feature_set_version:
        feature_set_version = STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
    if requested_feature_cols is not None:
        feature_cols = [str(item) for item in list(requested_feature_cols or []) if str(item).strip()]
        if not feature_cols:
            raise ValueError("feature_cols_override_empty")
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": feature_cols,
            "feature_contract_source": "explicit_override",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V7_SECTOR_RESONANCE_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v7_sector_resonance_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V8_LARGE_ORDER_FLOW_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v8_large_order_flow_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V9_STRUCTURE_INTENT_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v9_structure_intent_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V10_1_MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v10_1_market_heat_plus_structure_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V10_2A_MARKET_HEAT_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v10_2a_market_heat_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V10_2B_STRUCTURE_CANDIDATE:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "candidate_v10_2b_structure_preset",
        }
    if feature_set_version == STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": "formal_v11_structure_stable_heat",
        }
    if feature_set_version in {
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
        STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
    }:
        return {
            "feature_set_version": feature_set_version,
            "feature_cols": [*base_feature_cols, *list(MARKET_HEAT_STRUCTURE_ENERGY_CANDIDATE_FEATURE_NAMES)],
            "feature_contract_source": (
                "formal_v11_1_energy_profile_trader_specific"
                if feature_set_version == STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC
                else "candidate_v11_1_energy_profile_preset"
            ),
        }
    if feature_set_version != STOCK_SELECTION_LGBM_FEATURE_SET_VERSION:
        raise ValueError(f"unsupported_lgbm_feature_set_version:{feature_set_version}")
    return {
        "feature_set_version": STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        "feature_cols": base_feature_cols,
        "feature_contract_source": "formal_default",
    }


def _base_v2_lgbm_ranker_feature_cols() -> tuple[str, ...]:
    return (
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
    )


def _emit_lgbm_ranker_progress(payload: dict[str, Any]) -> None:
    try:
        logger.info(
            "lgbm_ranker_progress %s",
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
        )
    except LGBM_RUNTIME_PROGRESS_EMIT_EXCEPTIONS:
        return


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
    override_root = str(os.getenv("STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT", "") or "").strip()
    if override_root:
        return Path(override_root).expanduser()
    return Path("/tmp/selector_quality_repair/shared_dataset_build_cache")


_SHARED_DATASET_GLOBAL_CACHE_DIRNAME = "__global_content__"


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
    except LGBM_RUNTIME_JSON_READ_EXCEPTIONS:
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
        quality_payload = _safe_read_json_dict(quality_path)
        if not isinstance(quality_payload, dict):
            continue
        candidates.append((float(path.stat().st_mtime), path, manifest, quality_payload, Path(quality_path)))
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
        "schema_version": str(
            fresh_payload.get("schema_version")
            or baseline_payload.get("schema_version")
            or ""
        ),
        "quality_run_id": str(job_id),
        "generated_at": str(datetime.utcnow().replace(microsecond=0).isoformat() + "Z"),
        "as_of_date": str(as_of_date),
        "window_start": str(fresh_payload.get("window_start") or baseline_payload.get("window_start") or ""),
        "window_end": str(fresh_payload.get("window_end") or baseline_payload.get("window_end") or ""),
        "design_version": str(fresh_payload.get("design_version") or baseline_payload.get("design_version") or ""),
        "feature_set_version": str(feature_set_version or fresh_payload.get("feature_set_version") or baseline_payload.get("feature_set_version") or ""),
        "label_family_version": str(label_family_version or fresh_payload.get("label_family_version") or baseline_payload.get("label_family_version") or ""),
        "training_profile_id": str(training_profile_id or fresh_payload.get("training_profile_id") or baseline_payload.get("training_profile_id") or ""),
        "canonical_horizons_days": list(
            fresh_payload.get("canonical_horizons_days")
            or baseline_payload.get("canonical_horizons_days")
            or []
        ),
        "execution_mode": str(fresh_payload.get("execution_mode") or baseline_payload.get("execution_mode") or "training_runtime"),
        "source": str(fresh_payload.get("source") or baseline_payload.get("source") or "ssot_cross_section_ranker_groups"),
        "by_trader": ordered_by_trader,
        "metadata": metadata,
    }


def _quality_snapshot_payload_dict(snapshot: object) -> dict[str, Any]:
    to_dict = getattr(snapshot, "to_dict", None)
    if callable(to_dict):
        return dict(to_dict())
    return dict(snapshot or {})


def _merge_quality_snapshot_metadata(
    *,
    baseline_payload: dict[str, Any],
    fresh_payload: dict[str, Any],
) -> dict[str, Any]:
    metadata = dict((baseline_payload.get("metadata") if isinstance(baseline_payload.get("metadata"), dict) else {}) or {})
    metadata.update(dict((fresh_payload.get("metadata") if isinstance(fresh_payload.get("metadata"), dict) else {}) or {}))
    return metadata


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


def _serialize_shared_dataset_request_signature(req: _SharedDatasetRequestLike) -> dict[str, Any]:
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
        except LGBM_RUNTIME_PICKLE_READ_EXCEPTIONS:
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
            except LGBM_RUNTIME_PICKLE_READ_EXCEPTIONS:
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
    request: _SharedDatasetRequestLike,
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
    parts_X = cached_parts.get("parts_X") if isinstance(cached_parts.get("parts_X"), dict) else {}
    group_symbols = cached_parts.get("group_symbols") if isinstance(cached_parts.get("group_symbols"), dict) else {}
    group_as_of_dates = (
        cached_parts.get("group_as_of_dates") if isinstance(cached_parts.get("group_as_of_dates"), dict) else {}
    )
    future_return_parts = (
        cached_parts.get("future_return_parts") if isinstance(cached_parts.get("future_return_parts"), dict) else {}
    )
    future_max_drawdown_parts = (
        cached_parts.get("future_max_drawdown_parts")
        if isinstance(cached_parts.get("future_max_drawdown_parts"), dict)
        else {}
    )
    if not parts_X or not group_symbols or not future_return_parts or not future_max_drawdown_parts:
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
        "future_return_parts": {
            split: {str(horizon): [] for horizon in dict(future_return_parts.get(split) or {}).keys()}
            for split in ("train", "val", "test")
        },
        "future_max_drawdown_parts": {
            split: {str(horizon): [] for horizon in dict(future_max_drawdown_parts.get(split) or {}).keys()}
            for split in ("train", "val", "test")
        },
    }
    new_stats = dict(cached_stats)
    new_stats["cache_reencoded_label_family"] = str(label_family)
    new_stats["cache_reencoded_from_feature_parts"] = True
    new_stats["config"] = dict(new_stats.get("config") or {})
    new_stats["config"]["label_family"] = str(label_family)
    new_stats["config"]["label_version"] = str(getattr(cfg, "label_version", "") or "")
    new_stats["config"]["feature_set_version"] = str(getattr(cfg, "feature_set_version", "") or "")
    new_stats["config"]["feature_cols"] = list(requested_feature_cols)
    new_stats["splits"] = {"train": 0, "val": 0, "test": 0}
    new_stats["dropped_groups"] = {"purged": 0, "unknown_split": 0, "too_small": 0, "max_groups": 0}
    new_stats["dropped_rows"] = {"not_tradable": 0, "missing_features": 0, "missing_label": 0}
    label_values_by_split: dict[str, list[float]] = {"train": [], "val": [], "test": []}

    for split in ("train", "val", "test"):
        split_X = list(parts_X.get(split) or [])
        split_symbols = list(group_symbols.get(split) or [])
        split_dates = [str(item) for item in list(group_as_of_dates.get(split) or [])]
        split_future = future_return_parts.get(split) if isinstance(future_return_parts.get(split), dict) else {}
        split_dd = (
            future_max_drawdown_parts.get(split)
            if isinstance(future_max_drawdown_parts.get(split), dict)
            else {}
        )
        group_count = min(len(split_X), len(split_symbols), len(split_dates))
        for group_index in range(group_count):
            X_group = np.asarray(split_X[group_index], dtype=float)
            symbols = [str(item) for item in list(split_symbols[group_index] or [])]
            if X_group.ndim != 2 or X_group.shape[0] != len(symbols):
                new_stats["dropped_groups"]["too_small"] += 1
                continue
            raw_labels: list[float] = []
            kept_indices: list[int] = []
            for row_index, _symbol in enumerate(symbols):
                future_returns_by_horizon = {}
                for horizon_key, horizon_groups in dict(split_future or {}).items():
                    horizon_list = list(horizon_groups or [])
                    if group_index >= len(horizon_list):
                        continue
                    try:
                        future_returns_by_horizon[str(horizon_key)] = float(np.asarray(horizon_list[group_index], dtype=float)[row_index])
                    except (IndexError, TypeError, ValueError, OverflowError):
                        future_returns_by_horizon[str(horizon_key)] = float("nan")
                future_max_drawdowns_by_horizon = {}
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
                        label_values = [float(neutral.get(str(symbol), raw_value)) for symbol, raw_value in zip(kept_symbols, raw_labels, strict=True)]
                except (TypeError, ValueError, OverflowError):
                    label_values = list(raw_labels)
            y_int = request.encode_relevance(list(label_values))
            if len(y_int) != len(kept_indices):
                new_stats["dropped_groups"]["too_small"] += 1
                continue
            X2 = X_group[kept_indices, :][:, feature_indices]
            new_parts["parts_X"][split].append(X2)
            new_parts["parts_y"][split].append(np.asarray([int(item) for item in y_int], dtype=int))
            new_parts["group_symbols"][split].append(list(kept_symbols))
            new_parts["group_sizes"][split].append(int(X2.shape[0]))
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
        if (
            exact_key_match
            and str(cached_request_signatures.get(trader_type) or "") == str(expected_signature)
        ):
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
        except LGBM_RUNTIME_PICKLE_READ_EXCEPTIONS:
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
    except LGBM_RUNTIME_PATH_RESOLVE_EXCEPTIONS:
        root_resolved = cache_root
    try:
        current_run_resolved = current_run_dir.resolve(strict=False)
    except LGBM_RUNTIME_PATH_RESOLVE_EXCEPTIONS:
        current_run_resolved = current_run_dir

    released_current_cache_path = False
    try:
        current_cache_resolved = current_cache_path.resolve(strict=False)
    except LGBM_RUNTIME_PATH_RESOLVE_EXCEPTIONS:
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
        except LGBM_RUNTIME_PATH_RESOLVE_EXCEPTIONS:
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


def _extract_shared_dataset_phase_call_count(*, stats: dict[str, Any] | None, phase_name: str) -> int:
    payload = dict(stats or {})
    profile = payload.get("shared_dataset_build_profile") if isinstance(payload.get("shared_dataset_build_profile"), dict) else {}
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


def _shift_yyyymm(yyyymm: int, delta_months: int) -> int:
    year = int(yyyymm) // 100
    month = int(yyyymm) % 100
    month_index = year * 12 + (month - 1) + int(delta_months)
    new_year = month_index // 12
    new_month = month_index % 12 + 1
    return int(new_year * 100 + new_month)


def _yyyymm_to_first_day(yyyymm: int) -> str:
    year = int(yyyymm) // 100
    month = int(yyyymm) % 100
    return f"{year:04d}{month:02d}01"


def _resolve_lgbm_train_window(
    *,
    max_month: int,
    max_date_yyyymmdd: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
) -> dict[str, Any]:
    train_window = int(train_window_months)
    val_window = int(val_window_months)
    test_window = int(test_window_months)
    if train_window < int(val_window + test_window + 2):
        raise ValueError("train_window_months_too_small_for_val_test")
    train_span = int(train_window - val_window - test_window)
    test_end = int(max_month)
    test_start = _shift_yyyymm(test_end, -(test_window - 1))
    val_end = _shift_yyyymm(test_start, -1)
    val_start = _shift_yyyymm(val_end, -(val_window - 1))
    train_end = _shift_yyyymm(val_start, -1)
    train_start = _shift_yyyymm(train_end, -(train_span - 1))
    return {
        "train_month_start": int(train_start),
        "train_month_end": int(train_end),
        "val_month_start": int(val_start),
        "val_month_end": int(val_end),
        "test_month_start": int(test_start),
        "test_month_end": int(test_end),
        "train_window_months": int(train_window),
        "val_window_months": int(val_window),
        "test_window_months": int(test_window),
        "start_yyyymmdd": _yyyymm_to_first_day(train_start),
        "end_yyyymmdd": str(max_date_yyyymmdd),
    }


def _safe_market_code(value: object) -> int | None:
    try:
        if value is None:
            return None
        x = float(value)
        if not math.isfinite(x):
            return None
        return int(round(x))
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_group_market_state(*, X_group: np.ndarray, feature_index: dict[str, int]) -> dict[str, Any] | None:
    try:
        if X_group is None or getattr(X_group, "shape", (0, 0))[0] <= 0:
            return None
        row = X_group[0]
        prob_names = [
            "market_env_prob_high_volatility",
            "market_env_prob_low_volatility",
            "market_env_prob_trend_up",
            "market_env_prob_trend_down",
            "market_env_prob_neutral",
        ]
        probs: list[float] = []
        for name in prob_names:
            if name not in feature_index:
                return None
            try:
                value = float(row[feature_index[name]])
            except (IndexError, TypeError, ValueError, OverflowError):
                value = 0.0
            probs.append(float(value) if math.isfinite(value) else 0.0)
        if not any(value > 0.0 for value in probs):
            return None
        top2_margin = 0.0
        if "market_env_probability_top2_margin" in feature_index:
            try:
                top2_margin = float(row[feature_index["market_env_probability_top2_margin"]])
            except (IndexError, TypeError, ValueError, OverflowError):
                top2_margin = 0.0
        confidence = float(max(0.0, min(1.0, top2_margin if math.isfinite(top2_margin) else 0.0)))
        return {
            "market_env_probability_vector": probs,
            "market_env_confidence": confidence,
        }
    except LGBM_RUNTIME_MARKET_ENV_HELPER_EXCEPTIONS:
        return None


def _resolve_anchor_market_state(
    *,
    group_as_of_dates: dict[str, list[str]],
    parts_X: dict[str, list[np.ndarray]],
    feature_cols: list[str],
) -> dict[str, Any] | None:
    feature_index = {str(col): idx for idx, col in enumerate(list(feature_cols or []))}
    latest_date = ""
    latest_state: dict[str, Any] | None = None
    for split in ("train", "val", "test"):
        dates = list((group_as_of_dates or {}).get(split) or [])
        groups = list((parts_X or {}).get(split) or [])
        for as_of_date, X_group in zip(dates, groups, strict=False):
            day = str(as_of_date or "")
            if not day or day < latest_date:
                continue
            state = _extract_group_market_state(X_group=X_group, feature_index=feature_index)
            if state is None:
                continue
            latest_date = day
            latest_state = {"anchor_as_of_date": day, **state}
    return latest_state


def _calc_time_decay_multiplier(
    *,
    as_of_date: str,
    anchor_as_of_date: str,
    enabled: bool,
    half_life_days: int,
    weight_min: float,
    weight_max: float,
) -> float:
    if not bool(enabled):
        return 1.0
    try:
        base_dt = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
        anchor_dt = datetime.strptime(str(anchor_as_of_date), "%Y-%m-%d").date()
        age_days = max(0, int((anchor_dt - base_dt).days))
    except ValueError:
        return 1.0
    hl = max(1, int(half_life_days))
    raw = float(2.0 * math.exp(-math.log(2.0) * float(age_days) / float(hl)))
    return float(min(float(weight_max), max(float(weight_min), raw)))


def _calc_market_state_multiplier(
    *,
    sample_state: dict[str, Any] | None,
    anchor_state: dict[str, Any] | None,
    enabled: bool,
    profile: str,
) -> tuple[float, str]:
    if not bool(enabled):
        return 1.0, "disabled"
    if str(profile or "") != "market_state_soft_v1":
        return 1.0, "unsupported_profile"
    if not isinstance(sample_state, dict) or not isinstance(anchor_state, dict):
        return 1.0, "missing_state"

    sample_probs = [float(item or 0.0) for item in list(sample_state.get("market_env_probability_vector") or [])]
    anchor_probs = [float(item or 0.0) for item in list(anchor_state.get("market_env_probability_vector") or [])]
    if len(sample_probs) != len(anchor_probs) or not sample_probs:
        return 1.0, "missing_state"
    l1_distance = sum(abs(lhs - rhs) for lhs, rhs in zip(sample_probs, anchor_probs, strict=True))
    sim = float(max(0.0, min(1.0, 1.0 - l1_distance / 2.0)))
    confidence = min(
        float(sample_state.get("market_env_confidence") or 0.0),
        float(anchor_state.get("market_env_confidence") or 0.0),
    )
    confidence = float(max(0.0, min(1.0, confidence)))
    if sim >= 0.84:
        base = 1.22
        bucket = "high"
    elif sim >= 0.55:
        base = 1.08
        bucket = "mid"
    else:
        base = 0.92
        bucket = "low"
    weight = float(1.0 + (float(base) - 1.0) * confidence)
    return weight, bucket


def _build_sample_weights_for_ranker(
    *,
    group_as_of_dates: dict[str, list[str]],
    parts_X: dict[str, list[np.ndarray]],
    group_sizes: dict[str, list[int]],
    feature_cols: list[str],
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    anchor_state = _resolve_anchor_market_state(
        group_as_of_dates=group_as_of_dates,
        parts_X=parts_X,
        feature_cols=feature_cols,
    )
    anchor_as_of_date = str((anchor_state or {}).get("anchor_as_of_date") or "")
    feature_index = {str(col): idx for idx, col in enumerate(list(feature_cols or []))}
    weights_by_split: dict[str, np.ndarray] = {}
    split_summary: dict[str, Any] = {}
    for split in ("train", "val", "test"):
        split_weights: list[np.ndarray] = []
        time_terms: list[float] = []
        market_terms: list[float] = []
        bucket_counts = {"high": 0, "mid": 0, "low": 0, "disabled": 0, "missing_state": 0, "unsupported_profile": 0}
        dates = list((group_as_of_dates or {}).get(split) or [])
        groups = list((parts_X or {}).get(split) or [])
        sizes = list((group_sizes or {}).get(split) or [])
        for as_of_date, X_group, sz in zip(dates, groups, sizes, strict=False):
            group_size = int(sz or 0)
            if group_size <= 0:
                continue
            time_mult = _calc_time_decay_multiplier(
                as_of_date=str(as_of_date or ""),
                anchor_as_of_date=str(anchor_as_of_date or as_of_date or ""),
                enabled=bool(sample_time_decay_enabled),
                half_life_days=int(sample_time_decay_half_life_days),
                weight_min=float(sample_time_decay_weight_min),
                weight_max=float(sample_time_decay_weight_max),
            )
            sample_state = _extract_group_market_state(X_group=X_group, feature_index=feature_index)
            market_mult, bucket = _calc_market_state_multiplier(
                sample_state=sample_state,
                anchor_state=anchor_state,
                enabled=bool(market_state_weight_enabled),
                profile=str(market_state_weight_profile or ""),
            )
            bucket_counts[str(bucket)] = int(bucket_counts.get(str(bucket), 0)) + 1
            final_weight = float(time_mult * market_mult)
            split_weights.append(np.full(group_size, final_weight, dtype=float))
            time_terms.append(float(time_mult))
            market_terms.append(float(market_mult))
        weights = np.concatenate(split_weights) if split_weights else np.asarray([], dtype=float)
        weights_by_split[split] = weights
        split_summary[split] = {
            "rows": int(weights.size),
            "groups": int(len(split_weights)),
            "weight_min": float(weights.min()) if weights.size > 0 else None,
            "weight_mean": float(weights.mean()) if weights.size > 0 else None,
            "weight_max": float(weights.max()) if weights.size > 0 else None,
            "time_decay_mean": float(sum(time_terms) / len(time_terms)) if time_terms else None,
            "market_state_weight_mean": float(sum(market_terms) / len(market_terms)) if market_terms else None,
            "market_state_bucket_counts": {k: int(v) for k, v in bucket_counts.items() if int(v) > 0},
        }
    return weights_by_split, {
        "anchor_market_state": dict(anchor_state or {}),
        "sample_time_decay_enabled": bool(sample_time_decay_enabled),
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
        "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
        "market_state_weight_enabled": bool(market_state_weight_enabled),
        "market_state_weight_profile": str(market_state_weight_profile or ""),
        "split_summary": split_summary,
    }


def _resolve_lgbm_training_profile_id(
    *,
    explicit_profile_id: str | None,
    design_version: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    feature_scope_signature: str = "",
) -> tuple[str, str]:
    explicit = str(explicit_profile_id or "").strip()
    if explicit:
        return explicit, "cli_explicit"
    is_default = (
        str(design_version) == STOCK_SELECTION_LGBM_DESIGN_VERSION
        and int(train_window_months) == int(STOCK_SELECTION_LGBM_DEFAULT_TRAIN_WINDOW_MONTHS)
        and int(val_window_months) == int(STOCK_SELECTION_LGBM_DEFAULT_VAL_WINDOW_MONTHS)
        and int(test_window_months) == int(STOCK_SELECTION_LGBM_DEFAULT_TEST_WINDOW_MONTHS)
        and bool(sample_time_decay_enabled) == bool(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED)
        and int(sample_time_decay_half_life_days) == int(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS)
        and abs(float(sample_time_decay_weight_min) - float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN)) <= 1e-9
        and abs(float(sample_time_decay_weight_max) - float(STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX)) <= 1e-9
        and bool(market_state_weight_enabled) == bool(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED)
        and str(market_state_weight_profile or "") == str(STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE)
        and not str(feature_scope_signature or "").strip()
    )
    if is_default:
        return STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID, "contract_default"
    derived = (
        f"{str(design_version)}__"
        f"tw{int(train_window_months)}_vw{int(val_window_months)}_te{int(test_window_months)}__"
        f"td{'on' if sample_time_decay_enabled else 'off'}_{int(sample_time_decay_half_life_days)}_"
        f"{float(sample_time_decay_weight_min):.2f}_{float(sample_time_decay_weight_max):.2f}__"
        f"msw{'on' if market_state_weight_enabled else 'off'}_{str(market_state_weight_profile or 'none')}"
    )
    if str(feature_scope_signature or "").strip():
        derived = f"{derived}__{str(feature_scope_signature).strip()}"
    return derived, "derived_from_params"


def _normalize_feature_scope_items(values: list[str] | tuple[str, ...] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in list(values or []):
        item = str(raw or "").strip().lower()
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _build_feature_scope_signature(
    *,
    excluded_feature_groups: list[str],
    excluded_features: list[str],
) -> str:
    tokens: list[str] = []
    if excluded_feature_groups:
        tokens.append(f"fgx_{'_'.join(excluded_feature_groups)}")
    if excluded_features:
        tokens.append(f"fx_{'_'.join(excluded_features)}")
    return "__".join(tokens)


def _build_feature_scope_tracking_by_trader(
    *,
    trader_types: list[str],
    feature_scope_signature: str,
) -> dict[str, Any]:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    scope_id = str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
    scope_signature = str(feature_scope_signature or "").strip() or scope_id
    return {
        "feature_scope_by_trader": {
            str(trader_type): scope_id
            for trader_type in normalized_traders
        },
        "feature_scope_signature_by_trader": {
            str(trader_type): scope_signature
            for trader_type in normalized_traders
        },
        "scope_evidence_run_ids": [],
        "scope_decision_note": (
            "compat_default_shared_scope_all_traders;"
            " per-trader factor scope not formally enabled yet"
        ),
    }


def _normalize_feature_scope_spec_by_trader(
    *,
    trader_types: list[str],
    feature_scope_spec_by_trader: dict[str, Any] | None,
) -> dict[str, Any]:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    payload = dict(feature_scope_spec_by_trader or {})
    raw_by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    normalized_by_trader: dict[str, dict[str, Any]] = {}
    for trader_type in normalized_traders:
        raw_node = raw_by_trader.get(trader_type) if isinstance(raw_by_trader.get(trader_type), dict) else {}
        normalized_by_trader[str(trader_type)] = {
            "scope_id": str(raw_node.get("scope_id") or "").strip(),
            "excluded_feature_groups": _normalize_feature_scope_items(raw_node.get("excluded_feature_groups"))
            if "excluded_feature_groups" in raw_node
            else None,
            "excluded_features": _normalize_feature_scope_items(raw_node.get("excluded_features"))
            if "excluded_features" in raw_node
            else None,
            "fit_reason": str(raw_node.get("fit_reason") or "").strip(),
            "expected_money_improvement": str(raw_node.get("expected_money_improvement") or "").strip(),
            "risk_guardrail": str(raw_node.get("risk_guardrail") or "").strip(),
        }
    return {
        "by_trader": normalized_by_trader,
        "scope_evidence_run_ids": [
            str(item).strip()
            for item in list(payload.get("scope_evidence_run_ids") or [])
            if str(item).strip()
        ],
        "scope_decision_note": str(payload.get("scope_decision_note") or "").strip(),
        "paired_control_run_id": str(payload.get("paired_control_run_id") or "").strip(),
        "paired_control_role": str(payload.get("paired_control_role") or "").strip(),
    }


def _default_formal_v11_feature_scope_spec_by_trader(
    *,
    trader_types: list[str],
    feature_set_version: str = STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
) -> dict[str, Any]:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    is_v11_1_formal = str(feature_set_version) == STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC
    by_trader: dict[str, dict[str, Any]] = {}
    for trader_type in normalized_traders:
        if str(trader_type) == "stable" and is_v11_1_formal:
            by_trader[str(trader_type)] = {
                "scope_id": "stable_v11_1_structure_plus_market_heat_no_energy_v1",
                "excluded_features": list(ENERGY_PROFILE_CANDIDATE_FEATURE_NAMES),
                "fit_reason": "v11.1 shared paired-control 显示 energy profile 明显伤害 stable，因此 stable 保留 v11 结构 + 热度个性边界并排除 energy 字段。",
                "expected_money_improvement": "保留 stable 已验证的 relative_strength_20d / volume_ratio_10d 收益，同时避免 energy profile 对 stable 前排质量的负向扰动。",
                "risk_guardrail": "stable 不消费 amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality。",
            }
        elif str(trader_type) == "stable":
            by_trader[str(trader_type)] = {
                "scope_id": "stable_v11_structure_plus_market_heat_v1",
                "excluded_features": [],
                "fit_reason": "stable paired-control 证据显示 relative_strength_20d / volume_ratio_10d 大幅改善前排真钱质量，并明显降低 60d 伤害。",
                "expected_money_improvement": "stable 在共享结构字段基础上额外使用热度/量能事实，优先改善 5/10/20d 前排收益，并减少 60d 严重负向暴露。",
                "risk_guardrail": "该热度增强只给 stable，避免共享接入伤害 explorer。",
            }
        elif is_v11_1_formal:
            by_trader[str(trader_type)] = {
                "scope_id": f"{trader_type}_v11_1_structure_plus_energy_v1",
                "excluded_features": list(_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES),
                "fit_reason": "v11.1 shared paired-control 已显示 energy profile 对 trend/opportunistic/explorer 为正向信号，按 trader-specific 个性因子接入。",
                "expected_money_improvement": "保留 B 组结构字段收益，并让非 stable trader 使用放量确认、放量滞涨风险、缩量回调质量等量能画像字段。",
                "risk_guardrail": "trend/opportunistic/explorer 仍不消费 stable 专用 relative_strength_20d / volume_ratio_10d，避免重放 v10.2A 共享伤害。",
            }
        else:
            by_trader[str(trader_type)] = {
                "scope_id": f"{trader_type}_v11_structure_only_v1",
                "excluded_features": list(_STABLE_ONLY_MARKET_HEAT_FEATURE_NAMES),
                "fit_reason": "v10.2A 共享实验显示热度/量能字段伤害 explorer；非 stable 默认只使用 v10.2B 已验证的结构字段。",
                "expected_money_improvement": "保留 B 组共享结构字段收益，避免把 stable 专用热度增强扩散到其他 trader。",
                "risk_guardrail": "trend/opportunistic/explorer 不应消费 relative_strength_20d / volume_ratio_10d，除非后续单独 paired-control 证明有效。",
            }
    return {
        "by_trader": by_trader,
        "scope_evidence_run_ids": [
            "selector_quality_repair__20260515T180157Z",
            "selector_quality_repair__20260515T203719Z",
        ],
        "scope_decision_note": (
            "formal_v11_1: B structure fields are shared for all traders; "
            "A market heat fields are stable-only; energy profile fields are trend/opportunistic/explorer-only."
            if is_v11_1_formal
            else (
                "formal_v11: B structure fields are shared for all traders; "
                "A market heat fields are stable-only based on paired-control evidence."
            )
        ),
    }


def _resolve_feature_scope_plan_for_traders(
    *,
    trader_types: list[str],
    base_feature_cols: list[str],
    feature_supply_registry: dict[str, dict[str, Any]],
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
    feature_scope_spec_by_trader: dict[str, Any] | None,
) -> dict[str, Any]:
    normalized_traders = _normalize_feature_scope_items(trader_types)
    if not normalized_traders:
        normalized_traders = list(STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES)
    normalized_spec = _normalize_feature_scope_spec_by_trader(
        trader_types=list(normalized_traders),
        feature_scope_spec_by_trader=feature_scope_spec_by_trader,
    )
    feature_scope_by_trader: dict[str, str] = {}
    feature_scope_signature_by_trader: dict[str, str] = {}
    feature_scope_details_by_trader: dict[str, dict[str, Any]] = {}
    for trader_type in normalized_traders:
        override = dict((normalized_spec.get("by_trader") or {}).get(trader_type) or {})
        resolved_scope = _resolve_feature_scope_for_lgbm_training(
            feature_cols=list(base_feature_cols),
            feature_supply_registry=feature_supply_registry,
            excluded_feature_groups=(
                list(override.get("excluded_feature_groups") or [])
                if "excluded_feature_groups" in override and override.get("excluded_feature_groups") is not None
                else list(excluded_feature_groups or [])
            ),
            excluded_features=(
                list(override.get("excluded_features") or [])
                if "excluded_features" in override and override.get("excluded_features") is not None
                else list(excluded_features or [])
            ),
        )
        scope_signature = str(resolved_scope.get("feature_scope_signature") or "").strip() or str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        explicit_scope_id = str(override.get("scope_id") or "").strip()
        scope_id = explicit_scope_id or scope_signature
        if (
            not explicit_scope_id
            and not list(resolved_scope.get("excluded_feature_groups") or [])
            and not list(resolved_scope.get("excluded_features") or [])
        ):
            scope_id = str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
            scope_signature = str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        feature_scope_by_trader[str(trader_type)] = str(scope_id)
        feature_scope_signature_by_trader[str(trader_type)] = str(scope_signature)
        feature_scope_details_by_trader[str(trader_type)] = {
            "scope_id": str(scope_id),
            "feature_scope_signature": str(scope_signature),
            "excluded_feature_groups": list(resolved_scope.get("excluded_feature_groups") or []),
            "excluded_features": list(resolved_scope.get("excluded_features") or []),
            "resolved_excluded_feature_names": list(resolved_scope.get("resolved_excluded_feature_names") or []),
            "feature_cols": list(resolved_scope.get("feature_cols") or []),
            "fit_reason": str(override.get("fit_reason") or "").strip(),
            "expected_money_improvement": str(override.get("expected_money_improvement") or "").strip(),
            "risk_guardrail": str(override.get("risk_guardrail") or "").strip(),
        }
    unique_scope_signatures = [
        str(feature_scope_signature_by_trader.get(str(trader)) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        for trader in normalized_traders
    ]
    unique_scope_signature_set = {sig for sig in unique_scope_signatures if sig}
    if len(unique_scope_signature_set) == 1:
        only_signature = next(iter(unique_scope_signature_set))
        aggregate_signature = "" if only_signature == str(STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID) else str(only_signature)
    else:
        aggregate_signature = "__".join(
            f"{str(trader)}:{str(feature_scope_signature_by_trader.get(str(trader)) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)}"
            for trader in normalized_traders
        )
    scope_decision_note = str(normalized_spec.get("scope_decision_note") or "").strip()
    if not scope_decision_note:
        scope_decision_note = (
            "compat_default_shared_scope_all_traders"
            if not aggregate_signature
            else "per_trader_feature_scope_experiment"
        )
    return {
        "feature_scope_by_trader": feature_scope_by_trader,
        "feature_scope_signature_by_trader": feature_scope_signature_by_trader,
        "feature_scope_details_by_trader": feature_scope_details_by_trader,
        "scope_evidence_run_ids": list(normalized_spec.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(scope_decision_note),
        "paired_control_run_id": str(normalized_spec.get("paired_control_run_id") or ""),
        "paired_control_role": str(normalized_spec.get("paired_control_role") or ""),
        "aggregate_feature_scope_signature": str(aggregate_signature),
    }


def _resolve_feature_scope_for_lgbm_training(
    *,
    feature_cols: list[str],
    feature_supply_registry: dict[str, dict[str, Any]],
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
) -> dict[str, Any]:
    normalized_groups = _normalize_feature_scope_items(excluded_feature_groups)
    normalized_features = _normalize_feature_scope_items(excluded_features)
    available_groups = {
        str((spec or {}).get("source_provider") or "").strip().lower()
        for spec in dict(feature_supply_registry or {}).values()
        if str((spec or {}).get("source_provider") or "").strip()
    }
    registry_keys = {str(key or "").strip().lower() for key in dict(feature_supply_registry or {}).keys()}

    unknown_groups = [name for name in normalized_groups if name not in available_groups]
    if unknown_groups:
        raise ValueError(f"unknown_feature_groups:{','.join(unknown_groups)}")
    unknown_features = [name for name in normalized_features if name not in registry_keys]
    if unknown_features:
        raise ValueError(f"unknown_features:{','.join(unknown_features)}")

    selected_feature_cols: list[str] = []
    resolved_excluded_feature_names: list[str] = []
    for col in list(feature_cols or []):
        feature_name = str(col or "")
        feature_key = feature_name.strip().lower()
        spec = dict(feature_supply_registry or {}).get(feature_name) or {}
        source_provider = str(spec.get("source_provider") or "").strip().lower()
        if feature_key in normalized_features or source_provider in normalized_groups:
            resolved_excluded_feature_names.append(feature_name)
            continue
        selected_feature_cols.append(feature_name)

    if not selected_feature_cols:
        raise ValueError("feature_scope_excludes_all_features")

    return {
        "feature_cols": list(selected_feature_cols),
        "excluded_feature_groups": list(normalized_groups),
        "excluded_features": list(normalized_features),
        "resolved_excluded_feature_names": list(resolved_excluded_feature_names),
        "feature_scope_signature": _build_feature_scope_signature(
            excluded_feature_groups=list(normalized_groups),
            excluded_features=list(normalized_features),
        ),
    }


def _compute_ranker_future_return_diagnostics(
    *,
    scores: np.ndarray,
    group_sizes: list[int],
    future_return_parts: dict[str, list[np.ndarray]] | None,
    group_as_of_dates: list[str] | None = None,
    runtime_dir: str | Path | None = None,
    selection_ratio: float = 0.2,
) -> dict[str, Any]:
    if scores is None or not isinstance(scores, np.ndarray) or not group_sizes:
        return {}
    parts = dict(future_return_parts or {})
    out: dict[str, Any] = {
        "selection_policy": "pred_top20pct_vs_equal_weight_group_mean",
        "selection_ratio": float(selection_ratio),
    }
    market_state_lookup = _load_market_state_slice_lookup(
        runtime_dir=runtime_dir,
        group_as_of_dates=list(group_as_of_dates or []),
    )
    for horizon_key, arrays in parts.items():
        if not isinstance(arrays, list) or not arrays:
            continue
        picked_returns: list[float] = []
        picked_excess_returns: list[float] = []
        slice_acc: dict[str, dict[str, dict[str, Any]]] = {
            "market_env_probability_top1": {},
            "market_env_probability_confidence_bucket": {},
        }
        valid_groups = 0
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
            if selected.size <= 0:
                continue
            valid_groups += 1
            picked_returns.extend(float(x) for x in selected.tolist())
            picked_excess_returns.extend(float(x - group_mean) for x in selected.tolist())
            as_of_date = (
                str(group_as_of_dates[group_index] or "")
                if isinstance(group_as_of_dates, list) and group_index < len(group_as_of_dates)
                else ""
            )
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
            horizon_payload: dict[str, Any] = {
                "future_return_mean": float(sum(picked_returns) / len(picked_returns)),
                "future_return_count": int(len(picked_returns)),
                "future_excess_return_vs_equal_weight_mean": float(sum(picked_excess_returns) / len(picked_excess_returns)),
                "valid_group_count": int(valid_groups),
            }
            for slice_kind, grouped in slice_acc.items():
                rows: list[dict[str, Any]] = []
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
            lookup[str(raw_date)] = {
                str(k): str(v)
                for k, v in dict(_slice_values_from_env_row(env_row)).items()
                if str(k).strip()
            }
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


def _extract_label_distribution_by_trader(ds_by_trader: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for trader_type, payload in dict(ds_by_trader or {}).items():
        if not isinstance(payload, dict):
            continue
        out[str(trader_type)] = dict(payload.get("label_distribution_by_split") or {})
    return out


def _extract_market_state_slice_diagnostics_by_trader(models: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in list(models or []):
        if not isinstance(item, dict):
            continue
        trader_type = str(item.get("trader_type") or "").strip()
        if not trader_type:
            continue
        future_diag = item.get("future_return_diagnostics") if isinstance(item.get("future_return_diagnostics"), dict) else {}
        trader_out: dict[str, Any] = {}
        for split, split_payload in future_diag.items():
            if not isinstance(split_payload, dict):
                continue
            split_out: dict[str, Any] = {}
            for horizon_key, horizon_payload in split_payload.items():
                if not isinstance(horizon_payload, dict):
                    continue
                slice_payload = {
                    str(k): v
                    for k, v in horizon_payload.items()
                    if str(k).startswith("by_market_")
                }
                if slice_payload:
                    split_out[str(horizon_key)] = slice_payload
            if split_out:
                trader_out[str(split)] = split_out
        out[trader_type] = trader_out
    return out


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


def _build_lgbm_ranker_failure_payload(
    *,
    error: str,
    design_version: str,
    feature_set_version: str,
    label_family_version: str,
    training_profile_id: str,
    training_profile_source: str,
    training_parameter_snapshot: dict[str, Any],
    label_spec_overrides_by_trader: dict[str, dict[str, Any]],
    feature_scope_tracking: dict[str, Any],
    paired_control_run_id: str = "",
    paired_control_role: str = "",
    shared_dataset_build_reuse: dict[str, Any] | None = None,
    stock_behavior_preflight: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "success": False,
        "error": str(error),
        "models": [],
        "design_version": design_version,
        "feature_set_version": feature_set_version,
        "label_family_version": label_family_version,
        "training_profile_id": str(training_profile_id),
        "training_profile_source": str(training_profile_source),
        "training_parameter_snapshot": dict(training_parameter_snapshot),
        "label_spec_overrides_by_trader": dict(label_spec_overrides_by_trader),
        "feature_scope_by_trader": dict(feature_scope_tracking.get("feature_scope_by_trader") or {}),
        "feature_scope_signature_by_trader": dict(
            feature_scope_tracking.get("feature_scope_signature_by_trader") or {}
        ),
        "feature_scope_details_by_trader": dict(feature_scope_tracking.get("feature_scope_details_by_trader") or {}),
        "scope_evidence_run_ids": list(feature_scope_tracking.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "paired_control_run_id": str(paired_control_run_id),
        "paired_control_role": str(paired_control_role),
        "shared_dataset_build_reuse": dict(shared_dataset_build_reuse or {}),
        "stock_behavior_preflight": dict(stock_behavior_preflight or {}),
        "stock_selection_quality_snapshot_path": "",
        "stock_selection_quality_frozen_snapshot_path": "",
        "stock_selection_quality_history_path": "",
        "stock_selection_quality_summary_by_trader": {},
        "market_state_slice_diagnostics_by_trader": {},
        "label_distribution_by_trader": {},
    }
    if isinstance(extra, dict):
        payload.update(extra)
    return payload


def _build_lgbm_training_parameter_snapshot(
    *,
    resolved_training_profile_id: str,
    training_profile_source: str,
    train_window_months: int,
    val_window_months: int,
    test_window_months: int,
    sample_time_decay_enabled: bool,
    sample_time_decay_half_life_days: int,
    sample_time_decay_weight_min: float,
    sample_time_decay_weight_max: float,
    market_state_weight_enabled: bool,
    market_state_weight_profile: str,
    max_date_yyyymmdd: str,
    max_date_source: str,
    new_feature_coverage_gate_mode: str,
    allow_experimental_research_label_families: bool,
    excluded_feature_groups: list[str] | None,
    excluded_features: list[str] | None,
    feature_scope_tracking: dict[str, Any],
    lgbm_ranker_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_excluded_feature_names: list[str] = []
    seen_resolved_excluded: set[str] = set()
    for trader_scope in list((feature_scope_tracking.get("feature_scope_details_by_trader") or {}).values()):
        if not isinstance(trader_scope, dict):
            continue
        for item in list(trader_scope.get("resolved_excluded_feature_names") or []):
            text = str(item or "")
            if not text or text in seen_resolved_excluded:
                continue
            seen_resolved_excluded.add(text)
            resolved_excluded_feature_names.append(text)

    return {
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "train_window_months": int(train_window_months),
        "val_window_months": int(val_window_months),
        "test_window_months": int(test_window_months),
        "sample_time_decay_enabled": bool(sample_time_decay_enabled),
        "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
        "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
        "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
        "market_state_weight_enabled": bool(market_state_weight_enabled),
        "market_state_weight_profile": str(market_state_weight_profile or ""),
        "max_date_yyyymmdd": str(max_date_yyyymmdd),
        "max_date_source": str(max_date_source),
        "new_feature_coverage_gate_mode": str(new_feature_coverage_gate_mode or "strict"),
        "allow_experimental_research_label_families": bool(allow_experimental_research_label_families),
        "excluded_feature_groups": list(excluded_feature_groups or []),
        "excluded_features": list(excluded_features or []),
        "resolved_excluded_feature_names": list(resolved_excluded_feature_names),
        "feature_scope_signature": str(feature_scope_tracking.get("aggregate_feature_scope_signature") or ""),
        "feature_scope_by_trader": dict(feature_scope_tracking.get("feature_scope_by_trader") or {}),
        "feature_scope_signature_by_trader": dict(feature_scope_tracking.get("feature_scope_signature_by_trader") or {}),
        "feature_scope_details_by_trader": dict(feature_scope_tracking.get("feature_scope_details_by_trader") or {}),
        "scope_evidence_run_ids": list(feature_scope_tracking.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "label_spec_overrides_by_trader": {},
        "lgbm_ranker_overrides": dict(lgbm_ranker_overrides or {}),
    }


def _default_lgbm_ranker_hyperparams() -> dict[str, Any]:
    return {
        "objective": "lambdarank",
        "n_estimators": 400,
        "learning_rate": 0.05,
        "num_leaves": 63,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "random_state": 42,
    }


def _resolve_lgbm_ranker_hyperparams(raw_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    params = _default_lgbm_ranker_hyperparams()
    overrides = dict(raw_overrides or {})
    normalized: dict[str, Any] = {}

    def _read_float(key: str, *, min_inclusive: float | None = None, max_inclusive: float | None = None) -> None:
        if key not in overrides:
            return
        try:
            value = float(overrides.get(key))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid_lgbm_ranker_override:{key}") from exc
        if min_inclusive is not None and value < float(min_inclusive):
            raise ValueError(f"invalid_lgbm_ranker_override_range:{key}")
        if max_inclusive is not None and value > float(max_inclusive):
            raise ValueError(f"invalid_lgbm_ranker_override_range:{key}")
        normalized[key] = value

    def _read_int(key: str, *, min_inclusive: int | None = None, allow_negative_one: bool = False) -> None:
        if key not in overrides:
            return
        try:
            value = int(overrides.get(key))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid_lgbm_ranker_override:{key}") from exc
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
        params["colsample_bytree"] = float(normalized["feature_fraction"])
    for key in ("learning_rate", "num_leaves", "max_depth", "min_child_samples"):
        if key in normalized:
            params[key] = normalized[key]
    return params


def _apply_lgbm_label_spec_overrides(
    *,
    label_spec: dict[str, Any],
    raw_label_overrides: dict[str, Any],
) -> dict[str, Any]:
    normalized_label_overrides: dict[str, Any] = {}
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
            value = float(raw_label_overrides.get(raw_key))
        except (TypeError, ValueError, OverflowError):
            continue
        label_spec[target_key] = value
        normalized_label_overrides[target_key] = value
    return normalized_label_overrides


def _run_lgbm_stock_behavior_preflight_if_needed(
    *,
    job_id: str,
    as_of_date: str,
    total_traders: int,
    total_started_at: float,
    feature_scope_tracking: dict[str, Any],
    trader_runtime_specs: dict[str, dict[str, Any]],
    stock_behavior_feature_columns: list[str] | tuple[str, ...],
    ensure_stock_behavior_range_ready: _EnsureStockBehaviorRangeReady,
) -> dict[str, Any]:
    stock_behavior_feature_set = set(stock_behavior_feature_columns)
    all_feature_cols = {
        str(col)
        for scope in list((feature_scope_tracking.get("feature_scope_details_by_trader") or {}).values())
        if isinstance(scope, dict)
        for col in list(scope.get("feature_cols") or [])
    }
    if not any(str(col) in stock_behavior_feature_set for col in all_feature_cols):
        return {}

    range_start = min(str(spec["cfg"].start_yyyymmdd) for spec in trader_runtime_specs.values())
    range_end = max(str(spec["cfg"].end_yyyymmdd) for spec in trader_runtime_specs.values())
    _emit_lgbm_ranker_progress(
        {
            "job_id": str(job_id),
            "as_of_date": str(as_of_date),
            "trader_type": "shared",
            "trader_index": 0,
            "trader_total": int(total_traders),
            "phase": "stock_behavior_preflight_start",
            "phase_progress_pct": 0.0,
            "overall_progress_pct_est": 0.0,
            "elapsed_min": 0.0,
            "eta_min_est": None,
            "required_start_date": str(range_start),
            "required_end_date": str(range_end),
        }
    )
    stock_behavior_preflight = ensure_stock_behavior_range_ready(
        start_date=str(range_start),
        end_date=str(range_end),
        allow_refresh=True,
        refresh_reason="lgbm_training_preflight",
    )
    _emit_lgbm_ranker_progress(
        {
            "job_id": str(job_id),
            "as_of_date": str(as_of_date),
            "trader_type": "shared",
            "trader_index": 0,
            "trader_total": int(total_traders),
            "phase": "stock_behavior_preflight_done",
            "phase_progress_pct": 100.0,
            "overall_progress_pct_est": 2.0,
            "elapsed_min": round(float(max(0.0, time.time() - total_started_at) / 60.0), 2),
            "eta_min_est": None,
            "required_start_date": str(range_start),
            "required_end_date": str(range_end),
            "expected_days": int(stock_behavior_preflight.get("expected_days") or 0),
            "ready_days": int(stock_behavior_preflight.get("ready_days") or 0),
            "missing_days": int(stock_behavior_preflight.get("missing_days") or 0),
            "refreshed_days": int(stock_behavior_preflight.get("refreshed_days") or 0),
        }
    )
    return dict(stock_behavior_preflight or {})


def _resolve_lgbm_cost_assumptions() -> tuple[float, float, str]:
    # 成本口径（SSOT）：优先读取统一配置 config.backtest，避免训练/回测口径漂移。
    try:
        from config.unified_config_v2 import get_backtest_config

        bt = get_backtest_config()
        return float(bt.commission), float(bt.slippage), "ssot(config.backtest)"
    except LGBM_RUNTIME_COST_CONFIG_EXCEPTIONS as exc:
        raise LGBMCostAssumptionError(f"lgbm_cost_assumptions_missing:{exc}") from exc


def _build_lgbm_ranker_formal_context() -> dict[str, Any]:
    feature_contract = _resolve_lgbm_ranker_feature_contract()
    return {
        "entry_delay_days": 1,
        "trader_horizon_days": _default_lgbm_trader_horizon_days(),
        "target_encoding": "per_group_quantile_0_4",
        "design_version": STOCK_SELECTION_LGBM_DESIGN_VERSION,
        "feature_set_version": str(feature_contract["feature_set_version"]),
        "label_family_version": STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
        "feature_cols": list(feature_contract["feature_cols"]),
        "feature_contract_source": str(feature_contract["feature_contract_source"]),
        "base_v2_feature_cols": _base_v2_lgbm_ranker_feature_cols(),
        "min_new_feature_non_nan_ratio": 0.50,
    }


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
    sample_time_decay_enabled: bool = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_ENABLED,
    sample_time_decay_half_life_days: int = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_HALF_LIFE_DAYS,
    sample_time_decay_weight_min: float = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MIN,
    sample_time_decay_weight_max: float = STOCK_SELECTION_LGBM_DEFAULT_SAMPLE_TIME_DECAY_WEIGHT_MAX,
    market_state_weight_enabled: bool = STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_ENABLED,
    market_state_weight_profile: str = STOCK_SELECTION_LGBM_DEFAULT_MARKET_STATE_WEIGHT_PROFILE,
    training_profile_id: str | None = None,
    excluded_feature_groups: list[str] | None = None,
    excluded_features: list[str] | None = None,
    feature_scope_spec_by_trader: dict[str, Any] | None = None,
    label_spec_overrides_by_trader: dict[str, Any] | None = None,
    new_feature_coverage_gate_mode: str = "strict",
    allow_experimental_research_label_families: bool = False,
    max_date_yyyymmdd_override: str | None = None,
    feature_set_version_override: str | None = None,
    feature_cols_override: list[str] | tuple[str, ...] | None = None,
    lgbm_ranker_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """从 stock_daily/daily SSOT 重建历史截面，按 K7 切分训练 LGBMRanker（阶段一）。"""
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
    entry_delay_days = int(formal_context["entry_delay_days"])
    TRADER_HORIZON = dict(formal_context["trader_horizon_days"])
    target_encoding = str(formal_context["target_encoding"])
    design_version = str(formal_context["design_version"])
    try:
        feature_contract = _resolve_lgbm_ranker_feature_contract(
            requested_feature_set_version=feature_set_version_override,
            requested_feature_cols=feature_cols_override,
        )
    except LGBM_RUNTIME_ARGUMENT_VALIDATION_EXCEPTIONS as exc:
        return {"success": False, "error": f"invalid_feature_contract:{exc}", "models": []}
    feature_set_version = str(feature_contract["feature_set_version"])
    label_family_version = str(formal_context["label_family_version"])
    feature_cols = list(feature_contract["feature_cols"])
    feature_contract_source = str(feature_contract["feature_contract_source"])
    _BASE_V2_FEATURE_COLS = tuple(formal_context["base_v2_feature_cols"])
    _MIN_NEW_FEATURE_NON_NAN_RATIO = float(formal_context["min_new_feature_non_nan_ratio"])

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
        window_cfg = _resolve_lgbm_train_window(
            max_month=int(mx[:6]),
            max_date_yyyymmdd=str(mx),
            train_window_months=int(train_window_months),
            val_window_months=int(val_window_months),
            test_window_months=int(test_window_months),
        )
    except LGBM_RUNTIME_ARGUMENT_VALIDATION_EXCEPTIONS as exc:
        return {"success": False, "error": f"invalid_train_window:{exc}", "models": []}
    feature_supply_registry = get_stock_selection_feature_supply_registry(
        feature_set_version=feature_set_version,
    )
    effective_feature_scope_spec_by_trader = feature_scope_spec_by_trader
    if (
        feature_set_version in {
            STOCK_SELECTION_FEATURES_V11_STRUCTURE_STABLE_HEAT,
            STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_CANDIDATE,
            STOCK_SELECTION_FEATURES_V11_1_ENERGY_PROFILE_TRADER_SPECIFIC,
        }
        and not excluded_feature_groups
        and not excluded_features
        and not feature_scope_spec_by_trader
    ):
        effective_feature_scope_spec_by_trader = _default_formal_v11_feature_scope_spec_by_trader(
            trader_types=list(trader_types),
            feature_set_version=str(feature_set_version),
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
        feature_scope_signature=str(feature_scope_tracking.get("aggregate_feature_scope_signature") or ""),
    )
    normalized_label_spec_overrides_by_trader: dict[str, dict[str, Any]] = {}
    training_parameter_snapshot = _build_lgbm_training_parameter_snapshot(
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
        max_date_yyyymmdd=str(mx),
        max_date_source=str(max_date_source),
        new_feature_coverage_gate_mode=str(new_feature_coverage_gate_mode or "strict"),
        allow_experimental_research_label_families=bool(allow_experimental_research_label_families),
        excluded_feature_groups=excluded_feature_groups,
        excluded_features=excluded_features,
        feature_scope_tracking=feature_scope_tracking,
        lgbm_ranker_overrides=lgbm_ranker_overrides,
    )
    training_parameter_snapshot["feature_set_version"] = str(feature_set_version)
    training_parameter_snapshot["feature_contract_source"] = str(feature_contract_source)
    training_parameter_snapshot["feature_cols"] = list(feature_cols)

    out_dir = model_dir / "stock_selection_lgbm_ranker"
    out_dir.mkdir(parents=True, exist_ok=True)
    total_traders = int(len(trader_types))
    total_started_at = time.time()
    paired_control_run_id = str(feature_scope_tracking.get("paired_control_run_id") or "").strip()
    paired_control_role = str(feature_scope_tracking.get("paired_control_role") or "").strip()
    shared_dataset_build_reuse = {
        "enabled": bool(paired_control_run_id),
        "paired_control_run_id": paired_control_run_id,
        "cache_root": (
            str(_paired_control_shared_dataset_cache_root(runtime_dir).as_posix())
            if paired_control_run_id
            else ""
        ),
        "group_hits": [],
        "group_misses": [],
        "group_writes": [],
    }

    def _failure_payload(
        error: str,
        *,
        stock_behavior_preflight: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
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

    raw_label_change_hints_by_trader = {
        str(trader_type): dict((label_spec_overrides_by_trader or {}).get(trader_type) or {})
        for trader_type in list(trader_types or [])
        if str(trader_type or "").strip()
    }
    paired_control_target_traders = _detect_paired_control_target_traders(
        trader_types=list(trader_types),
        feature_scope_tracking=feature_scope_tracking,
        normalized_label_spec_overrides_by_trader=raw_label_change_hints_by_trader,
        paired_control_role=paired_control_role,
    )
    paired_control_frozen_traders = [
        str(trader_type)
        for trader_type in list(trader_types)
        if str(trader_type) not in set(paired_control_target_traders)
    ] if paired_control_run_id and paired_control_role and paired_control_role != _PAIRED_CONTROL_BASELINE_ROLE else []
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
    baseline_manifest = dict((baseline_bundle or {}).get("manifest") or {})
    baseline_quality_payload = dict((baseline_bundle or {}).get("quality_payload") or {})
    baseline_models_by_trader = {
        str(item.get("trader_type") or ""): dict(item)
        for item in list(baseline_manifest.get("models") or [])
        if isinstance(item, dict) and str(item.get("trader_type") or "").strip()
    }
    baseline_ds_by_trader = dict(baseline_manifest.get("dataset_stats_by_trader") or {})
    baseline_quality_by_trader = dict(baseline_quality_payload.get("by_trader") or {})
    missing_frozen_traders = [
        trader_type
        for trader_type in paired_control_frozen_traders
        if trader_type not in baseline_models_by_trader or trader_type not in baseline_quality_by_trader
    ]
    if missing_frozen_traders:
        return _failure_payload(f"paired_control_baseline_incomplete:{','.join(missing_frozen_traders)}")

    trader_runtime_specs: dict[str, dict[str, Any]] = {}
    shared_request_groups: dict[tuple[str, ...], dict[str, Any]] = {}
    for tt in list(trader_types):
        tt = str(tt or "").lower().strip() or "stable"
        horizon_days = int(TRADER_HORIZON.get(tt, 5))
        label_spec = get_default_lgbm_ranker_label_spec(
            trader_type=tt,
            horizon_days=int(horizon_days),
            industry_neutral_label=bool(industry_neutral_label),
            epsilon=float(risk_adjusted_epsilon),
        )
        raw_label_overrides = (
            dict((label_spec_overrides_by_trader or {}).get(tt) or {})
            if isinstance(label_spec_overrides_by_trader, dict)
            else {}
        )
        normalized_label_overrides = _apply_lgbm_label_spec_overrides(
            label_spec=label_spec,
            raw_label_overrides=raw_label_overrides,
        )
        resolved_label_family = str(label_spec.get("label_family") or "raw_return_v1").strip() or "raw_return_v1"
        resolved_industry_neutral = bool(label_spec.get("industry_neutral_label", industry_neutral_label))
        label_prefix = "industry_neutral_" if resolved_industry_neutral else ""
        label_spec["label_version"] = (
            f"{STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION}_{label_prefix}{resolved_label_family}_h{int(horizon_days)}"
        )
        if normalized_label_overrides:
            normalized_label_spec_overrides_by_trader[str(tt)] = dict(normalized_label_overrides)
        label_version = str(
            label_spec.get("label_version")
            or f"{STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION}_raw_return_v1_h{horizon_days}"
        )
        label_family = str(label_spec.get("label_family") or "raw_return_v1")
        label_epsilon = float(label_spec.get("label_epsilon") or risk_adjusted_epsilon)
        tail_risk_threshold = float(label_spec.get("tail_risk_threshold") or 0.08)
        requires_experimental_label_gate = requires_experimental_multi_horizon_label_gate(label_family)
        if requires_experimental_label_gate and not bool(
            allow_experimental_research_label_families
        ):
            return _failure_payload(
                f"research_only_multi_horizon_label_family_blocked:{tt}:{label_family}",
                extra={
                    "blocked_trader_type": str(tt),
                    "blocked_label_family": str(label_family),
                    "allow_experimental_research_label_families": False,
                },
            )

        # Gate TS1: embargo derived from max forward horizon / holding period.
        embargo_days = int(entry_delay_days + horizon_days)

        # K7 windows (month-based) + test end clamped to local max date.
        trader_scope = dict((feature_scope_tracking.get("feature_scope_details_by_trader") or {}).get(tt) or {})
        trader_feature_cols = list(trader_scope.get("feature_cols") or feature_cols)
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
            feature_cols=tuple(trader_feature_cols),
            train_month_start=int(window_cfg["train_month_start"]),
            train_month_end=int(window_cfg["train_month_end"]),
            val_month_start=int(window_cfg["val_month_start"]),
            val_month_end=int(window_cfg["val_month_end"]),
            test_month_start=int(window_cfg["test_month_start"]),
            test_month_end=int(window_cfg["test_month_end"]),
            train_window_months=int(window_cfg["train_window_months"]),
            val_window_months=int(window_cfg["val_window_months"]),
            test_window_months=int(window_cfg["test_window_months"]),
            embargo_trading_days=int(embargo_days),
            start_yyyymmdd=str(window_cfg["start_yyyymmdd"]),
            end_yyyymmdd=str(window_cfg["end_yyyymmdd"]),
        )
        trader_runtime_specs[tt] = {
            "cfg": cfg,
            "label_version": label_version,
            "label_family": label_family,
            "label_epsilon": float(label_epsilon),
            "tail_risk_threshold": float(tail_risk_threshold),
            "horizon_days": int(horizon_days),
            "allow_experimental_multi_horizon_label": bool(allow_experimental_research_label_families),
            "requires_experimental_multi_horizon_label_gate": bool(requires_experimental_label_gate),
            "label_spec": dict(label_spec),
            "feature_scope": dict(trader_scope),
        }
        group_key = tuple(trader_feature_cols)
        group_payload = shared_request_groups.setdefault(
            group_key,
            {
                "feature_cols": list(trader_feature_cols),
                "requests": [],
            },
        )
        group_payload["requests"].append(
            SharedTraderDatasetRequest(
                trader_type=str(tt),
                cfg=cfg,
                encode_relevance=_encode_rank_labels_0_4,
            )
        )
    training_parameter_snapshot["label_spec_overrides_by_trader"] = dict(normalized_label_spec_overrides_by_trader)

    stock_behavior_preflight = _run_lgbm_stock_behavior_preflight_if_needed(
        job_id=str(job_id),
        as_of_date=str(as_of_date),
        total_traders=int(total_traders),
        total_started_at=float(total_started_at),
        feature_scope_tracking=feature_scope_tracking,
        trader_runtime_specs=trader_runtime_specs,
        stock_behavior_feature_columns=STOCK_BEHAVIOR_FEATURE_COLUMNS,
        ensure_stock_behavior_range_ready=ensure_stock_behavior_range_ready,
    )
    if stock_behavior_preflight and not bool(stock_behavior_preflight.get("success")):
        return _failure_payload(
            "stock_behavior_preflight_failed",
            stock_behavior_preflight=stock_behavior_preflight,
        )

    def _shared_progress_cb(evt: dict[str, Any]) -> None:
        phase_pct = float(evt.get("phase_progress_pct") or 0.0)
        total_elapsed = max(0.0, float(time.time() - total_started_at))
        overall_completion = max(0.0, min(0.70, float(phase_pct / 100.0 * 0.70)))
        total_eta = (
            float(total_elapsed / overall_completion * (1.0 - overall_completion))
            if overall_completion > 1e-6
            else None
        )
        _emit_lgbm_ranker_progress(
            {
                "job_id": str(job_id),
                "as_of_date": str(as_of_date),
                "trader_type": "shared",
                "trader_index": 0,
                "trader_total": int(total_traders),
                "phase": str(evt.get("phase") or "shared_dataset_build"),
                "snapshot_day_index": int(evt.get("snapshot_day_index") or 0),
                "snapshot_day_total": int(evt.get("snapshot_day_total") or 0),
                "snapshot_date": str(evt.get("snapshot_date") or ""),
                "groups_emitted": int(evt.get("groups_emitted") or 0),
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
    shared_parts_by_trader: dict[str, Any] = {}
    shared_stats_by_trader: dict[str, Any] = {}
    total_scope_groups = max(1, int(len(shared_request_groups)))
    for group_index, group_payload in enumerate(list(shared_request_groups.values()), start=1):
        group_requests = [
            item
            for item in list(group_payload.get("requests") or [])
            if isinstance(item, SharedTraderDatasetRequest)
        ]

        def _group_progress_cb(evt: dict[str, Any], *, _group_index: int = group_index) -> None:
            evt_payload = dict(evt or {})
            base_pct = float(evt_payload.get("phase_progress_pct") or 0.0)
            group_completion = (float(_group_index) - 1.0 + float(base_pct / 100.0)) / max(1.0, float(total_scope_groups))
            evt_payload["phase_progress_pct"] = float(group_completion * 100.0)
            _shared_progress_cb(evt_payload)

        cache_hit = _try_load_paired_control_shared_dataset_cache(
            runtime_dir=Path(runtime_dir),
            paired_control_run_id=paired_control_run_id,
            requests=group_requests,
        )
        if cache_hit is not None:
            group_parts, group_stats, cache_event = cache_hit
            shared_dataset_build_reuse["group_hits"].append(dict(cache_event))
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
            group_parts, group_stats = build_ssot_ranker_datasets_shared_scan(
                requests=group_requests,
                progress_callback=_group_progress_cb,
            )
            integrity = _validate_shared_dataset_stats_integrity(
                stats_by_trader=dict(group_stats or {}),
                trader_types=[str(req.trader_type) for req in group_requests],
            )
            if isinstance(integrity, dict):
                invalid_map = {
                    str(item.get("trader_type") or ""): dict(item)
                    for item in list(integrity.get("by_trader") or [])
                    if isinstance(item, dict) and str(item.get("trader_type") or "").strip()
                }
                for trader_key in [str(req.trader_type) for req in group_requests]:
                    node = dict((group_stats or {}).get(trader_key) or {})
                    node["success"] = False
                    node["error"] = str(integrity.get("error") or "shared_dataset_build_incomplete")
                    node["shared_dataset_build_validation"] = dict(invalid_map.get(trader_key) or {})
                    group_stats[trader_key] = node
            if paired_control_run_id:
                shared_dataset_build_reuse["group_misses"].append(
                    {
                        "status": "miss_rebuilt",
                        "paired_control_run_id": paired_control_run_id,
                        "requested_traders": [str(req.trader_type) for req in group_requests],
                    }
                )
                if not isinstance(integrity, dict):
                    cache_write = _persist_paired_control_shared_dataset_cache(
                        runtime_dir=Path(runtime_dir),
                        paired_control_run_id=paired_control_run_id,
                        requests=group_requests,
                        parts_by_trader=group_parts,
                        stats_by_trader=group_stats,
                    )
                    if isinstance(cache_write, dict):
                        shared_dataset_build_reuse["group_writes"].append(dict(cache_write))
        shared_parts_by_trader.update(dict(group_parts or {}))
        shared_stats_by_trader.update(dict(group_stats or {}))
    shared_dataset_build_reuse["hit_group_count"] = int(len(shared_dataset_build_reuse["group_hits"]))
    shared_dataset_build_reuse["miss_group_count"] = int(len(shared_dataset_build_reuse["group_misses"]))
    shared_dataset_build_reuse["written_group_count"] = int(len(shared_dataset_build_reuse["group_writes"]))

    def _train_one(*, trader_type: str, trader_index: int) -> tuple[dict[str, Any], dict[str, Any] | None]:
        tt = str(trader_type or "").lower().strip() or "stable"
        spec = dict(trader_runtime_specs.get(tt) or {})
        cfg = spec.get("cfg")
        label_version = str(spec.get("label_version") or "")
        label_family = str(spec.get("label_family") or "raw_return_v1")
        label_epsilon = float(spec.get("label_epsilon") or risk_adjusted_epsilon)
        tail_risk_threshold = float(spec.get("tail_risk_threshold") or 0.08)
        horizon_days = int(spec.get("horizon_days") or TRADER_HORIZON.get(tt, 5))
        label_spec = dict(spec.get("label_spec") or {})
        ds_stats = shared_stats_by_trader.get(tt)
        shared_parts = dict(shared_parts_by_trader.get(tt) or {})
        parts_X = shared_parts.get("parts_X") if isinstance(shared_parts.get("parts_X"), dict) else {"train": [], "val": [], "test": []}
        parts_y = shared_parts.get("parts_y") if isinstance(shared_parts.get("parts_y"), dict) else {"train": [], "val": [], "test": []}
        group_sizes = shared_parts.get("group_sizes") if isinstance(shared_parts.get("group_sizes"), dict) else {"train": [], "val": [], "test": []}
        group_as_of_dates = (
            shared_parts.get("group_as_of_dates")
            if isinstance(shared_parts.get("group_as_of_dates"), dict)
            else {"train": [], "val": [], "test": []}
        )
        future_return_parts = (
            shared_parts.get("future_return_parts")
            if isinstance(shared_parts.get("future_return_parts"), dict)
            else {"train": {}, "val": {}, "test": {}}
        )
        if not bool((ds_stats or {}).get("success", True)):
            return (
                {
                    "trader_type": tt,
                    "success": False,
                    "error": str((ds_stats or {}).get("error") or "dataset_build_failed"),
                    "label_version": label_version,
                    "label_family": label_family,
                    "horizon_days": int(horizon_days),
                },
                ds_stats if isinstance(ds_stats, dict) else None,
                {},
            )

        if not group_sizes["train"] or not group_sizes["val"]:
            return (
                {
                    "trader_type": tt,
                    "success": False,
                    "error": "insufficient_groups_for_split",
                    "label_version": label_version,
                    "label_family": label_family,
                    "horizon_days": int(horizon_days),
                    "train_group_count": int(len(group_sizes["train"])),
                    "val_group_count": int(len(group_sizes["val"])),
                    "test_group_count": int(len(group_sizes["test"])),
                },
                ds_stats if isinstance(ds_stats, dict) else None,
                {},
            )

        X_train = np.vstack(parts_X["train"]).astype(float, copy=False)
        y_train = np.concatenate(parts_y["train"]).astype(int, copy=False)
        g_train = list(group_sizes["train"])

        X_val = np.vstack(parts_X["val"]).astype(float, copy=False)
        y_val = np.concatenate(parts_y["val"]).astype(int, copy=False)
        g_val = list(group_sizes["val"])
        effective_feature_cols = list(cfg.feature_cols)
        effective_parts_X = {
            "train": list(parts_X.get("train") or []),
            "val": list(parts_X.get("val") or []),
            "test": list(parts_X.get("test") or []),
        }
        weights_by_split, dataset_weight_summary = _build_sample_weights_for_ranker(
            group_as_of_dates=group_as_of_dates,
            parts_X=parts_X,
            group_sizes=group_sizes,
            feature_cols=list(cfg.feature_cols),
            sample_time_decay_enabled=bool(sample_time_decay_enabled),
            sample_time_decay_half_life_days=int(sample_time_decay_half_life_days),
            sample_time_decay_weight_min=float(sample_time_decay_weight_min),
            sample_time_decay_weight_max=float(sample_time_decay_weight_max),
            market_state_weight_enabled=bool(market_state_weight_enabled),
            market_state_weight_profile=str(market_state_weight_profile or ""),
        )
        w_train = weights_by_split.get("train")
        w_val = weights_by_split.get("val")

        # Data quality gate (fix-xuangu-2): new features must have enough coverage,
        # otherwise the training signal is dominated by missing values.
        try:
            dq_train = evaluate_new_feature_coverage_gate(
                X=X_train,
                feature_cols=tuple(cfg.feature_cols),
                base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
                min_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
                feature_supply_registry=feature_supply_registry,
            )
            dq_val = evaluate_new_feature_coverage_gate(
                X=X_val,
                feature_cols=tuple(cfg.feature_cols),
                base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
                min_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
                feature_supply_registry=feature_supply_registry,
            )
            data_quality = {"train": dict(dq_train), "val": dict(dq_val)}
        except LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS as exc:
            data_quality = {"error": f"data_quality_gate_eval_failed:{exc}"}

        # Fail-fast on train split (the model is trained on train; train coverage is the hard requirement).
        if isinstance(data_quality, dict) and isinstance(data_quality.get("train"), dict):
            if not bool(data_quality["train"].get("passed", False)):
                gate_mode = str(new_feature_coverage_gate_mode or "strict").strip().lower()
                failing_train_features = [
                    str(item.get("feature") or "")
                    for item in list(data_quality["train"].get("failing_new_features") or [])
                    if str(item.get("feature") or "").strip()
                ]
                failing_train_feature_set = set(failing_train_features)
                if gate_mode == "repair_soft_drop" and failing_train_feature_set:
                    keep_indices = [
                        idx
                        for idx, feature_name in enumerate(effective_feature_cols)
                        if str(feature_name) not in failing_train_feature_set
                    ]
                    soft_dropped_features = [
                        str(feature_name)
                        for feature_name in effective_feature_cols
                        if str(feature_name) in failing_train_feature_set
                    ]
                    if not keep_indices:
                        return (
                            {
                                "trader_type": tt,
                                "success": False,
                                "error": "data_quality_gate_failed:no_effective_features_after_soft_drop",
                                "label_version": label_version,
                                "label_family": label_family,
                                "horizon_days": int(horizon_days),
                                "train_group_count": int(len(g_train)),
                                "val_group_count": int(len(g_val)),
                                "test_group_count": int(len(group_sizes["test"])),
                                "data_quality": dict(data_quality),
                            },
                            ds_stats if isinstance(ds_stats, dict) else None,
                            {},
                        )
                    effective_feature_cols = [str(effective_feature_cols[idx]) for idx in keep_indices]
                    effective_parts_X = {
                        split: [
                            np.asarray(arr, dtype=float)[:, keep_indices].astype(float, copy=False)
                            for arr in list(parts_X.get(split) or [])
                        ]
                        for split in ("train", "val", "test")
                    }
                    X_train = np.vstack(effective_parts_X["train"]).astype(float, copy=False)
                    X_val = np.vstack(effective_parts_X["val"]).astype(float, copy=False)
                    data_quality["gate_mode"] = "repair_soft_drop"
                    data_quality["soft_dropped_features"] = list(soft_dropped_features)
                    data_quality["soft_drop_reason"] = "new_features_insufficient_coverage"
                    try:
                        data_quality["effective_train"] = dict(
                            evaluate_new_feature_coverage_gate(
                                X=X_train,
                                feature_cols=tuple(effective_feature_cols),
                                base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
                                min_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
                                feature_supply_registry=feature_supply_registry,
                            )
                        )
                        data_quality["effective_val"] = dict(
                            evaluate_new_feature_coverage_gate(
                                X=X_val,
                                feature_cols=tuple(effective_feature_cols),
                                base_feature_cols=tuple(_BASE_V2_FEATURE_COLS),
                                min_non_nan_ratio=float(_MIN_NEW_FEATURE_NON_NAN_RATIO),
                                feature_supply_registry=feature_supply_registry,
                            )
                        )
                    except LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS as exc:
                        data_quality["effective_eval_error"] = f"data_quality_gate_eval_failed_after_soft_drop:{exc}"
                else:
                    return (
                        {
                            "trader_type": tt,
                            "success": False,
                            "error": "data_quality_gate_failed:new_features_insufficient_coverage",
                            "label_version": label_version,
                            "label_family": label_family,
                            "horizon_days": int(horizon_days),
                            "train_group_count": int(len(g_train)),
                            "val_group_count": int(len(g_val)),
                            "test_group_count": int(len(group_sizes["test"])),
                            "data_quality": dict(data_quality),
                        },
                        ds_stats if isinstance(ds_stats, dict) else None,
                        {},
                    )

        fit_started_at = time.time()
        total_elapsed_before_fit = max(0.0, float(fit_started_at - total_started_at))
        fit_start_completion = 0.70 + (float(trader_index) - 1.0) / max(1.0, float(total_traders)) * 0.25
        fit_start_completion = max(0.0, min(0.999, fit_start_completion))
        fit_start_eta = (
            float(total_elapsed_before_fit / fit_start_completion * (1.0 - fit_start_completion))
            if fit_start_completion > 1e-6
            else None
        )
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
        model = LGBMRanker(**_resolve_lgbm_ranker_hyperparams(lgbm_ranker_overrides))
        model.fit(
            X_train,
            y_train,
            group=g_train,
            sample_weight=w_train if isinstance(w_train, np.ndarray) and w_train.size == y_train.size else None,
            eval_set=[(X_val, y_val)],
            eval_group=[g_val],
            eval_sample_weight=[w_val] if isinstance(w_val, np.ndarray) and w_val.size == y_val.size else None,
            eval_at=[5, 10],
        )
        fit_elapsed = max(0.0, float(time.time() - fit_started_at))
        total_elapsed_after_fit = max(0.0, float(time.time() - total_started_at))
        fit_done_completion = 0.70 + float(trader_index) / max(1.0, float(total_traders)) * 0.25
        fit_done_completion = max(0.0, min(0.999, fit_done_completion))
        fit_done_eta = (
            float(total_elapsed_after_fit / fit_done_completion * (1.0 - fit_done_completion))
            if fit_done_completion > 1e-6
            else None
        )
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

        # 可执行排序质量指标（SSOT）：优先取 LightGBM 训练过程的 ndcg@10；拿不到再回退为自算。
        ranking_metrics: dict[str, Any] = {}
        try:
            ev = getattr(model, "evals_result_", None) or {}
            v0 = (ev or {}).get("valid_0") or (ev or {}).get("eval") or {}
            ndcg10 = None
            for k in ("ndcg@10", "ndcg@10.0"):
                if k in v0 and isinstance(v0.get(k), list) and v0.get(k):
                    ndcg10 = float(v0[k][-1])
                    break
            if ndcg10 is not None:
                ranking_metrics["val_ndcg@10"] = float(ndcg10)
                ranking_metrics["source"] = "lightgbm.evals_result_"
        except LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS:
            ranking_metrics = {}
        if "val_ndcg@10" not in ranking_metrics:
            try:
                scores = model.predict(X_val)

                def _ndcg_at_k(rels: list[int], preds: list[float], k: int = 10) -> float:
                    order = list(sorted(range(len(preds)), key=lambda i: float(preds[i]), reverse=True))
                    k2 = int(min(max(1, k), len(order)))
                    dcg = 0.0
                    for rank, i in enumerate(order[:k2], start=1):
                        dcg += (2.0 ** float(rels[i]) - 1.0) / math.log2(float(rank) + 1.0)
                    ideal = sorted([float(r) for r in rels], reverse=True)
                    idcg = 0.0
                    for rank, r in enumerate(ideal[:k2], start=1):
                        idcg += (2.0 ** float(r) - 1.0) / math.log2(float(rank) + 1.0)
                    return float(dcg / idcg) if idcg > 0.0 else 0.0

                idx = 0
                ndcgs: list[float] = []
                for sz in g_val:
                    sz2 = int(sz)
                    rels = [int(x) for x in y_val[idx : idx + sz2].tolist()]
                    preds = [float(x) for x in scores[idx : idx + sz2].tolist()]
                    ndcgs.append(_ndcg_at_k(rels, preds, k=10))
                    idx += sz2
                ranking_metrics["val_ndcg@10"] = float(sum(ndcgs) / max(1, len(ndcgs)))
                ranking_metrics["source"] = "self_calc(pred+group)"
            except LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS:
                pass
        future_return_diagnostics: dict[str, Any] = {}
        try:
            scores = np.asarray(model.predict(X_val), dtype=float)
            future_return_diagnostics["val"] = _compute_ranker_future_return_diagnostics(
                scores=scores,
                group_sizes=list(g_val),
                future_return_parts=(
                    future_return_parts.get("val") if isinstance(future_return_parts.get("val"), dict) else {}
                ),
                group_as_of_dates=list((group_as_of_dates or {}).get("val") or []),
                runtime_dir=runtime_dir,
            )
        except LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS:
            future_return_diagnostics = {}

        quality_payload: dict[str, Any] = {
            "feature_cols": list(effective_feature_cols),
            "parts_X": effective_parts_X,
            "group_sizes": group_sizes,
            "group_as_of_dates": group_as_of_dates,
            "future_return_parts": future_return_parts,
            "future_max_drawdown_parts": (
                shared_parts.get("future_max_drawdown_parts")
                if isinstance(shared_parts.get("future_max_drawdown_parts"), dict)
                else {}
            ),
            "score_parts": {},
        }
        try:
            val_scores = np.asarray(model.predict(X_val), dtype=float)
            quality_payload["score_parts"]["val"] = [
                np.asarray(x, dtype=float)
                for x in _split_scores_by_group_sizes(scores=val_scores, group_sizes=list(g_val))
            ]
        except LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS:
            quality_payload["score_parts"]["val"] = []
        try:
            if group_sizes["test"] and effective_parts_X["test"]:
                X_test = np.vstack(effective_parts_X["test"]).astype(float, copy=False)
                test_scores = np.asarray(model.predict(X_test), dtype=float)
                quality_payload["score_parts"]["test"] = [
                    np.asarray(x, dtype=float)
                    for x in _split_scores_by_group_sizes(scores=test_scores, group_sizes=list(group_sizes["test"]))
                ]
        except LGBM_RUNTIME_MODEL_DIAGNOSTIC_EXCEPTIONS:
            quality_payload["score_parts"]["test"] = []

        model_path = out_dir / f"{tt}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "model": model,
                    "trader_type": tt,
                    "feature_cols": list(effective_feature_cols),
                    "design_version": design_version,
                    "feature_set_version": feature_set_version,
                    "label_family_version": label_family_version,
                    "training_profile_id": str(resolved_training_profile_id),
                    "training_profile_source": str(training_profile_source),
                    "training_parameter_snapshot": dict(training_parameter_snapshot),
                    "industry_code_map": (ds_stats or {}).get("industry_code_map", {}),
                    "trained_at": datetime.now().isoformat(),
                    "label_version": label_version,
                    "label_family": label_family,
                    "risk_adjusted_label": bool(risk_adjusted_label),
                    "risk_adjusted_epsilon": float(label_epsilon),
                    "tail_risk_threshold": float(tail_risk_threshold),
                    "entry_delay_days": entry_delay_days,
                    "horizon_days": horizon_days,
                    "commission": commission,
                    "slippage": slippage,
                    "cost_model_source": cost_source,
                    "target_encoding": target_encoding,
                    "group_key": "as_of_date",
                    "dataset_source": "ssot_stock_daily_daily_snapshots",
                    "train_group_count": int(len(g_train)),
                    "val_group_count": int(len(g_val)),
                    "test_group_count": int(len(group_sizes["test"])),
                    "ranking_metrics": dict(ranking_metrics),
                    "future_return_diagnostics": dict(future_return_diagnostics),
                    "data_quality": dict(data_quality) if isinstance(data_quality, dict) else {},
                    "dataset_weight_summary": dict(dataset_weight_summary),
                },
                f,
            )

        return (
            {
                "trader_type": tt,
                "success": True,
                "error": "",
                "model_path": str(model_path.as_posix()),
                "label_version": label_version,
                "label_family": label_family,
                "risk_adjusted_label": bool(risk_adjusted_label),
                "risk_adjusted_epsilon": float(label_epsilon),
                "industry_neutral_label": bool(label_spec.get("industry_neutral_label", industry_neutral_label)),
                "tail_risk_threshold": float(tail_risk_threshold),
                "entry_delay_days": entry_delay_days,
                "horizon_days": horizon_days,
                "commission": commission,
                "slippage": slippage,
                "cost_model_source": cost_source,
                "target_encoding": target_encoding,
                "group_key": "as_of_date",
                "design_version": design_version,
                "feature_set_version": feature_set_version,
                "feature_contract_source": str(feature_contract_source),
                "label_family_version": label_family_version,
                "training_profile_id": str(resolved_training_profile_id),
                "training_profile_source": str(training_profile_source),
                "train_window_months": int(train_window_months),
                "val_window_months": int(val_window_months),
                "test_window_months": int(test_window_months),
                "sample_time_decay_enabled": bool(sample_time_decay_enabled),
                "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
                "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
                "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
                "market_state_weight_enabled": bool(market_state_weight_enabled),
                "market_state_weight_profile": str(market_state_weight_profile or ""),
                "train_group_count": int(len(g_train)),
                "val_group_count": int(len(g_val)),
                "test_group_count": int(len(group_sizes["test"])),
                "dataset_source": "ssot_stock_daily_daily_snapshots",
                "ranking_metrics": dict(ranking_metrics),
                "future_return_diagnostics": dict(future_return_diagnostics),
                "data_quality": dict(data_quality) if isinstance(data_quality, dict) else {},
                "dataset_weight_summary": dict(dataset_weight_summary),
                "effective_feature_cols": list(effective_feature_cols),
            },
            ds_stats if isinstance(ds_stats, dict) else None,
            quality_payload,
        )

    models: list[dict[str, Any]] = []
    ds_by_trader: dict[str, Any] = {}
    quality_inputs_by_trader: dict[str, dict[str, Any]] = {}
    for idx, tt in enumerate(list(trader_types), start=1):
        if str(tt) in set(paired_control_frozen_traders):
            models.append(dict(baseline_models_by_trader.get(str(tt)) or {}))
            if isinstance(baseline_ds_by_trader.get(str(tt)), dict):
                ds_by_trader[str(tt)] = dict(baseline_ds_by_trader.get(str(tt)) or {})
            continue
        m, ds_stats, quality_inputs = _train_one(trader_type=str(tt), trader_index=int(idx))
        models.append(dict(m))
        if isinstance(ds_stats, dict):
            ds_by_trader[str(tt)] = ds_stats
        if isinstance(quality_inputs, dict) and quality_inputs:
            quality_inputs_by_trader[str(tt)] = dict(quality_inputs)
    label_distribution_by_trader = _extract_label_distribution_by_trader(ds_by_trader)
    market_state_slice_diagnostics_by_trader = _extract_market_state_slice_diagnostics_by_trader(models)
    data_quality_alerts: list[dict[str, Any]] = []
    for model_entry in models:
        if not isinstance(model_entry, dict):
            continue
        data_quality = model_entry.get("data_quality")
        if not isinstance(data_quality, dict):
            continue
        soft_dropped_features = [
            str(item)
            for item in list(data_quality.get("soft_dropped_features") or [])
            if str(item).strip()
        ]
        if not soft_dropped_features:
            continue
        data_quality_alerts.append(
            {
                "alert_code": "repair_soft_drop_applied",
                "severity": "warning",
                "trader_type": str(model_entry.get("trader_type") or ""),
                "reason": str(data_quality.get("soft_drop_reason") or "new_features_insufficient_coverage"),
                "soft_dropped_features": list(soft_dropped_features),
                "action_required": "review_missing_feature_coverage_before_adopt_or_rerun",
            }
        )

    quality_artifact_paths: dict[str, str] = {}
    quality_summary_by_trader: dict[str, Any] = {}
    quality_generation_error = ""
    frozen_quality_snapshot_path = ""
    quality_last_path = ""
    if quality_inputs_by_trader or baseline_quality_by_trader:
        try:
            quality_snapshot = build_stock_selection_quality_snapshot_from_ranker_parts(
                quality_run_id=str(job_id),
                as_of_date=str(as_of_date),
                trader_payloads=quality_inputs_by_trader,
                design_version="stock_selection_quality_service_v1",
                feature_set_version=str(feature_set_version),
                label_family_version=str(label_family_version),
                training_profile_id=str(resolved_training_profile_id),
                execution_mode="training_runtime",
                source="ssot_cross_section_ranker_groups",
                include_splits=("val",),
                metadata={
                    "quality_window_sample_splits": ["val"],
                    "source_manifest_family": "stock_selection_lgbm_ranker",
                    "quality_run_scope": "lgbm_validation_snapshot",
                },
                topk=10,
            ) if quality_inputs_by_trader else {}
            if baseline_quality_by_trader:
                quality_snapshot = _merge_quality_snapshot_by_trader(
                    baseline_quality_payload=baseline_quality_payload,
                    fresh_quality_snapshot=quality_snapshot,
                    trader_types=list(trader_types),
                    job_id=str(job_id),
                    as_of_date=str(as_of_date),
                    feature_set_version=str(feature_set_version),
                    label_family_version=str(label_family_version),
                    training_profile_id=str(resolved_training_profile_id),
                )
            quality_artifact_paths = persist_stock_selection_quality_snapshot(
                runtime_dir=Path(runtime_dir),
                snapshot=quality_snapshot,
            )
            frozen_quality_snapshot_path = str(
                quality_artifact_paths.get("history_path") or quality_artifact_paths.get("last_path") or ""
            )
            quality_last_path = str(quality_artifact_paths.get("last_path") or "")
            generate_stock_selection_quality_weekly_rollup(runtime_dir=Path(runtime_dir), write=True)
            generate_stock_selection_quality_regime_slice(runtime_dir=Path(runtime_dir), write=True)
            generate_stock_selection_factor_governance(runtime_dir=Path(runtime_dir), write=True)
            quality_summary_by_trader = {
                str(trader_key): build_trader_quality_manifest_summary(
                    quality_snapshot,
                    trader_type=str(trader_key),
                    source_path=str(frozen_quality_snapshot_path),
                )
                for trader_key in trader_types
            }
        except LGBM_RUNTIME_QUALITY_GATE_EXCEPTIONS as exc:
            quality_generation_error = str(exc)
            quality_summary_by_trader = {
                str(trader_key): {"status": "error", "trader_type": str(trader_key), "error": str(exc)}
                for trader_key in trader_types
            }

    for model_entry in models:
        if not isinstance(model_entry, dict):
            continue
        trader_key = str(model_entry.get("trader_type") or "")
        if trader_key and trader_key in quality_summary_by_trader:
            model_entry["stock_selection_quality_summary"] = dict(quality_summary_by_trader.get(trader_key) or {})
        if quality_artifact_paths:
            model_entry["stock_selection_quality_snapshot_path"] = str(quality_last_path or "")
            model_entry["stock_selection_quality_frozen_snapshot_path"] = str(frozen_quality_snapshot_path or "")

    manifest_feature_col_set = {
        str(col)
        for scope in list((feature_scope_tracking.get("feature_scope_details_by_trader") or {}).values())
        if isinstance(scope, dict)
        for col in list(scope.get("feature_cols") or [])
    }
    manifest_feature_cols = [str(col) for col in list(feature_cols) if str(col) in manifest_feature_col_set]
    success_feature_cols = [
        list(model_entry.get("effective_feature_cols") or [])
        for model_entry in models
        if isinstance(model_entry, dict) and bool(model_entry.get("success")) and list(model_entry.get("effective_feature_cols") or [])
    ]
    if success_feature_cols:
        first_cols = list(success_feature_cols[0])
        if all(list(cols) == first_cols for cols in success_feature_cols[1:]):
            manifest_feature_cols = list(first_cols)
    manifest_industry_neutral_flags = [
        bool(m.get("industry_neutral_label"))
        for m in models
        if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
    ]
    manifest_industry_neutral_label = bool(industry_neutral_label)
    if manifest_industry_neutral_flags and len(set(manifest_industry_neutral_flags)) == 1:
        manifest_industry_neutral_label = bool(manifest_industry_neutral_flags[0])

    resolved_selector_version_id = f"lgbm_ranker__{as_of_date}__{job_id}"
    style_fit_shadow_trained_at = datetime.now().isoformat()
    style_fit_source_mode = "supervised"
    style_fit_shadow_version_id = f"{style_fit_source_mode}_shadow::{resolved_selector_version_id}"
    manifest_dir = Path(runtime_dir) / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{as_of_date}_lgbm_ranker_manifest__{job_id}.json"
    manifest_path.write_text(
        json.dumps(
            {
                "timestamp": datetime.now().isoformat(),
                "as_of_date": as_of_date,
                "job_id": job_id,
                "version_id": str(resolved_selector_version_id),
                "design_version": design_version,
                "feature_set_version": feature_set_version,
                "label_family_version": label_family_version,
                "training_profile_id": str(resolved_training_profile_id),
                "training_profile_source": str(training_profile_source),
                "style_fit_source_mode": str(style_fit_source_mode),
                "style_fit_shadow_version_id": str(style_fit_shadow_version_id),
                "style_fit_shadow_label_version": str(STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION),
                "style_fit_shadow_artifact_path": str(_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH),
                "style_fit_shadow_trained_at": str(style_fit_shadow_trained_at),
                "style_fit_shadow_status": str(_STYLE_FIT_SHADOW_PENDING_STATUS),
                "training_parameter_snapshot": dict(training_parameter_snapshot),
                "feature_scope_by_trader": dict(feature_scope_tracking.get("feature_scope_by_trader") or {}),
                "feature_scope_signature_by_trader": dict(feature_scope_tracking.get("feature_scope_signature_by_trader") or {}),
                "feature_scope_details_by_trader": dict(feature_scope_tracking.get("feature_scope_details_by_trader") or {}),
                "scope_evidence_run_ids": list(feature_scope_tracking.get("scope_evidence_run_ids") or []),
                "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
                "paired_control_run_id": str(feature_scope_tracking.get("paired_control_run_id") or ""),
                "paired_control_role": str(feature_scope_tracking.get("paired_control_role") or ""),
                "feature_cols": list(manifest_feature_cols),
                "risk_adjusted_label": bool(risk_adjusted_label),
                "risk_adjusted_epsilon": float(risk_adjusted_epsilon),
                "industry_neutral_label": bool(manifest_industry_neutral_label),
                "industry_neutral_label_by_trader": {
                    str(m.get("trader_type") or ""): bool(m.get("industry_neutral_label"))
                    for m in models
                    if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
                },
                "train_window_months": int(train_window_months),
                "val_window_months": int(val_window_months),
                "test_window_months": int(test_window_months),
                "sample_time_decay_enabled": bool(sample_time_decay_enabled),
                "sample_time_decay_half_life_days": int(sample_time_decay_half_life_days),
                "sample_time_decay_weight_min": float(sample_time_decay_weight_min),
                "sample_time_decay_weight_max": float(sample_time_decay_weight_max),
                "market_state_weight_enabled": bool(market_state_weight_enabled),
                "market_state_weight_profile": str(market_state_weight_profile or ""),
                "train_window_bounds": {
                    "train_month_start": int(window_cfg["train_month_start"]),
                    "train_month_end": int(window_cfg["train_month_end"]),
                    "val_month_start": int(window_cfg["val_month_start"]),
                    "val_month_end": int(window_cfg["val_month_end"]),
                    "test_month_start": int(window_cfg["test_month_start"]),
                    "test_month_end": int(window_cfg["test_month_end"]),
                    "start_yyyymmdd": str(window_cfg["start_yyyymmdd"]),
                    "end_yyyymmdd": str(window_cfg["end_yyyymmdd"]),
                },
                "stock_behavior_preflight": dict(stock_behavior_preflight),
                "label_family_by_trader": {
                    str(m.get("trader_type") or ""): str(m.get("label_family") or "")
                    for m in models
                    if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
                },
                "trader_types": list(trader_types),
                "training_env_ready": True,
                "training_env_status": "ready",
                "label_version_by_trader": {
                    str(m.get("trader_type") or ""): str(m.get("label_version") or "")
                    for m in models
                    if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
                },
                "horizon_days_by_trader": {
                    str(m.get("trader_type") or ""): int(m.get("horizon_days"))
                    for m in models
                    if isinstance(m, dict)
                    and str(m.get("trader_type") or "").strip()
                    and m.get("horizon_days") is not None
                },
                "models": models,
                "dataset_stats_by_trader": ds_by_trader,
                "label_distribution_by_trader": dict(label_distribution_by_trader),
                "future_return_diagnostics_by_trader": {
                    str(m.get("trader_type") or ""): dict(m.get("future_return_diagnostics") or {})
                    for m in models
                    if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
                },
                "market_state_slice_diagnostics_by_trader": dict(market_state_slice_diagnostics_by_trader),
                "data_quality_alerts": list(data_quality_alerts),
                "stock_selection_quality_snapshot_path": str(quality_last_path or ""),
                "stock_selection_quality_frozen_snapshot_path": str(frozen_quality_snapshot_path or ""),
                "stock_selection_quality_history_path": str(quality_artifact_paths.get("history_path") or ""),
                "shared_dataset_build_reuse": dict(shared_dataset_build_reuse),
                "metadata": {
                    "ic_ir_summary": dict(quality_summary_by_trader),
                    "stock_selection_quality_artifacts": dict(quality_artifact_paths),
                    "shared_dataset_build_reuse": dict(shared_dataset_build_reuse),
                    "stock_selection_quality_status": "ready"
                    if quality_artifact_paths
                    else ("error" if quality_generation_error else "missing"),
                    "stock_selection_quality_error": str(quality_generation_error or ""),
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    ok = [m for m in models if bool(m.get("success"))]
    err = [m for m in models if not bool(m.get("success"))]
    shared_build_integrity = _validate_shared_dataset_stats_integrity(
        stats_by_trader=dict(ds_by_trader or {}),
        trader_types=list(trader_types),
    )
    top_level_error = "" if (bool(ok) and not bool(err)) else ("partial_failure" if ok else "all_failed")
    if not ok:
        if isinstance(shared_build_integrity, dict):
            top_level_error = str(shared_build_integrity.get("error") or top_level_error)
        else:
            unique_errors = {
                str(item.get("error") or "").strip()
                for item in err
                if isinstance(item, dict) and str(item.get("error") or "").strip()
            }
            if len(unique_errors) == 1:
                only_error = next(iter(unique_errors))
                if only_error:
                    top_level_error = only_error
    # Facts-only: treat "any_success" as success to avoid incorrectly triggering fallback training.
    return {
        "success": bool(ok),
        "error": top_level_error,
        "version_id": str(resolved_selector_version_id),
        "models": models,
        "manifest_path": str(manifest_path.as_posix()),
        "design_version": design_version,
        "feature_set_version": feature_set_version,
        "feature_contract_source": str(feature_contract_source),
        "feature_cols": list(manifest_feature_cols),
        "label_family_version": label_family_version,
        "training_profile_id": str(resolved_training_profile_id),
        "training_profile_source": str(training_profile_source),
        "style_fit_source_mode": str(style_fit_source_mode),
        "style_fit_shadow_version_id": str(style_fit_shadow_version_id),
        "style_fit_shadow_label_version": str(STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION),
        "style_fit_shadow_artifact_path": str(_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH),
        "style_fit_shadow_trained_at": str(style_fit_shadow_trained_at),
        "style_fit_shadow_status": str(_STYLE_FIT_SHADOW_PENDING_STATUS),
        "training_parameter_snapshot": dict(training_parameter_snapshot),
        "label_spec_overrides_by_trader": dict(normalized_label_spec_overrides_by_trader),
        "feature_scope_by_trader": dict(feature_scope_tracking.get("feature_scope_by_trader") or {}),
        "feature_scope_signature_by_trader": dict(feature_scope_tracking.get("feature_scope_signature_by_trader") or {}),
        "feature_scope_details_by_trader": dict(feature_scope_tracking.get("feature_scope_details_by_trader") or {}),
        "industry_neutral_label_by_trader": {
            str(m.get("trader_type") or ""): bool(m.get("industry_neutral_label"))
            for m in models
            if isinstance(m, dict) and str(m.get("trader_type") or "").strip()
        },
        "scope_evidence_run_ids": list(feature_scope_tracking.get("scope_evidence_run_ids") or []),
        "scope_decision_note": str(feature_scope_tracking.get("scope_decision_note") or ""),
        "paired_control_run_id": str(feature_scope_tracking.get("paired_control_run_id") or ""),
        "paired_control_role": str(feature_scope_tracking.get("paired_control_role") or ""),
        "dataset_stats_by_trader": ds_by_trader,
        "label_distribution_by_trader": dict(label_distribution_by_trader),
        "stock_behavior_preflight": dict(stock_behavior_preflight),
        "shared_dataset_build_reuse": dict(shared_dataset_build_reuse),
        "stock_selection_quality_summary_by_trader": dict(quality_summary_by_trader),
        "market_state_slice_diagnostics_by_trader": dict(market_state_slice_diagnostics_by_trader),
        "data_quality_alerts": list(data_quality_alerts),
        "stock_selection_quality_snapshot_path": str(quality_last_path or ""),
        "stock_selection_quality_frozen_snapshot_path": str(frozen_quality_snapshot_path or ""),
        "stock_selection_quality_history_path": str(quality_artifact_paths.get("history_path") or ""),
    }


def _new_lgbm_job_id() -> str:
    return datetime.now().strftime("lgbm_train_%Y%m%d_%H%M%S")


def _iter_selection_snapshot_paths(runtime_dir: Path) -> list[Path]:
    # runtime_data/stock_selection_history + cache/runtime_data/stock_selection_history
    runtime_history = runtime_dir / "stock_selection_history"
    cache_history = runtime_dir.parent / "cache" / "runtime_data" / "stock_selection_history"

    paths: list[Path] = []
    for base in (runtime_history, cache_history):
        if base.exists() and base.is_dir():
            paths.extend(sorted(base.glob("*_stock_selection_by_trader.json")))

    # 去重（同名双写）
    seen: set[str] = set()
    uniq: list[Path] = []
    for p in paths:
        key = p.name
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return uniq


def _load_selection_samples(*, runtime_dir: Path, window_days: int) -> tuple[list[_SelectionSample], dict[str, Any]]:
    """从历史快照中构造训练样本列表（仅使用真实落盘的选股结果）。"""
    cutoff = date.today() - timedelta(days=int(window_days))

    samples: list[_SelectionSample] = []
    by_trader_counts: dict[str, int] = {}
    symbols: set[str] = set()

    for path in _iter_selection_snapshot_paths(runtime_dir):
        # 文件名以 YYYY-MM-DD_ 开头
        as_of = path.name.split("_", 1)[0]
        try:
            as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        except ValueError:
            continue
        if as_of_dt < cutoff:
            continue

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except LGBM_RUNTIME_JSON_READ_EXCEPTIONS:
            continue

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
    }
    return samples, stats


def _normalise_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    work = df.copy()
    if "symbol" in work.columns:
        # 上游可能返回多标的，尽力保持单标的数据由调用方过滤；此处不强制过滤
        work["symbol"] = work["symbol"].astype(str)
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
        work.index = pd.to_datetime(work.index, errors="coerce").normalize()
        work = work[~work.index.isna()]
    except (TypeError, ValueError):
        return pd.DataFrame()

    for col in ("close", "volume"):
        if col in work.columns:
            work[col] = pd.to_numeric(work[col], errors="coerce")

    work = work.dropna(subset=["close"])
    work = work.sort_index()
    return work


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
) -> dict[str, Any]:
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

    trained: list[dict[str, Any]] = []
    total_samples = 0

    for trader_type, items in sorted(by_trader.items()):
        rows: list[dict[str, Any]] = []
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
            row = dict(feats)
            row["as_of_date"] = it.as_of_date
            row["symbol"] = it.symbol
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
    n = int(len(vals))
    if n <= 0:
        return []
    if n == 1:
        return [0]
    # Stable tie-breaking: rank by (value, original_index).
    order = sorted(range(n), key=lambda i: (float(vals[i]), int(i)))
    out = [0] * n
    denom = float(max(1, n - 1))
    for rank_pos, idx in enumerate(order):
        q = float(rank_pos) / denom  # 0..1
        out[idx] = int(min(4, max(0, int(q * 4.0 + 1e-9))))
    return out


def _train_lgbm_ranker_models_from_selection_history(
    *,
    runtime_dir: Path,
    model_dir: Path,
    as_of_date: str,
    job_id: str,
    window_days: int,
) -> dict[str, Any]:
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

    rows: list[dict[str, Any]] = []
    y_list: list[int] = []
    group_sizes: list[int] = []
    drop_reasons: dict[str, int] = {}

    for as_of, syms in groups:
        n0 = 0
        tmp_rows: list[dict[str, Any]] = []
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

            row = dict(feats)
            row["as_of_date"] = as_of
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

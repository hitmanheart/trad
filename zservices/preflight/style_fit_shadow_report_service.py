"""
文件路径：zservices/preflight/style_fit_shadow_report_service.py
文件名：style_fit_shadow_report_service.py
文件职责：
- 只读复用监督式 `style_fit shadow` 模型，为正式选股快照生成风格贴合影子读板；
- 生成一份给人和 AI 使用的 `style_fit` 影子读板报告；
- 本服务自身只写 `runtime_data/tmp/style_fit_shadow_report_last.json`，不直接改变训练标签或真钱行为；正式排序若消费本服务同源监督式模型，必须在 ranker 层显式留痕。
"""

from __future__ import annotations

import json
import math
import pickle
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol, TypedDict, cast

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
)
from share.utils.structure_intent_runtime_resolver import load_structure_intent_live_latest
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.trading.stock_selector_config_registry import StockSelectorConfigRegistry
from zservices.trading.trader_universe_policy import _role_contract_fields_for_trader
from zservices.training.style_fit_shadow_training_service import _build_style_fit_feature_row

SCHEMA_VERSION = "style_fit_shadow_score_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
DEFAULT_SCAN_LIMIT = 8
DEFAULT_STYLE_FIT_SOURCE_MODE = "supervised"
DEFAULT_STYLE_FIT_SHADOW_LABEL_VERSION = STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION
DEFAULT_STYLE_FIT_SHADOW_ARTIFACT_PATH = "runtime_data/tmp/style_fit_shadow_report_last.json"
DEFAULT_STYLE_FIT_SHADOW_STATUS = "supervised_shadow_pending_refresh"
DEFAULT_PRODUCER_TASK_TYPE = "style_fit_shadow_report_refresh"
OUT_LAST_RELATIVE_PATH = Path("tmp") / "style_fit_shadow_report_last.json"
OUT_HISTORY_DIR_RELATIVE_PATH = Path("tmp") / "style_fit_shadow_report_history"


class StructureIntentCandidateRow(TypedDict, total=False):
    structure_intent_label: str
    structure_intent_risk_flags: list[object]
    structure_intent_context_tags: list[object]
    structure_intent_label_confidence: object
    structure_intent_score_confidence: object
    structure_intent_pullback_quality: object
    structure_intent_startup_strength: object
    structure_intent_distribution_risk_score: object
    structure_intent_breakdown_risk_score: object
    structure_intent_rule_support_count: object
    structure_intent_rule_conflict_count: object
    structure_intent_source_trade_date: str
    structure_intent_research_only: bool
    structure_intent_formal_use_allowed: bool


class PredictPipeline(Protocol):
    def predict(self, values: object) -> Sequence[object]: ...


class RegistryMetadata(TypedDict, total=False):
    version_id: str
    updated_at: str
    style_fit_source_mode: str
    style_fit_shadow_version_id: str
    style_fit_shadow_design_version: str
    style_fit_shadow_label_version: str
    style_fit_shadow_artifact_path: str
    style_fit_shadow_status: str
    style_fit_shadow_trained_at: str
    style_fit_shadow_refreshed_at: str
    source_manifest_path: str
    feature_scope_by_trader: dict[str, object]
    feature_scope_signature_by_trader: dict[str, object]
    effective_feature_cols_by_trader: dict[str, object]


class QualityMetadata(TypedDict):
    as_of_date: str
    generated_at: str
    status: str


class StyleFitScoreCalibration(TypedDict, total=False):
    score: float
    raw_percentile: float
    calibration_mode: str


class SupervisedShadowModelPayload(TypedDict):
    pipeline: object
    feature_cols: list[str]
    model_path: str
    label_version: str
    score_calibration: dict[str, object]


class SupervisedShadowModels(TypedDict, total=False):
    status: str
    manifest_path: str
    models: dict[str, SupervisedShadowModelPayload]
    errors: dict[str, str]


class StyleFitPrediction(TypedDict, total=False):
    score: float
    raw_score: float
    raw_percentile: object
    score_calibration_mode: str
    score_source: str
    model_path: str
    label_version: str
    symbol: str


class StyleFitShadowRefreshSummary(TypedDict, total=False):
    status: str
    formal_use_allowed: bool
    trigger_reason: str
    as_of_date: str
    generated_at: str
    style_fit_source_mode: str
    style_fit_shadow_version_id: str
    style_fit_shadow_status: str
    style_fit_shadow_refreshed_at: str
    stock_selector_version_id: str
    selector_version_id: str
    source_manifest_path: str
    producer_task_type: str
    producer_trace_id: str
    headline: str
    available_trader_count: int
    fit_trader_count: int
    mismatch_trader_count: int
    latest_snapshot_path: str


class CandidateSourceRefs(TypedDict):
    stock_selection_snapshot: str
    stock_selection_snapshot_pointer: str
    feature_scope_by_trader_ref: str
    feature_scope_signature_by_trader_ref: str
    stock_selector_registry: str
    stock_selection_quality_ref: str
    role_contract_helper: str


def _as_dict(value: object) -> dict[str, object]:
    return dict(cast(dict[str, object], value)) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _as_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, int | float | str):
        return default
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _as_optional_float(value: object) -> float | None:
    if not isinstance(value, int | float | str):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _is_valid_style_fit_shadow_status(status: str | None) -> bool:
    text = str(status or "").strip()
    return bool(text) and (
        text.startswith("supervised_shadow")
        or text == "stale_previous_version_kept"
        or text == "supervised_shadow_train_failed_keep_current"
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, object] | None:
    try:
        if not path.exists():
            return None
        obj: object = json.loads(path.read_text(encoding="utf-8"))
        return _as_dict(obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _load_structure_intent_candidate_map(input_root: Path) -> dict[str, StructureIntentCandidateRow]:
    live_latest = load_structure_intent_live_latest(input_root=input_root)
    live_latest_payload = _as_dict(live_latest)
    symbol_readout_map = _as_dict(live_latest_payload.get("symbol_readout_map"))
    latest_trade_date = str(live_latest_payload.get("trade_date") or "")
    rows = [dict(row, symbol=symbol) for symbol, row in symbol_readout_map.items() if isinstance(row, dict)]
    out: dict[str, StructureIntentCandidateRow] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        structure_scores = _as_dict(row.get("structure_scores"))
        out[symbol] = {
            "structure_intent_label": str(row.get("structure_label") or ""),
            "structure_intent_risk_flags": _as_list(row.get("risk_flags")),
            "structure_intent_context_tags": _as_list(row.get("context_tags")),
            "structure_intent_label_confidence": row.get("label_confidence"),
            "structure_intent_score_confidence": row.get("score_confidence"),
            "structure_intent_pullback_quality": structure_scores.get("pullback_quality"),
            "structure_intent_startup_strength": structure_scores.get("startup_strength"),
            "structure_intent_distribution_risk_score": structure_scores.get("distribution_risk_score"),
            "structure_intent_breakdown_risk_score": structure_scores.get("breakdown_risk_score"),
            "structure_intent_rule_support_count": row.get("rule_support_count"),
            "structure_intent_rule_conflict_count": row.get("rule_conflict_count"),
            "structure_intent_source_trade_date": str(row.get("trade_date") or latest_trade_date),
            "structure_intent_research_only": True,
            "structure_intent_formal_use_allowed": False,
        }
    return out


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _bucket_from_score(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score >= 0.67:
        return "fit"
    if score >= 0.45:
        return "neutral"
    return "mismatch"


def _structure_candidate_readout(
    *,
    style_fit_bucket: str,
    structure_intent_row: Mapping[str, object],
) -> tuple[str, list[str]]:
    if not structure_intent_row:
        return "insufficient_structure_evidence", ["structure_candidate_readout_insufficient_structure_evidence"]
    pullback_quality = _as_float(structure_intent_row.get("structure_intent_pullback_quality"), float("nan"))
    distribution_risk = _as_float(structure_intent_row.get("structure_intent_distribution_risk_score"), float("nan"))
    style_fit_is_good = str(style_fit_bucket or "") == "fit"
    pullback_high = math.isfinite(pullback_quality) and pullback_quality >= 0.60
    distribution_high = math.isfinite(distribution_risk) and distribution_risk >= 0.60
    if style_fit_is_good and pullback_high and not distribution_high:
        return "pullback_confirmed", ["structure_candidate_readout_pullback_confirmed"]
    if style_fit_is_good and distribution_high:
        return "distribution_risk_warning", ["structure_candidate_readout_distribution_risk_warning"]
    if pullback_high or distribution_high:
        return "mixed_structure", ["structure_candidate_readout_mixed_structure"]
    return "insufficient_structure_evidence", ["structure_candidate_readout_insufficient_structure_evidence"]


def _display_runtime_path(path: Path, *, input_root: Path) -> str:
    try:
        relative = path.relative_to(input_root)
        return (Path("runtime_data") / relative).as_posix()
    except ValueError:
        return path.as_posix()


def _collect_snapshot_paths(snapshot_root: Path, *, limit: int) -> list[Path]:
    paths = [
        p
        for p in sorted(snapshot_root.glob("*_stock_selection_by_trader.json"), reverse=True)
        if p.is_file() and "__partial_" not in p.name
    ]
    return paths[: int(max(1, limit))]


def _load_registry_metadata(input_root: Path) -> RegistryMetadata:
    registry = StockSelectorConfigRegistry(base_dir=str(input_root))
    registry.ensure_bootstrap_defaults(env_tag="global")
    current = registry.get_current("global") or {}
    metadata = _as_dict(current.get("metadata"))
    out = dict(metadata)
    version_id = str(current.get("version_id") or "")
    updated_at = str(current.get("updated_at") or "")
    source_mode = str(out.get("style_fit_source_mode") or DEFAULT_STYLE_FIT_SOURCE_MODE).strip().lower() or DEFAULT_STYLE_FIT_SOURCE_MODE
    if source_mode != "supervised":
        source_mode = DEFAULT_STYLE_FIT_SOURCE_MODE
    version_id_raw = str(out.get("style_fit_shadow_version_id") or "").strip()
    if version_id_raw and not version_id_raw.startswith("supervised_shadow::"):
        version_id_raw = ""
    label_version = str(out.get("style_fit_shadow_label_version") or DEFAULT_STYLE_FIT_SHADOW_LABEL_VERSION).strip()
    if label_version != DEFAULT_STYLE_FIT_SHADOW_LABEL_VERSION:
        label_version = DEFAULT_STYLE_FIT_SHADOW_LABEL_VERSION
    status = str(out.get("style_fit_shadow_status") or DEFAULT_STYLE_FIT_SHADOW_STATUS).strip()
    if not _is_valid_style_fit_shadow_status(status):
        status = DEFAULT_STYLE_FIT_SHADOW_STATUS
    out["version_id"] = version_id
    out["updated_at"] = updated_at
    out["style_fit_source_mode"] = str(source_mode)
    out["style_fit_shadow_version_id"] = str(
        version_id_raw or f"{source_mode}_shadow::{version_id or 'unknown_selector'}"
    )
    out["style_fit_shadow_label_version"] = str(label_version)
    out["style_fit_shadow_artifact_path"] = str(
        out.get("style_fit_shadow_artifact_path") or DEFAULT_STYLE_FIT_SHADOW_ARTIFACT_PATH
    )
    out["style_fit_shadow_status"] = str(status)
    out["style_fit_shadow_trained_at"] = str(
        out.get("style_fit_shadow_trained_at")
        or out.get("manifest_timestamp")
        or updated_at
        or ""
    )
    out["style_fit_shadow_refreshed_at"] = str(
        out.get("style_fit_shadow_refreshed_at")
        or out.get("style_fit_shadow_trained_at")
        or updated_at
        or ""
    )
    out["source_manifest_path"] = str(out.get("manifest_path") or "")
    return cast(RegistryMetadata, out)


def _load_quality_metadata(input_root: Path) -> QualityMetadata:
    payload = _try_read_json(input_root / "stock_selection_quality_last.json") or {}
    return {
        "as_of_date": str(payload.get("as_of_date") or payload.get("window_end") or ""),
        "generated_at": str(payload.get("generated_at") or ""),
        "status": str(payload.get("status") or ""),
    }


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return float(sum(values) / len(values))


def _resolve_repo_path(*, input_root: Path, raw_path: str | Path | None) -> Path | None:
    text = str(raw_path or "").strip()
    if not text:
        return None
    path = Path(text)
    if path.is_absolute():
        return path
    candidates = [input_root / path, input_root.parent / path, path]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _declares_current_style_fit_design(*values: object) -> bool:
    design_version = STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION
    version_token = f"supervised_shadow::{design_version}::"
    return any(
        str(value or "").strip() == design_version
        or version_token in str(value or "").strip()
        for value in values
    )


def _validate_current_style_fit_artifact_metadata(
    *,
    registry_meta: Mapping[str, object],
    manifest: Mapping[str, object],
) -> str | None:
    design_version = STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION
    registry_design_version = str(registry_meta.get("style_fit_shadow_design_version") or "").strip()
    manifest_design_version = str(manifest.get("design_version") or "").strip()
    manifest_shadow_design_version = str(manifest.get("style_fit_shadow_design_version") or "").strip()
    if registry_design_version != design_version:
        return "registry_style_fit_shadow_design_version_mismatch"
    if manifest_design_version != design_version:
        return "manifest_design_version_mismatch"
    if manifest_shadow_design_version != design_version:
        return "manifest_style_fit_shadow_design_version_mismatch"

    registry_version_id = str(registry_meta.get("style_fit_shadow_version_id") or "").strip()
    manifest_version_id = str(manifest.get("style_fit_shadow_version_id") or "").strip()
    if not registry_version_id.startswith(f"supervised_shadow::{design_version}::"):
        return "registry_style_fit_shadow_version_id_invalid"
    if manifest_version_id != registry_version_id:
        return "manifest_registry_style_fit_shadow_version_id_mismatch"

    registry_label_version = str(registry_meta.get("style_fit_shadow_label_version") or "").strip()
    manifest_label_version = str(manifest.get("label_version") or "").strip()
    if registry_label_version != STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION:
        return "registry_style_fit_shadow_label_version_mismatch"
    if manifest_label_version != registry_label_version:
        return "manifest_registry_style_fit_shadow_label_version_mismatch"
    if not str(manifest.get("selector_version_id") or "").strip():
        return "manifest_selector_version_id_missing"
    return None


def _normalise_supervised_prediction_with_calibration(
    raw_score: float | None,
    *,
    score_calibration: Mapping[str, object] | None = None,
) -> StyleFitScoreCalibration | None:
    if raw_score is None or not np.isfinite(float(raw_score)):
        return None
    raw_value = float(raw_score)
    calibration = _as_dict(score_calibration)
    quantiles = []
    raw_scores = []
    try:
        quantiles = [
            value
            for item in _as_list(calibration.get("quantiles"))
            if (value := _as_optional_float(item)) is not None
        ]
        raw_scores = [
            value
            for item in _as_list(calibration.get("raw_scores"))
            if (value := _as_optional_float(item)) is not None
        ]
    except (TypeError, ValueError, OverflowError):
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
                    np.interp(raw_value, raw_knots, quantile_knots, left=quantile_knots[0], right=quantile_knots[-1]),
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


def _load_supervised_shadow_models(*, input_root: Path, registry_meta: Mapping[str, object]) -> SupervisedShadowModels:
    if str(registry_meta.get("style_fit_source_mode") or "").strip() != "supervised":
        return {
            "status": "not_supervised_source",
            "models": {},
        }
    manifest_path = _resolve_repo_path(
        input_root=input_root,
        raw_path=str(registry_meta.get("style_fit_shadow_artifact_path") or ""),
    )
    manifest = _try_read_json(manifest_path) if manifest_path is not None else None
    if not isinstance(manifest, dict):
        return {
            "status": "missing_supervised_shadow_manifest",
            "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
            "models": {},
        }
    current_design_declared = _declares_current_style_fit_design(
        registry_meta.get("style_fit_shadow_design_version"),
        registry_meta.get("style_fit_shadow_version_id"),
        manifest.get("design_version"),
        manifest.get("style_fit_shadow_design_version"),
        manifest.get("style_fit_shadow_version_id"),
    )
    if current_design_declared:
        contract_error = _validate_current_style_fit_artifact_metadata(
            registry_meta=registry_meta,
            manifest=manifest,
        )
        if contract_error is not None:
            return {
                "status": "supervised_shadow_v3_contract_mismatch",
                "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
                "models": {},
                "errors": {"__artifact__": contract_error},
            }
    models: dict[str, SupervisedShadowModelPayload] = {}
    errors: dict[str, str] = {}
    current_design_model_mismatch = False
    for item_index, item in enumerate(_as_list(manifest.get("models"))):
        if not isinstance(item, dict) or not bool(item.get("success")):
            continue
        trader_type = str(item.get("trader_type") or "").strip().lower()
        model_path = _resolve_repo_path(input_root=input_root, raw_path=str(item.get("model_path") or ""))
        if not trader_type or model_path is None:
            if current_design_declared:
                errors[f"__model_{item_index}__"] = "manifest_success_model_identity_missing"
                current_design_model_mismatch = True
            continue
        try:
            with model_path.open("rb") as f:
                payload = pickle.load(f)
        except (OSError, pickle.PickleError, EOFError, AttributeError, TypeError, ValueError) as exc:
            errors[trader_type] = f"model_load_failed:{exc}"
            if current_design_declared:
                current_design_model_mismatch = True
            continue
        if not isinstance(payload, dict):
            errors[trader_type] = "model_payload_not_dict"
            if current_design_declared:
                current_design_model_mismatch = True
            continue
        model_design_version = str(payload.get("design_version") or "").strip()
        payload_declares_current_design = _declares_current_style_fit_design(model_design_version)
        if current_design_declared or payload_declares_current_design:
            expected_selector_version_id = str(manifest.get("selector_version_id") or "").strip()
            expected_label_version = str(manifest.get("label_version") or "").strip()
            model_contract_error = ""
            if not current_design_declared:
                model_contract_error = "model_declares_v3_but_artifact_metadata_does_not"
            elif model_design_version != STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION:
                model_contract_error = "model_design_version_mismatch"
            elif str(payload.get("selector_version_id") or "").strip() != expected_selector_version_id:
                model_contract_error = "model_selector_version_id_mismatch"
            elif str(payload.get("label_version") or "").strip() != expected_label_version:
                model_contract_error = "model_label_version_mismatch"
            elif str(payload.get("trader_type") or "").strip().lower() != trader_type:
                model_contract_error = "model_trader_type_mismatch"
            elif str(item.get("label_version") or "").strip() != expected_label_version:
                model_contract_error = "manifest_model_label_version_mismatch"
            if model_contract_error:
                errors[trader_type] = model_contract_error
                current_design_model_mismatch = True
                continue
        pipeline = payload.get("pipeline")
        feature_cols = [str(col) for col in list(payload.get("feature_cols") or []) if str(col)]
        if pipeline is None or not feature_cols:
            errors[trader_type] = "missing_pipeline_or_feature_cols"
            if current_design_declared:
                current_design_model_mismatch = True
            continue
        models[trader_type] = {
            "pipeline": pipeline,
            "feature_cols": feature_cols,
            "model_path": model_path.as_posix(),
            "label_version": str(payload.get("label_version") or manifest.get("label_version") or ""),
            "score_calibration": dict(payload.get("score_calibration") or {}),
        }
    if current_design_model_mismatch:
        return {
            "status": "supervised_shadow_v3_contract_mismatch",
            "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
            "models": {},
            "errors": errors,
        }
    return {
        "status": "ok" if models else "no_supervised_shadow_models_loaded",
        "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
        "models": models,
        "errors": errors,
    }


def _predict_supervised_style_fit_score(
    *,
    shadow_models: Mapping[str, object],
    trader_type: str,
    symbol: str,
    as_of_date: str,
) -> StyleFitPrediction | None:
    models = _as_dict(shadow_models.get("models"))
    model_payload = _as_dict(models.get(str(trader_type).strip().lower()))
    pipeline_obj = model_payload.get("pipeline")
    feature_cols = [str(col) for col in _as_list(model_payload.get("feature_cols")) if str(col)]
    if pipeline_obj is None or not feature_cols:
        return None
    pipeline = cast(PredictPipeline, pipeline_obj)
    try:
        mgr = get_local_unified_data_manager()
        base_ts = datetime.strptime(str(as_of_date), "%Y-%m-%d").date()
        start = (base_ts - timedelta(days=110)).isoformat()
        end = (base_ts + timedelta(days=10)).isoformat()
    except ValueError:
        return None
    try:
        raw = mgr.get_stock_data(symbol=str(symbol), start_date=start, end_date=end)
        if raw is None:
            return None
        features = _build_style_fit_feature_row(ohlcv_df=raw, as_of_date=str(as_of_date))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    if not isinstance(features, dict):
        return None
    values: list[float] = []
    for col in feature_cols:
        values.append(_as_float(features.get(col), float("nan")))
    try:
        raw_score = _as_optional_float(pipeline.predict(np.asarray([values], dtype=float))[0])
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    if raw_score is None:
        return None
    score_payload = _normalise_supervised_prediction_with_calibration(
        raw_score,
        score_calibration=_as_dict(model_payload.get("score_calibration")),
    )
    if not isinstance(score_payload, dict):
        return None
    score = _as_optional_float(score_payload.get("score"))
    if score is None:
        return None
    return {
        "score": score,
        "raw_score": float(raw_score),
        "raw_percentile": score_payload.get("raw_percentile"),
        "score_calibration_mode": str(score_payload.get("calibration_mode") or ""),
        "score_source": "supervised_shadow_model",
        "model_path": str(model_payload.get("model_path") or ""),
        "label_version": str(model_payload.get("label_version") or ""),
    }


def load_current_supervised_style_fit_shadow_models(
    *,
    input_root: Path,
    registry_meta: Mapping[str, object],
) -> SupervisedShadowModels:
    return _load_supervised_shadow_models(input_root=input_root, registry_meta=dict(registry_meta or {}))


def predict_supervised_style_fit_score(
    *,
    shadow_models: Mapping[str, object],
    trader_type: str,
    symbol: str,
    as_of_date: str,
) -> StyleFitPrediction | None:
    return _predict_supervised_style_fit_score(
        shadow_models=shadow_models,
        trader_type=str(trader_type),
        symbol=str(symbol),
        as_of_date=str(as_of_date),
    )


def predict_supervised_style_fit_score_from_ohlcv(
    *,
    shadow_models: Mapping[str, object],
    trader_type: str,
    symbol: str,
    as_of_date: str,
    ohlcv_df: pd.DataFrame,
) -> StyleFitPrediction | None:
    models = _as_dict(shadow_models.get("models"))
    model_payload = _as_dict(models.get(str(trader_type).strip().lower()))
    pipeline_obj = model_payload.get("pipeline")
    feature_cols = [str(col) for col in _as_list(model_payload.get("feature_cols")) if str(col)]
    if pipeline_obj is None or not feature_cols:
        return None
    pipeline = cast(PredictPipeline, pipeline_obj)
    features = _build_style_fit_feature_row(ohlcv_df=ohlcv_df, as_of_date=str(as_of_date))
    if not isinstance(features, dict):
        return None
    values: list[float] = []
    for col in feature_cols:
        values.append(_as_float(features.get(col), float("nan")))
    try:
        raw_score = _as_optional_float(pipeline.predict(np.asarray([values], dtype=float))[0])
    except (AttributeError, IndexError, TypeError, ValueError, OverflowError):
        return None
    if raw_score is None:
        return None
    score_payload = _normalise_supervised_prediction_with_calibration(
        raw_score,
        score_calibration=_as_dict(model_payload.get("score_calibration")),
    )
    if not isinstance(score_payload, dict):
        return None
    score = _as_optional_float(score_payload.get("score"))
    if score is None:
        return None
    return {
        "score": score,
        "raw_score": float(raw_score),
        "raw_percentile": score_payload.get("raw_percentile"),
        "score_calibration_mode": str(score_payload.get("calibration_mode") or ""),
        "score_source": "supervised_shadow_model",
        "model_path": str(model_payload.get("model_path") or ""),
        "label_version": str(model_payload.get("label_version") or ""),
        "symbol": str(symbol),
    }


def build_style_fit_shadow_refresh_summary(raw: object) -> StyleFitShadowRefreshSummary:
    if not isinstance(raw, dict):
        return {
            "status": "missing_style_fit_shadow_report",
            "formal_use_allowed": False,
        }
    summary = _as_dict(raw.get("summary"))
    return {
        "status": str(raw.get("status") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "style_fit_source_mode": str(raw.get("style_fit_source_mode") or ""),
        "style_fit_shadow_version_id": str(raw.get("style_fit_shadow_version_id") or ""),
        "style_fit_shadow_status": str(raw.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_refreshed_at": str(raw.get("style_fit_shadow_refreshed_at") or ""),
        "stock_selector_version_id": str(raw.get("stock_selector_version_id") or ""),
        "source_manifest_path": str(raw.get("source_manifest_path") or ""),
        "producer_task_type": str(raw.get("producer_task_type") or ""),
        "producer_trace_id": str(raw.get("producer_trace_id") or ""),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": int(_as_float(summary.get("available_trader_count"), 0.0)),
        "fit_trader_count": int(_as_float(summary.get("fit_trader_count"), 0.0)),
        "mismatch_trader_count": int(_as_float(summary.get("mismatch_trader_count"), 0.0)),
        "latest_snapshot_path": str(summary.get("latest_snapshot_path") or ""),
    }


def _candidate_source_refs(
    *,
    snapshot_display_path: str,
    trader_type: str,
    registry_path: str,
    quality_path: str,
    feature_scope_ref: str,
    feature_scope_signature: str,
) -> CandidateSourceRefs:
    return {
        "stock_selection_snapshot": snapshot_display_path,
        "stock_selection_snapshot_pointer": f"{snapshot_display_path}::stock_selection_by_trader.{trader_type}.diagnostics.top_candidate_diagnostics",
        "feature_scope_by_trader_ref": str(feature_scope_ref),
        "feature_scope_signature_by_trader_ref": str(feature_scope_signature),
        "stock_selector_registry": registry_path,
        "stock_selection_quality_ref": quality_path,
        "role_contract_helper": "zservices/trading/trader_universe_policy.py",
    }


def _extract_trader_row(
    *,
    trader_type: str,
    trader_payload: Mapping[str, object],
    snapshot_display_path: str,
    registry_path: str,
    quality_path: str,
    feature_scope_ref: str,
    feature_scope_signature: str,
    effective_feature_cols: list[str],
    as_of_date: str,
    shadow_models: Mapping[str, object],
    structure_intent_by_symbol: Mapping[str, StructureIntentCandidateRow],
) -> dict[str, object]:
    role_contract_version, role_identity, _divergence_seed_fields = _role_contract_fields_for_trader(trader_type)
    diagnostics = _as_dict(trader_payload.get("diagnostics"))
    top_rows = _as_list(diagnostics.get("top_candidate_diagnostics"))
    selected_symbols = _as_list(trader_payload.get("selected_symbols"))
    candidate_rows: list[dict[str, object]] = []
    candidate_scores: list[float] = []
    calibration_mode_counts: dict[str, int] = {}
    bucket_counts = {"fit": 0, "neutral": 0, "mismatch": 0, "unknown": 0}
    structure_candidate_readout_counts = {
        "pullback_confirmed": 0,
        "distribution_risk_warning": 0,
        "mixed_structure": 0,
        "insufficient_structure_evidence": 0,
    }
    base_source_refs = _candidate_source_refs(
        snapshot_display_path=snapshot_display_path,
        trader_type=trader_type,
        registry_path=registry_path,
        quality_path=quality_path,
        feature_scope_ref=feature_scope_ref,
        feature_scope_signature=feature_scope_signature,
    )

    for idx, row in enumerate(top_rows, start=1):
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("symbol") or "")
        supervised_prediction = _predict_supervised_style_fit_score(
            shadow_models=shadow_models,
            trader_type=trader_type,
            symbol=symbol,
            as_of_date=as_of_date,
        )
        score_source = "missing_supervised_shadow_model"
        raw_model_score = None
        raw_percentile = None
        model_path = ""
        label_version = ""
        calibration_mode = "missing_supervised_calibration"
        if isinstance(supervised_prediction, dict):
            score = _as_optional_float(supervised_prediction.get("score"))
            raw_model_score = _as_optional_float(supervised_prediction.get("raw_score"))
            raw_percentile = supervised_prediction.get("raw_percentile")
            score_source = str(supervised_prediction.get("score_source") or score_source)
            model_path = str(supervised_prediction.get("model_path") or "")
            label_version = str(supervised_prediction.get("label_version") or "")
            calibration_mode = str(supervised_prediction.get("score_calibration_mode") or calibration_mode)
        else:
            score = None
        calibration_mode_counts[calibration_mode] = int(calibration_mode_counts.get(calibration_mode) or 0) + 1
        bucket = _bucket_from_score(score)
        bucket_counts[bucket] += 1
        if score is not None:
            candidate_scores.append(score)
        structure_intent_row = (
            dict(structure_intent_by_symbol.get(symbol) or {})
            if isinstance(structure_intent_by_symbol.get(symbol), dict)
            else {}
        )
        reason_codes = [
            "style_fit_supervised_inference" if score_source == "supervised_shadow_model" else "style_fit_supervised_missing",
            f"top_candidate_rank_{idx}",
            f"bucket_{bucket}",
        ]
        structure_candidate_readout, readout_reason_codes = _structure_candidate_readout(
            style_fit_bucket=bucket,
            structure_intent_row=structure_intent_row,
        )
        structure_candidate_readout_counts[structure_candidate_readout] = (
            int(structure_candidate_readout_counts.get(structure_candidate_readout) or 0) + 1
        )
        reason_codes.extend(readout_reason_codes)
        if structure_intent_row:
            reason_codes.append("structure_intent_available")
            pullback_quality = _as_optional_float(structure_intent_row.get("structure_intent_pullback_quality"))
            distribution_risk = _as_optional_float(structure_intent_row.get("structure_intent_distribution_risk_score"))
            if pullback_quality is not None and pullback_quality >= 0.60:
                reason_codes.append("structure_pullback_quality_high")
            if distribution_risk is not None and distribution_risk >= 0.60:
                reason_codes.append("structure_distribution_risk_high")
        candidate_rows.append(
            {
                "symbol": symbol,
                "rank": int(idx),
                "candidate_score": float(row.get("score_composite") or 0.0) if isinstance(row.get("score_composite"), (int, float)) else None,
                "style_fit_score_0_1": score,
                "style_fit_raw_model_score": raw_model_score,
                "style_fit_raw_percentile": raw_percentile,
                "style_fit_bucket": bucket,
                "style_fit_score_source": score_source,
                "style_fit_score_calibration_mode": calibration_mode,
                "style_fit_model_path": model_path,
                "style_fit_label_version": label_version,
                "structure_intent_candidate_readout": structure_candidate_readout,
                "reason_codes": reason_codes,
                "source_refs": dict(base_source_refs),
                "formal_use_allowed": False,
                **structure_intent_row,
            }
        )

    mean_score = _mean(candidate_scores)
    trader_bucket = _bucket_from_score(mean_score)
    status = "ok" if candidate_rows else "missing_style_fit_diag"
    reason_codes = [
        "style_fit_supervised_present" if candidate_scores else "style_fit_supervised_missing",
        f"trader_bucket_{trader_bucket}",
    ]
    if len(candidate_rows) < len(selected_symbols):
        reason_codes.append("top_candidate_diagnostics_truncated")

    return {
        "status": status,
        "trader_type": str(trader_type),
        "role_contract_version": str(role_contract_version),
        "role_identity": str(role_identity),
        "feature_scope_by_trader_ref": str(feature_scope_ref),
        "feature_scope_signature_by_trader_ref": str(feature_scope_signature),
        "effective_feature_cols": [str(col) for col in list(effective_feature_cols or []) if str(col)],
        "selected_symbol_count": int(len(selected_symbols)),
        "top_candidate_count": int(len(candidate_rows)),
        "style_fit_score_0_1": mean_score,
        "style_fit_bucket": trader_bucket,
        "bucket_counts": bucket_counts,
        "structure_candidate_readout_counts": structure_candidate_readout_counts,
        "style_fit_score_calibration_modes": calibration_mode_counts,
        "reason_codes": reason_codes,
        "source_refs": dict(base_source_refs),
        "formal_use_allowed": False,
        "top_candidates": candidate_rows,
    }


def generate_style_fit_shadow_report(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    scan_limit: int = DEFAULT_SCAN_LIMIT,
    producer_task_type: str | None = None,
    producer_trace_id: str | None = None,
) -> dict[str, object]:
    snapshot_root = input_root / "stock_selection_history"
    snapshot_paths = _collect_snapshot_paths(snapshot_root, limit=scan_limit)
    registry_meta = _load_registry_metadata(input_root)
    quality_meta = _load_quality_metadata(input_root)
    shadow_models = _load_supervised_shadow_models(input_root=input_root, registry_meta=registry_meta)
    structure_intent_by_symbol = _load_structure_intent_candidate_map(input_root)

    latest_snapshot = snapshot_paths[0] if snapshot_paths else None
    latest_display_path = _display_runtime_path(latest_snapshot, input_root=input_root) if latest_snapshot is not None else ""
    latest_payload = _as_dict(_try_read_json(latest_snapshot)) if latest_snapshot is not None else {}
    as_of_date = str(latest_payload.get("as_of_date") or (latest_snapshot.name[:10] if latest_snapshot else ""))
    by_trader = _as_dict(latest_payload.get("stock_selection_by_trader"))
    feature_scope_by_trader = _as_dict(registry_meta.get("feature_scope_by_trader"))
    feature_scope_signature_by_trader = _as_dict(registry_meta.get("feature_scope_signature_by_trader"))
    effective_feature_cols_by_trader = _as_dict(registry_meta.get("effective_feature_cols_by_trader"))

    per_trader: dict[str, dict[str, object]] = {}
    history_by_trader: dict[str, dict[str, object]] = {}
    for trader_type in ("stable", "trend", "opportunistic", "explorer"):
        trader_payload = _as_dict(by_trader.get(trader_type))
        feature_scope_ref = str(feature_scope_by_trader.get(trader_type) or "shared_scope_all_traders")
        feature_scope_signature = str(
            feature_scope_signature_by_trader.get(trader_type) or feature_scope_ref
        )
        per_trader[trader_type] = _extract_trader_row(
            trader_type=trader_type,
            trader_payload=trader_payload,
            snapshot_display_path=latest_display_path,
            registry_path="runtime_data/stock_selector_registry__global.json",
            quality_path="runtime_data/stock_selection_quality_last.json",
            feature_scope_ref=feature_scope_ref,
            feature_scope_signature=feature_scope_signature,
            effective_feature_cols=[
                str(col) for col in _as_list(effective_feature_cols_by_trader.get(trader_type)) if str(col)
            ],
            as_of_date=as_of_date,
            shadow_models=shadow_models,
            structure_intent_by_symbol=structure_intent_by_symbol,
        )
        history_by_trader[trader_type] = {
            "sample_count": 0,
            "style_fit_score_0_1_mean": None,
            "latest_style_fit_score_0_1": per_trader[trader_type].get("style_fit_score_0_1"),
            "bucket_counts": {"fit": 0, "neutral": 0, "mismatch": 0, "unknown": 0},
            "latest_snapshot_path": latest_display_path,
        }

    for snapshot_path in snapshot_paths:
        payload = _as_dict(_try_read_json(snapshot_path))
        rows = _as_dict(payload.get("stock_selection_by_trader"))
        snapshot_display = _display_runtime_path(snapshot_path, input_root=input_root)
        for trader_type in history_by_trader.keys():
            trader_payload = _as_dict(rows.get(trader_type))
            diagnostics = _as_dict(trader_payload.get("diagnostics"))
            top_rows = _as_list(diagnostics.get("top_candidate_diagnostics"))
            scores = [
                _as_float(item.get("score_style_fit"))
                for item in top_rows
                if isinstance(item, dict)
                and str(item.get("score_style_fit_source") or "") == "supervised_shadow_model"
                and isinstance(item.get("score_style_fit"), (int, float))
            ]
            row_mean = _mean(scores)
            if row_mean is None:
                continue
            hist = history_by_trader[trader_type]
            score_rows = _as_list(hist.get("_score_rows"))
            score_rows.append(row_mean)
            hist["_score_rows"] = score_rows
            hist["sample_count"] = int(_as_float(hist.get("sample_count"), 0.0)) + 1
            bucket = _bucket_from_score(row_mean)
            bucket_counts = _as_dict(hist.get("bucket_counts"))
            bucket_counts[bucket] = int(_as_float(bucket_counts.get(bucket), 0.0)) + 1
            hist["bucket_counts"] = bucket_counts
            if not hist.get("latest_snapshot_path"):
                hist["latest_snapshot_path"] = snapshot_display

    for _trader_type, hist in history_by_trader.items():
        hist["style_fit_score_0_1_mean"] = _mean(
            [_as_float(item) for item in _as_list(hist.get("_score_rows"))]
        )
        hist.pop("_score_rows", None)

    available_trader_count = sum(1 for row in per_trader.values() if str(row.get("status") or "") == "ok")
    fit_trader_count = sum(1 for row in per_trader.values() if str(row.get("style_fit_bucket") or "") == "fit")
    mismatch_trader_count = sum(1 for row in per_trader.values() if str(row.get("style_fit_bucket") or "") == "mismatch")

    status = "ok" if latest_snapshot is not None and available_trader_count > 0 else "missing_style_fit_shadow_inputs"
    summary_headline = (
        f"latest {available_trader_count}/4 个 trader 已有 style_fit 影子读板；fit={fit_trader_count} mismatch={mismatch_trader_count}"
        if status == "ok"
        else "缺少正式选股快照或监督式 style_fit 影子模型，暂时无法生成影子读板"
    )

    selector_version_id = str(registry_meta.get("version_id") or "")
    resolved_producer_task_type = str(producer_task_type or DEFAULT_PRODUCER_TASK_TYPE).strip() or DEFAULT_PRODUCER_TASK_TYPE
    resolved_producer_trace_id = str(producer_trace_id or "").strip() or (
        f"{resolved_producer_task_type}::{as_of_date or 'unknown'}::{selector_version_id or 'unknown_selector'}"
    )
    report: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "generated_at": _utc_now_iso(),
        "as_of_date": as_of_date,
        "evidence_mode": "shadow",
        "formal_use_allowed": False,
        "style_fit_source_mode": str(registry_meta.get("style_fit_source_mode") or DEFAULT_STYLE_FIT_SOURCE_MODE),
        "style_fit_shadow_version_id": str(registry_meta.get("style_fit_shadow_version_id") or ""),
        "style_fit_shadow_label_version": str(registry_meta.get("style_fit_shadow_label_version") or ""),
        "style_fit_shadow_artifact_path": str(registry_meta.get("style_fit_shadow_artifact_path") or ""),
        "style_fit_shadow_status": str(registry_meta.get("style_fit_shadow_status") or ""),
        "style_fit_shadow_trained_at": str(registry_meta.get("style_fit_shadow_trained_at") or ""),
        "style_fit_shadow_refreshed_at": str(registry_meta.get("style_fit_shadow_refreshed_at") or ""),
        "style_fit_shadow_model_load_status": str(shadow_models.get("status") or ""),
        "style_fit_shadow_loaded_trader_count": int(len(dict(shadow_models.get("models") or {}))),
        "style_fit_shadow_model_load_errors": dict(shadow_models.get("errors") or {}),
        "stock_selector_version_id": selector_version_id,
        "source_manifest_path": str(registry_meta.get("source_manifest_path") or ""),
        "producer_task_type": resolved_producer_task_type,
        "producer_trace_id": resolved_producer_trace_id,
        "summary": {
            "headline": summary_headline,
            "available_trader_count": int(available_trader_count),
            "fit_trader_count": int(fit_trader_count),
            "mismatch_trader_count": int(mismatch_trader_count),
            "scanned_snapshot_count": int(len(snapshot_paths)),
            "latest_snapshot_path": latest_display_path,
            "selector_version_id": selector_version_id,
            "selector_updated_at": str(registry_meta.get("updated_at") or ""),
            "stock_selection_quality_as_of_date": str(quality_meta.get("as_of_date") or ""),
            "style_fit_source_mode": str(registry_meta.get("style_fit_source_mode") or DEFAULT_STYLE_FIT_SOURCE_MODE),
            "style_fit_shadow_version_id": str(registry_meta.get("style_fit_shadow_version_id") or ""),
            "style_fit_shadow_model_load_status": str(shadow_models.get("status") or ""),
            "style_fit_shadow_loaded_trader_count": int(len(dict(shadow_models.get("models") or {}))),
        },
        "per_trader": per_trader,
        "recent_history_summary": {
            "scan_limit": int(max(1, scan_limit)),
            "per_trader": history_by_trader,
        },
        "source_refs": {
            "stock_selection_snapshot": latest_display_path,
            "stock_selector_registry": "runtime_data/stock_selector_registry__global.json",
            "stock_selection_quality": "runtime_data/stock_selection_quality_last.json",
            "selector_manifest": str(registry_meta.get("source_manifest_path") or ""),
            "role_contract_helper": "zservices/trading/trader_universe_policy.py",
            "style_fit_shadow_manifest": str(shadow_models.get("manifest_path") or ""),
        },
        "artifacts": {},
    }

    if write:
        out_last = output_root / OUT_LAST_RELATIVE_PATH
        out_history = output_root / OUT_HISTORY_DIR_RELATIVE_PATH
        _safe_write_json(out_last, report)
        history_name = f"{str(report.get('as_of_date') or 'unknown')}_style_fit_shadow_report.json"
        _safe_write_json(out_history / history_name, report)
        _prune_history(out_history, history_keep)
        report["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": out_history.as_posix(),
        }

    return report


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_SCAN_LIMIT",
    "OUT_HISTORY_DIR_RELATIVE_PATH",
    "OUT_LAST_RELATIVE_PATH",
    "build_style_fit_shadow_refresh_summary",
    "generate_style_fit_shadow_report",
    "load_current_supervised_style_fit_shadow_models",
    "predict_supervised_style_fit_score",
    "predict_supervised_style_fit_score_from_ohlcv",
]

"""
文件路径：zservices/preflight/held_action_score_report_service.py
文件名：held_action_score_report_service.py
文件职责：
- 只读复用正式交易计划里的 held_reasoning_snapshot 与 seat_state_action_summary；
- 生成 held_action_score 影子读板报告，帮助人和 AI 看懂已持仓动作原因；
- 默认只写 runtime_data/tmp/held_action_score_report_last.json，不改变正式持仓裁决、订单、RL 标签或 Team Gate 权重。
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, SupportsInt, TypedDict, cast

import numpy as np

from share.contracts.model_version_contracts import HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION
from zservices.training.held_action_shadow_shared import (
    DEFAULT_HELD_ACTION_SOURCE_MODE_RULE,
    DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
    HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
    HELD_ACTION_MODEL_READINESS_PENDING,
    HELD_ACTION_MODEL_READINESS_STALE,
    HELD_ACTION_MODEL_READINESS_TRAINED,
    HELD_ACTION_SCORE_SOURCE_RULE,
    HELD_ACTION_SCORE_SOURCE_SUPERVISED,
    HELD_ACTION_SCORE_SOURCE_SUPERVISED_PENDING,
    build_held_action_feature_row,
    held_action_hint_from_score,
    held_action_thresholds_for_trader,
    load_ohlcv_df_for_shadow,
    normalise_shadow_score_with_calibration,
)

SCHEMA_VERSION = "held_action_score_v0"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_REPORTS_ROOT = Path("reports") / "trader_plans"
DEFAULT_HISTORY_KEEP = 10
DEFAULT_PRODUCER_TASK_TYPE = "held_action_score_report_refresh"
DEFAULT_HELD_ACTION_SHADOW_LABEL_VERSION = HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION
RETIRED_HELD_ACTION_SOURCE_MODE = "retired"
RETIRED_HELD_ACTION_SHADOW_STATUS = "retired_incompatible_sklearn_1_8_artifact"
OUT_LAST_RELATIVE_PATH = Path("tmp") / "held_action_score_report_last.json"
OUT_HISTORY_DIR_RELATIVE_PATH = Path("tmp") / "held_action_score_report_history"
_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_ACTION_HINT_BY_REASON = {
    "held_keep_minimal": "keep",
    "held_reduce_minimal": "reduce",
    "held_exit_minimal": "exit",
    "held_add_minimal": "add_candidate",
}
_SCORE_BY_ACTION_HINT = {
    "keep": 0.55,
    "reduce": 0.7,
    "exit": 0.85,
    "add_candidate": 0.65,
    "unknown": 0.5,
}
_FORMAL_EXIT_SEMANTICS_BRIDGE_VERSION = "formal_exit_semantics_bridge_v1"
_FORMAL_EXIT_SEMANTICS_BRIDGE_ENABLED_TRADERS = {"trend", "explorer"}

JsonObject = dict[str, object]


class HeldActionPredictPipeline(Protocol):
    def predict(self, rows: object) -> object: ...


class FormalActionSemantics(TypedDict):
    direction: str
    strength_0_1: float
    strong_semantics: bool
    evidence_codes: list[str]


class FormalExitSemanticsBridgePayload(TypedDict):
    action_hint: str
    score_0_1: float | None
    applied: bool
    bridge_version: str
    bridge_reason: str
    raw_model_action_hint: str
    raw_model_score_0_1: float | None
    raw_model_same_sell_family_with_formal_plan: bool | None
    raw_model_strong_formal_action_semantics_conflict: bool
    raw_model_strong_formal_action_semantics_conflict_reason: str


class HeldActionShadowTrainingMetadata(TypedDict, total=False):
    held_action_source_mode: str
    held_action_shadow_version_id: str
    held_action_shadow_label_version: str
    held_action_shadow_artifact_path: str
    held_action_shadow_trained_at: str
    held_action_shadow_status: str


class SupervisedShadowModelPayload(TypedDict):
    pipeline: HeldActionPredictPipeline
    feature_cols: list[str]
    model_path: str
    label_version: str
    label_spec: JsonObject
    score_calibration: JsonObject


class SupervisedShadowModelsLoadResult(TypedDict, total=False):
    status: str
    manifest_path: str
    models: dict[str, SupervisedShadowModelPayload]
    errors: dict[str, str]
    model_readiness_by_trader: dict[str, str]
    fallback_reason_by_trader: dict[str, str]


class SupervisedHeldActionScorePrediction(TypedDict):
    score: float
    raw_score: float
    raw_percentile: object
    score_calibration_mode: str
    score_source: str
    predicted_action_hint: str
    model_path: str
    label_version: str
    label_spec: JsonObject


class SnapshotMetrics(TypedDict, total=False):
    current_position_ratio: float
    avg_cost: float
    sellable_shares: float
    locked_shares_today: float
    approved_buying_power: float
    deployable_cash: float
    style_metrics: dict[str, float]


class HeldActionScoreSourceRefs(TypedDict):
    trading_plan: str
    signal_ref: str
    held_reasoning_snapshot_ref: str


class StrengthExplanationContract(TypedDict):
    strength_explanation_owner: str
    strength_explanation_owner_status: str
    strength_explanation_source: str
    effective_scores_strength_consumer_source: str
    effective_scores_strength_consumer_status: str
    consumer_read_order: list[str]
    legacy_strength_values_retained: bool


class LearningIntentReadonlyTrace(TypedDict):
    status: str
    consumer: str
    contract_id: str
    candidate_sample_complete: bool
    candidate_local_intended_target_position_before_position_sizing: object
    candidate_local_urgency_before_rebalance_scheduler: object
    candidate_local_action_intent_before_h3_team_gate_orders: object
    release_allowed_now: bool
    used_for_behavior: bool
    feature_cols_or_labels_changed: bool
    safe_action_now: str


class LearningIntentIndependentProducerShadowTrace(LearningIntentReadonlyTrace):
    reward_observation_action_space_training_label_changed: bool


class HeldActionSignalMetrics(TypedDict):
    signal_action: str
    seat_action_mode: str
    target_position: object
    delta_target_position: object
    signal_strength: object
    raw_strength: object
    policy_entry_score: object
    local_intended_target_position_before_position_sizing: object


class HeldActionScoreActionRow(TypedDict, total=False):
    symbol: str
    trader_type: str
    held_reasoning_snapshot_ref: str
    score_0_1: float
    action_hint: str
    confidence_0_1: float | None
    urgency_0_1: float | None
    reasoning_key: str
    reason_codes: list[str]
    source_refs: HeldActionScoreSourceRefs
    strength_explanation_owner: str
    strength_explanation_owner_status: str
    strength_explanation_source: str
    effective_scores_strength_consumer_source: str
    effective_scores_strength_consumer_status: str
    strength_explanation_contract: StrengthExplanationContract
    learning_intent_successor_candidate_readonly_trace: LearningIntentReadonlyTrace
    learning_intent_independent_producer_shadow_trace: LearningIntentIndependentProducerShadowTrace
    snapshot_metrics: SnapshotMetrics
    signal_metrics: HeldActionSignalMetrics
    rl_visibility: str
    formal_use_allowed: bool
    formal_plan_action_hint: str
    formal_action_semantics: FormalActionSemantics
    rule_shadow_score_0_1: float
    rule_shadow_action_hint: str
    score_source: str
    score_source_semantics: str
    score_source_human_read: str
    score_raw_model: float
    score_raw_percentile: object
    score_calibration_mode: str
    label_version: str
    label_horizons: JsonObject
    raw_model_action_hint: str
    raw_model_score_0_1: float | None
    raw_model_same_sell_family_with_formal_plan: bool | None
    raw_model_strong_formal_action_semantics_conflict: bool
    raw_model_strong_formal_action_semantics_conflict_reason: str
    action_bridge_applied: bool
    action_bridge_version: str
    action_bridge_reason: str
    model_readiness: str
    fallback_reason: str
    same_direction_with_formal_plan: bool | None
    same_sell_family_with_formal_plan: bool | None
    formal_candidate_allowed: bool
    formal_candidate_mode: str
    strong_formal_action_semantics_conflict: bool
    strong_formal_action_semantics_conflict_reason: str


class SeatStateActionSummary(TypedDict, total=False):
    seat_action_mode_counts: dict[str, object]
    held_reasoning_snapshot_reason_counts: dict[str, object]
    held_add_count: object


class HeldActionScoreRefreshSummary(TypedDict, total=False):
    status: str
    trigger_reason: str
    as_of_date: str
    generated_at: str
    evidence_mode: str
    formal_use_allowed: bool
    rl_visibility: str
    held_action_source_mode: str
    held_action_shadow_version_id: str
    held_action_shadow_status: str
    held_action_shadow_loaded_trader_count: int
    headline: str
    available_trader_count: int
    held_action_count: int
    latest_plan_dir: str
    plan_files: int
    reports_root: str


class FormalActionSemanticsSummary(TypedDict):
    strong_semantics_count: int
    strong_conflict_count: int
    bridge_applied_count: int
    sell_family_mismatch_count: int


class HeldActionScoreTraderReport(TypedDict, total=False):
    status: str
    trader_type: str
    model_readiness: str
    fallback_reason: str
    plan_path: str
    held_action_count: int
    score_0_1_mean: float | None
    action_hint_counts: dict[str, int]
    seat_state_action_summary: SeatStateActionSummary
    formal_action_semantics_summary: FormalActionSemanticsSummary
    actions: list[HeldActionScoreActionRow]
    formal_use_allowed: bool
    formal_candidate_allowed: bool


class HeldActionScoreReportSummary(TypedDict):
    headline: str
    available_trader_count: int
    held_action_count: int
    latest_plan_dir: str
    held_action_source_mode: str
    held_action_shadow_model_load_status: str
    held_action_shadow_loaded_trader_count: int
    held_action_model_readiness_by_trader: JsonObject
    formal_action_semantics_summary: FormalActionSemanticsSummary


class HeldActionScoreSourceRefsReport(TypedDict):
    reports_root: str
    latest_plan_dir: str
    held_contract: str
    held_action_shadow_manifest: str
    held_action_shadow_training_last: str


class HeldActionScoreArtifacts(TypedDict, total=False):
    last_path: str
    history_dir: str


class HeldActionScoreReport(TypedDict):
    schema_version: str
    status: str
    generated_at: str
    as_of_date: str
    evidence_mode: str
    formal_use_allowed: bool
    rl_visibility: str
    held_action_source_mode: str
    held_action_shadow_version_id: str
    held_action_shadow_label_version: str
    held_action_shadow_artifact_path: str
    held_action_shadow_trained_at: str
    held_action_shadow_status: str
    held_action_shadow_model_load_status: str
    held_action_shadow_loaded_trader_count: int
    held_action_shadow_model_load_errors: JsonObject
    held_action_model_readiness_by_trader: JsonObject
    held_action_fallback_reason_by_trader: JsonObject
    producer_task_type: str
    producer_trace_id: str
    summary: HeldActionScoreReportSummary
    per_trader: dict[str, HeldActionScoreTraderReport]
    source_refs: HeldActionScoreSourceRefsReport
    artifacts: HeldActionScoreArtifacts


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> JsonObject | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return cast(JsonObject, obj) if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _safe_dict(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def _safe_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _safe_int(value: object) -> int:
    if not isinstance(value, (str, bytes, bytearray, int, float, SupportsInt, bool)):
        return 0
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _clamp01(value: object) -> float | None:
    raw = _safe_float(value)
    if raw is None:
        return None
    return float(max(0.0, min(1.0, raw)))


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(float(sum(values) / float(len(values))), 6)


def _safe_feature_value(value: object) -> float:
    raw = _safe_float(value)
    if raw is None:
        return 0.0
    out = float(np.nan_to_num(raw, nan=0.0))
    return out if np.isfinite(out) else 0.0


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, bytes, bytearray, int, float, bool)):
        return None
    try:
        if value is None:
            return None
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if np.isfinite(out) else None


def _same_sell_family_with_formal_plan(*, formal_action_hint: str, model_action_hint: str) -> bool | None:
    formal = str(formal_action_hint or "").strip().lower()
    model = str(model_action_hint or "").strip().lower()
    if not formal or not model:
        return None
    if formal == model:
        return True
    sell_family = {"reduce", "exit"}
    return bool(formal in sell_family and model in sell_family)


def _derive_formal_action_semantics(*, action_row: Mapping[str, object]) -> FormalActionSemantics:
    formal_action_hint = str(action_row.get("formal_plan_action_hint") or action_row.get("action_hint") or "").strip().lower()
    signal_metrics = _safe_dict(action_row.get("signal_metrics"))
    seat_action_mode = str(signal_metrics.get("seat_action_mode") or "").strip().lower()
    signal_action = str(signal_metrics.get("signal_action") or "").strip().lower()
    target_position = _safe_float(signal_metrics.get("target_position"))
    delta_target_position = _safe_float(signal_metrics.get("delta_target_position"))
    intended_target_position = _safe_float(
        signal_metrics.get("local_intended_target_position_before_position_sizing")
    )
    urgency = _clamp01(action_row.get("urgency_0_1"))
    confidence = _clamp01(action_row.get("confidence_0_1"))
    evidence_codes: list[str] = []
    strength = 0.0

    if formal_action_hint == "exit":
        strength += 0.25
        evidence_codes.append("formal_plan_exit")
        if seat_action_mode == "held_exit":
            strength += 0.25
            evidence_codes.append("seat_action_mode_held_exit")
        if signal_action == "sell":
            strength += 0.15
            evidence_codes.append("signal_action_sell")
        if target_position is not None and target_position <= 1e-9:
            strength += 0.10
            evidence_codes.append("target_position_zero")
        if intended_target_position is not None and intended_target_position <= 1e-9:
            strength += 0.10
            evidence_codes.append("local_intended_target_zero")
        if delta_target_position is not None and delta_target_position < -0.0025:
            strength += 0.10
            evidence_codes.append("delta_target_negative")
        if urgency is not None and confidence is not None and urgency >= confidence:
            strength += 0.05
            evidence_codes.append("urgency_ge_confidence")
    elif formal_action_hint == "reduce":
        strength += 0.25
        evidence_codes.append("formal_plan_reduce")
        if seat_action_mode == "held_reduce":
            strength += 0.25
            evidence_codes.append("seat_action_mode_held_reduce")
        if signal_action == "reduce":
            strength += 0.15
            evidence_codes.append("signal_action_reduce")
        if target_position is not None and target_position > 1e-9:
            strength += 0.10
            evidence_codes.append("target_position_positive")
        if intended_target_position is not None and intended_target_position > 1e-9:
            strength += 0.05
            evidence_codes.append("local_intended_target_positive")
        if delta_target_position is not None and delta_target_position < -0.0025:
            strength += 0.10
            evidence_codes.append("delta_target_negative")
        if urgency is not None and confidence is not None and urgency >= confidence:
            strength += 0.05
            evidence_codes.append("urgency_ge_confidence")

    strength = float(max(0.0, min(1.0, strength)))
    strong_threshold = 0.75 if formal_action_hint == "exit" else (0.65 if formal_action_hint == "reduce" else 1.01)
    return {
        "direction": formal_action_hint or "unknown",
        "strength_0_1": float(strength),
        "strong_semantics": bool(formal_action_hint in {"exit", "reduce"} and strength >= strong_threshold),
        "evidence_codes": evidence_codes,
    }


def _derive_formal_action_semantics_conflict(*, action_row: Mapping[str, object]) -> tuple[bool, str]:
    formal_action_hint = str(action_row.get("formal_plan_action_hint") or "").strip().lower()
    model_action_hint = str(action_row.get("action_hint") or "").strip().lower()
    semantics = _safe_dict(action_row.get("formal_action_semantics"))
    if formal_action_hint not in {"exit", "reduce"}:
        return False, ""
    if not bool(semantics.get("strong_semantics")):
        return False, ""
    if formal_action_hint == "exit":
        return (model_action_hint != "exit"), ("strong_exit_semantics_but_model_not_exit" if model_action_hint != "exit" else "")
    sell_family_aligned = _same_sell_family_with_formal_plan(
        formal_action_hint=formal_action_hint,
        model_action_hint=model_action_hint,
    )
    if sell_family_aligned is False:
        return True, "strong_reduce_semantics_but_model_not_sell_family"
    return False, ""


def _apply_formal_exit_semantics_bridge(
    *,
    trader_type: str,
    action_row: Mapping[str, object],
    raw_model_action_hint: str,
    raw_model_score_0_1: float | None,
) -> FormalExitSemanticsBridgePayload:
    trader = str(trader_type or "").strip().lower()
    formal_action_hint = str(action_row.get("formal_plan_action_hint") or "").strip().lower()
    raw_action = str(raw_model_action_hint or "").strip().lower()
    raw_score = _safe_float(raw_model_score_0_1)
    semantics = _safe_dict(action_row.get("formal_action_semantics"))
    thresholds = held_action_thresholds_for_trader(trader)
    raw_conflict, raw_conflict_reason = _derive_formal_action_semantics_conflict(
        action_row={**dict(action_row), "action_hint": raw_action}
    )
    out: FormalExitSemanticsBridgePayload = {
        "action_hint": raw_action or "unknown",
        "score_0_1": float(raw_score) if raw_score is not None else None,
        "applied": False,
        "bridge_version": "",
        "bridge_reason": "bridge_not_needed",
        "raw_model_action_hint": raw_action or "unknown",
        "raw_model_score_0_1": float(raw_score) if raw_score is not None else None,
        "raw_model_same_sell_family_with_formal_plan": _same_sell_family_with_formal_plan(
            formal_action_hint=formal_action_hint,
            model_action_hint=raw_action,
        ),
        "raw_model_strong_formal_action_semantics_conflict": bool(raw_conflict),
        "raw_model_strong_formal_action_semantics_conflict_reason": str(raw_conflict_reason or ""),
    }
    if trader not in _FORMAL_EXIT_SEMANTICS_BRIDGE_ENABLED_TRADERS:
        out["bridge_reason"] = "trader_not_enabled"
        return out
    if formal_action_hint not in {"reduce", "exit"}:
        out["bridge_reason"] = "formal_action_not_reduce_exit"
        return out
    if not bool(semantics.get("strong_semantics")):
        out["bridge_reason"] = "formal_semantics_not_strong"
        return out
    if formal_action_hint == "reduce" and out["raw_model_same_sell_family_with_formal_plan"] is not False:
        out["bridge_reason"] = "raw_model_already_in_sell_family"
        return out
    if formal_action_hint == "exit" and raw_action == "exit":
        out["bridge_reason"] = "raw_model_already_exit"
        return out

    reduce_threshold = float(thresholds.get("reduce") or 0.44)
    keep_threshold = float(thresholds.get("keep") or 0.60)
    if formal_action_hint == "exit":
        bridged_score = float(max(0.0, min(float(raw_score if raw_score is not None else 0.0), reduce_threshold - 0.01)))
        bridged_action = "exit"
    else:
        lower = float(min(reduce_threshold + 0.01, keep_threshold - 0.01))
        upper = float(max(reduce_threshold + 0.01, keep_threshold - 0.01))
        base_score = float(raw_score if raw_score is not None else lower)
        bridged_score = float(min(max(base_score, lower), upper))
        bridged_action = "reduce"
    out.update(
        {
            "action_hint": bridged_action,
            "score_0_1": float(bridged_score),
            "applied": True,
            "bridge_version": _FORMAL_EXIT_SEMANTICS_BRIDGE_VERSION,
            "bridge_reason": (
                "strong_exit_semantics_bridge_applied" if formal_action_hint == "exit" else "strong_reduce_semantics_bridge_applied"
            ),
        }
    )
    return out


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


def _load_held_action_shadow_training_metadata(input_root: Path) -> HeldActionShadowTrainingMetadata:
    path = input_root / "tmp" / "held_action_shadow_training_last.json"
    payload = _try_read_json(path) or {}
    out: HeldActionShadowTrainingMetadata = {}
    raw_version_id = payload.get("held_action_shadow_version_id")
    raw_artifact_path = payload.get("held_action_shadow_artifact_path")
    raw_trained_at = payload.get("held_action_shadow_trained_at")
    raw_status = payload.get("held_action_shadow_status")
    raw_source_mode = payload.get("held_action_source_mode")
    if raw_version_id is not None:
        out["held_action_shadow_version_id"] = str(raw_version_id)
    if raw_artifact_path is not None:
        out["held_action_shadow_artifact_path"] = str(raw_artifact_path)
    if raw_trained_at is not None:
        out["held_action_shadow_trained_at"] = str(raw_trained_at)
    if raw_status is not None:
        out["held_action_shadow_status"] = str(raw_status)
    source_mode = str(raw_source_mode or DEFAULT_HELD_ACTION_SOURCE_MODE_RULE).strip().lower()
    if source_mode not in {
        DEFAULT_HELD_ACTION_SOURCE_MODE_RULE,
        DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        RETIRED_HELD_ACTION_SOURCE_MODE,
    }:
        source_mode = DEFAULT_HELD_ACTION_SOURCE_MODE_RULE
    out["held_action_source_mode"] = source_mode
    out["held_action_shadow_label_version"] = str(
        out.get("held_action_shadow_label_version") or DEFAULT_HELD_ACTION_SHADOW_LABEL_VERSION
    )
    return out


def _load_supervised_shadow_models(
    *,
    input_root: Path,
    training_meta: Mapping[str, object],
) -> SupervisedShadowModelsLoadResult:
    if str(training_meta.get("held_action_source_mode") or "") == RETIRED_HELD_ACTION_SOURCE_MODE:
        return {
            "status": "retired",
            "models": {},
            "model_readiness_by_trader": {},
            "fallback_reason_by_trader": {},
        }
    if str(training_meta.get("held_action_source_mode") or "") != DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED:
        return {
            "status": "rule_shadow_only",
            "models": {},
            "model_readiness_by_trader": {},
            "fallback_reason_by_trader": {},
        }
    manifest_path = _resolve_repo_path(input_root=input_root, raw_path=str(training_meta.get("held_action_shadow_artifact_path") or ""))
    manifest = _try_read_json(manifest_path) if manifest_path is not None else None
    if not isinstance(manifest, dict):
        return {
            "status": "missing_supervised_shadow_manifest",
            "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
            "models": {},
            "model_readiness_by_trader": {},
            "fallback_reason_by_trader": {},
        }
    models: dict[str, SupervisedShadowModelPayload] = {}
    errors: dict[str, str] = {}
    manifest_readiness = _safe_dict(manifest.get("model_readiness_by_trader"))
    manifest_fallback = _safe_dict(manifest.get("fallback_reason_by_trader"))
    for item in _safe_list(manifest.get("models")):
        if not isinstance(item, dict) or not bool(item.get("success")):
            continue
        trader_type = str(item.get("trader_type") or "").strip().lower()
        model_path = _resolve_repo_path(input_root=input_root, raw_path=str(item.get("model_path") or ""))
        if not trader_type or model_path is None:
            continue
        try:
            with model_path.open("rb") as f:
                payload = pickle.load(f)
        except (OSError, pickle.PickleError, EOFError, AttributeError, TypeError, ValueError) as exc:
            errors[trader_type] = f"model_load_failed:{exc}"
            continue
        if not isinstance(payload, dict):
            errors[trader_type] = "model_payload_not_dict"
            continue
        pipeline = payload.get("pipeline")
        feature_cols = [str(col) for col in list(payload.get("feature_cols") or []) if str(col)]
        if pipeline is None or not feature_cols:
            errors[trader_type] = "missing_pipeline_or_feature_cols"
            continue
        models[trader_type] = {
            "pipeline": pipeline,
            "feature_cols": feature_cols,
            "model_path": model_path.as_posix(),
            "label_version": str(payload.get("label_version") or manifest.get("label_version") or ""),
            "label_spec": _safe_dict(payload.get("label_spec")),
            "score_calibration": _safe_dict(payload.get("score_calibration")),
        }
    return {
        "status": "ok" if models else "no_supervised_shadow_models_loaded",
        "manifest_path": str(manifest_path.as_posix()) if manifest_path is not None else "",
        "models": models,
        "errors": errors,
        "model_readiness_by_trader": {
            str(k): str(v) for k, v in manifest_readiness.items() if str(k).strip()
        },
        "fallback_reason_by_trader": {
            str(k): str(v) for k, v in manifest_fallback.items() if str(k).strip()
        },
    }


def _predict_supervised_held_action_score(
    *,
    shadow_models: Mapping[str, object],
    trader_type: str,
    action_row: Mapping[str, object],
    as_of_date: str,
) -> SupervisedHeldActionScorePrediction | None:
    model_payload = _safe_dict(_safe_dict(shadow_models.get("models")).get(str(trader_type).strip().lower()))
    raw_pipeline = model_payload.get("pipeline")
    feature_cols = [str(col) for col in _safe_list(model_payload.get("feature_cols")) if str(col)]
    if raw_pipeline is None or not feature_cols:
        return None
    pipeline = cast(HeldActionPredictPipeline, raw_pipeline)
    symbol = str(action_row.get("symbol") or "").strip()
    if not symbol:
        return None
    ohlcv_df = load_ohlcv_df_for_shadow(symbol=symbol, as_of_date=as_of_date)
    if ohlcv_df is None:
        return None
    features = build_held_action_feature_row(
        action_row=dict(action_row),
        trader_type=trader_type,
        as_of_date=as_of_date,
        ohlcv_df=ohlcv_df,
    )
    if not isinstance(features, dict):
        return None
    values = [_safe_feature_value(features.get(col)) for col in feature_cols]
    try:
        raw_predictions = cast(Sequence[object], pipeline.predict(np.asarray([values], dtype=float)))
        raw_score = _safe_float(raw_predictions[0])
        if raw_score is None:
            return None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None
    score_payload = normalise_shadow_score_with_calibration(
        raw_score,
        score_calibration=_safe_dict(model_payload.get("score_calibration")),
    )
    if not isinstance(score_payload, dict):
        return None
    score = _safe_float(score_payload.get("score"))
    if score is None:
        return None
    return {
        "score": score,
        "raw_score": float(raw_score),
        "raw_percentile": score_payload.get("raw_percentile"),
        "score_calibration_mode": str(score_payload.get("calibration_mode") or ""),
        "score_source": "supervised_shadow_model",
        "predicted_action_hint": held_action_hint_from_score(trader_type=trader_type, score_0_1=score),
        "model_path": str(model_payload.get("model_path") or ""),
        "label_version": str(model_payload.get("label_version") or ""),
        "label_spec": _safe_dict(model_payload.get("label_spec")),
    }


def _display_report_path(path: Path, *, reports_root: Path) -> str:
    try:
        relative = path.relative_to(reports_root)
        return (Path("reports") / "trader_plans" / relative).as_posix()
    except ValueError:
        return path.as_posix()


def _resolve_plan_date_dir(reports_root: Path, as_of_date: str | None) -> Path | None:
    if as_of_date:
        candidate = reports_root / str(as_of_date)
        if candidate.exists():
            return candidate
    dirs = [path for path in reports_root.glob("*") if path.is_dir()]
    if not dirs:
        return None
    dirs.sort(key=lambda item: item.name, reverse=True)
    return dirs[0]


def _resolve_reasoning_key(*, signal: Mapping[str, object], snapshot: Mapping[str, object]) -> str:
    key = str(snapshot.get("reasoning_key") or "").strip()
    if key:
        return key
    reasoning = str(signal.get("reasoning") or "")
    for candidate in _ACTION_HINT_BY_REASON:
        if candidate in reasoning:
            return candidate
    return ""


def _action_hint_for(*, reason_key: str, seat_action_mode: str) -> str:
    if reason_key in _ACTION_HINT_BY_REASON:
        return _ACTION_HINT_BY_REASON[reason_key]
    if seat_action_mode == "held_exit":
        return "exit"
    if seat_action_mode == "held_reduce":
        return "reduce"
    if seat_action_mode == "held_keep":
        return "keep"
    if reason_key == "held_add_minimal" or seat_action_mode == "held_add":
        return "add_candidate"
    return "unknown"


def _extract_snapshot_metrics(
    snapshot: Mapping[str, object],
    *,
    signal: Mapping[str, object] | None = None,
) -> SnapshotMetrics:
    style_metrics = _safe_dict(snapshot.get("style_metrics"))
    raw_signal = signal or {}
    out: SnapshotMetrics = {}
    for key in (
        "current_position_ratio",
        "avg_cost",
        "sellable_shares",
        "locked_shares_today",
        "approved_buying_power",
        "deployable_cash",
    ):
        value = snapshot.get(key)
        if value is None:
            if key == "current_position_ratio":
                value = raw_signal.get("current_position")
            else:
                value = raw_signal.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = float(value)
    compact_style_metrics: dict[str, float] = {}
    for key, value in style_metrics.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            compact_style_metrics[str(key)] = float(value)
    if compact_style_metrics:
        out["style_metrics"] = compact_style_metrics
    return out


def _build_action_row(
    *,
    signal: Mapping[str, object],
    plan_display_path: str,
    trader_type: str,
    row_index: int,
) -> HeldActionScoreActionRow | None:
    snapshot = _safe_dict(signal.get("held_reasoning_snapshot"))
    seat_action_mode = str(signal.get("seat_action_mode") or "").strip()
    reasoning_key = _resolve_reasoning_key(signal=signal, snapshot=snapshot)
    if not snapshot and not seat_action_mode.startswith("held_") and "held_" not in str(signal.get("reasoning") or ""):
        return None
    action_hint = _action_hint_for(reason_key=reasoning_key, seat_action_mode=seat_action_mode)
    confidence = _clamp01(signal.get("confidence"))
    urgency = _clamp01(signal.get("local_urgency_before_rebalance_scheduler"))
    score_base = float(_SCORE_BY_ACTION_HINT.get(action_hint, _SCORE_BY_ACTION_HINT["unknown"]))
    confidence_for_score = confidence if confidence is not None else urgency
    score = round(float(0.7 * score_base + 0.3 * float(confidence_for_score if confidence_for_score is not None else score_base)), 6)
    reason_codes = [
        "held_reasoning_snapshot_present" if snapshot else "held_reasoning_snapshot_missing",
        f"action_hint_{action_hint}",
    ]
    if reasoning_key:
        reason_codes.append(f"reasoning_key_{reasoning_key}")
    if seat_action_mode:
        reason_codes.append(f"seat_action_mode_{seat_action_mode}")
    strength_explanation_contract: StrengthExplanationContract = {
        "strength_explanation_owner": str(signal.get("strength_explanation_owner") or ""),
        "strength_explanation_owner_status": str(signal.get("strength_explanation_owner_status") or ""),
        "strength_explanation_source": str(signal.get("strength_explanation_source") or ""),
        "effective_scores_strength_consumer_source": str(signal.get("effective_scores_strength_consumer_source") or ""),
        "effective_scores_strength_consumer_status": str(signal.get("effective_scores_strength_consumer_status") or ""),
        "consumer_read_order": [
            "strength_explanation_owner",
            "strength_explanation_owner_status",
            "strength_explanation_source",
            "effective_scores_strength_consumer_source",
            "effective_scores_strength_consumer_status",
            "confidence_0_1",
            "signal_metrics.raw_strength",
        ],
        "legacy_strength_values_retained": True,
    }
    learning_intent_sample = _safe_dict(signal.get("learning_intent_successor_candidate_readonly_sample"))
    learning_intent_outputs = _safe_dict(learning_intent_sample.get("candidate_outputs"))
    learning_intent_trace: LearningIntentReadonlyTrace = {
        "status": "readable_not_released" if learning_intent_sample else "missing_readonly_candidate_sample",
        "consumer": "held_action_shadow_training_samples",
        "contract_id": str(learning_intent_sample.get("contract_id") or "rebalance_scheduler_intent_adapter_candidate_v1"),
        "candidate_sample_complete": bool(learning_intent_sample.get("candidate_sample_complete")) if learning_intent_sample else False,
        "candidate_local_intended_target_position_before_position_sizing": learning_intent_outputs.get(
            "local_intended_target_position_before_position_sizing"
        ),
        "candidate_local_urgency_before_rebalance_scheduler": learning_intent_outputs.get(
            "local_urgency_before_rebalance_scheduler"
        ),
        "candidate_local_action_intent_before_h3_team_gate_orders": learning_intent_outputs.get(
            "local_action_intent_before_h3_team_gate_orders"
        ),
        "release_allowed_now": False,
        "used_for_behavior": False,
        "feature_cols_or_labels_changed": False,
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }
    independent_shadow_sample = _safe_dict(signal.get("learning_intent_independent_producer_shadow_sample"))
    independent_shadow_outputs = _safe_dict(independent_shadow_sample.get("candidate_outputs"))
    independent_shadow_trace: LearningIntentIndependentProducerShadowTrace = {
        "status": (
            "independent_producer_shadow_readable_not_released"
            if independent_shadow_sample
            else "missing_independent_producer_shadow_sample"
        ),
        "consumer": "held_action_shadow_training_samples",
        "contract_id": str(
            independent_shadow_sample.get("contract_id") or "learning_intent_independent_producer_shadow_v1"
        ),
        "candidate_sample_complete": bool(
            independent_shadow_sample.get("candidate_sample_complete")
        ) if independent_shadow_sample else False,
        "candidate_local_intended_target_position_before_position_sizing": independent_shadow_outputs.get(
            "local_intended_target_position_before_position_sizing"
        ),
        "candidate_local_urgency_before_rebalance_scheduler": independent_shadow_outputs.get(
            "local_urgency_before_rebalance_scheduler"
        ),
        "candidate_local_action_intent_before_h3_team_gate_orders": independent_shadow_outputs.get(
            "local_action_intent_before_h3_team_gate_orders"
        ),
        "release_allowed_now": False,
        "used_for_behavior": False,
        "feature_cols_or_labels_changed": False,
        "reward_observation_action_space_training_label_changed": False,
        "safe_action_now": "keep_rl_outputs_do_not_delete_or_rename",
    }
    return {
        "symbol": str(signal.get("symbol") or ""),
        "trader_type": str(trader_type),
        "held_reasoning_snapshot_ref": f"{plan_display_path}::signals[{row_index}].held_reasoning_snapshot",
        "score_0_1": float(score),
        "action_hint": action_hint,
        "confidence_0_1": confidence,
        "urgency_0_1": urgency,
        "reasoning_key": reasoning_key,
        "reason_codes": reason_codes,
        "source_refs": {
            "trading_plan": plan_display_path,
            "signal_ref": f"{plan_display_path}::signals[{row_index}]",
            "held_reasoning_snapshot_ref": f"{plan_display_path}::signals[{row_index}].held_reasoning_snapshot",
        },
        "strength_explanation_owner": strength_explanation_contract["strength_explanation_owner"],
        "strength_explanation_owner_status": strength_explanation_contract["strength_explanation_owner_status"],
        "strength_explanation_source": strength_explanation_contract["strength_explanation_source"],
        "effective_scores_strength_consumer_source": strength_explanation_contract[
            "effective_scores_strength_consumer_source"
        ],
        "effective_scores_strength_consumer_status": strength_explanation_contract[
            "effective_scores_strength_consumer_status"
        ],
        "strength_explanation_contract": strength_explanation_contract,
        "learning_intent_successor_candidate_readonly_trace": learning_intent_trace,
        "learning_intent_independent_producer_shadow_trace": independent_shadow_trace,
        "snapshot_metrics": _extract_snapshot_metrics(snapshot, signal=signal),
        "signal_metrics": {
            "signal_action": str(signal.get("signal_action") or ""),
            "seat_action_mode": str(seat_action_mode or ""),
            "target_position": signal.get("target_position"),
            "delta_target_position": signal.get("delta_target_position"),
            "signal_strength": signal.get("signal_strength"),
            "raw_strength": signal.get("raw_strength"),
            "policy_entry_score": signal.get("policy_entry_score"),
            "local_intended_target_position_before_position_sizing": signal.get(
                "local_intended_target_position_before_position_sizing"
            ),
        },
        "rl_visibility": "readonly_candidate",
        "formal_use_allowed": False,
    }


def _extract_summary(plan_payload: Mapping[str, object]) -> SeatStateActionSummary:
    diagnostics = _safe_dict(plan_payload.get("diagnostics"))
    trader_diag = _safe_dict(diagnostics.get("trader"))
    summary = _safe_dict(trader_diag.get("seat_state_action_summary"))
    if summary:
        return {
            "seat_action_mode_counts": _safe_dict(summary.get("seat_action_mode_counts")),
            "held_reasoning_snapshot_reason_counts": _safe_dict(
                summary.get("held_reasoning_snapshot_reason_counts")
            ),
            "held_add_count": summary.get("held_add_count"),
        }
    trader_evidence = _safe_dict(plan_payload.get("trader_evidence"))
    ev_diagnostics = _safe_dict(trader_evidence.get("diagnostics"))
    ev_trader = _safe_dict(ev_diagnostics.get("trader"))
    ev_summary = _safe_dict(ev_trader.get("seat_state_action_summary"))
    if not ev_summary:
        return {}
    return {
        "seat_action_mode_counts": _safe_dict(ev_summary.get("seat_action_mode_counts")),
        "held_reasoning_snapshot_reason_counts": _safe_dict(
            ev_summary.get("held_reasoning_snapshot_reason_counts")
        ),
        "held_add_count": ev_summary.get("held_add_count"),
    }


def _build_trader_report(
    *,
    input_root: Path,
    trader_type: str,
    plan_path: Path | None,
    reports_root: Path,
    plan_payload: Mapping[str, object] | None,
    as_of_date: str,
    shadow_models: Mapping[str, object],
    action_preview_limit: int | None,
    evidence_mode: str,
) -> HeldActionScoreTraderReport:
    payload = plan_payload if isinstance(plan_payload, dict) else {}
    plan_display_path = _display_report_path(plan_path, reports_root=reports_root) if plan_path is not None else ""
    if str(shadow_models.get("status") or "") == "retired":
        return {
            "status": "retired",
            "trader_type": trader_type,
            "model_readiness": "retired",
            "fallback_reason": RETIRED_HELD_ACTION_SHADOW_STATUS,
            "plan_path": plan_display_path,
            "held_action_count": 0,
            "score_0_1_mean": None,
            "action_hint_counts": {
                "keep": 0,
                "reduce": 0,
                "exit": 0,
                "add_candidate": 0,
                "unknown": 0,
            },
            "seat_state_action_summary": {
                "seat_action_mode_counts": {},
                "held_reasoning_snapshot_reason_counts": {},
                "held_add_count": 0,
            },
            "formal_action_semantics_summary": {
                "strong_semantics_count": 0,
                "strong_conflict_count": 0,
                "bridge_applied_count": 0,
                "sell_family_mismatch_count": 0,
            },
            "actions": [],
            "formal_use_allowed": False,
            "formal_candidate_allowed": False,
        }
    signals = _safe_list(payload.get("signals"))
    action_rows: list[HeldActionScoreActionRow] = []
    supervised_mode_active = str(shadow_models.get("status") or "").strip().lower() != "rule_shadow_only"
    shadow_model_readiness = _safe_dict(shadow_models.get("model_readiness_by_trader"))
    shadow_model_payloads = _safe_dict(shadow_models.get("models"))
    trader_model_readiness = str(
        shadow_model_readiness.get(trader_type)
        or (
            HELD_ACTION_MODEL_READINESS_TRAINED
            if isinstance(shadow_model_payloads.get(trader_type), dict)
            else (
                HELD_ACTION_MODEL_READINESS_PENDING
                if str(shadow_models.get("status") or "") == "ok"
                else (
                    HELD_ACTION_MODEL_READINESS_STALE
                    if str(shadow_models.get("status") or "") == "stale_previous_version_kept"
                    else HELD_ACTION_MODEL_READINESS_PENDING
                )
            )
        )
    ).strip()
    trader_fallback_reason = str(_safe_dict(shadow_models.get("fallback_reason_by_trader")).get(trader_type) or "").strip()
    allow_formal_candidate = str(evidence_mode or "").strip().lower() == "formal_candidate"
    for row_index, raw_signal in enumerate(signals):
        if not isinstance(raw_signal, dict):
            continue
        owner = str(raw_signal.get("owner_trader") or raw_signal.get("seat_id") or trader_type).strip()
        if owner and owner != trader_type:
            continue
        row = _build_action_row(
            signal=raw_signal,
            plan_display_path=plan_display_path,
            trader_type=trader_type,
            row_index=row_index,
        )
        if row is not None:
            row["formal_plan_action_hint"] = str(row.get("action_hint") or "")
            row["formal_action_semantics"] = _derive_formal_action_semantics(action_row=row)
            supervised_prediction = _predict_supervised_held_action_score(
                shadow_models=shadow_models,
                trader_type=trader_type,
                action_row=row,
                as_of_date=as_of_date,
            )
            if isinstance(supervised_prediction, dict):
                row["rule_shadow_score_0_1"] = float(row.get("score_0_1") or 0.0)
                row["rule_shadow_action_hint"] = str(row.get("action_hint") or "")
                bridge_payload = _apply_formal_exit_semantics_bridge(
                    trader_type=trader_type,
                    action_row=row,
                    raw_model_action_hint=str(supervised_prediction.get("predicted_action_hint") or row.get("action_hint") or ""),
                    raw_model_score_0_1=_safe_float(supervised_prediction.get("score")),
                )
                bridged_score = _safe_float(bridge_payload.get("score_0_1"))
                fallback_score = _safe_float(supervised_prediction.get("score")) or 0.0
                row["score_0_1"] = float(bridged_score if bridged_score is not None else fallback_score)
                row["action_hint"] = str(bridge_payload.get("action_hint") or supervised_prediction.get("predicted_action_hint") or row.get("action_hint") or "")
                row["score_source"] = str(supervised_prediction.get("score_source") or HELD_ACTION_SCORE_SOURCE_SUPERVISED)
                row["score_source_semantics"] = "supervised_shadow_model"
                row["score_source_human_read"] = "监督 shadow 模型已命中，当前分数来自 shadow 模型读板。"
                row["score_raw_model"] = float(_safe_float(supervised_prediction.get("raw_score")) or 0.0)
                row["score_raw_percentile"] = supervised_prediction.get("raw_percentile")
                row["score_calibration_mode"] = str(supervised_prediction.get("score_calibration_mode") or "")
                row["label_version"] = str(supervised_prediction.get("label_version") or "")
                row["label_horizons"] = _safe_dict(_safe_dict(supervised_prediction.get("label_spec")).get("label_horizons"))
                row["raw_model_action_hint"] = str(bridge_payload.get("raw_model_action_hint") or "")
                row["raw_model_score_0_1"] = bridge_payload.get("raw_model_score_0_1")
                row["raw_model_same_sell_family_with_formal_plan"] = bridge_payload.get("raw_model_same_sell_family_with_formal_plan")
                row["raw_model_strong_formal_action_semantics_conflict"] = bool(
                    bridge_payload.get("raw_model_strong_formal_action_semantics_conflict")
                )
                row["raw_model_strong_formal_action_semantics_conflict_reason"] = str(
                    bridge_payload.get("raw_model_strong_formal_action_semantics_conflict_reason") or ""
                )
                row["action_bridge_applied"] = bool(bridge_payload.get("applied"))
                row["action_bridge_version"] = str(bridge_payload.get("bridge_version") or "")
                row["action_bridge_reason"] = str(bridge_payload.get("bridge_reason") or "")
                row["model_readiness"] = HELD_ACTION_MODEL_READINESS_TRAINED
                row["fallback_reason"] = ""
                row["same_direction_with_formal_plan"] = bool(
                    str(row.get("formal_plan_action_hint") or "") == str(row.get("action_hint") or "")
                )
                row["same_sell_family_with_formal_plan"] = _same_sell_family_with_formal_plan(
                    formal_action_hint=str(row.get("formal_plan_action_hint") or ""),
                    model_action_hint=str(row.get("action_hint") or ""),
                )
                row["formal_candidate_allowed"] = bool(allow_formal_candidate and row.get("same_direction_with_formal_plan"))
                row["formal_candidate_mode"] = "same_direction_only"
            else:
                row["score_source"] = (
                    HELD_ACTION_SCORE_SOURCE_SUPERVISED_PENDING
                    if supervised_mode_active
                    else HELD_ACTION_SCORE_SOURCE_RULE
                )
                if supervised_mode_active:
                    row["score_source_semantics"] = "supervised_shadow_pending_readback_only"
                    row["score_source_human_read"] = (
                        "监督 shadow 仍未就绪，本行继续沿用 rule shadow 读板；该状态只表示待训/样本不足，不表示正式业务降级。"
                    )
                else:
                    row["score_source_semantics"] = "rule_shadow_baseline"
                    row["score_source_human_read"] = "当前未开启监督 shadow，继续使用 rule shadow 基线读板。"
                row["score_calibration_mode"] = "rule_shadow_default"
                row["label_version"] = ""
                row["label_horizons"] = {}
                row["raw_model_action_hint"] = ""
                row["raw_model_score_0_1"] = None
                row["raw_model_same_sell_family_with_formal_plan"] = None
                row["raw_model_strong_formal_action_semantics_conflict"] = False
                row["raw_model_strong_formal_action_semantics_conflict_reason"] = ""
                row["action_bridge_applied"] = False
                row["action_bridge_version"] = ""
                row["action_bridge_reason"] = "supervised_prediction_missing"
                row["model_readiness"] = trader_model_readiness
                row["fallback_reason"] = trader_fallback_reason or (
                    "insufficient_samples"
                    if trader_model_readiness == HELD_ACTION_MODEL_READINESS_INSUFFICIENT
                    else (
                        "missing_supervised_shadow_model"
                        if supervised_mode_active
                        else ""
                    )
                )
                row["same_direction_with_formal_plan"] = None
                row["same_sell_family_with_formal_plan"] = _same_sell_family_with_formal_plan(
                    formal_action_hint=str(row.get("formal_plan_action_hint") or ""),
                    model_action_hint=str(row.get("action_hint") or ""),
                )
                row["formal_candidate_allowed"] = False
                row["formal_candidate_mode"] = "same_direction_only"
            row["strong_formal_action_semantics_conflict"] = bool(row.get("raw_model_strong_formal_action_semantics_conflict"))
            row["strong_formal_action_semantics_conflict_reason"] = str(
                row.get("raw_model_strong_formal_action_semantics_conflict_reason") or ""
            )
            action_rows.append(row)

    action_counts = {"keep": 0, "reduce": 0, "exit": 0, "add_candidate": 0, "unknown": 0}
    for row in action_rows:
        hint = str(row.get("action_hint") or "unknown")
        action_counts[hint] = int(action_counts.get(hint) or 0) + 1
    strong_semantics_count = 0
    for row in action_rows:
        formal_semantics = row.get("formal_action_semantics")
        if isinstance(formal_semantics, dict) and bool(formal_semantics.get("strong_semantics")):
            strong_semantics_count += 1
    strong_conflict_count = sum(
        1
        for row in action_rows
        if bool(row.get("strong_formal_action_semantics_conflict"))
    )
    bridge_applied_count = sum(
        1
        for row in action_rows
        if bool(row.get("action_bridge_applied"))
    )
    sell_family_mismatch_count = sum(
        1
        for row in action_rows
        if row.get("same_sell_family_with_formal_plan") is False
    )
    seat_summary = _extract_summary(payload)
    status = "ok" if action_rows or seat_summary else "missing_held_action_inputs"
    scores = [float(row["score_0_1"]) for row in action_rows if isinstance(row.get("score_0_1"), (int, float))]
    return {
        "status": status,
        "trader_type": trader_type,
        "model_readiness": trader_model_readiness,
        "fallback_reason": trader_fallback_reason,
        "plan_path": plan_display_path,
        "held_action_count": int(len(action_rows)),
        "score_0_1_mean": _mean(scores),
        "action_hint_counts": action_counts,
        "seat_state_action_summary": {
            "seat_action_mode_counts": _safe_dict(seat_summary.get("seat_action_mode_counts")),
            "held_reasoning_snapshot_reason_counts": _safe_dict(
                seat_summary.get("held_reasoning_snapshot_reason_counts")
            ),
            "held_add_count": _safe_int(seat_summary.get("held_add_count")) if seat_summary else 0,
        },
        "formal_action_semantics_summary": {
            "strong_semantics_count": int(strong_semantics_count),
            "strong_conflict_count": int(strong_conflict_count),
            "bridge_applied_count": int(bridge_applied_count),
            "sell_family_mismatch_count": int(sell_family_mismatch_count),
        },
        "actions": action_rows if action_preview_limit is None else action_rows[: int(max(0, action_preview_limit))],
        "formal_use_allowed": False,
        "formal_candidate_allowed": bool(
            allow_formal_candidate
            and any(bool(item.get("formal_candidate_allowed")) for item in action_rows)
        ),
    }


def build_held_action_score_refresh_summary(raw: object) -> HeldActionScoreRefreshSummary:
    if not isinstance(raw, dict):
        return {
            "status": "missing_held_action_score_report",
            "formal_use_allowed": False,
        }
    summary = _safe_dict(raw.get("summary"))
    return {
        "status": str(raw.get("status") or ""),
        "as_of_date": str(raw.get("as_of_date") or ""),
        "generated_at": str(raw.get("generated_at") or ""),
        "evidence_mode": str(raw.get("evidence_mode") or ""),
        "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
        "rl_visibility": str(raw.get("rl_visibility") or ""),
        "held_action_source_mode": str(raw.get("held_action_source_mode") or ""),
        "held_action_shadow_version_id": str(raw.get("held_action_shadow_version_id") or ""),
        "held_action_shadow_status": str(raw.get("held_action_shadow_status") or ""),
        "held_action_shadow_loaded_trader_count": _safe_int(raw.get("held_action_shadow_loaded_trader_count")),
        "headline": str(summary.get("headline") or ""),
        "available_trader_count": _safe_int(summary.get("available_trader_count")),
        "held_action_count": _safe_int(summary.get("held_action_count")),
        "latest_plan_dir": str(summary.get("latest_plan_dir") or ""),
    }


def generate_held_action_score_report(
    *,
    input_root: Path = DEFAULT_INPUT_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    reports_root: Path = DEFAULT_REPORTS_ROOT,
    as_of_date: str | None = None,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
    action_preview_limit: int | None = 20,
    producer_task_type: str | None = None,
    producer_trace_id: str | None = None,
    evidence_mode: str = "shadow",
) -> HeldActionScoreReport:
    resolved_evidence_mode = str(evidence_mode or "shadow").strip().lower() or "shadow"
    if resolved_evidence_mode not in {"diagnostic", "shadow", "formal_candidate"}:
        resolved_evidence_mode = "shadow"
    date_dir = _resolve_plan_date_dir(reports_root, as_of_date)
    resolved_as_of_date = str(as_of_date or (date_dir.name if date_dir is not None else ""))
    training_meta = _load_held_action_shadow_training_metadata(input_root)
    shadow_models = _load_supervised_shadow_models(input_root=input_root, training_meta=training_meta)
    per_trader: dict[str, HeldActionScoreTraderReport] = {}
    for trader_type in _TRADERS:
        plan_path = date_dir / f"trading_plan_{trader_type}.json" if date_dir is not None else None
        plan_payload = _try_read_json(plan_path) if plan_path is not None else None
        per_trader[trader_type] = _build_trader_report(
            input_root=input_root,
            trader_type=trader_type,
            plan_path=plan_path,
            reports_root=reports_root,
            plan_payload=plan_payload,
            as_of_date=resolved_as_of_date,
            shadow_models=shadow_models,
            action_preview_limit=action_preview_limit,
            evidence_mode=resolved_evidence_mode,
        )

    available_trader_count = sum(1 for row in per_trader.values() if str(row.get("status") or "") == "ok")
    held_action_count = sum(_safe_int(row.get("held_action_count")) for row in per_trader.values())
    strong_semantics_count = sum(
        _safe_int(_safe_dict(row.get("formal_action_semantics_summary")).get("strong_semantics_count"))
        for row in per_trader.values()
        if isinstance(row, dict)
    )
    strong_conflict_count = sum(
        _safe_int(_safe_dict(row.get("formal_action_semantics_summary")).get("strong_conflict_count"))
        for row in per_trader.values()
        if isinstance(row, dict)
    )
    bridge_applied_count = sum(
        _safe_int(_safe_dict(row.get("formal_action_semantics_summary")).get("bridge_applied_count"))
        for row in per_trader.values()
        if isinstance(row, dict)
    )
    sell_family_mismatch_count = sum(
        _safe_int(_safe_dict(row.get("formal_action_semantics_summary")).get("sell_family_mismatch_count"))
        for row in per_trader.values()
        if isinstance(row, dict)
    )
    is_retired = str(shadow_models.get("status") or "") == "retired"
    status = "retired" if is_retired else ("ok" if available_trader_count > 0 else "missing_held_action_score_inputs")
    resolved_producer_task_type = str(producer_task_type or DEFAULT_PRODUCER_TASK_TYPE).strip() or DEFAULT_PRODUCER_TASK_TYPE
    resolved_producer_trace_id = str(producer_trace_id or "").strip() or (
        f"{resolved_producer_task_type}::{resolved_as_of_date or 'unknown'}"
    )
    latest_plan_dir = (
        _display_report_path(date_dir, reports_root=reports_root)
        if date_dir is not None
        else ""
    )
    shadow_model_payloads = _safe_dict(shadow_models.get("models"))
    model_readiness_by_trader = _safe_dict(shadow_models.get("model_readiness_by_trader"))
    fallback_reason_by_trader = _safe_dict(shadow_models.get("fallback_reason_by_trader"))
    report: HeldActionScoreReport = {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "generated_at": _utc_now_iso(),
        "as_of_date": resolved_as_of_date,
        "evidence_mode": resolved_evidence_mode,
        "formal_use_allowed": False,
        "rl_visibility": "retired" if is_retired else "readonly_candidate",
        "held_action_source_mode": str(
            training_meta.get("held_action_source_mode")
            or (DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED if shadow_model_payloads else DEFAULT_HELD_ACTION_SOURCE_MODE_RULE)
        ),
        "held_action_shadow_version_id": str(training_meta.get("held_action_shadow_version_id") or ""),
        "held_action_shadow_label_version": str(training_meta.get("held_action_shadow_label_version") or ""),
        "held_action_shadow_artifact_path": str(training_meta.get("held_action_shadow_artifact_path") or ""),
        "held_action_shadow_trained_at": str(training_meta.get("held_action_shadow_trained_at") or ""),
        "held_action_shadow_status": str(training_meta.get("held_action_shadow_status") or ""),
        "held_action_shadow_model_load_status": str(shadow_models.get("status") or ""),
        "held_action_shadow_loaded_trader_count": int(len(shadow_model_payloads)),
        "held_action_shadow_model_load_errors": _safe_dict(shadow_models.get("errors")),
        "held_action_model_readiness_by_trader": model_readiness_by_trader,
        "held_action_fallback_reason_by_trader": fallback_reason_by_trader,
        "producer_task_type": resolved_producer_task_type,
        "producer_trace_id": resolved_producer_trace_id,
        "summary": {
            "headline": (
                "held_action 监督影子模型已退役；不加载模型、不输出评分或同向候选证据。"
                if is_retired
                else (
                    f"latest {available_trader_count}/4 个 trader 已有 held_action_score 影子读板；held_action_count={held_action_count}"
                    if status == "ok"
                    else "缺少正式交易计划或 held 结构化证据，暂时无法生成已持仓动作影子读板"
                )
            ),
            "available_trader_count": int(available_trader_count),
            "held_action_count": int(held_action_count),
            "latest_plan_dir": latest_plan_dir,
            "held_action_source_mode": str(
                training_meta.get("held_action_source_mode")
                or (DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED if shadow_model_payloads else DEFAULT_HELD_ACTION_SOURCE_MODE_RULE)
            ),
            "held_action_shadow_model_load_status": str(shadow_models.get("status") or ""),
            "held_action_shadow_loaded_trader_count": int(len(shadow_model_payloads)),
            "held_action_model_readiness_by_trader": model_readiness_by_trader,
            "formal_action_semantics_summary": {
                "strong_semantics_count": int(strong_semantics_count),
                "strong_conflict_count": int(strong_conflict_count),
                "bridge_applied_count": int(bridge_applied_count),
                "sell_family_mismatch_count": int(sell_family_mismatch_count),
            },
        },
        "per_trader": per_trader,
        "source_refs": {
            "reports_root": reports_root.as_posix(),
            "latest_plan_dir": latest_plan_dir,
            "held_contract": "docs/architecture/PROJECT_CONTRACTS.md::held_action_score shadow",
            "held_action_shadow_manifest": str(shadow_models.get("manifest_path") or ""),
            "held_action_shadow_training_last": "runtime_data/tmp/held_action_shadow_training_last.json",
        },
        "artifacts": {},
    }
    if write:
        out_last = output_root / OUT_LAST_RELATIVE_PATH
        out_history = output_root / OUT_HISTORY_DIR_RELATIVE_PATH
        history_name = f"{resolved_as_of_date or 'unknown'}_held_action_score_report.json"
        report["artifacts"] = {
            "last_path": (Path("runtime_data") / OUT_LAST_RELATIVE_PATH).as_posix(),
            "history_dir": (Path("runtime_data") / OUT_HISTORY_DIR_RELATIVE_PATH).as_posix(),
        }
        _safe_write_json(out_last, report)
        _safe_write_json(out_history / history_name, report)
        _prune_history(out_history, history_keep)
    return report


__all__ = [
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_REPORTS_ROOT",
    "OUT_HISTORY_DIR_RELATIVE_PATH",
    "OUT_LAST_RELATIVE_PATH",
    "build_held_action_score_refresh_summary",
    "generate_held_action_score_report",
]

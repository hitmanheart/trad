"""
文件路径：zservices/training/held_action_shadow_training_service.py
文件名：held_action_shadow_training_service.py
文件职责：
- 从 official/replay/reset_archive 的正式语义 held 样本中训练监督式 `held_action_score shadow`；
- 统一维护 4 个 trader 的监督学习外壳，用于读板与 AI 解释，不进入正式持仓裁决；
- 当部分 trader 样本不足时，在同一份 artifact 中显式写出 `insufficient_samples`，避免长期分裂成两套实现；
- 训练失败时保留上一版成功 artifact，避免消费者读到空白状态。
"""

from __future__ import annotations

import json
import pickle
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import SupportsFloat, SupportsIndex, TypedDict

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
    HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
)
from zservices.preflight.held_action_formal_candidate_evidence_service import (
    discover_formal_candidate_reports_roots,
)
from zservices.preflight.held_action_score_report_service import generate_held_action_score_report
from zservices.training.held_action_shadow_shared import (
    DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
    HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
    HELD_ACTION_MODEL_READINESS_TRAINED,
    apply_formal_action_hint_target_shaping,
    build_held_action_feature_row,
    build_held_action_shadow_label,
    build_score_calibration,
    compute_held_action_sample_weight,
    default_feature_cols_for_trader,
    load_ohlcv_df_for_shadow,
    prune_history_dir,
    prune_successful_shadow_artifacts_with_protection,
    required_forward_days_for_shadow_label,
    runtime_relative,
    safe_write_json,
    summarise_sample_weights,
)

DEFAULT_SELECTED_TRADERS = ("stable", "trend", "opportunistic", "explorer")
DEFAULT_SAMPLE_WINDOW_MONTHS = 18
DEFAULT_MIN_TRAIN_ROWS_PER_TRADER = 24
DEFAULT_HISTORY_KEEP_SUCCESSFUL = 3
DEFAULT_HISTORY_KEEP_RUNS = 10

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class HeldActionShadowMetadata(TypedDict):
    held_action_source_mode: str
    held_action_shadow_version_id: str
    held_action_shadow_label_version: str
    held_action_shadow_artifact_path: str
    held_action_shadow_trained_at: str
    held_action_shadow_status: str


class StrengthExplanationContractReadiness(TypedDict):
    status: str
    sample_count: int
    owner_source_ready_count: int
    legacy_strength_value_count: int
    required_owner_source_fields: list[str]
    missing_by_field: dict[str, int]
    by_trader_ready_count: dict[str, int]
    by_trader_sample_count: dict[str, int]
    old_strength_values_still_required: bool
    feature_cols_or_labels_changed: bool
    behavior_change_allowed: bool


class LearningIntentSuccessorCandidateReadiness(TypedDict):
    status: str
    sample_count: int
    readonly_candidate_readable_count: int
    candidate_sample_complete_count: int
    used_for_behavior_count: int
    consumer: str
    contract_id: str
    release_allowed_now: bool
    old_rl_intent_fields_still_required: bool
    feature_cols_or_labels_changed: bool
    reward_observation_action_space_training_label_changed: bool
    behavior_change_allowed: bool
    by_trader_readable_count: dict[str, int]
    by_trader_sample_count: dict[str, int]


class LearningIntentIndependentProducerShadowReadiness(TypedDict):
    status: str
    sample_count: int
    independent_shadow_readable_count: int
    candidate_sample_complete_count: int
    used_for_behavior_count: int
    forbidden_source_present_count: int
    consumer: str
    contract_id: str
    release_allowed_now: bool
    old_rl_intent_fields_still_required: bool
    feature_cols_or_labels_changed: bool
    reward_observation_action_space_training_label_changed: bool
    behavior_change_allowed: bool
    by_trader_readable_count: dict[str, int]
    by_trader_sample_count: dict[str, int]


class HeldActionTrainingSampleRow(TypedDict):
    reports_root: str
    as_of_date: str
    trader_type: str
    action_row: JsonDict


class HeldActionTrainingSampleStats(TypedDict):
    sample_window_months: int
    reports_root_count: int
    scanned_date_count: int
    row_count: int
    by_trader_counts: dict[str, int]
    by_reports_root_counts: dict[str, int]
    strength_explanation_contract_readiness: StrengthExplanationContractReadiness
    learning_intent_successor_candidate_readiness: LearningIntentSuccessorCandidateReadiness
    learning_intent_independent_producer_shadow_readiness: LearningIntentIndependentProducerShadowReadiness


def _resolve_previous_shadow_metadata(
    previous_training_metadata: Mapping[str, object] | None,
) -> HeldActionShadowMetadata | None:
    meta = dict(previous_training_metadata or {})
    if not meta:
        return None
    version_id = str(meta.get("held_action_shadow_version_id") or "").strip()
    artifact_path = str(meta.get("held_action_shadow_artifact_path") or "").strip()
    trained_at = str(meta.get("held_action_shadow_trained_at") or "").strip()
    label_version = str(meta.get("held_action_shadow_label_version") or HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION).strip()
    if not version_id or not artifact_path:
        return None
    return {
        "held_action_source_mode": DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        "held_action_shadow_version_id": version_id,
        "held_action_shadow_label_version": label_version,
        "held_action_shadow_artifact_path": artifact_path,
        "held_action_shadow_trained_at": trained_at,
        "held_action_shadow_status": "stale_previous_version_kept",
    }


def _build_success_shadow_metadata(*, job_id: str, artifact_path: str, trained_at: str) -> HeldActionShadowMetadata:
    return {
        "held_action_source_mode": DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        "held_action_shadow_version_id": f"supervised_shadow::{job_id}",
        "held_action_shadow_label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
        "held_action_shadow_artifact_path": str(artifact_path),
        "held_action_shadow_trained_at": str(trained_at),
        "held_action_shadow_status": "supervised_shadow_trained",
    }


def load_previous_training_summary(runtime_dir: Path) -> dict[str, object]:
    path = runtime_dir / "tmp" / "held_action_shadow_training_last.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def discover_default_reports_roots(*, repo_root: Path, runtime_dir: Path) -> list[Path]:
    return discover_formal_candidate_reports_roots(
        repo_root=repo_root,
        runtime_dir=runtime_dir,
        include_replay=True,
    )


def _collect_training_rows(
    *,
    runtime_dir: Path,
    reports_roots: list[Path],
    selected_traders: list[str],
    sample_window_months: int,
) -> tuple[list[HeldActionTrainingSampleRow], HeldActionTrainingSampleStats]:
    cutoff_ts = pd.Timestamp(datetime.now().date()) - pd.DateOffset(months=int(sample_window_months))
    rows: list[HeldActionTrainingSampleRow] = []
    by_trader_counts = {str(trader): 0 for trader in selected_traders}
    by_root_counts: dict[str, int] = {}
    scanned_dates = 0
    for reports_root in reports_roots:
        date_dirs = sorted([path for path in reports_root.glob("*") if path.is_dir()], key=lambda item: item.name)
        for date_dir in date_dirs:
            try:
                as_of_ts = pd.Timestamp(str(date_dir.name)).normalize()
            except (TypeError, ValueError):
                continue
            if as_of_ts < cutoff_ts:
                continue
            scanned_dates += 1
            report = generate_held_action_score_report(
                input_root=runtime_dir,
                output_root=runtime_dir,
                reports_root=reports_root,
                as_of_date=str(date_dir.name),
                write=False,
                action_preview_limit=None,
                evidence_mode="diagnostic",
            )
            per_trader = _dict_or_empty(report.get("per_trader"))
            for trader_type in selected_traders:
                trader_payload = _dict_or_empty(per_trader.get(trader_type))
                actions = _list_or_empty(trader_payload.get("actions"))
                for action_row in actions:
                    if not isinstance(action_row, dict):
                        continue
                    rows.append(
                        {
                            "reports_root": reports_root.as_posix(),
                            "as_of_date": str(date_dir.name),
                            "trader_type": trader_type,
                            "action_row": dict(action_row),
                        }
                    )
                    by_trader_counts[trader_type] = int(by_trader_counts.get(trader_type) or 0) + 1
                    by_root_counts[reports_root.as_posix()] = int(by_root_counts.get(reports_root.as_posix()) or 0) + 1
    return rows, {
        "sample_window_months": int(sample_window_months),
        "reports_root_count": int(len(reports_roots)),
        "scanned_date_count": int(scanned_dates),
        "row_count": int(len(rows)),
        "by_trader_counts": by_trader_counts,
        "by_reports_root_counts": by_root_counts,
        "strength_explanation_contract_readiness": _summarise_strength_explanation_contract_readiness(rows),
        "learning_intent_successor_candidate_readiness": _summarise_learning_intent_successor_candidate_readiness(rows),
        "learning_intent_independent_producer_shadow_readiness": (
            _summarise_learning_intent_independent_producer_shadow_readiness(rows)
        ),
    }


def _summarise_strength_explanation_contract_readiness(
    rows: list[HeldActionTrainingSampleRow],
) -> StrengthExplanationContractReadiness:
    required_fields = [
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
    ]
    sample_count = 0
    ready_count = 0
    legacy_value_count = 0
    missing_by_field = {field: 0 for field in required_fields}
    by_trader_ready: dict[str, int] = {}
    by_trader_total: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        action_row = _dict_or_empty(row.get("action_row"))
        trader_type = str(row.get("trader_type") or action_row.get("trader_type") or "").strip().lower()
        sample_count += 1
        if trader_type:
            by_trader_total[trader_type] = int(by_trader_total.get(trader_type) or 0) + 1
        contract = _dict_or_empty(action_row.get("strength_explanation_contract"))
        field_values = {
            field: str(action_row.get(field) or contract.get(field) or "").strip()
            for field in required_fields
        }
        for field, value in field_values.items():
            if not value:
                missing_by_field[field] = int(missing_by_field.get(field) or 0) + 1
        row_ready = all(field_values.values())
        if row_ready:
            ready_count += 1
            if trader_type:
                by_trader_ready[trader_type] = int(by_trader_ready.get(trader_type) or 0) + 1
        signal_metrics = _dict_or_empty(action_row.get("signal_metrics"))
        if action_row.get("confidence_0_1") is not None or signal_metrics.get("raw_strength") is not None:
            legacy_value_count += 1
    return {
        "status": "owner_source_contract_read_ready" if sample_count > 0 and ready_count == sample_count else "partial_or_missing_owner_source_contract",
        "sample_count": int(sample_count),
        "owner_source_ready_count": int(ready_count),
        "legacy_strength_value_count": int(legacy_value_count),
        "required_owner_source_fields": required_fields,
        "missing_by_field": missing_by_field,
        "by_trader_ready_count": by_trader_ready,
        "by_trader_sample_count": by_trader_total,
        "old_strength_values_still_required": True,
        "feature_cols_or_labels_changed": False,
        "behavior_change_allowed": False,
    }


def _summarise_learning_intent_successor_candidate_readiness(
    rows: list[HeldActionTrainingSampleRow],
) -> LearningIntentSuccessorCandidateReadiness:
    sample_count = 0
    readable_count = 0
    complete_count = 0
    used_for_behavior_count = 0
    by_trader_readable: dict[str, int] = {}
    by_trader_total: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        action_row = _dict_or_empty(row.get("action_row"))
        trader_type = str(row.get("trader_type") or action_row.get("trader_type") or "").strip().lower()
        sample_count += 1
        if trader_type:
            by_trader_total[trader_type] = int(by_trader_total.get(trader_type) or 0) + 1
        trace = _dict_or_empty(action_row.get("learning_intent_successor_candidate_readonly_trace"))
        if str(trace.get("status") or "") == "readable_not_released":
            readable_count += 1
            if trader_type:
                by_trader_readable[trader_type] = int(by_trader_readable.get(trader_type) or 0) + 1
        if bool(trace.get("candidate_sample_complete")):
            complete_count += 1
        if bool(trace.get("used_for_behavior")):
            used_for_behavior_count += 1
    return {
        "status": "readonly_candidate_read_ready" if sample_count > 0 and readable_count == sample_count else "partial_or_missing_readonly_candidate",
        "sample_count": int(sample_count),
        "readonly_candidate_readable_count": int(readable_count),
        "candidate_sample_complete_count": int(complete_count),
        "used_for_behavior_count": int(used_for_behavior_count),
        "consumer": "held_action_shadow_training_samples",
        "contract_id": "rebalance_scheduler_intent_adapter_candidate_v1",
        "release_allowed_now": False,
        "old_rl_intent_fields_still_required": True,
        "feature_cols_or_labels_changed": False,
        "reward_observation_action_space_training_label_changed": False,
        "behavior_change_allowed": False,
        "by_trader_readable_count": by_trader_readable,
        "by_trader_sample_count": by_trader_total,
    }


def _summarise_learning_intent_independent_producer_shadow_readiness(
    rows: list[HeldActionTrainingSampleRow],
) -> LearningIntentIndependentProducerShadowReadiness:
    sample_count = 0
    readable_count = 0
    complete_count = 0
    used_for_behavior_count = 0
    forbidden_source_present_count = 0
    by_trader_readable: dict[str, int] = {}
    by_trader_total: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        action_row = _dict_or_empty(row.get("action_row"))
        trader_type = str(row.get("trader_type") or action_row.get("trader_type") or "").strip().lower()
        sample_count += 1
        if trader_type:
            by_trader_total[trader_type] = int(by_trader_total.get(trader_type) or 0) + 1
        trace = _dict_or_empty(action_row.get("learning_intent_independent_producer_shadow_trace"))
        if str(trace.get("status") or "") == "independent_producer_shadow_readable_not_released":
            readable_count += 1
            if trader_type:
                by_trader_readable[trader_type] = int(by_trader_readable.get(trader_type) or 0) + 1
        if bool(trace.get("candidate_sample_complete")):
            complete_count += 1
        if bool(trace.get("used_for_behavior")):
            used_for_behavior_count += 1
        if bool(trace.get("forbidden_sources_present")) or bool(trace.get("forbidden_sources_used")):
            forbidden_source_present_count += 1
    return {
        "status": (
            "independent_shadow_read_ready"
            if sample_count > 0 and readable_count == sample_count
            else "partial_or_missing_independent_shadow"
        ),
        "sample_count": int(sample_count),
        "independent_shadow_readable_count": int(readable_count),
        "candidate_sample_complete_count": int(complete_count),
        "used_for_behavior_count": int(used_for_behavior_count),
        "forbidden_source_present_count": int(forbidden_source_present_count),
        "consumer": "held_action_shadow_training_samples",
        "contract_id": "learning_intent_independent_producer_shadow_v1",
        "release_allowed_now": False,
        "old_rl_intent_fields_still_required": True,
        "feature_cols_or_labels_changed": False,
        "reward_observation_action_space_training_label_changed": False,
        "behavior_change_allowed": False,
        "by_trader_readable_count": by_trader_readable,
        "by_trader_sample_count": by_trader_total,
    }


def _safe_value(value: object) -> float:
    try:
        if not isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return 0.0
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return float(out) if np.isfinite(out) else 0.0


def _policy_name_for_trader(trader_type: str) -> str:
    _, diag = compute_held_action_sample_weight(trader_type=trader_type, action_hint="keep", label_score_0_1=0.5)
    return str(diag.get("policy") or "uniform_v1")


def _write_training_summary(*, runtime_dir: Path, payload: JsonDict, history_keep_runs: int) -> None:
    last_path = runtime_dir / "tmp" / "held_action_shadow_training_last.json"
    history_dir = runtime_dir / "tmp" / "held_action_shadow_training_history"
    safe_write_json(last_path, payload)
    history_name = f"{str(payload.get('generated_at') or datetime.now().isoformat()).replace(':', '').replace('+', '_')}_held_action_shadow_training.json"
    safe_write_json(history_dir / history_name, payload)
    prune_history_dir(history_dir, int(max(1, history_keep_runs)))


def _resolve_model_readiness(*, success: bool, row_count: int, min_rows: int, status: str) -> str:
    if bool(success):
        return HELD_ACTION_MODEL_READINESS_TRAINED
    if str(status or "").strip() == "stale_previous_version_kept":
        return "stale_previous_version_kept"
    if int(row_count) < int(min_rows):
        return HELD_ACTION_MODEL_READINESS_INSUFFICIENT
    return "pending_training"


def _resolve_previous_artifact_path(
    *,
    runtime_dir: Path,
    previous_training_metadata: Mapping[str, object] | None,
) -> Path | None:
    raw_path = str((previous_training_metadata or {}).get("held_action_shadow_artifact_path") or "").strip()
    if not raw_path:
        return None
    path = Path(raw_path)
    candidates = [path, runtime_dir / path, runtime_dir.parent / path]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def train_held_action_shadow_supervised(
    *,
    runtime_dir: Path,
    model_dir: Path,
    reports_roots: list[Path],
    job_id: str,
    selected_traders: list[str] | None = None,
    sample_window_months: int = DEFAULT_SAMPLE_WINDOW_MONTHS,
    min_train_rows_per_trader: int = DEFAULT_MIN_TRAIN_ROWS_PER_TRADER,
    history_keep_successful: int = DEFAULT_HISTORY_KEEP_SUCCESSFUL,
    history_keep_runs: int = DEFAULT_HISTORY_KEEP_RUNS,
    previous_training_metadata: Mapping[str, object] | None = None,
) -> JsonDict:
    try:
        from sklearn.linear_model import Ridge  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
        from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
        from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped]  # Upstream has no py.typed marker.
    except (ImportError, ModuleNotFoundError) as exc:  # pragma: no cover
        previous_shadow = _resolve_previous_shadow_metadata(previous_training_metadata)
        return {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": f"sklearn_unavailable:{exc}",
            "resolved_shadow_metadata": previous_shadow,
        }

    resolved_traders = [
        str(item).strip().lower()
        for item in list(selected_traders or DEFAULT_SELECTED_TRADERS)
        if str(item).strip()
    ]
    sample_rows, sample_stats = _collect_training_rows(
        runtime_dir=runtime_dir,
        reports_roots=list(reports_roots),
        selected_traders=resolved_traders,
        sample_window_months=int(sample_window_months),
    )
    by_trader_rows: dict[str, list[HeldActionTrainingSampleRow]] = {trader: [] for trader in resolved_traders}
    for row in sample_rows:
        by_trader_rows[str(row.get("trader_type") or "")].append(row)

    trained_at = datetime.now().isoformat()
    artifact_dir = runtime_dir / "held_action_shadow_supervised"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    models_out_dir = model_dir / "held_action_shadow_supervised"
    models_out_dir.mkdir(parents=True, exist_ok=True)
    trained_models: JsonRows = []
    successful_traders: list[str] = []
    model_readiness_by_trader: dict[str, str] = {}
    fallback_reason_by_trader: dict[str, str] = {}

    for trader_type in resolved_traders:
        trader_rows = list(by_trader_rows.get(trader_type) or [])
        feature_rows: JsonRows = []
        labels: list[float] = []
        weights: list[float] = []
        label_spec: JsonDict | None = None
        action_distribution: dict[str, int] = {}
        target_shaping_summary = {
            "applied_count": 0,
            "exit_applied_count": 0,
            "reduce_applied_count": 0,
            "max_weight_multiplier": 1.0,
        }
        for sample in trader_rows:
            action_row = _dict_or_empty(sample.get("action_row"))
            symbol = str(action_row.get("symbol") or "").strip()
            as_of_date = str(sample.get("as_of_date") or "").strip()
            if not symbol or not as_of_date:
                continue
            ohlcv_df = load_ohlcv_df_for_shadow(
                symbol=symbol,
                as_of_date=as_of_date,
                forward_days=required_forward_days_for_shadow_label(trader_type),
            )
            if ohlcv_df is None:
                continue
            feature_row = build_held_action_feature_row(
                action_row=action_row,
                trader_type=trader_type,
                as_of_date=as_of_date,
                ohlcv_df=ohlcv_df,
            )
            built_label = build_held_action_shadow_label(
                trader_type=trader_type,
                as_of_date=as_of_date,
                ohlcv_df=ohlcv_df,
            )
            if feature_row is None or built_label is None:
                continue
            label_score, label_meta = built_label
            formal_action_hint = str(action_row.get("formal_plan_action_hint") or "").strip().lower()
            label_score, target_shaping_diag = apply_formal_action_hint_target_shaping(
                trader_type=trader_type,
                formal_action_hint=formal_action_hint,
                label_score_0_1=float(label_score),
                label_meta=dict(label_meta or {}),
            )
            action_hint = str(
                action_row.get("formal_plan_action_hint")
                or action_row.get("rule_shadow_action_hint")
                or action_row.get("action_hint")
                or "unknown"
            )
            sample_weight, _weight_diag = compute_held_action_sample_weight(
                trader_type=trader_type,
                action_hint=action_hint,
                label_score_0_1=label_score,
            )
            if bool(target_shaping_diag.get("applied")):
                weight_multiplier = _safe_value(target_shaping_diag.get("weight_multiplier")) or 1.0
                sample_weight = float(
                    np.clip(
                        float(sample_weight) * weight_multiplier,
                        0.25,
                        2.5,
                    )
                )
                target_shaping_summary["applied_count"] = int(target_shaping_summary.get("applied_count") or 0) + 1
                if formal_action_hint == "exit":
                    target_shaping_summary["exit_applied_count"] = int(target_shaping_summary.get("exit_applied_count") or 0) + 1
                elif formal_action_hint == "reduce":
                    target_shaping_summary["reduce_applied_count"] = int(target_shaping_summary.get("reduce_applied_count") or 0) + 1
                target_shaping_summary["max_weight_multiplier"] = float(
                    max(
                        _safe_value(target_shaping_summary.get("max_weight_multiplier")) or 1.0,
                        weight_multiplier,
                    )
                )
            feature_rows.append({**dict(feature_row), "symbol": symbol, "as_of_date": as_of_date})
            labels.append(float(label_score))
            weights.append(float(sample_weight))
            action_distribution[action_hint] = int(action_distribution.get(action_hint) or 0) + 1
            label_spec = dict(label_meta)

        feature_cols = default_feature_cols_for_trader(trader_type, feature_rows)
        policy_name = _policy_name_for_trader(trader_type)
        if len(feature_rows) < int(min_train_rows_per_trader):
            model_readiness_by_trader[trader_type] = HELD_ACTION_MODEL_READINESS_INSUFFICIENT
            fallback_reason_by_trader[trader_type] = "insufficient_samples"
            trained_models.append(
                {
                    "trader_type": trader_type,
                    "success": False,
                    "model_readiness": HELD_ACTION_MODEL_READINESS_INSUFFICIENT,
                    "error": "insufficient_rows",
                    "row_count": int(len(feature_rows)),
                    "required_min_rows": int(min_train_rows_per_trader),
                    "action_distribution": action_distribution,
                    "formal_hint_target_shaping_summary": dict(target_shaping_summary),
                    "sample_weight_policy": policy_name,
                    "sample_weight_summary": summarise_sample_weights(weights),
                }
            )
            continue

        frame = pd.DataFrame(feature_rows).sort_values(["as_of_date", "symbol"], ascending=[True, True])
        X = np.asarray(
            [[_safe_value(frame.iloc[row_idx].get(col)) for col in feature_cols] for row_idx in range(len(frame))],
            dtype=float,
        )
        y = np.asarray(labels, dtype=float)
        sample_weights = np.asarray(weights, dtype=float)
        split = max(1, int(len(y) * 0.8))
        if split >= len(y):
            split = max(1, len(y) - 1)
        X_train, y_train = X[:split], y[:split]
        X_val, y_val = X[split:], y[split:]
        w_train = sample_weights[:split]

        pipe = Pipeline(
            steps=[
                ("scaler", StandardScaler(with_mean=True, with_std=True)),
                ("model", Ridge(alpha=1.0)),
            ]
        )
        pipe.fit(X_train, y_train, model__sample_weight=w_train)
        y_pred = pipe.predict(X_val) if len(y_val) > 0 else np.asarray([], dtype=float)
        all_pred = pipe.predict(X)
        corr = 0.0
        if len(y_val) >= 2:
            try:
                corr = float(np.corrcoef(y_val, y_pred)[0, 1])
            except (FloatingPointError, TypeError, ValueError, IndexError):
                corr = 0.0
        model_path = models_out_dir / f"{trader_type}__{job_id}.pkl"
        with model_path.open("wb") as f:
            pickle.dump(
                {
                    "pipeline": pipe,
                    "feature_cols": feature_cols,
                    "trader_type": trader_type,
                    "trained_at": trained_at,
                    "design_version": HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
                    "feature_set_version": HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
                    "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
                    "label_spec": dict(label_spec or {}),
                    "score_calibration": build_score_calibration(all_pred),
                    "action_distribution": action_distribution,
                    "formal_hint_target_shaping_summary": dict(target_shaping_summary),
                    "sample_weight_policy": policy_name,
                    "sample_weight_summary": summarise_sample_weights(weights),
                },
                f,
            )
        successful_traders.append(trader_type)
        model_readiness_by_trader[trader_type] = HELD_ACTION_MODEL_READINESS_TRAINED
        fallback_reason_by_trader[trader_type] = ""
        trained_models.append(
            {
                "trader_type": trader_type,
                "success": True,
                "model_readiness": HELD_ACTION_MODEL_READINESS_TRAINED,
                "row_count": int(len(y)),
                "train_count": int(len(y_train)),
                "val_count": int(len(y_val)),
                "validation_corr": float(corr),
                "label_mean": float(np.mean(y)) if len(y) else 0.0,
                "label_std": float(np.std(y)) if len(y) else 0.0,
                "feature_cols": list(feature_cols),
                "label_spec": dict(label_spec or {}),
                "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
                "model_path": model_path.as_posix(),
                "action_distribution": action_distribution,
                "formal_hint_target_shaping_summary": dict(target_shaping_summary),
                "sample_weight_policy": policy_name,
                "sample_weight_summary": summarise_sample_weights(weights),
                "score_calibration": build_score_calibration(all_pred),
            }
        )

    previous_shadow = _resolve_previous_shadow_metadata(previous_training_metadata)
    if not successful_traders:
        out: JsonDict = {
            "success": False,
            "status": "stale_previous_version_kept" if previous_shadow else "supervised_shadow_train_failed_keep_current",
            "error": "no_held_action_shadow_models_trained",
            "resolved_shadow_metadata": previous_shadow,
            "sample_stats": sample_stats,
            "models": trained_models,
            "model_readiness_by_trader": {
                trader: model_readiness_by_trader.get(trader, "pending_training")
                for trader in resolved_traders
            },
            "fallback_reason_by_trader": {
                trader: fallback_reason_by_trader.get(trader, "")
                for trader in resolved_traders
            },
        }
        _write_training_summary(
            runtime_dir=runtime_dir,
            payload={**out, "generated_at": trained_at, "job_id": str(job_id)},
            history_keep_runs=int(history_keep_runs),
        )
        return out

    artifact_path = artifact_dir / f"{datetime.now().date().isoformat()}_held_action_shadow_manifest__{job_id}.json"
    artifact_rel = runtime_relative(artifact_path, runtime_dir=runtime_dir)
    shadow_metadata = _build_success_shadow_metadata(job_id=job_id, artifact_path=artifact_rel, trained_at=trained_at)
    artifact_payload: JsonDict = {
        "timestamp": trained_at,
        "job_id": str(job_id),
        "source_mode": DEFAULT_HELD_ACTION_SOURCE_MODE_SUPERVISED,
        "design_version": HELD_ACTION_SHADOW_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": HELD_ACTION_SHADOW_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": HELD_ACTION_SHADOW_SUPERVISED_LABEL_VERSION,
        "sample_window_months": int(sample_window_months),
        "sample_stats": sample_stats,
        "sample_sources": [path.as_posix() for path in reports_roots],
        "sample_count_by_trader": dict(sample_stats.get("by_trader_counts") or {}),
        "models": trained_models,
        "model_readiness_by_trader": {
            trader: model_readiness_by_trader.get(trader, "pending_training")
            for trader in resolved_traders
        },
        "fallback_reason_by_trader": {
            trader: fallback_reason_by_trader.get(trader, "")
            for trader in resolved_traders
        },
        "feature_cols_by_trader": {
            str(item.get("trader_type") or ""): _list_or_empty(item.get("feature_cols"))
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
        "label_spec_by_trader": {
            str(item.get("trader_type") or ""): _dict_or_empty(item.get("label_spec"))
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
        "sample_weight_policy_by_trader": {
            str(item.get("trader_type") or ""): str(item.get("sample_weight_policy") or "")
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
        "sample_weight_summary_by_trader": {
            str(item.get("trader_type") or ""): _dict_or_empty(item.get("sample_weight_summary"))
            for item in trained_models
            if isinstance(item, dict) and bool(item.get("success"))
        },
    }
    safe_write_json(artifact_path, artifact_payload)
    previous_artifact_path = _resolve_previous_artifact_path(
        runtime_dir=runtime_dir,
        previous_training_metadata=previous_training_metadata,
    )
    prune_successful_shadow_artifacts_with_protection(
        artifact_dir=artifact_dir,
        keep_successful=int(max(1, history_keep_successful)),
        protect_manifest_paths=[previous_artifact_path] if previous_artifact_path is not None else [],
    )
    success_out: JsonDict = {
        "success": True,
        "status": "supervised_shadow_trained",
        "error": "",
        "artifact_manifest_path": str(artifact_rel),
        "resolved_shadow_metadata": shadow_metadata,
        "sample_stats": sample_stats,
        "models": trained_models,
        "model_readiness_by_trader": {
            trader: model_readiness_by_trader.get(trader, "pending_training")
            for trader in resolved_traders
        },
        "fallback_reason_by_trader": {
            trader: fallback_reason_by_trader.get(trader, "")
            for trader in resolved_traders
        },
    }
    _write_training_summary(
        runtime_dir=runtime_dir,
        payload={
            **success_out,
            "generated_at": trained_at,
            "job_id": str(job_id),
            "held_action_source_mode": shadow_metadata["held_action_source_mode"],
            "held_action_shadow_version_id": shadow_metadata["held_action_shadow_version_id"],
            "held_action_shadow_label_version": shadow_metadata["held_action_shadow_label_version"],
            "held_action_shadow_artifact_path": shadow_metadata["held_action_shadow_artifact_path"],
            "held_action_shadow_trained_at": shadow_metadata["held_action_shadow_trained_at"],
            "held_action_shadow_status": shadow_metadata["held_action_shadow_status"],
        },
        history_keep_runs=int(history_keep_runs),
    )
    return success_out


__all__ = [
    "DEFAULT_HISTORY_KEEP_RUNS",
    "DEFAULT_HISTORY_KEEP_SUCCESSFUL",
    "DEFAULT_MIN_TRAIN_ROWS_PER_TRADER",
    "DEFAULT_SAMPLE_WINDOW_MONTHS",
    "DEFAULT_SELECTED_TRADERS",
    "discover_default_reports_roots",
    "load_previous_training_summary",
    "train_held_action_shadow_supervised",
]

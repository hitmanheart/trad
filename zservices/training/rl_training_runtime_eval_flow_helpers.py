"""
文件路径：zservices/training/rl_training_runtime_eval_flow_helpers.py
文件名：rl_training_runtime_eval_flow_helpers.py
文件职责：承接 rl_training_runtime 中训练后评估、晋升判定、工件保存与 shadow 产物编排。
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

import numpy as np
import pandas as pd
from stable_baselines3.common.base_class import BaseAlgorithm

from share.contracts.evaluation_contracts import (
    FORMAL_CURRENT_ORDER_REPLAY_MODE,
    POLICY_RAW_ORDER_REPLAY_MODE,
)
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_SERVING_DATE_SEMANTICS,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_SEMANTICS,
)
from zservices.trading.offline_eval_history_source_policy import (
    resolve_offline_eval_artifact_path,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    ROLLING_RESEARCH_SEED_SOURCE,
)
from zservices.trading.replay.index_service import (
    _content_digest_for_file_set,
    build_replay_sector_calibration_timeline,
    generate_production_aligned_replay_report,
    resolve_replay_sector_calibration_inputs,
    resolve_replay_window_coverage_facts,
)
from zservices.training.rl_serving_runtime_observation import (
    use_bound_serving_policy_snapshot,
    use_bound_serving_risk_snapshot,
)
from zservices.training.rl_training_runtime_data import (
    _validate_stage2_daily_selector_projection,
)
from zservices.training.rl_training_runtime_eval import (
    RESEARCH_EXECUTION_TRACE_MAX_ROWS,
    _build_eval_diagnostics_contexts,
    _build_eval_result_payload_from_context,
    _build_eval_summary_payload,
    _build_eval_symbol_maps,
    _extract_eval_reset_symbol_and_update_touched,
    _merge_eval_step_diagnostics_outcome,
    _record_eval_episode_completion,
    _record_eval_runtime_timing_metadata,
    _record_eval_step_info_diagnostics,
)
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _apply_post_eval_reward_diagnostics_metadata,
    _build_learning_fields_shadow_error_summary,
    _build_promotion_compare_window_payload,
    _log_post_eval_gate_warnings,
    _raise_if_learning_fields_shadow_failed,
    _resolve_learning_fields_shadow_readiness,
)
from zservices.training.rl_training_runtime_feature_runtime_helpers import (
    _build_post_eval_gate_and_compare_payloads,
)
from zservices.training.rl_training_runtime_metadata import (
    _build_artifact_save_metadata_payload,
    _build_completed_manifest_metrics,
    _build_completed_manifest_stages,
    _build_env_cost_proxy_notes,
    _build_optimization_summary_line,
    _update_observation_and_vector_env_consistency,
)
from zservices.training.rl_training_runtime_observation import (
    _CONTINUOUS_ACTION_EDGE_EPSILON,
    _SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
    _SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
    _SEAT_ENV_FAMILY_ID,
    _ActionSpaceEnvLike,
    _assert_env_matches_action_space_identity,
    _assert_env_matches_observation_contract,
    _build_action_space_identity,
    _ObservationEnvLike,
)
from zservices.training.rl_training_runtime_promotion import (
    _apply_observation_schema_lifecycle_promotion_guard,
    _build_compare_formula_payload,
    _compute_compare_score,
    _evaluate_promotion_decision,
)
from zservices.training.rl_training_runtime_schedule import (
    _apply_temporal_oos_qualification,
    _resolve_recent_fair25d_freshness_status,
    _resolve_sector_calibration_temporal_status,
    build_policy_raw_qualification_facts,
    build_training_selection_identity as _build_selection_identity,
    extract_policy_raw_consensus_identity,
    market_env_versions_available_at_cutoff,
    resolve_policy_raw_bound_market_env_digest,
    resolve_policy_raw_sector_calibration_digest,
    resolve_recent_policy_raw_market_env_pit_digest,
    validate_cross_seed_training_input_identity,
    validate_formal_reference_paired_input_digests as _validate_formal_reference_paired_input_digests,
)
from zservices.training.rl_training_runtime_training_setup_helpers import (
    ReplayServingProfile,
    _build_symbol_frame_map_content_digest,
    _validate_formal_repeat_prepared_data_identity,
    bind_policy_raw_lane_identity,
    bind_policy_raw_risk_config_snapshot,
    bind_policy_raw_snapshot_input_receipt,
    build_replay_bound_market_env_identities_from_profiles,
    build_replay_sector_calibration_identity,
    freeze_replay_bound_market_env_inputs,
    hold_training_snapshot_read_lease,
    read_policy_raw_snapshot_input_receipt,
    resolve_policy_raw_sidecar_cost_model_snapshot,
    resolve_policy_raw_sidecar_lane_identity,
    resolve_policy_raw_sidecar_risk_snapshot,
    resolve_policy_raw_sidecar_snapshot_receipt,
    resolve_replay_sector_calibration_profile,
    resolve_replay_serving_switches,
)

if TYPE_CHECKING:
    from zinfra.di.container import Container

JsonDict = dict[str, object]
FrameMap = Mapping[str, pd.DataFrame]
_TASK_ALIGNED_DYNAMIC_EVAL_MODE = "task_aligned_dynamic_single_trajectory_v1"
_SELECTOR_DAILY_HELD_FIRST_POLICY = "selector_daily_held_first_v1"


class _TrainingManifest(Protocol):
    metadata: JsonDict
    warm_start: JsonDict
    stages: JsonDict


class _BuildTrainingEnvFn(Protocol):
    def __call__(
        self,
        *,
        symbol_to_df: dict[str, pd.DataFrame],
        seed: int,
        **kwargs: object,
    ) -> _EvalEnvLike: ...


class _EvalEnvLike(Protocol):
    def reset(self, *, seed: int | None = None) -> tuple[object, object]: ...

    def step(self, action: object) -> tuple[object, object, bool, bool, object]: ...

    def close(self) -> None: ...


class _NormalizeActionIdsFn(Protocol):
    def __call__(self, action: object, *, max_action_id: int) -> Sequence[int]: ...


class _ClipSymbolMapToRecentWindowFn(Protocol):
    def __call__(
        self,
        symbol_to_df: FrameMap,
        *,
        keep_days: int,
        min_rows_required: int,
    ) -> tuple[dict[str, pd.DataFrame], object]: ...


class _WarningLogger(Protocol):
    def warning(self, msg: str, *args: object) -> None: ...


class _ArtifactStore(Protocol):
    def save_model(
        self,
        *,
        model_key: str,
        model_obj: object,
        metadata: dict[str, object] | None = None,
    ) -> str: ...

    def update_metadata(
        self,
        *,
        artifact_id: str,
        metadata: Mapping[str, object],
    ) -> None: ...


def _bootstrap_replay_services_for_sidecar() -> Container:
    """Configure replay facades when the sidecar runs inside a training process.

    The normal replay CLI performs this bootstrap itself.  Formal-reference
    sidecars are invoked directly from the RL runtime, so they must use the
    same composition root before resolving calendar and other compatibility
    facades.
    """
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    container = get_container()
    bootstrap_services(container)
    return container


def _ensure_replay_services_configured_for_sidecar() -> None:
    """Reuse the process composition root, bootstrapping it only when needed."""
    from zservices.trading.calendar_service import get_calendar_service

    try:
        get_calendar_service()
    except RuntimeError as exc:
        if "TradingCalendarService 尚未由组合根配置" not in str(exc):
            raise
        container = _bootstrap_replay_services_for_sidecar()
        try:
            get_calendar_service()
        except RuntimeError as retry_exc:
            if "TradingCalendarService 尚未由组合根配置" not in str(retry_exc):
                raise
            # ServiceBootstrap may short-circuit an already-marked container;
            # re-run the same cross-layer composition root only when the facade
            # is still genuinely unconfigured.
            from bootstrap_app_services import register_di_lifecycle_services

            register_di_lifecycle_services(container)
            get_calendar_service()


class _AlgoClassLike(Protocol):
    __name__: str


class PostTrainingEvalFlowResult(TypedDict):
    meta: JsonDict
    optimization_context: JsonDict
    eval_metrics: JsonDict
    recent_eval_metrics: JsonDict
    trader_window_eval_metrics: dict[str, JsonDict]
    trader_window_band_eval_metrics: dict[str, JsonDict]
    reward_decomposition_report: JsonDict
    reward_knob_influence_audit: JsonDict
    quality_passed: bool
    quality_reasons: list[str]
    quality_gate_payload: JsonDict
    evidence_gate: JsonDict
    member_snapshot_fallback_used: bool
    member_snapshot_earliest_anchor_used: bool
    challenger_compare_summary: JsonDict
    challenger_compare_score: float
    compare_incumbent_candidate: JsonDict | None
    promotion_decision: JsonDict
    bootstrap_incumbent_decision: JsonDict
    artifact_id: str
    final_artifact_metadata: JsonDict
    learning_fields_shadow_path: Path
    learning_fields_shadow_summary: JsonDict
    completed_manifest_stages: JsonDict
    completed_manifest_metrics: JsonDict


class PostArtifactPolicyRawResult(TypedDict):
    executed: bool
    optimization_context: JsonDict
    quality_gate_payload: JsonDict
    evidence_gate: JsonDict
    challenger_compare_summary: JsonDict
    challenger_compare_score: float
    compare_incumbent_candidate: JsonDict | None
    promotion_decision: JsonDict
    bootstrap_incumbent_decision: JsonDict
    final_artifact_metadata: JsonDict


def _dict_value(payload: Mapping[str, object], key: str) -> JsonDict:
    value = payload.get(key)
    return dict(value) if isinstance(value, dict) else {}


def _list_value(payload: Mapping[str, object], key: str) -> list[object]:
    value = payload.get(key)
    return list(value) if isinstance(value, list) else []


def _safe_float_or_none(value: object) -> float | None:
    if not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _optional_metric_delta(challenger: object, incumbent: object) -> float | None:
    challenger_value = _safe_float_or_none(challenger)
    incumbent_value = _safe_float_or_none(incumbent)
    if challenger_value is None or incumbent_value is None:
        return None
    return float(challenger_value - incumbent_value)


def _build_relative_cross_seed_context(
    *,
    meta: Mapping[str, object],
    trader_type: str,
    as_of_date: str,
    seed: int,
    incumbent_candidate: Mapping[str, object] | None,
) -> JsonDict:
    prior = _dict_value(meta, "relative_cross_seed_prior")
    confirmation_required = bool(meta.get("formal_repeat_confirmation_required"))
    if not prior and not confirmation_required:
        return {}
    return {
        "confirmation_required": confirmation_required,
        "promotion_final": bool(meta.get("formal_repeat_promotion_final")),
        "prior": prior,
        "current": {
            "trader_type": str(trader_type),
            "schedule_mode": str(meta.get("schedule_mode") or meta.get("mode") or ""),
            "as_of_date": str(as_of_date),
            "seed": int(seed),
            "repeat_group_id": str(meta.get("repeat_group_id") or ""),
            "repeat_index": int(_int_or_default(meta.get("repeat_index"), 0)),
            "repeat_total": int(_int_or_default(meta.get("repeat_total"), 0)),
            "candidate_snapshot_path": str(meta.get("candidate_snapshot_path") or ""),
            "candidate_snapshot_as_of_date": str(meta.get("candidate_snapshot_as_of_date") or ""),
            "selection_identity": _build_selection_identity(meta=meta),
            "incumbent_artifact_id": str((incumbent_candidate or {}).get("artifact_id") or ""),
        },
    }


def _int_or_default(value: object, default: int) -> int:
    if isinstance(value, int):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return int(default)
    return int(default)


def _runtime_mapping(runtime_context: Mapping[str, object], key: str) -> JsonDict:
    value = runtime_context[key]
    return dict(cast(Mapping[str, object], value))


def _runtime_frame_map(runtime_context: Mapping[str, object], key: str) -> dict[str, pd.DataFrame]:
    return cast(dict[str, pd.DataFrame], _runtime_mapping(runtime_context, key))


def _runtime_str_or_none(runtime_context: Mapping[str, object], key: str) -> str | None:
    value = runtime_context[key]
    return str(value) if isinstance(value, str) else None


def _runtime_path(runtime_context: Mapping[str, object], key: str) -> Path:
    return cast(Path, runtime_context[key])


def _runtime_optional_mapping(runtime_context: Mapping[str, object], key: str) -> JsonDict | None:
    value = runtime_context[key]
    return dict(value) if isinstance(value, Mapping) else None


def _runtime_int(runtime_context: Mapping[str, object], key: str) -> int:
    value = runtime_context[key]
    return int(cast(int | str | bytes | bytearray, value))


def _runtime_float(runtime_context: Mapping[str, object], key: str) -> float:
    value = runtime_context[key]
    return float(cast(float | int | str | bytes | bytearray, value))


def _runtime_float_list(runtime_context: Mapping[str, object], key: str) -> list[float]:
    value = runtime_context[key]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [float(cast(float | int | str | bytes | bytearray, item)) for item in value]
    return []


def _resolve_eval_symbol_map(
    *,
    eval_symbol_map: Mapping[str, object] | None,
    holdout_map_effective: Mapping[str, object],
    fine_map_effective: Mapping[str, object],
) -> JsonDict:
    if isinstance(eval_symbol_map, dict) and eval_symbol_map:
        return dict(eval_symbol_map)
    if isinstance(holdout_map_effective, dict) and holdout_map_effective:
        return dict(holdout_map_effective)
    return dict(fine_map_effective)


def _resolve_eval_episode_contract(
    *,
    requested_eval_episodes: int,
    evaluation_mode: str,
    active_symbol_policy: str,
    eval_symbol_count: int,
    seat_symbol_count: int,
) -> tuple[int, str]:
    requested = max(1, int(requested_eval_episodes))
    if str(evaluation_mode) == _TASK_ALIGNED_DYNAMIC_EVAL_MODE:
        return (
            1,
            "task_aligned_dynamic_single_trajectory;seed_cannot_create_independent_history",
        )
    if (
        requested > 1
        and str(active_symbol_policy) == "episode_static_v1"
        and int(eval_symbol_count) <= int(seat_symbol_count)
    ):
        return (
            1,
            "deterministic_static_symbol_map_fits_seat;seed_cannot_change_eval_universe",
        )
    return requested, "requested_eval_episodes_used"


def _resolve_task_aligned_dynamic_eval_symbol_map(
    *,
    training_env_common_kwargs: Mapping[str, object],
    fine_map_effective: FrameMap,
    meta: Mapping[str, object],
    window_size: int,
    seat_symbol_count: int,
) -> dict[str, pd.DataFrame] | None:
    semantics = _dict_value(meta, "post_training_eval_semantics")
    mode = str(semantics.get("evaluation_mode") or "")
    if mode != _TASK_ALIGNED_DYNAMIC_EVAL_MODE:
        return None
    if (
        str(semantics.get("active_symbol_permutation_policy") or "")
        != _SELECTOR_DAILY_HELD_FIRST_POLICY
    ):
        raise RuntimeError("task_aligned_eval_policy_mismatch")

    raw_rankings = training_env_common_kwargs.get("ranked_symbols_by_date")
    if not isinstance(raw_rankings, Mapping) or not raw_rankings:
        raise RuntimeError("task_aligned_eval_rankings_missing")
    rankings: dict[str, list[str]] = {}
    for raw_date, raw_symbols in raw_rankings.items():
        date_key = str(raw_date or "").strip()
        if not date_key or not isinstance(raw_symbols, list):
            raise RuntimeError("task_aligned_eval_rankings_invalid")
        symbols = [str(symbol or "").strip() for symbol in raw_symbols]
        symbols = [symbol for symbol in symbols if symbol]
        if not symbols:
            raise RuntimeError(f"task_aligned_eval_rankings_empty:{date_key}")
        rankings[date_key] = symbols

    actual_projection = _validate_stage2_daily_selector_projection(
        rankings_by_date=rankings,
        fine_map=fine_map_effective,
        window_size=int(window_size),
        seat_symbol_count=int(seat_symbol_count),
    )
    actual_rankings = actual_projection["rankings_by_date"]
    actual_validation = actual_projection["diagnostics"]
    ordered_union: list[str] = []
    for symbols in actual_rankings.values():
        for symbol in symbols:
            if symbol not in ordered_union:
                ordered_union.append(symbol)

    projection = _dict_value(meta, "stage2_daily_selector_projection")
    if str(projection.get("status") or "") != "ready":
        raise RuntimeError("task_aligned_eval_projection_not_ready")
    validation = _dict_value(projection, "validation")
    required_dates = [
        str(value)
        for value in _list_value(validation, "required_state_dates")
        if str(value)
    ]
    actual_required_dates = [
        str(value)
        for value in _list_value(actual_validation, "required_state_dates")
        if str(value)
    ]
    if not required_dates or actual_required_dates != required_dates:
        raise RuntimeError("task_aligned_eval_required_dates_drift")
    projection_digest = str(validation.get("content_digest") or "")
    actual_projection_digest = str(actual_validation.get("content_digest") or "")
    if (
        not projection_digest
        or actual_projection_digest != projection_digest
        or str(semantics.get("projection_content_digest") or "") != projection_digest
    ):
        raise RuntimeError("task_aligned_eval_projection_digest_drift")

    data_scope = _dict_value(meta, "stage2_daily_selector_data_scope")
    if str(data_scope.get("status") or "") != "ready":
        raise RuntimeError("task_aligned_eval_data_scope_not_ready")
    data_scope_dates = [
        str(value)
        for value in _list_value(data_scope, "required_state_dates")
        if str(value)
    ]
    if data_scope_dates != required_dates:
        raise RuntimeError("task_aligned_eval_data_scope_dates_drift")
    data_scope_trade_dates = [
        str(value)
        for value in _list_value(data_scope, "required_trade_dates")
        if str(value)
    ]
    actual_trade_dates = [
        str(value)
        for value in _list_value(actual_validation, "required_trade_dates")
        if str(value)
    ]
    if data_scope_trade_dates != actual_trade_dates:
        raise RuntimeError("task_aligned_eval_data_scope_trade_dates_drift")
    expected_union = [
        str(value)
        for value in _list_value(data_scope, "candidate_union_symbols")
        if str(value)
    ]
    if not expected_union or ordered_union != expected_union:
        raise RuntimeError("task_aligned_eval_candidate_union_drift")
    if _int_or_default(data_scope.get("candidate_union_symbol_count"), 0) != len(expected_union):
        raise RuntimeError("task_aligned_eval_candidate_union_count_drift")
    available = {str(symbol) for symbol in fine_map_effective}
    missing = [symbol for symbol in expected_union if symbol not in available]
    expected_set = set(expected_union)
    extra = [symbol for symbol in available if symbol not in expected_set]
    if missing or extra:
        raise RuntimeError(
            "task_aligned_eval_fine_map_drift:"
            f"missing={','.join(missing[:8])}:extra={','.join(sorted(extra)[:8])}"
        )
    return {symbol: fine_map_effective[symbol] for symbol in expected_union}


def _read_json_dict(path: Path | None) -> JsonDict:
    if not isinstance(path, Path):
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    from zinfra.utils.atomic_file_writer import AtomicFileWriter

    AtomicFileWriter.write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n", backup=False)


def _resolve_existing_path(path_text: str | Path | None) -> Path | None:
    text = str(path_text or "").strip()
    if not text:
        return None
    candidates = [Path(text)]
    if text.startswith("/app/"):
        candidates.append(Path(text.removeprefix("/app/")))
    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate
        except OSError:
            continue
    return None


def _validate_policy_raw_candidate_manifest_ready(
    *,
    request_payload: Mapping[str, object],
    trader_type: str,
    artifact_id: str,
) -> JsonDict:
    """Recheck candidate lifecycle identity immediately before sidecar replay."""
    base_facts: JsonDict = {
        "trader_type": str(trader_type),
        "artifact_id": str(artifact_id),
        "facts_only": True,
    }

    def _blocked(reason: str, **facts: object) -> JsonDict:
        return {**base_facts, "status": "blocked", "reason": reason, **facts}

    registry_path = _resolve_existing_path(
        str(request_payload.get("trader_rl_serving_registry_override_path") or "")
    )
    if registry_path is None:
        return _blocked("policy_raw_candidate_registry_missing")
    registry_payload = _read_json_dict(registry_path)
    registry_entry = _dict_value(_dict_value(registry_payload, "incumbents"), str(trader_type))
    expected_artifact_id = str(registry_entry.get("artifact_id") or "").strip()
    if expected_artifact_id != str(artifact_id).strip():
        return _blocked(
            "policy_raw_candidate_artifact_identity_mismatch",
            registry_artifact_id=expected_artifact_id,
        )
    return _validate_policy_raw_registry_manifest(
        registry_entry=registry_entry, trader_type=trader_type, artifact_id=artifact_id,
    )


def _validate_policy_raw_registry_manifest(
    *,
    registry_entry: Mapping[str, object],
    trader_type: str,
    artifact_id: str,
) -> JsonDict:
    base_facts: JsonDict = {
        "trader_type": str(trader_type), "artifact_id": str(artifact_id), "facts_only": True,
    }

    def _blocked(reason: str, **facts: object) -> JsonDict:
        return {**base_facts, "status": "blocked", "reason": reason, **facts}

    manifest_path = _resolve_existing_path(str(registry_entry.get("manifest_path") or ""))
    if manifest_path is None:
        return _blocked("policy_raw_candidate_manifest_missing")
    manifest = _read_json_dict(manifest_path)
    manifest_status = str(manifest.get("status") or "missing").strip().lower()
    if manifest_status != "completed":
        return _blocked(
            f"policy_raw_candidate_manifest_not_completed:{trader_type}:{manifest_status}",
            manifest_path=str(manifest_path.as_posix()),
            manifest_status=manifest_status,
        )
    manifest_artifact_id = str(
        _dict_value(_dict_value(manifest, "stages"), "artifact").get("artifact_id") or ""
    ).strip()
    if not manifest_artifact_id:
        return _blocked(
            "policy_raw_candidate_manifest_artifact_identity_missing",
            manifest_path=str(manifest_path.as_posix()),
        )
    requested_artifact_id = str(artifact_id).strip()
    if manifest_artifact_id == requested_artifact_id:
        return {
            **base_facts,
            "status": "ready",
            "reason": "candidate_manifest_completed_and_identity_matched",
            "manifest_path": str(manifest_path.as_posix()),
            "manifest_status": manifest_status,
        }

    metadata = _dict_value(manifest, "metadata")
    migration = _dict_value(metadata, "deterministic_observation_migration")
    registry_migration = _dict_value(registry_entry, "deterministic_observation_migration")
    registry_summary = _dict_value(registry_entry, "summary")
    manifest_signature = _dict_value(metadata, "model_compatibility_signature")
    registry_signature = _dict_value(registry_entry, "signature")
    target_signature = _dict_value(migration, "target_signature")
    equivalence = _dict_value(migration, "equivalence")
    reload_equivalence = _dict_value(migration, "reload_equivalence")
    migration_identity_matches = (
        str(migration.get("status") or "").strip().lower() == "applied"
        and str(migration.get("migration_id") or "").strip()
        == "v10_3_to_v11_full_slot_first_layer_fold_v1"
        and str(migration.get("source_artifact_id") or "").strip() == manifest_artifact_id
        and str(migration.get("retired_source_audit_artifact_id") or "").strip()
        == manifest_artifact_id
        and registry_migration == migration
        and str(registry_summary.get("artifact_id") or "").strip() == requested_artifact_id
        and str(registry_entry.get("updated_at_utc") or "").strip()
        == str(migration.get("applied_at_utc") or "").strip()
        and bool(str(migration.get("applied_at_utc") or "").strip())
        and bool(migration.get("requires_full_active_slots"))
        and migration.get("automatic_fallback_allowed") is False
        and str(equivalence.get("status") or "").strip().lower() == "equivalent"
        and str(reload_equivalence.get("status") or "").strip().lower() == "equivalent"
        and bool(target_signature)
        and target_signature == manifest_signature
        and target_signature == registry_signature
    )
    if migration_identity_matches:
        return {
            **base_facts,
            "status": "ready",
            "reason": "candidate_manifest_completed_and_migration_identity_matched",
            "manifest_path": str(manifest_path.as_posix()),
            "manifest_status": manifest_status,
            "manifest_artifact_id": manifest_artifact_id,
            "published_artifact_id": requested_artifact_id,
            "migration_id": str(migration.get("migration_id") or ""),
        }
    return _blocked(
        "policy_raw_candidate_manifest_artifact_identity_mismatch",
        manifest_path=str(manifest_path.as_posix()),
        manifest_artifact_id=manifest_artifact_id,
    )


def _find_policy_raw_incumbent_manifest_conflict(
    incumbents: Mapping[str, object],
    trader_types: Sequence[str],
) -> JsonDict:
    for trader_type in trader_types:
        entry = _dict_value(incumbents, trader_type)
        artifact_id = str(entry.get("artifact_id") or "").strip()
        if not artifact_id:
            continue
        check = _validate_policy_raw_registry_manifest(
            registry_entry=entry, trader_type=trader_type, artifact_id=artifact_id,
        )
        if check.get("reason") == "policy_raw_candidate_manifest_artifact_identity_mismatch":
            return {**check, "reason": "policy_raw_incumbent_manifest_artifact_identity_mismatch"}
    return {}


def _normalize_calendar_date_text(value: object) -> str:
    text = str(value or "").strip()
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


def _resolve_formal_reference_trading_days(*, as_of_date: str, horizon_days: int = 25) -> list[str]:
    try:
        raw_date = _normalize_calendar_date_text(as_of_date)
        end_day = date.fromisoformat(raw_date)
    except ValueError:
        return []
    from zservices.trading.calendar_service import get_calendar_service

    calendar_start = (end_day - timedelta(days=max(90, int(horizon_days) * 4))).isoformat()
    try:
        trading_days = get_calendar_service().get_trading_dates(
            start_date=str(calendar_start),
            end_date=raw_date,
        )
    except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
        trading_days = []

    normalized: list[str] = []
    for item in trading_days:
        try:
            normalized.append(pd.Timestamp(str(item)).date().isoformat())
        except (TypeError, ValueError):
            continue
    normalized = sorted(set(normalized))
    selected = normalized[-int(horizon_days) :]
    if len(selected) == int(horizon_days) and selected[-1] == raw_date:
        return selected

    # The scheduled training CLI intentionally does not construct DI services.
    # A partially initialized provider can also return an empty result. In either
    # case, reuse the project trading-calendar SSOT instead of treating a missing
    # DI result as evidence that the fair window is unavailable.
    relative_calendar_path = Path("trad_data") / "unified" / "trading_calendar.csv"
    repository_calendar_path = Path(__file__).resolve().parents[2] / relative_calendar_path
    calendar_paths = list(dict.fromkeys((relative_calendar_path, repository_calendar_path)))
    calendar_frame: pd.DataFrame | None = None
    for calendar_path in calendar_paths:
        try:
            candidate_frame = pd.read_csv(calendar_path, dtype=str)
        except (OSError, ValueError, TypeError):
            continue
        if not candidate_frame.empty:
            calendar_frame = candidate_frame
            break
    if calendar_frame is None:
        return []
    try:
        date_column = next(
            (column for column in ("trade_date", "date", "cal_date") if column in calendar_frame.columns),
            "",
        )
        if not date_column:
            return []
        if "is_open" in calendar_frame.columns:
            calendar_frame = calendar_frame[calendar_frame["is_open"].astype(str).str.strip() == "1"]
        start_ymd = str(calendar_start).replace("-", "")
        end_ymd = raw_date.replace("-", "")
        trading_days = [item for item in calendar_frame[date_column].dropna().astype(str).tolist() if start_ymd <= str(item).replace("-", "")[:8] <= end_ymd]
    except (OSError, ValueError, KeyError, TypeError):
        return []

    normalized = []
    for item in trading_days:
        try:
            normalized.append(pd.Timestamp(str(item)).date().isoformat())
        except (TypeError, ValueError):
            continue
    normalized = sorted(set(normalized))
    selected = normalized[-int(horizon_days) :]
    if len(selected) != int(horizon_days) or selected[-1] != raw_date:
        return []
    return selected


def _resolve_formal_reference_replay_trading_days(
    *,
    evaluation_trading_days: Sequence[str],
) -> list[str]:
    evaluation_days = [str(item).strip() for item in evaluation_trading_days if str(item).strip()]
    if len(evaluation_days) != 25 or evaluation_days != sorted(set(evaluation_days)):
        return []
    resolved = _resolve_formal_reference_trading_days(
        as_of_date=evaluation_days[-1],
        horizon_days=26,
    )
    if len(resolved) == 26 and resolved[1:] == evaluation_days:
        return resolved


    try:
        first_evaluation_day = date.fromisoformat(evaluation_days[0])
    except ValueError:
        return []
    for offset in range(1, 11):
        candidate = (first_evaluation_day - timedelta(days=offset)).isoformat()
        previous = _resolve_formal_reference_trading_days(
            as_of_date=candidate,
            horizon_days=1,
        )
        if previous == [candidate]:
            return [candidate, *evaluation_days]
    return []


def _build_recent_fair25d_scope_facts(
    *,
    metadata: Mapping[str, object],
    evaluation_window_start: str,
    evaluation_end_date: str,
    selection_policy: str,
) -> JsonDict:
    """Bind F25D freshness to the run's successful data preflight and calendar."""
    end_text = _normalize_calendar_date_text(evaluation_end_date)
    preflight = _dict_value(metadata, "recent_fair25d_preflight")
    latest_text = _normalize_calendar_date_text(metadata.get("recent_latest_complete_trade_date"))
    training_as_of_date = _normalize_calendar_date_text(metadata.get("as_of_date"))
    facts: JsonDict = {
        "freshness_status": "unavailable",
        "preflight_status": str(preflight.get("status") or "").strip().lower(),
        "evaluation_end": end_text,
        "evaluation_window_start": str(evaluation_window_start or "").strip(),
        "training_as_of_date": training_as_of_date,
        "latest_mature_trading_day": latest_text,
        "max_trading_day_lag": 3,
        "selection_policy": str(selection_policy or ""),
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "facts_only": True,
    }
    if (
        str(preflight.get("status") or "").strip().lower() != "success"
        or not end_text
        or not latest_text
        or selection_policy != "pre_registered_single_candidate"
    ):
        return facts
    try:
        end_day = date.fromisoformat(end_text)
        latest_day = date.fromisoformat(latest_text)
        if end_day.isoformat() != end_text or latest_day.isoformat() != latest_text or end_day > latest_day:
            return facts
        from zservices.trading.calendar_service import get_calendar_service

        dates = get_calendar_service().get_trading_dates(start_date=end_text, end_date=latest_text)
        normalized = sorted({pd.Timestamp(str(item)).date().isoformat() for item in dates})
    except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
        normalized = []
        for calendar_path in (
            Path("trad_data") / "unified" / "trading_calendar.csv",
            Path(__file__).resolve().parents[2] / "trad_data" / "unified" / "trading_calendar.csv",
        ):
            try:
                frame = pd.read_csv(calendar_path, dtype=str)
                date_column = next(
                    (column for column in ("trade_date", "date", "cal_date") if column in frame.columns),
                    "",
                )
                if not date_column:
                    continue
                if "is_open" in frame.columns:
                    frame = frame[frame["is_open"].astype(str).str.strip() == "1"]
                start_ymd = end_text.replace("-", "")
                end_ymd = latest_text.replace("-", "")
                values = frame[date_column].dropna().astype(str).str.replace("-", "", regex=False)
                normalized = sorted(
                    {
                        pd.Timestamp(value).date().isoformat()
                        for value in values
                        if start_ymd <= value[:8] <= end_ymd
                    }
                )
                if normalized:
                    break
            except (OSError, TypeError, ValueError, KeyError):
                continue
        if not normalized:
            return facts
    if not normalized or normalized[0] != end_text or normalized[-1] != latest_text:
        return facts
    lag = len(normalized) - 1
    window_start = str(evaluation_window_start or "").strip()
    try:
        start_day = date.fromisoformat(window_start)
        training_day = date.fromisoformat(training_as_of_date)
        temporal_status = (
            "ok"
            if start_day.isoformat() == window_start
            and training_day.isoformat() == training_as_of_date
            and start_day > training_day
            else "research_current_overlap"
        )
    except ValueError:
        temporal_status = "unavailable"
    facts.update({
        "freshness_status": "ok" if lag <= 3 else "stale",
        "trading_day_lag": int(lag),
        "calendar_trading_days": normalized,
        "temporal_status": temporal_status,
    })
    return facts


@dataclass(frozen=True)
class RecentFair25dWindow:
    replay_days: tuple[str, ...]
    scope_facts: JsonDict
    sector_calibration: JsonDict = dataclasses.field(default_factory=dict)
    cost_model_snapshot: JsonDict | None = None
    bound_market_env: JsonDict = dataclasses.field(default_factory=dict)


def _resolve_recent_fair25d_request_window(
    *,
    metadata: Mapping[str, object],
    relative_cross_seed_prior: Mapping[str, object] | None,
) -> RecentFair25dWindow | None:
    """Resolve a new recent window, or keep the exact request frozen by seed 1."""
    if relative_cross_seed_prior is not None:
        compare = _dict_value(relative_cross_seed_prior, "policy_raw_compare")
        if (
            compare.get("promotion_metric_scope") != "recent_fair25d"
            or _resolve_recent_fair25d_freshness_status(compare)[0] != "ok"
        ):
            return None
        prior_path = _resolve_existing_path(str(compare.get("request_path") or ""))
        if prior_path is None:
            return None
        request = _read_json_dict(prior_path)
        digest = hashlib.sha256(
            json.dumps(request, ensure_ascii=True, sort_keys=True).encode("utf-8")
        ).hexdigest()
        facts = _dict_value(request, "promotion_metric_scope_facts")
        compare_facts = _dict_value(compare, "promotion_metric_scope_facts")
        end = str(compare.get("compare_window_end") or "")
        days = _resolve_formal_reference_trading_days(as_of_date=end, horizon_days=25)
        replay_days = _resolve_formal_reference_replay_trading_days(evaluation_trading_days=days)
        if (
            digest != compare.get("request_sha256")
            or len(days) != 25
            or days != request.get("evaluation_trading_days")
            or len(replay_days) != 26
            or replay_days != request.get("replay_trading_days")
            or replay_days[0] != request.get("replay_preroll_date")
            or days[0] != compare.get("compare_window_start")
            or end != days[-1]
            or end != request.get("evaluation_end_date")
            or _resolve_recent_fair25d_freshness_status({
                "compare_window_start": compare.get("compare_window_start"),
                "compare_window_end": end,
                "promotion_metric_scope_facts": facts,
            })[0] != "ok"
            or any(compare_facts.get(key) != value for key, value in facts.items())
            or request.get("training_as_of_date") != metadata.get("as_of_date")
            or facts.get("training_as_of_date") != request.get("training_as_of_date")
            or metadata.get("evaluation_end_date") not in (None, "", end)
            or metadata.get("evaluation_trading_days") not in (None, days)
        ):
            return None
        sector_calibration = _dict_value(request, "sector_calibration")
        if sector_calibration != _dict_value(compare, "sector_calibration"):
            return None
        if sector_calibration and not resolve_policy_raw_sector_calibration_digest(request):
            return None
        return RecentFair25dWindow(tuple(replay_days), facts, sector_calibration)

    preflight = _dict_value(metadata, "recent_fair25d_preflight")
    end = _normalize_calendar_date_text(preflight.get("latest_complete_trade_date"))
    if (
        preflight.get("status") != "success"
        or not end
        or end != _normalize_calendar_date_text(metadata.get("recent_latest_complete_trade_date"))
    ):
        return None
    days = _resolve_formal_reference_trading_days(as_of_date=end, horizon_days=25)
    if len(days) != 25 or days[-1] != end:
        return None
    facts = _build_recent_fair25d_scope_facts(
        metadata=metadata,
        evaluation_window_start=days[0],
        evaluation_end_date=end,
        selection_policy=str(metadata.get("promotion_candidate_selection_policy") or ""),
    )
    if facts.get("freshness_status") != "ok":
        return None
    replay_days = _resolve_formal_reference_replay_trading_days(evaluation_trading_days=days)
    if len(replay_days) != 26 or replay_days[1:] != days:
        return None
    return RecentFair25dWindow(tuple(replay_days), facts)


def prepare_formal_repeat_recent_fair25d_window(
    *, metadata: Mapping[str, object], trader_type: str, challenger_market_env_enabled: bool,
    runtime_dir: Path = Path("runtime_data"),
) -> tuple[str, RecentFair25dWindow | None]:
    """Check whether the requested first seed can produce recent paired evidence."""
    if (
        metadata.get("promotion_metric_scope") != "recent_fair25d"
        or metadata.get("formal_repeat_confirmation_required") is not True
        or metadata.get("schedule_mode") != "formal"
        or metadata.get("training_release_lane") == "research_only"
        or metadata.get("research_only") is True
        or metadata.get("diagnostic_only") is True
    ):
        return "", None

    from zservices.training.rl_training_runtime_training_setup_helpers import (
        _load_replay_serving_input_profile,
        resolve_replay_market_env_version,
    )

    is_confirmation_seed = metadata.get("formal_repeat_promotion_final") is True
    prior = _dict_value(metadata, "relative_cross_seed_prior") if is_confirmation_seed else None
    window = _resolve_recent_fair25d_request_window(metadata=metadata, relative_cross_seed_prior=prior)
    if window is None:
        return "recent_fair25d_window_unavailable", None
    registry_path = str(metadata.get("frozen_incumbent_registry_path") or "").strip()
    if not registry_path:
        return "frozen_incumbent_registry_missing_or_empty", None
    versions: list[str] = []
    incumbent_profiles: dict[str, ReplayServingProfile] = {}
    try:
        for seat in ("stable", "trend", "opportunistic", "explorer"):
            incumbent, switches = _load_replay_serving_input_profile(
                registry_path=registry_path, trader=seat,
            )
            version = resolve_replay_market_env_version(metadata=incumbent, observation_switches=switches)
            if version is not None:
                versions.append(version)
            incumbent_profiles[seat] = incumbent, switches
        challenger_switches = resolve_replay_serving_switches(
            metadata=metadata, signature=_dict_value(metadata, "model_compatibility_signature"),
        )
        challenger_version = resolve_replay_market_env_version(
            metadata=metadata, observation_switches=challenger_switches,
        )
    except (OSError, TypeError, ValueError, RuntimeError):
        return "policy_raw_bound_market_env_identity_invalid", None
    if trader_type not in incumbent_profiles or (challenger_version is not None) != challenger_market_env_enabled:
        return "policy_raw_bound_market_env_identity_invalid", None
    if challenger_version is not None:
        versions.append(challenger_version)
    plan_day = date.fromisoformat(window.replay_days[0])
    if not market_env_versions_available_at_cutoff(versions=versions, cutoff=plan_day, first_plan_day=plan_day):
        return "policy_raw_bound_market_env_identity_invalid", None
    if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() == "research_iofast":
        try:
            read_policy_raw_snapshot_input_receipt(start_date=window.replay_days[0], end_date=window.replay_days[-1])
        except (OSError, ValueError) as exc:
            return f"policy_raw_start_snapshot_input_unavailable:{exc}", None
    challenger_profiles = {**incumbent_profiles, trader_type: (metadata, challenger_switches)}
    try:
        bound_market_env: JsonDict = dict(build_replay_bound_market_env_identities_from_profiles(
            lane_profiles={"incumbent": incumbent_profiles, "challenger": challenger_profiles},
            plan_dates=window.replay_days,
            bound_frames={},
            allow_research_bound_facts=True,
        ))
    except (OSError, TypeError, ValueError, RuntimeError) as exc:
        return f"policy_raw_start_bound_market_env_unavailable:{exc}", None
    if is_confirmation_seed:
        compare = _dict_value(prior or {}, "policy_raw_compare")
        selector_binding = _dict_value(metadata, "formal_candidate_snapshot_binding")
        if _dict_value(compare, "replay_report") and selector_binding.get("expected_stock_selector_version_id"):
            selector_snapshot = _resolve_formal_reference_current_selector_snapshot_root(
                runtime_dir=runtime_dir,
                formal_candidate_snapshot_binding=selector_binding,
                trading_days=window.replay_days,
                trader_type=trader_type,
                selector_replay_identity=_dict_value(metadata, "selector_replay_identity"),
                relative_cross_seed_prior=prior,
            )
            if selector_snapshot.get("status") != "ok":
                return str(selector_snapshot.get("reason") or "formal_cross_seed_selector_snapshot_validation_failed"), None
        if not resolve_policy_raw_bound_market_env_digest(compare):
            return "policy_raw_prior_bound_market_env_identity_invalid", None
        if bound_market_env != _dict_value(compare, "bound_market_env"):
            return "policy_raw_cross_seed_bound_market_env_identity_mismatch", None
        if not window.sector_calibration:
            return "policy_raw_prior_sector_calibration_identity_invalid", None
        try:
            for lane in ("incumbent", "challenger"):
                resolve_replay_sector_calibration_inputs(
                    identity=_dict_value(window.sector_calibration, lane), plan_dates=window.replay_days,
                )
        except (OSError, ValueError, TypeError) as exc:
            return f"policy_raw_sector_calibration_unavailable:{exc}", None
        return "", replace(window, bound_market_env=bound_market_env)
    try:
        incumbent_bindings: JsonDict = {
            seat: resolve_replay_sector_calibration_profile(metadata=profile, switches=switches)
            for seat, (profile, switches) in incumbent_profiles.items()
        }
        challenger_bindings = {
            **incumbent_bindings,
            trader_type: resolve_replay_sector_calibration_profile(
                metadata=metadata, switches=_dict_value(metadata, "observation_profile_effective_switches"),
            ),
        }
        paired = {"incumbent": incumbent_bindings, "challenger": challenger_bindings}
        _bind_legacy_replay_sector_timeline(lanes=paired, plan_dates=window.replay_days)
    except (OSError, ValueError, TypeError) as exc:
        return f"policy_raw_sector_calibration_unavailable:{exc}", None
    from zservices.trading.replay.index_service import resolve_replay_cost_model_snapshot

    try:
        cost_model_snapshot = resolve_replay_cost_model_snapshot()
    except (OSError, ValueError, TypeError) as exc:
        return f"policy_raw_start_cost_model_snapshot_unavailable:{exc}", None
    return "", replace(
        window, sector_calibration=dict(paired), cost_model_snapshot=cost_model_snapshot,
        bound_market_env=bound_market_env,
    )


def _account_snapshot_root_has_days(*, account_snapshot_root: str, trading_days: Sequence[str]) -> bool:
    root_text = str(account_snapshot_root or "").strip()
    required_days = [str(item).strip() for item in trading_days if str(item).strip()]
    if not root_text or not required_days:
        return False
    root = Path(root_text)
    candidates = [root]
    if root_text.startswith("/app/"):
        candidates.append(Path(root_text.removeprefix("/app/")))
    for candidate in candidates:
        hist_dir = candidate if candidate.name == "account_snapshot_history" else candidate / "account_snapshot_history"
        try:
            if all((hist_dir / f"{day}_account_snapshot.json").exists() for day in required_days):
                return True
        except OSError:
            continue
    return False


def _is_isolated_research_200k_account_root(account_snapshot_root: str) -> bool:
    root_text = str(account_snapshot_root or "").strip().replace("\\", "/")
    if not root_text or "/research_accounts/" not in f"/{root_text.strip('/')}/":
        return False
    root = Path(root_text)
    account_name = root.parent.name if root.name == "account_snapshot_history" else root.name
    return str(account_name).startswith("cash_200000_")


def _reject_formal_accounting_root(account_snapshot_root: str) -> None:
    """研究可写账户不得解析到正式 accounting 或其子目录/链接。"""
    raw = str(account_snapshot_root or "").strip()
    if not raw:
        raise ValueError("research_account_snapshot_root_required")
    resolved = Path(raw).resolve()
    formal = Path("runtime_data/accounting").resolve()
    try:
        resolved.relative_to(formal)
    except ValueError:
        return
    raise ValueError("research_account_snapshot_root_points_to_formal_accounting")


def _selector_model_path_for_trader(snapshot: Mapping[str, object], trader_type: str) -> str:
    trader_key = str(trader_type or "").strip()
    if not trader_key:
        return ""
    selection_by_trader = _dict_value(snapshot, "stock_selection_by_trader")
    trader_selection = _dict_value(selection_by_trader, trader_key)
    diagnostics = _dict_value(trader_selection, "diagnostics")
    return str(diagnostics.get("model_path") or "").strip().replace("\\", "/")


def _selector_model_paths_by_trader(snapshot: Mapping[str, object]) -> dict[str, str]:
    return {trader: model_path for trader in ("stable", "trend", "opportunistic", "explorer") if (model_path := _selector_model_path_for_trader(snapshot, trader))}


def _selector_model_path_mismatches(
    *,
    actual: Mapping[str, object],
    expected: Mapping[str, object],
) -> dict[str, JsonDict]:
    mismatches: dict[str, JsonDict] = {}
    for trader, raw_expected_path in expected.items():
        expected_path = str(raw_expected_path or "").strip().replace("\\", "/")
        actual_path = str(actual.get(trader) or "").strip().replace("\\", "/")
        if expected_path and actual_path != expected_path:
            mismatches[str(trader)] = {
                "expected_stock_selector_model_path": expected_path,
                "actual_stock_selector_model_path": actual_path,
            }
    return mismatches


def _validate_formal_reference_selector_snapshot_root(
    *,
    snapshot_root: Path,
    trading_days: Sequence[str],
    expected_selector_version: str,
    trader_type: str = "",
    expected_selector_model_path: str = "",
    expected_selector_model_path_by_trader: Mapping[str, object] | None = None,
) -> JsonDict:
    """Validate a frozen selector snapshot set without reading formal runtime state."""
    frozen_model_paths_by_trader: dict[str, str] | None = None
    for trading_day in trading_days:
        day = str(trading_day).strip()
        snapshot_path = snapshot_root / f"{day}_stock_selection_by_trader.json"
        snapshot = _read_json_dict(snapshot_path)
        if not snapshot:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_day_missing",
                "snapshot_root": str(snapshot_root.as_posix()),
                "missing_day": day,
            }
        if str(snapshot.get("as_of_date") or "").strip() != day:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_day_mismatch",
                "snapshot_root": str(snapshot_root.as_posix()),
                "mismatched_day": day,
            }
        actual_selector_version = str(snapshot.get("stock_selector_version_id") or "").strip()
        actual_selector_model_path = _selector_model_path_for_trader(snapshot, trader_type)
        actual_model_paths_by_trader = _selector_model_paths_by_trader(snapshot)
        if frozen_model_paths_by_trader is None:
            frozen_model_paths_by_trader = actual_model_paths_by_trader
        elif actual_model_paths_by_trader != frozen_model_paths_by_trader:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_model_path_drift",
                "snapshot_root": str(snapshot_root.as_posix()),
                "mismatched_day": day,
            }
        normalized_expected_model_path = str(expected_selector_model_path or "").strip().replace("\\", "/")
        if normalized_expected_model_path and actual_selector_model_path != normalized_expected_model_path:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_trader_model_path_mismatch",
                "snapshot_root": str(snapshot_root.as_posix()),
                "mismatched_day": day,
                "trader_type": str(trader_type),
                "expected_stock_selector_model_path": normalized_expected_model_path,
                "actual_stock_selector_model_path": actual_selector_model_path,
            }
        model_path_mismatches = _selector_model_path_mismatches(
            actual=actual_model_paths_by_trader,
            expected=expected_selector_model_path_by_trader or {},
        )
        if model_path_mismatches:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_model_path_mismatch_by_trader",
                "snapshot_root": str(snapshot_root.as_posix()),
                "mismatched_day": day,
                "mismatches_by_trader": model_path_mismatches,
            }
        if not normalized_expected_model_path and actual_selector_version != expected_selector_version:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_selector_version_mismatch",
                "snapshot_root": str(snapshot_root.as_posix()),
                "mismatched_day": day,
                "expected_stock_selector_version_id": expected_selector_version,
                "actual_stock_selector_version_id": actual_selector_version,
            }
    return {
        "status": "ok",
        "snapshot_root": str(snapshot_root.as_posix()),
        "stock_selector_version_id": expected_selector_version,
        "selector_identity_scope": ("trader_model_path" if str(expected_selector_model_path or "").strip() else "aggregate_version"),
        "trader_type": str(trader_type or ""),
        "stock_selector_model_path": str(expected_selector_model_path or "").strip().replace("\\", "/"),
        "stock_selector_model_path_by_trader": dict(frozen_model_paths_by_trader or {}),
    }


def _build_isolated_formal_reference_selector_snapshots(
    *,
    snapshot_root: Path,
    trading_days: Sequence[str],
    expected_selector_version: str,
    trader_type: str = "",
    expected_selector_model_path: str = "",
    expected_selector_model_path_by_trader: Mapping[str, object] | None = None,
    selector_replay_identity: Mapping[str, object] | None = None,
) -> JsonDict:
    """Rebuild current-selector snapshots in a run-only directory for formal replay."""
    try:
        from config.path_manager import get_path_manager
        from zinfra.di.bootstrap import get_container
        from zinfra.di.service_bootstrap import bootstrap_services
        from zservices.data.unified_symbol_service import get_unified_symbol_service
        from zservices.trading.replay.index_service import (
            build_formal_current_replay_request_identity,
            calculate_stock_selection_replay_fingerprint,
            replay_stock_selection_history_for_days,
        )

        bootstrap_services(get_container())
        unified_root = Path(get_path_manager().get_data_dir())
        replay_request_identity = build_formal_current_replay_request_identity(
            trading_days=[str(day) for day in trading_days],
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            unified_root=unified_root,
            selector_replay_identity=selector_replay_identity,
        )
        selector_config_override: Mapping[str, object] | None = None
        selector_version_id_override: str | None = None
        candidate_generation_config_override: Mapping[str, object] | None = None
        frozen_selector = dict(selector_replay_identity or {})
        if str(frozen_selector.get("status") or "").strip().lower() == "ready":
            selector_config = frozen_selector.get("selector_config")
            selector_version_id_override = str(frozen_selector.get("selector_version_id") or "").strip() or None
            if not isinstance(selector_config, Mapping) or not selector_version_id_override:
                raise ValueError("formal_current_selector_replay_identity_incomplete")
            selector_config_override = dict(selector_config)
            candidate_generation_config = frozen_selector.get("candidate_generation_config")
            if not isinstance(candidate_generation_config, Mapping):
                raise ValueError("formal_current_candidate_generation_replay_identity_incomplete")
            candidate_generation_config_override = dict(candidate_generation_config)
        elif frozen_selector:
            raise ValueError("formal_current_selector_replay_identity_not_ready")
        request_fingerprint = calculate_stock_selection_replay_fingerprint(replay_request_identity)
        effective_snapshot_root = snapshot_root / request_fingerprint
        replay = replay_stock_selection_history_for_days(
            trading_days=[str(day) for day in trading_days],
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            snapshot_out_dir=effective_snapshot_root,
            overwrite=False,
            progress_path=effective_snapshot_root / "progress.json",
            symbol_service_provider=get_unified_symbol_service,
            replay_request_identity=replay_request_identity,
            selector_config_override=selector_config_override,
            selector_version_id_override=selector_version_id_override,
            candidate_generation_config_override=candidate_generation_config_override,
            stage_input_fingerprint=request_fingerprint,
            replay_unified_root=unified_root,
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
        return {
            "status": "blocked",
            "reason": "formal_current_selector_snapshot_rebuild_failed",
            "snapshot_root": str(snapshot_root.as_posix()),
            "error": f"{type(exc).__name__}:{exc}",
        }

    validated = _validate_formal_reference_selector_snapshot_root(
        snapshot_root=effective_snapshot_root,
        trading_days=trading_days,
        expected_selector_version=expected_selector_version,
        trader_type=trader_type,
        expected_selector_model_path=expected_selector_model_path,
        expected_selector_model_path_by_trader=expected_selector_model_path_by_trader,
    )
    if str(validated.get("status") or "") != "ok":
        return {
            "status": "blocked",
            "reason": "formal_current_selector_snapshot_rebuild_incomplete",
            "snapshot_root": str(effective_snapshot_root.as_posix()),
            "replay": dict(replay),
            "rebuilt_snapshot_validation": dict(validated),
        }
    return {
        **validated,
        "source": (
            "run_isolated_current_selector_snapshot_reuse"
            if str(replay.get("resume_status") or "") == "completed_batch_reused"
            else "run_isolated_current_selector_snapshot_rebuild"
        ),
        "request_fingerprint": request_fingerprint,
        "replay": dict(replay),
    }


def _resolve_formal_reference_current_selector_snapshot_root(
    *,
    runtime_dir: Path,
    formal_candidate_snapshot_binding: Mapping[str, object] | None,
    trading_days: Sequence[str],
    isolated_snapshot_root: Path | None = None,
    trader_type: str = "",
    selector_replay_identity: Mapping[str, object] | None = None,
    relative_cross_seed_prior: Mapping[str, object] | None = None,
) -> JsonDict:
    binding = dict(formal_candidate_snapshot_binding or {})
    candidate_snapshot_path = str(binding.get("candidate_snapshot_path") or "").strip()
    expected_selector_version = str(binding.get("expected_stock_selector_version_id") or "").strip()
    binding_required = str(binding.get("status") or "").strip().lower() == "required"
    # A declared formal binding must identify its selector. Canonical history remains
    # available only to legacy/non-formal diagnostics that do not declare a binding.
    if not expected_selector_version:
        if binding_required:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_selector_version_required",
                "candidate_snapshot_path": candidate_snapshot_path,
            }
        return {
            "status": "canonical_history",
            "reason": "canonical_history_default",
            "candidate_snapshot_path": candidate_snapshot_path,
        }
    if not candidate_snapshot_path:
        return {
            "status": "blocked",
            "reason": "formal_candidate_snapshot_binding_missing",
        }

    candidate_path = Path(candidate_snapshot_path)
    if not candidate_path.is_absolute() and not candidate_path.exists():
        candidate_path = runtime_dir.parent / candidate_path
    candidate_payload = _read_json_dict(candidate_path)
    expected_selector_model_path = _selector_model_path_for_trader(candidate_payload, trader_type)
    expected_selector_model_path_by_trader = {item: model_path for item in ("stable", "trend", "opportunistic", "explorer") if (model_path := _selector_model_path_for_trader(candidate_payload, item))}
    frozen_selector = dict(selector_replay_identity or {})
    if str(frozen_selector.get("status") or "").strip().lower() == "ready":
        frozen_paths = _dict_value(frozen_selector, "model_path_by_trader")
        if frozen_paths:
            expected_selector_model_path_by_trader = {
                str(key): str(value)
                for key, value in frozen_paths.items()
                if str(key).strip() and str(value).strip()
            }
            expected_selector_model_path = str(
                expected_selector_model_path_by_trader.get(str(trader_type)) or ""
            )
    explicit_snapshot_root_text = str(binding.get("source_snapshot_root") or "").strip()
    if explicit_snapshot_root_text:
        snapshot_root = Path(explicit_snapshot_root_text)
        if not snapshot_root.is_absolute() and not snapshot_root.exists():
            snapshot_root = runtime_dir.parent / snapshot_root
        source_snapshot_path = snapshot_root / f"{str(trading_days[-1]).strip()}_stock_selection_by_trader.json"
    else:
        candidate_payload = _read_json_dict(candidate_path)
        diagnostics = _dict_value(candidate_payload, "diagnostics")
        source_snapshot_path_text = str(diagnostics.get("source_snapshot_path") or "").strip()
        if (
            not source_snapshot_path_text
            and isolated_snapshot_root is not None
            and str(frozen_selector.get("status") or "") == "ready"
        ):
            source_snapshot_path_text = str(
                isolated_snapshot_root / f"{str(trading_days[-1]).strip()}_stock_selection_by_trader.json"
            )
        if not source_snapshot_path_text:
            return {
                "status": "blocked",
                "reason": "formal_candidate_snapshot_source_missing",
                "candidate_snapshot_path": str(candidate_path.as_posix()),
            }
        source_snapshot_path = Path(source_snapshot_path_text)
        if not source_snapshot_path.is_absolute() and not source_snapshot_path.exists():
            source_snapshot_path = runtime_dir.parent / source_snapshot_path
        snapshot_root = source_snapshot_path.parent
    if not source_snapshot_path.exists() or not snapshot_root.is_dir():
        canonical_validation: JsonDict = {
            "status": "blocked",
            "reason": "formal_candidate_snapshot_root_missing",
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "source_snapshot_path": str(source_snapshot_path.as_posix()),
        }
    else:
        canonical_validation = _validate_formal_reference_selector_snapshot_root(
            snapshot_root=snapshot_root,
            trading_days=trading_days,
            expected_selector_version=expected_selector_version,
            trader_type=trader_type,
            expected_selector_model_path=expected_selector_model_path,
            expected_selector_model_path_by_trader=expected_selector_model_path_by_trader,
        )
    prior_context: Mapping[str, object] = (
        relative_cross_seed_prior if isinstance(relative_cross_seed_prior, Mapping) else {}
    )
    prior_policy_raw_compare = _dict_value(prior_context, "policy_raw_compare")
    prior_replay_report = _dict_value(prior_policy_raw_compare, "replay_report")
    prior_request = _dict_value(prior_replay_report, "request")
    prior_snapshot_root_text = str(prior_request.get("snapshot_root") or "").strip()
    if prior_replay_report and not prior_snapshot_root_text:
        return {
            "status": "blocked",
            "reason": "formal_cross_seed_selector_snapshot_root_missing",
        }
    if prior_snapshot_root_text:
        prior_manifest_path = _resolve_existing_path(
            str(prior_context.get("manifest_path") or "")
        )
        if not isinstance(prior_manifest_path, Path):
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_prior_manifest_missing",
            }
        prior_policy_root = (prior_manifest_path.parent / "policy_raw_compare").resolve()
        prior_snapshot_root = Path(prior_snapshot_root_text)
        if not prior_snapshot_root.is_absolute() and not prior_snapshot_root.exists():
            prior_snapshot_root = runtime_dir.parent / prior_snapshot_root
        try:
            prior_snapshot_root = prior_snapshot_root.resolve()
            prior_snapshot_root.relative_to(prior_policy_root)
        except (OSError, ValueError):
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_snapshot_root_outside_prior_run",
                "snapshot_root": str(prior_snapshot_root),
            }
        if not prior_snapshot_root.is_dir():
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_snapshot_root_missing",
                "snapshot_root": str(prior_snapshot_root),
            }
        prior_frozen_inputs = _dict_value(
            _dict_value(prior_replay_report, "results"),
            "frozen_replay_input_digests",
        )
        prior_selector_digest = _dict_value(prior_frozen_inputs, "selector_snapshot")
        prior_digest = str(prior_selector_digest.get("content_digest") or "").strip()
        if not prior_digest:
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_snapshot_digest_missing",
                "snapshot_root": str(prior_snapshot_root),
            }
        try:
            actual_digest = _content_digest_for_file_set(
                root=prior_snapshot_root,
                pattern="*_stock_selection_by_trader.json",
                source_kind="selector_snapshot_root",
                ignored_json_keys=frozenset({"generated_at", "trace_id"}),
                relative_paths=[
                    f"{str(day).strip()}_stock_selection_by_trader.json"
                    for day in trading_days
                ],
            )
        except (ImportError, OSError, TypeError, ValueError, AttributeError) as exc:
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_snapshot_digest_check_failed",
                "error": f"{type(exc).__name__}:{exc}",
            }
        if (
            str(actual_digest.get("status") or "") != "ok"
            or str(actual_digest.get("content_digest") or "") != prior_digest
        ):
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_snapshot_digest_mismatch",
                "snapshot_root": str(prior_snapshot_root),
                "expected_content_digest": prior_digest,
                "actual_content_digest": str(actual_digest.get("content_digest") or ""),
            }
        reused_validation = _validate_formal_reference_selector_snapshot_root(
            snapshot_root=prior_snapshot_root,
            trading_days=trading_days,
            expected_selector_version=expected_selector_version,
            trader_type=trader_type,
            expected_selector_model_path=expected_selector_model_path,
            expected_selector_model_path_by_trader=expected_selector_model_path_by_trader,
        )
        if str(reused_validation.get("status") or "") != "ok":
            return {
                "status": "blocked",
                "reason": "formal_cross_seed_selector_snapshot_validation_failed",
                "snapshot_root": str(prior_snapshot_root),
                "validation": dict(reused_validation),
            }
        return {
            **reused_validation,
            "source": "cross_seed_prior_selector_snapshot_reuse",
            "snapshot_root": str(prior_snapshot_root),
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "source_snapshot_path": str(
                prior_snapshot_root / f"{str(trading_days[-1]).strip()}_stock_selection_by_trader.json"
            ),
            "content_digest": prior_digest,
        }

    if isolated_snapshot_root is not None:
        rebuilt = _build_isolated_formal_reference_selector_snapshots(
            snapshot_root=isolated_snapshot_root,
            trading_days=trading_days,
            expected_selector_version=expected_selector_version,
            trader_type=trader_type,
            expected_selector_model_path=expected_selector_model_path,
            expected_selector_model_path_by_trader=expected_selector_model_path_by_trader,
            selector_replay_identity=frozen_selector,
        )
        if str(rebuilt.get("status") or "") != "ok":
            return rebuilt
        rebuilt_model_paths = _dict_value(rebuilt, "stock_selector_model_path_by_trader")
        rebuilt_mismatches = _selector_model_path_mismatches(
            actual=rebuilt_model_paths,
            expected=expected_selector_model_path_by_trader,
        )
        if rebuilt_mismatches:
            return {
                "status": "blocked",
                "reason": "formal_reference_selector_model_path_mismatch_by_trader",
                "snapshot_root": str(rebuilt.get("snapshot_root") or ""),
                "mismatches_by_trader": rebuilt_mismatches,
            }
        return {
            **rebuilt,
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "source_snapshot_path": str(source_snapshot_path.as_posix()),
        }
    if str(canonical_validation.get("status") or "") != "ok":
        return canonical_validation

    return {
        "status": "ok",
        "snapshot_root": str(snapshot_root.as_posix()),
        "source_snapshot_path": str(source_snapshot_path.as_posix()),
        "stock_selector_version_id": expected_selector_version,
        "selector_identity_scope": ("trader_model_path" if expected_selector_model_path else "aggregate_version"),
        "trader_type": str(trader_type or ""),
        "stock_selector_model_path": expected_selector_model_path,
        "stock_selector_model_path_by_trader": _dict_value(canonical_validation, "stock_selector_model_path_by_trader"),
        "candidate_snapshot_path": str(candidate_path.as_posix()),
    }


def validate_explicit_formal_reference_selector_snapshot(
    *,
    binding: Mapping[str, object],
    traders: Sequence[str],
    as_of_date: str,
    runtime_dir: Path,
) -> JsonDict | None:
    """Reuse the read-only formal selector preflight before any learning."""
    fields = {
        "formal_candidate_snapshot_path": str(binding.get("candidate_snapshot_path") or "").strip(),
        "formal_candidate_selector_version_id": str(binding.get("expected_stock_selector_version_id") or "").strip(),
        "formal_reference_selector_snapshot_root": str(binding.get("source_snapshot_root") or "").strip(),
    }
    missing_fields = sorted(key for key, value in fields.items() if not value)
    if missing_fields:
        return {
            "status": "blocked",
            "reason": "formal_current_selector_snapshot_binding_incomplete",
            "missing_fields": missing_fields,
        }
    trading_days = _resolve_formal_reference_trading_days(as_of_date=as_of_date, horizon_days=25)
    if len(trading_days) != 25 or trading_days[-1] != as_of_date:
        return {
            "status": "blocked", "reason": "formal_reference_trading_days_unavailable",
            "as_of_date": as_of_date, "resolved_trading_day_count": len(trading_days),
        }
    replay_days = _resolve_formal_reference_replay_trading_days(evaluation_trading_days=trading_days)
    if len(replay_days) != 26 or replay_days[1:] != trading_days:
        return {
            "status": "blocked", "reason": "formal_reference_preroll_trading_day_not_ready",
            "as_of_date": as_of_date, "resolved_replay_trading_day_count": len(replay_days),
        }
    validation_by_trader: dict[str, JsonDict] = {}
    for trader in traders:
        validation = _resolve_formal_reference_current_selector_snapshot_root(
            runtime_dir=runtime_dir,
            formal_candidate_snapshot_binding=binding,
            trading_days=replay_days,
            isolated_snapshot_root=None,
            trader_type=trader,
        )
        if str(validation.get("status") or "") != "ok":
            validation_by_trader[trader] = validation
    if validation_by_trader:
        first = next(iter(validation_by_trader.values()))
        return {
            "status": "blocked",
            "reason": str(first.get("reason") or "formal_reference_selector_snapshot_preflight_failed"),
            "validation_by_trader": validation_by_trader,
        }
    return None


def _resolve_formal_reference_account_seed_root(
    *,
    as_of_date: str,
    trader_types: Sequence[str],
    trading_days: Sequence[str],
) -> str:
    from zservices.trading.trading_plan_generation_service import (
        resolve_current_research_fair25d_evidence,
    )

    try:
        evidence = resolve_current_research_fair25d_evidence(
            as_of_date=str(as_of_date),
            trader_types=[str(item) for item in trader_types],
            evaluation_target_source="formal_current",
            horizon=25,
        )
    except (ImportError, OSError, RuntimeError, TypeError, ValueError):
        return ""
    if (
        str(evidence.get("status") or "") != "ok"
        or str(evidence.get("window_end") or "") != str(as_of_date)
    ):
        return ""
    account_seed_root = str(evidence.get("account_seed_root") or "").strip()
    try:
        _reject_formal_accounting_root(account_seed_root)
    except ValueError:
        return ""
    if _is_isolated_research_200k_account_root(account_seed_root) and _account_snapshot_root_has_days(
        account_snapshot_root=account_seed_root,
        trading_days=trading_days,
    ):
        return account_seed_root
    return ""


def _build_run_isolated_formal_reference_account(
    *,
    sidecar_dir: Path,
    run_id: str,
    as_of_date: str,
    trading_days: Sequence[str],
) -> JsonDict:
    from zservices.trading.max_position_size_offline_compare_service import (
        build_research_account_snapshots,
    )

    digest = hashlib.sha256(f"{run_id}:{as_of_date}".encode()).hexdigest()[:12]
    return build_research_account_snapshots(
        days=[str(item) for item in trading_days],
        initial_cash=200000.0,
        fp_sha12=f"formal25_{digest}",
        base_dir=sidecar_dir / "research_accounts",
    )


def _build_formal_reference_lane_identity_snapshots(
    *,
    sidecar_dir: Path,
    trader_type: str,
    run_id: str,
    artifact_id: str,
    as_of_date: str,
    compatibility_signature: Mapping[str, object],
    expected_traders: Sequence[str],
    frozen_incumbent_registry_payload: Mapping[str, object],
    expected_stock_selector_version_id: str,
    expected_stock_selector_model_path_by_trader: Mapping[str, object],
    challenger_manifest_path: Path,
    selector_replay_identity: Mapping[str, object] | None = None,
    model_artifact_store_base_dir: str = "",
) -> tuple[Path, Path]:
    """Persist immutable lane identities for a paired formal-current replay."""
    from zservices.trading.replay.index_service import (
        _build_stock_selector_snapshot,
        _file_content_identity,
    )

    def _first_existing(candidates: Sequence[Path]) -> Path | None:
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    def _artifact_identities(
        *,
        artifact_id_value: str,
        trader_type_value: str,
        manifest_path_value: str,
        artifact_store_base_dir: str = "",
    ) -> tuple[JsonDict, JsonDict, JsonDict]:
        manifest_identity = _file_content_identity(Path(manifest_path_value))
        explicit_base = str(artifact_store_base_dir).strip()
        if explicit_base:
            # Match the existing filesystem store layout without constructing a
            # persistence instance (which would create directories during reads).
            base = Path(explicit_base)
            return (
                manifest_identity,
                _file_content_identity(base / "models" / f"{artifact_id_value}.zip"),
                _file_content_identity(base / "metadata" / f"{artifact_id_value}.json"),
            )
        model_candidates = [Path("models") / "models" / f"{artifact_id_value}.zip"]
        metadata_candidates = [Path("models") / "metadata" / f"{artifact_id_value}.json"]
        for root in (
            Path("runtime_data") / "model_snapshots" / "rl_trader" / trader_type_value,
            Path("/app/runtime_data") / "model_snapshots" / "rl_trader" / trader_type_value,
        ):
            if root.is_dir():
                model_candidates.extend(root.glob(f"*/artifact/{artifact_id_value}.zip"))
                metadata_candidates.extend(root.glob(f"*/artifact/{artifact_id_value}.json"))
        model_identity = _file_content_identity(_first_existing(model_candidates) or model_candidates[0])
        metadata_identity = _file_content_identity(
            _first_existing(metadata_candidates) or metadata_candidates[0]
        )
        return manifest_identity, model_identity, metadata_identity

    selector_model_paths = {
        str(key): str(value).strip().replace("\\", "/")
        for key, value in expected_stock_selector_model_path_by_trader.items()
        if str(key).strip() and str(value).strip()
    }
    frozen_selector = dict(selector_replay_identity or {})
    if str(frozen_selector.get("status") or "").strip().lower() == "ready":
        def _replay_file_identity(identity: Mapping[str, object]) -> JsonDict:
            path = str(identity.get("path") or identity.get("relative_path") or "").strip()
            sha = str(identity.get("sha256") or "").strip()
            size = identity.get("size_bytes")
            if (
                identity.get("status") != "ok"
                or not path
                or len(sha) != 64
                or any(char not in "0123456789abcdef" for char in sha)
                or not isinstance(size, int)
                or isinstance(size, bool)
                or size < 0
            ):
                return {"status": "missing", "path": path, "facts_only": True}
            return {
                "status": "ok", "path": path, "size_bytes": size,
                "content_digest": sha, "facts_only": True,
            }

        selector_version_matches = (
            str(frozen_selector.get("selector_version_id") or "")
            == str(expected_stock_selector_version_id)
        )
        selector_manifest_identity = _replay_file_identity(
            _dict_value(frozen_selector, "selector_manifest_content_identity"),
        )
        frozen_models = _dict_value(frozen_selector, "model_content_identities_by_trader")
        selector_model_identities = {
            str(trader): _replay_file_identity(_dict_value(frozen_models, str(trader)))
            for trader in expected_traders
        }
    else:
        live_selector_snapshot = _build_stock_selector_snapshot()
        selector_version_matches = (
            str(live_selector_snapshot.get("version_id") or "") == str(expected_stock_selector_version_id)
        )
        selector_manifest_identity = (
            _dict_value(live_selector_snapshot, "manifest_content_identity")
            if selector_version_matches
            else {"status": "missing", "path": "", "facts_only": True}
        )
        selector_model_identities = {
            trader: _file_content_identity(Path(path))
            for trader, path in selector_model_paths.items()
        }
    selector_identity_ready = bool(
        selector_version_matches
        and str(selector_manifest_identity.get("status") or "") == "ok"
        and expected_traders
        and all(
            str(_dict_value(selector_model_identities, str(trader)).get("status") or "") == "ok"
            and str(_dict_value(selector_model_identities, str(trader)).get("content_digest") or "")
            for trader in expected_traders
        )
    )
    incumbents = _dict_value(frozen_incumbent_registry_payload, "incumbents")
    by_trader: JsonDict = {}
    missing_traders: list[str] = []
    for item in expected_traders:
        trader = str(item)
        entry = _dict_value(incumbents, trader)
        artifact_id_value = str(entry.get("artifact_id") or "").strip()
        manifest_path = str(entry.get("manifest_path") or "").strip()
        signature = _dict_value(entry, "signature")
        signature_json = json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        signature_digest = hashlib.sha256(signature_json.encode("utf-8")).hexdigest()[:16] if signature else ""
        run_id_value = str(entry.get("run_id") or "").strip() or (Path(manifest_path).parent.name if manifest_path else "")
        manifest_exists = bool(manifest_path and Path(manifest_path).exists())
        manifest_identity, model_identity, metadata_identity = _artifact_identities(
            artifact_id_value=artifact_id_value,
            trader_type_value=trader,
            manifest_path_value=manifest_path,
            artifact_store_base_dir=str(entry.get("model_artifact_store_base_dir") or ""),
        )
        status = (
            "ok"
            if artifact_id_value
            and manifest_exists
            and str(manifest_identity.get("status") or "") == "ok"
            and str(model_identity.get("status") or "") == "ok"
            and str(metadata_identity.get("status") or "") == "ok"
            else "missing"
        )
        if status != "ok":
            missing_traders.append(trader)
        by_trader[trader] = {
            "status": status,
            "artifact_id": artifact_id_value,
            "run_id": run_id_value,
            "manifest_path": manifest_path,
            "manifest_exists": manifest_exists,
            "manifest_content_identity": manifest_identity,
            "model_content_identity": model_identity,
            "metadata_content_identity": metadata_identity,
            "signature": signature,
            "signature_digest": signature_digest,
            "updated_at_utc": str(entry.get("updated_at_utc") or ""),
            "as_of_date": str(entry.get("as_of_date") or ""),
            "facts_only": True,
        }
    incumbent_snapshot: JsonDict = {
        "stock_selector": {
            "status": "ok" if selector_identity_ready else "error",
            "version_id": str(expected_stock_selector_version_id),
            "model_paths": selector_model_paths,
            "model_path_by_trader": selector_model_paths,
            "model_content_identities_by_trader": selector_model_identities,
            "manifest_content_identity": selector_manifest_identity,
            "source": "formal_candidate_snapshot_binding",
            "facts_only": True,
        },
        "rl_incumbents": {
            "status": "ok" if not missing_traders else "error",
            "identity_contract_version": "rl_incumbent_identity_v1",
            "registry_path": "frozen_sidecar_registry_payload",
            "updated_at_utc": str(frozen_incumbent_registry_payload.get("updated_at_utc") or ""),
            "missing_traders": missing_traders,
            "by_trader": by_trader,
            "facts_only": True,
        },
        "facts_only": True,
    }
    challenger_snapshot = json.loads(json.dumps(incumbent_snapshot, ensure_ascii=False))
    challenger_rl = challenger_snapshot.get("rl_incumbents")
    if not isinstance(challenger_rl, dict):
        raise ValueError("formal_reference_current_incumbents_snapshot_missing_rl")
    challenger_by_trader = challenger_rl.get("by_trader")
    if not isinstance(challenger_by_trader, dict):
        raise ValueError("formal_reference_current_incumbents_snapshot_missing_traders")
    signature = dict(compatibility_signature)
    signature_json = json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    candidate_manifest_identity, candidate_model_identity, candidate_metadata_identity = _artifact_identities(
        artifact_id_value=str(artifact_id),
        trader_type_value=str(trader_type),
        manifest_path_value=str(challenger_manifest_path.as_posix()),
        artifact_store_base_dir=model_artifact_store_base_dir,
    )
    candidate_status = (
        "ok"
        if str(artifact_id).strip()
        and challenger_manifest_path.is_file()
        and str(candidate_manifest_identity.get("status") or "") == "ok"
        and str(candidate_model_identity.get("status") or "") == "ok"
        and str(candidate_metadata_identity.get("status") or "") == "ok"
        else "missing"
    )
    challenger_by_trader[str(trader_type)] = {
        "status": candidate_status,
        "artifact_id": str(artifact_id),
        "trader_type": str(trader_type),
        "run_id": str(run_id),
        "manifest_path": str(challenger_manifest_path.as_posix()),
        "manifest_exists": bool(challenger_manifest_path.exists()),
        "manifest_content_identity": candidate_manifest_identity,
        "model_content_identity": candidate_model_identity,
        "metadata_content_identity": candidate_metadata_identity,
        "signature": signature,
        "signature_digest": hashlib.sha256(signature_json.encode("utf-8")).hexdigest()[:16],
        "updated_at_utc": "",
        "as_of_date": str(as_of_date),
        "facts_only": True,
    }
    challenger_missing_traders = [
        str(item)
        for item in challenger_rl.get("missing_traders", [])
        if str(item) != str(trader_type)
    ]
    if candidate_status != "ok":
        challenger_missing_traders.append(str(trader_type))
    challenger_missing_traders = list(dict.fromkeys(challenger_missing_traders))
    challenger_rl["missing_traders"] = challenger_missing_traders
    challenger_rl["status"] = "ok" if not challenger_missing_traders else "error"
    challenger_snapshot["paired_lane"] = "challenger"
    challenger_snapshot["challenger_trader_type"] = str(trader_type)
    incumbent_snapshot["paired_lane"] = "incumbent"
    incumbent_path = sidecar_dir / "incumbent_current_incumbents_snapshot.json"
    challenger_path = sidecar_dir / "challenger_current_incumbents_snapshot.json"
    _write_json(incumbent_path, incumbent_snapshot)
    _write_json(challenger_path, challenger_snapshot)
    return incumbent_path, challenger_path


def _build_formal_reference_eval_sidecar_contract(
    *,
    run_dir: Path,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    artifact_id: str,
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    promotion_decision: Mapping[str, object],
    compatibility_signature: Mapping[str, object],
    selection_as_of_date: str = "",
    fair25d_trading_days: Sequence[str] | None = None,
    model_artifact_store_base_dir: str = "",
    formal_candidate_snapshot_binding: Mapping[str, object] | None = None,
    frozen_incumbent_registry_path: str = "",
    selection_identity: Mapping[str, object] | None = None,
    sidecar_dir_override: Path | None = None,
    request_filename: str = "formal_reference_eval_request.json",
    force_isolated_research_account: bool = False,
    evaluation_snapshot_input_receipt: Mapping[str, object] | None = None,
    evaluation_risk_config_snapshot: Mapping[str, object] | None = None,
    evaluation_policy_config_snapshot: Mapping[str, object] | None = None,
    evaluation_cost_model_snapshot: Mapping[str, object] | None = None,
    evaluation_lane_identities: Mapping[str, object] | None = None,
    relative_cross_seed_prior: Mapping[str, object] | None = None,
    expected_first_plan_day: str = "",
) -> JsonDict:
    runtime_dir = run_dir.parent.parent if len(run_dir.parents) >= 2 else Path("runtime_data")
    current_registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    requested_frozen_registry_path = _resolve_existing_path(frozen_incumbent_registry_path)
    current_registry_payload = _read_json_dict(requested_frozen_registry_path) if str(frozen_incumbent_registry_path or "").strip() else _read_json_dict(current_registry_path)
    if str(frozen_incumbent_registry_path or "").strip() and not _dict_value(current_registry_payload, "incumbents"):
        return {
            "status": "blocked",
            "reason": "frozen_incumbent_registry_missing_or_empty",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "frozen_incumbent_registry_path": str(frozen_incumbent_registry_path),
        }
    sidecar_dir = sidecar_dir_override or (run_dir / "formal_reference_eval")
    run_channel_suffix = hashlib.sha256(str(run_id).encode("utf-8")).hexdigest()[:8]
    # Keep room for the paired ``_incumbent`` suffix before replay normalizes
    # channels to 64 characters.  The run digest preserves cross-run identity.
    runtime_channel = f"research_formal_ref_{str(trader_type)[:8]}_{str(run_id)[:12]}_{run_channel_suffix}"
    default_sidecar_dirs = {
        run_dir / "formal_reference_eval",
        run_dir / "policy_raw_compare",
    }
    if sidecar_dir not in default_sidecar_dirs:
        recheck_suffix = hashlib.sha256(str(sidecar_dir.as_posix()).encode("utf-8")).hexdigest()[:8]
        runtime_channel = f"research_recheck_{str(trader_type)[:8]}_{str(run_id)[-8:]}_{recheck_suffix}"
    request_path = sidecar_dir / str(request_filename)
    incumbent_registry_override_path = sidecar_dir / "incumbent_trader_rl_serving_registry_override.json"
    registry_override_path = sidecar_dir / "trader_rl_serving_registry_override.json"
    incumbent_generated_plan_root_base = sidecar_dir / "generated_plans" / "incumbent"
    generated_plan_root_base = sidecar_dir / "generated_plans" / "challenger"
    incumbent_trajectory_output_dir = sidecar_dir / "trajectories" / "incumbent"
    trajectory_output_dir = sidecar_dir / "trajectories" / "challenger"
    # Research-side formal reference is now intentionally a single recent fair-confirm
    # window built from the latest continuous trading-day span, rather than a mixed
    # multi-window bundle. Formal main gate still reads its own anchor elsewhere; this
    # sidecar only supplies research-only current-formal compare evidence.
    requested_horizons = [25]
    expected_traders = ["stable", "trend", "opportunistic", "explorer"]

    # A written request already identifies this sidecar's frozen registry.
    existing_frozen_registry_payload = _read_json_dict(incumbent_registry_override_path)
    existing_frozen_incumbents = _dict_value(existing_frozen_registry_payload, "incumbents")
    if not existing_frozen_incumbents and (
        request_path.exists() or incumbent_registry_override_path.exists()
    ):
        return {
            "status": "blocked",
            "reason": "formal_reference_frozen_incumbent_registry_unavailable",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "runtime_channel": str(runtime_channel),
            "frozen_incumbent_registry_path": str(incumbent_registry_override_path.as_posix()),
        }
    frozen_incumbent_registry_payload = (
        existing_frozen_registry_payload if existing_frozen_incumbents else current_registry_payload
    )
    frozen_incumbents = _dict_value(frozen_incumbent_registry_payload, "incumbents")

    if not frozen_incumbents:
        return {
            "status": "blocked",
            "reason": "current_registry_missing_or_empty",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": str(request_path.as_posix()),
            "runtime_channel": str(runtime_channel),
            "current_registry_path": str(current_registry_path.as_posix()),
        }

    normalized_selection_as_of_date = str(selection_as_of_date or "").strip()
    if normalized_selection_as_of_date and normalized_selection_as_of_date != str(as_of_date):
        return {
            "status": "blocked",
            "reason": "selection_as_of_date_mismatch",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "runtime_channel": str(runtime_channel),
            "as_of_date": str(as_of_date),
            "selection_as_of_date": str(normalized_selection_as_of_date),
        }

    incumbent_manifest_conflict = _find_policy_raw_incumbent_manifest_conflict(frozen_incumbents, expected_traders)
    if incumbent_manifest_conflict:
        return {**incumbent_manifest_conflict, "request_path": ""}

    evaluation_trading_days = (
        [str(item).strip() for item in fair25d_trading_days if str(item).strip()]
        if fair25d_trading_days is not None
        else _resolve_formal_reference_trading_days(as_of_date=str(as_of_date), horizon_days=25)
    )
    if len(evaluation_trading_days) != 25 or evaluation_trading_days[-1] != str(as_of_date):
        return {
            "status": "blocked",
            "reason": "formal_reference_fair25d_trading_days_not_ready",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "runtime_channel": str(runtime_channel),
            "as_of_date": str(as_of_date),
            "selected_trading_day_count": int(len(evaluation_trading_days)),
        }
    replay_trading_days = _resolve_formal_reference_replay_trading_days(
        evaluation_trading_days=evaluation_trading_days,
    )
    if expected_first_plan_day and replay_trading_days[:1] != [expected_first_plan_day]:
        return {"status": "blocked", "reason": "policy_raw_recent_window_changed_recheck_required"}
    if len(replay_trading_days) != 26 or replay_trading_days[1:] != evaluation_trading_days:
        return {
            "status": "blocked",
            "reason": "formal_reference_preroll_trading_day_not_ready",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "runtime_channel": str(runtime_channel),
            "as_of_date": str(as_of_date),
            "selected_trading_day_count": int(len(evaluation_trading_days)),
            "replay_trading_day_count": int(len(replay_trading_days)),
        }

    challenger_manifest = _read_json_dict(run_dir / "manifest.json")
    selector_snapshot = _resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding=formal_candidate_snapshot_binding,
        trading_days=replay_trading_days,
        isolated_snapshot_root=sidecar_dir / "current_selector_snapshot_history",
        trader_type=str(trader_type),
        selector_replay_identity=_dict_value(
            _dict_value(challenger_manifest, "metadata"),
            "selector_replay_identity",
        ),
        relative_cross_seed_prior=relative_cross_seed_prior,
    )
    selector_snapshot_status = str(selector_snapshot.get("status") or "")
    if selector_snapshot_status not in {"ok", "canonical_history"}:
        return {
            "status": "blocked",
            "reason": str(selector_snapshot.get("reason") or "formal_candidate_snapshot_unavailable"),
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "runtime_channel": str(runtime_channel),
            "selector_snapshot": dict(selector_snapshot),
        }

    account_snapshot_root = ""
    account_snapshot_source = "run_isolated_research_200k_generated"
    if not force_isolated_research_account:
        account_snapshot_root = _resolve_formal_reference_account_seed_root(
            as_of_date=str(as_of_date),
            trader_types=expected_traders,
            trading_days=replay_trading_days,
        )
        account_snapshot_source = "research_current_incumbents_fair25d_reuse"
    account_snapshots: JsonDict = {}
    if not account_snapshot_root:
        try:
            account_snapshots = _build_run_isolated_formal_reference_account(
                sidecar_dir=sidecar_dir,
                run_id=str(run_id),
                as_of_date=str(as_of_date),
                trading_days=replay_trading_days,
            )
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
            return {
                "status": "blocked",
                "reason": "formal_reference_research_account_build_failed",
                "error": str(exc),
                "engine_family": "unified_training_evaluator_real_daily_backtest",
                "source": "research_only_formal_reference_sidecar_contract",
                "facts_only": True,
                "request_path": "",
                "runtime_channel": str(runtime_channel),
            }
        account_snapshot_root = str(account_snapshots.get("account_snapshot_root") or "")
        account_snapshot_source = "run_isolated_research_200k_generated"
    if not account_snapshot_root or not _account_snapshot_root_has_days(
        account_snapshot_root=account_snapshot_root,
        trading_days=replay_trading_days,
    ):
        return {
            "status": "blocked",
            "reason": "formal_reference_research_account_coverage_incomplete",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
            "source": "research_only_formal_reference_sidecar_contract",
            "facts_only": True,
            "request_path": "",
            "runtime_channel": str(runtime_channel),
            "account_snapshot_root": str(account_snapshot_root),
            "selected_trading_day_count": int(len(evaluation_trading_days)),
            "replay_trading_day_count": int(len(replay_trading_days)),
        }

    challenger_manifest_path = run_dir / "manifest.json"
    challenger_manifest = _read_json_dict(challenger_manifest_path)
    challenger_artifact_as_of_date = str(challenger_manifest.get("as_of_date") or as_of_date).strip()

    registry_payload = dict(frozen_incumbent_registry_payload)
    registry_payload["schema_version"] = _int_or_default(registry_payload.get("schema_version"), 1)
    registry_incumbents = _dict_value(frozen_incumbent_registry_payload, "incumbents")
    challenger_registry_entry: JsonDict = {
        "artifact_id": str(artifact_id),
        "trader_type": str(trader_type),
        "as_of_date": str(challenger_artifact_as_of_date),
        "manifest_path": str(challenger_manifest_path.as_posix()),
        "signature": dict(compatibility_signature),
        "summary": dict(challenger_compare_summary),
        "compare_score": float(challenger_compare_score),
        "promotion_decision": dict(promotion_decision),
        "updated_at_utc": str(promotion_decision.get("generated_at_utc") or ""),
    }
    normalized_artifact_store_base_dir = str(model_artifact_store_base_dir or "").strip()
    if normalized_artifact_store_base_dir:
        challenger_registry_entry["model_artifact_store_base_dir"] = normalized_artifact_store_base_dir
        challenger_registry_entry["model_artifact_store_scope"] = "run_isolated_research"
    registry_incumbents[str(trader_type)] = challenger_registry_entry
    registry_payload["incumbents"] = dict(registry_incumbents)
    registry_payload["updated_at_utc"] = str(promotion_decision.get("generated_at_utc") or "")
    _write_json(incumbent_registry_override_path, frozen_incumbent_registry_payload)
    _write_json(registry_override_path, registry_payload)
    (
        incumbent_current_incumbents_snapshot_path,
        challenger_current_incumbents_snapshot_path,
    ) = _build_formal_reference_lane_identity_snapshots(
        sidecar_dir=sidecar_dir,
        trader_type=str(trader_type),
        run_id=str(run_id),
        artifact_id=str(artifact_id),
        as_of_date=str(challenger_artifact_as_of_date),
        compatibility_signature=compatibility_signature,
        expected_traders=expected_traders,
        frozen_incumbent_registry_payload=frozen_incumbent_registry_payload,
        expected_stock_selector_version_id=str(selector_snapshot.get("stock_selector_version_id") or "").strip(),
        expected_stock_selector_model_path_by_trader=_dict_value(
            selector_snapshot,
            "stock_selector_model_path_by_trader",
        ),
        challenger_manifest_path=challenger_manifest_path,
        model_artifact_store_base_dir=normalized_artifact_store_base_dir,
        selector_replay_identity=_dict_value(
            _dict_value(challenger_manifest, "metadata"),
            "selector_replay_identity",
        ),
    )

    missing_expected_traders = [trader for trader in expected_traders if str(trader) not in set(registry_incumbents.keys())]
    request_payload = {
        **({"evaluation_snapshot_input_receipt": dict(evaluation_snapshot_input_receipt)} if evaluation_snapshot_input_receipt else {}),
        **({"evaluation_risk_config_snapshot": dict(evaluation_risk_config_snapshot)} if evaluation_risk_config_snapshot else {}),
        **({"evaluation_policy_config_snapshot": dict(evaluation_policy_config_snapshot)} if evaluation_policy_config_snapshot else {}),
        **({"evaluation_cost_model_snapshot": dict(evaluation_cost_model_snapshot)} if evaluation_cost_model_snapshot else {}),
        **{key: value for key, value in (evaluation_lane_identities or {}).items()
           if key in {"bound_market_env", "sector_calibration"} and value},
        "schema_version": 1,
        "status": "planned",
        "request_kind": "research_only_formal_reference_sidecar",
        "request_source": "rl_training_post_eval_sidecar_contract",
        "run_id": str(run_id),
        "trader_type": str(trader_type),
        "artifact_id": str(artifact_id),
        "artifact_as_of_date": str(challenger_artifact_as_of_date),
        "as_of_date": str(as_of_date),
        "selection_as_of_date": str(normalized_selection_as_of_date or as_of_date),
        "start_date": str(replay_trading_days[0]),
        "end_date": str(as_of_date),
        "selected_trading_days": list(evaluation_trading_days),
        "evaluation_trading_days": list(evaluation_trading_days),
        "replay_trading_days": list(replay_trading_days),
        "replay_preroll_date": str(replay_trading_days[0]),
        "evaluation_window_start": str(evaluation_trading_days[0]),
        "evaluation_window_end": str(evaluation_trading_days[-1]),
        "snapshot_root": str(selector_snapshot.get("snapshot_root") or ""),
        "selector_snapshot": dict(selector_snapshot),
        "selection_identity": dict(selection_identity or {}),
        "trader_types": list(expected_traders),
        "horizons": list(requested_horizons),
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
        "alignment_mode": "formal-current",
        "evaluation_seat_allocation_mode": "equal_seat",
        "fair_compare_window_policy": "latest_continuous_trading_days_25_with_one_day_preroll",
        "runtime_channel": str(runtime_channel),
        "incumbent_runtime_channel": f"{str(runtime_channel)}_incumbent",
        "generated_plan_root_base": str(generated_plan_root_base.as_posix()),
        "incumbent_generated_plan_root_base": str(incumbent_generated_plan_root_base.as_posix()),
        "incumbent_trajectory_output_dir": str(incumbent_trajectory_output_dir.as_posix()),
        "account_snapshot_root": str(account_snapshot_root),
        "account_snapshot_source": str(account_snapshot_source),
        "research_initial_cash": 200000.0,
        "incumbent_trader_rl_serving_registry_override_path": str(incumbent_registry_override_path.as_posix()),
        "trader_rl_serving_registry_override_path": str(registry_override_path.as_posix()),
        "trajectory_output_dir": str(trajectory_output_dir.as_posix()),
        "current_incumbents_snapshot_override_path": str(challenger_current_incumbents_snapshot_path.as_posix()),
        "incumbent_current_incumbents_snapshot_override_path": str(incumbent_current_incumbents_snapshot_path.as_posix()),
        "write_reports": True,
        "refresh_derived": False,
        "dry_run": False,
        "prepare_only": False,
        "use_resume": True,
        "trace_id": f"formal_reference_{str(artifact_id)[:24]}",
        "parent_trace_id": str(run_id),
        "notes": [
            "research_only_formal_reference_sidecar",
            "do_not_refresh_official_latest",
            "paired_incumbent_and_challenger_registry_overrides",
            "paired_lane_specific_current_incumbents_snapshots",
            "same_25d_same_200k_account_with_one_day_preroll",
            "fixed_equal_seat_capital_for_model_ability_compare",
        ],
        "current_registry_path": str(current_registry_path.as_posix()),
        "missing_expected_traders": list(missing_expected_traders),
        "facts_only": True,
    }
    _write_json(request_path, request_payload)

    status = "planned"
    reason = "request_contract_generated_not_executed"
    if missing_expected_traders:
        status = "planned_registry_incomplete"
        reason = "request_contract_generated_with_incomplete_registry"
    return {
        "status": str(status),
        "reason": str(reason),
        "engine_family": "unified_training_evaluator_real_daily_backtest",
        "source": "research_only_formal_reference_sidecar_contract",
        "facts_only": True,
        "request_path": str(request_path.as_posix()),
        "registry_override_path": str(registry_override_path.as_posix()),
        "incumbent_registry_override_path": str(incumbent_registry_override_path.as_posix()),
        "incumbent_current_incumbents_snapshot_path": str(incumbent_current_incumbents_snapshot_path.as_posix()),
        "challenger_current_incumbents_snapshot_path": str(challenger_current_incumbents_snapshot_path.as_posix()),
        "generated_plan_root_base": str(generated_plan_root_base.as_posix()),
        "incumbent_generated_plan_root_base": str(incumbent_generated_plan_root_base.as_posix()),
        "account_snapshot_root": str(account_snapshot_root),
        "account_snapshot_source": str(account_snapshot_source),
        "account_snapshots": dict(account_snapshots),
        "runtime_channel": str(runtime_channel),
        "evaluation_seat_allocation_mode": "equal_seat",
        "requested_horizons": list(requested_horizons),
        "selected_trading_days": list(evaluation_trading_days),
        "evaluation_trading_days": list(evaluation_trading_days),
        "replay_trading_days": list(replay_trading_days),
        "replay_preroll_date": str(replay_trading_days[0]),
        "evaluation_window_start": str(evaluation_trading_days[0]),
        "evaluation_window_end": str(evaluation_trading_days[-1]),
        "snapshot_root": str(selector_snapshot.get("snapshot_root") or ""),
        "selector_snapshot": dict(selector_snapshot),
        "start_date": str(request_payload.get("start_date") or ""),
        "end_date": str(as_of_date),
        "missing_expected_traders": list(missing_expected_traders),
        "current_registry_path": str(current_registry_path.as_posix()),
    }


def _build_formal_reference_band_summary(
    *,
    profitability_after_fee: float | None,
    risk_adjusted_return_mean: float | None,
    max_drawdown_mean: float | None,
    win_rate_mean: float | None,
    trade_win_rate_mean: float | None,
    turnover_cost_ratio: float | None,
    source: str,
    window_days: int,
    min_window_days: int,
    max_window_days: int,
    member_window_days: list[int],
) -> JsonDict:
    payload: JsonDict = {
        "status": "ready",
        "window_days": int(window_days),
        "min_window_days": int(min_window_days),
        "max_window_days": int(max_window_days),
        "member_window_days": list(member_window_days),
    }
    if isinstance(profitability_after_fee, (int, float)):
        payload["profitability_after_fee"] = float(profitability_after_fee)
        payload["profitability_after_fee_source"] = str(source)
    if isinstance(risk_adjusted_return_mean, (int, float)):
        payload["risk_adjusted_return_mean"] = float(risk_adjusted_return_mean)
    if isinstance(max_drawdown_mean, (int, float)):
        payload["max_drawdown_mean"] = float(max_drawdown_mean)
    if isinstance(win_rate_mean, (int, float)):
        payload["win_rate_mean"] = float(win_rate_mean)
    if isinstance(trade_win_rate_mean, (int, float)):
        payload["trade_win_rate_mean"] = float(trade_win_rate_mean)
    if isinstance(turnover_cost_ratio, (int, float)):
        payload["turnover_cost_ratio"] = float(turnover_cost_ratio)
    return payload


def _build_policy_raw_compare_sidecar_contract(
    *,
    run_dir: Path,
    run_id: str,
    trader_type: str,
    as_of_date: str,
    artifact_id: str,
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    promotion_decision: Mapping[str, object],
    compatibility_signature: Mapping[str, object],
    selection_as_of_date: str = "",
    fair25d_trading_days: Sequence[str] | None = None,
    model_artifact_store_base_dir: str = "",
    formal_candidate_snapshot_binding: Mapping[str, object] | None = None,
    frozen_incumbent_registry_path: str = "",
    selection_identity: Mapping[str, object] | None = None,
    promotion_minimum_profitability_delta: float | None = None,
    sidecar_dir_override: Path | None = None,
    force_isolated_research_account: bool = False,
    evaluation_end_date: str = "",
    relative_cross_seed_prior: Mapping[str, object] | None = None,
    promotion_metric_scope: str = "",
    promotion_metric_scope_facts: Mapping[str, object] | None = None,
    expected_first_plan_day: str = "",
    frozen_bound_market_env: Mapping[str, object] | None = None,
    frozen_sector_calibration: Mapping[str, object] | None = None,
    frozen_cost_model_snapshot: Mapping[str, object] | None = None,
    frozen_risk_config_snapshot: Mapping[str, object] | None = None,
    frozen_policy_config_snapshot: Mapping[str, object] | None = None,
) -> JsonDict:
    training_as_of_date = str(as_of_date)
    evaluation_end_date = _normalize_calendar_date_text(evaluation_end_date)
    if evaluation_end_date:
        evaluation_days = _resolve_formal_reference_trading_days(as_of_date=evaluation_end_date, horizon_days=25)
        if (
            len(evaluation_days) != 25
            or evaluation_days[-1] != evaluation_end_date
            or (
                str(promotion_metric_scope or "").strip().lower() != "recent_fair25d"
                and evaluation_days[0] <= training_as_of_date
            )
            or list(fair25d_trading_days or []) != evaluation_days
        ):
            return {"status": "blocked", "reason": "policy_raw_oos_evaluation_window_invalid"}
        as_of_date = selection_as_of_date = evaluation_end_date
        force_isolated_research_account = True
    from zinfra.utils.process_lock import acquire_process_lock

    request_dir = sidecar_dir_override or run_dir / "policy_raw_compare"
    request_path = request_dir / "policy_raw_compare_request.json"
    request_lock_path = request_dir / "policy_raw_compare_request.risk.lock"
    request_lock = acquire_process_lock(path=str(request_lock_path))
    try:
        try:
            if str(promotion_metric_scope or "").strip().lower() == "recent_fair25d" and request_path.exists():
                existing = _read_json_dict(request_path)
                if (
                    existing.get("evaluation_trading_days") != list(fair25d_trading_days or ())
                    or existing.get("promotion_metric_scope_facts") != promotion_metric_scope_facts
                    or (expected_first_plan_day and existing.get("replay_preroll_date") != expected_first_plan_day)
                ):
                    return {"status": "blocked", "reason": "policy_raw_recent_window_changed_recheck_required"}
            bound_market_env = resolve_policy_raw_sidecar_lane_identity(
                request_path=request_path,
                prior=relative_cross_seed_prior,
            )
            if frozen_bound_market_env:
                if bound_market_env and bound_market_env != frozen_bound_market_env:
                    return {"status": "blocked", "reason": "policy_raw_bound_market_env_identity_mismatch"}
                bound_market_env = dict(frozen_bound_market_env)
            sector_calibration = resolve_policy_raw_sidecar_lane_identity(
                request_path=request_path,
                prior=relative_cross_seed_prior, field="sector_calibration",
            )
            if frozen_sector_calibration:
                if sector_calibration and sector_calibration != frozen_sector_calibration:
                    return {"status": "blocked", "reason": "policy_raw_frozen_sector_calibration_identity_mismatch"}
                sector_calibration = dict(frozen_sector_calibration)
            snapshot_receipt = resolve_policy_raw_sidecar_snapshot_receipt(
                request_path=request_path,
                prior=relative_cross_seed_prior,
                evaluation_days=fair25d_trading_days or _resolve_formal_reference_trading_days(as_of_date=as_of_date),
            )
            risk_snapshot = resolve_policy_raw_sidecar_risk_snapshot(
                request_path=request_path,
                prior=relative_cross_seed_prior,
                frozen=frozen_risk_config_snapshot,
            )
            policy_snapshot = resolve_policy_raw_sidecar_risk_snapshot(
                request_path=request_path,
                prior=relative_cross_seed_prior, kind="policy",
                frozen=frozen_policy_config_snapshot,
            )
            cost_snapshot = (
                resolve_policy_raw_sidecar_cost_model_snapshot(
                    request_path=request_path, prior=relative_cross_seed_prior, frozen=frozen_cost_model_snapshot,
                )
                if str(promotion_metric_scope or "").strip().lower() == "recent_fair25d" else {}
            )
        except (OSError, ValueError) as exc:
            return {"status": "blocked", "reason": str(exc)}
        result = _build_formal_reference_eval_sidecar_contract(
            run_dir=run_dir, run_id=run_id, trader_type=trader_type,
            as_of_date=as_of_date, artifact_id=artifact_id,
            challenger_compare_summary=challenger_compare_summary,
            challenger_compare_score=challenger_compare_score,
            promotion_decision=promotion_decision, compatibility_signature=compatibility_signature,
            selection_as_of_date=selection_as_of_date, fair25d_trading_days=fair25d_trading_days,
            model_artifact_store_base_dir=model_artifact_store_base_dir,
            formal_candidate_snapshot_binding=formal_candidate_snapshot_binding,
            frozen_incumbent_registry_path=frozen_incumbent_registry_path,
            selection_identity=selection_identity,
            sidecar_dir_override=request_dir,
            request_filename="policy_raw_compare_request.json",
            force_isolated_research_account=force_isolated_research_account,
            evaluation_snapshot_input_receipt=snapshot_receipt,
            evaluation_risk_config_snapshot=risk_snapshot,
            evaluation_policy_config_snapshot=policy_snapshot,
            evaluation_cost_model_snapshot=cost_snapshot,
            evaluation_lane_identities={"bound_market_env": bound_market_env, "sector_calibration": sector_calibration},
            relative_cross_seed_prior=relative_cross_seed_prior,
            expected_first_plan_day=expected_first_plan_day,
        )
        resolved_request_path = _resolve_existing_path(str(result.get("request_path") or ""))
        if resolved_request_path is None:
            return {**dict(result), "source": "research_only_policy_raw_compare_sidecar_contract"}
        request_payload = _read_json_dict(resolved_request_path)
        if bound_market_env:
            request_payload["bound_market_env"] = bound_market_env
        if sector_calibration:
            request_payload["sector_calibration"] = sector_calibration
        request_payload.update(
            {
                # Paired RAW may describe overlap diagnostics or post-training OOS.
                "request_kind": "paired_policy_raw",
                "request_source": "rl_training_post_eval_policy_raw_sidecar_contract",
                "evaluation_target_source": "policy_raw_seat_local",
                "promotion_minimum_profitability_delta": (
                    float(promotion_minimum_profitability_delta)
                    if isinstance(promotion_minimum_profitability_delta, (int, float))
                    else 0.0
                ),
            }
        )
        if promotion_metric_scope:
            request_payload["promotion_metric_scope"] = str(promotion_metric_scope)
        elif evaluation_end_date:
            request_payload["promotion_metric_scope"] = "post_training_oos"
        if promotion_metric_scope_facts:
            request_payload["promotion_metric_scope_facts"] = dict(promotion_metric_scope_facts)
        if evaluation_end_date:
            request_payload.update({
                "artifact_as_of_date": training_as_of_date, "training_as_of_date": training_as_of_date,
                "evaluation_end_date": evaluation_end_date,
            })
        notes = [str(item) for item in _list_value(request_payload, "notes") if str(item)]
        notes.extend(["paired_policy_raw_is_model_promotion_authority", "undeclared_overlap_fair25d_is_not_promotion_evidence"])
        request_payload["notes"] = list(dict.fromkeys(notes))
        _write_json(resolved_request_path, request_payload)
        return {
            **dict(result),
            "source": "research_only_policy_raw_compare_sidecar_contract",
            "evaluation_target_source": "policy_raw_seat_local",
        }
    finally:
        request_lock.release()


def build_policy_raw_oos_recheck_request(
    *,
    run_dir: Path,
    evaluation_end_date: str,
    fair25d_trading_days: Sequence[str] | None = None,
    sidecar_dir_override: Path | None = None,
    dry_run: bool = False,
    monitoring_only: bool = False,
) -> JsonDict:
    """Preflight without writes, or prepare an isolated OOS sidecar; never publish."""
    resolved_run_dir = Path(run_dir).resolve()
    manifest_path = resolved_run_dir / "manifest.json"
    manifest = _read_json_dict(manifest_path)
    metadata = _dict_value(manifest, "metadata")
    context: JsonDict = {"run_dir": str(resolved_run_dir.as_posix()), "facts_only": True}

    def _blocked(reason: str, **details: object) -> JsonDict:
        return {**context, "status": "blocked", "reason": reason, **details}

    status = str(manifest.get("status") or "").strip().lower()
    if status != "completed":
        return _blocked("policy_raw_oos_requires_completed_run", manifest_status=status)
    run_id = str(manifest.get("run_id") or resolved_run_dir.name).strip()
    trader_type = str(manifest.get("trader_type") or metadata.get("trader_type") or "").strip().lower()
    artifact_stage = _dict_value(_dict_value(manifest, "stages"), "artifact")
    artifact_id = str(artifact_stage.get("artifact_id") or metadata.get("artifact_id") or "").strip()
    training_as_of_date = str(manifest.get("as_of_date") or metadata.get("as_of_date")
                              or metadata.get("artifact_as_of_date") or "").strip()
    if trader_type not in {"stable", "trend", "opportunistic", "explorer"} or not artifact_id:
        return _blocked("policy_raw_oos_run_identity_incomplete", trader_type=trader_type, artifact_id=artifact_id)
    evaluation_end = str(evaluation_end_date or "").strip()
    context.update({"trader_type": trader_type, "artifact_id": artifact_id,
                    "training_as_of_date": training_as_of_date, "evaluation_end_date": evaluation_end})
    try:
        training_day = date.fromisoformat(training_as_of_date)
        evaluation_day = date.fromisoformat(evaluation_end)
    except ValueError:
        return _blocked("policy_raw_oos_date_invalid")
    if evaluation_day <= training_day:
        return _blocked("policy_raw_oos_window_not_after_training_cutoff")
    evaluation_days = [
        str(item).strip()
        for item in (fair25d_trading_days or _resolve_formal_reference_trading_days(as_of_date=evaluation_end, horizon_days=25))
        if str(item).strip()
    ]
    if len(evaluation_days) != 25 or evaluation_days[-1] != evaluation_end:
        return _blocked("policy_raw_oos_evaluation_window_not_25_trading_days", evaluation_trading_day_count=len(evaluation_days))
    canonical_evaluation_days = _resolve_formal_reference_trading_days(
        as_of_date=evaluation_end,
        horizon_days=25,
    )
    if canonical_evaluation_days != evaluation_days:
        return _blocked("policy_raw_oos_evaluation_window_not_canonical_trading_days")
    context.update({"evaluation_window_start": evaluation_days[0], "evaluation_window_end": evaluation_end})
    if date.fromisoformat(evaluation_days[0]) <= training_day:
        return _blocked("policy_raw_oos_evaluation_window_overlaps_training")
    schedule_mode = str(metadata.get("schedule_mode") or metadata.get("mode") or "").strip().lower()
    training_release_lane = str(metadata.get("training_release_lane") or "").strip().lower()
    repeat_index = _int_or_default(metadata.get("repeat_index"), 0)
    repeat_total = _int_or_default(metadata.get("repeat_total"), 0)
    is_formal_challenger = (
        schedule_mode == "formal" and training_release_lane == "formal_challenger"
    )
    is_seed1_oos = (
        is_formal_challenger
        and repeat_index == 1
        and repeat_total == 2
        and not bool(metadata.get("research_only"))
        and not bool(metadata.get("diagnostic_only"))
        and not bool(metadata.get("registry_write_applied"))
    )
    current_registry_path = resolved_run_dir.parent.parent / "trader_rl_incumbent_registry.json"
    current_registry = _read_json_dict(current_registry_path)
    current_incumbent = _dict_value(
        _dict_value(current_registry, "incumbents"), trader_type
    )
    is_promoted_monitor = (
        is_formal_challenger
        and repeat_index == 2
        and repeat_total == 2
        and not bool(metadata.get("research_only"))
        and not bool(metadata.get("diagnostic_only"))
        and bool(metadata.get("registry_write_applied"))
        and bool(metadata.get("formal_repeat_promotion_final"))
        and str(current_incumbent.get("artifact_id") or "").strip() == artifact_id
    )
    if not (is_promoted_monitor if monitoring_only else is_seed1_oos):
        return _blocked(
            "policy_raw_oos_requires_completed_formal_seed1"
            if not monitoring_only
            else "policy_raw_oos_monitor_requires_current_promoted_repeat2",
            schedule_mode=schedule_mode,
            training_release_lane=training_release_lane,
            repeat_index=repeat_index,
            repeat_total=repeat_total,
            registry_write_applied=bool(metadata.get("registry_write_applied")),
            monitoring_only=bool(monitoring_only),
            current_registry_artifact_id=str(current_incumbent.get("artifact_id") or ""),
        )
    compare_root = resolved_run_dir / "policy_raw_compare"
    if sidecar_dir_override is None:
        suffix = hashlib.sha256(f"{run_id}:{artifact_id}:{evaluation_end}".encode()).hexdigest()[:10]
        sidecar_dir = compare_root / f"oos_recheck_{evaluation_end.replace('-', '')}_{suffix}"
    else:
        sidecar_dir = Path(sidecar_dir_override).resolve()
    try:
        compare_root.resolve().relative_to(resolved_run_dir)
        if sidecar_dir.resolve() == compare_root.resolve():
            raise ValueError("overlap_sidecar_root")
        sidecar_dir.resolve().relative_to(compare_root.resolve())
    except ValueError:
        return _blocked("policy_raw_oos_sidecar_must_be_under_run_policy_raw_compare", sidecar_dir=str(sidecar_dir.as_posix()))
    binding = _dict_value(metadata, "formal_candidate_snapshot_binding")
    if (
        str(binding.get("status") or "").strip().lower() != "required"
        or not str(binding.get("candidate_snapshot_path") or "").strip()
        or not str(binding.get("expected_stock_selector_version_id") or "").strip()
    ):
        return _blocked("policy_raw_oos_selector_binding_required")
    selector_replay_identity = _dict_value(metadata, "selector_replay_identity")
    if str(selector_replay_identity.get("status") or "").strip().lower() != "ready":
        return _blocked("policy_raw_oos_selector_replay_identity_missing",
                        selector_replay_identity_status=str(selector_replay_identity.get("status") or "missing"),
                        selector_replay_identity_reason=str(selector_replay_identity.get("reason") or ""))
    model_identities = _dict_value(selector_replay_identity, "model_content_identities_by_trader")
    if (str(selector_replay_identity.get("selector_version_id") or "") != str(binding["expected_stock_selector_version_id"])
        or not _dict_value(selector_replay_identity, "selector_config")
        or not _dict_value(selector_replay_identity, "candidate_generation_config")
        or not _dict_value(selector_replay_identity, "selector_manifest_content_identity").get("sha256")
        or any(not _dict_value(model_identities, seat).get("sha256")
               for seat in ("stable", "trend", "opportunistic", "explorer"))):
        return _blocked("policy_raw_oos_selector_replay_identity_incomplete")
    frozen_registry_path = _resolve_existing_path(str(metadata.get("frozen_incumbent_registry_path") or ""))
    frozen_registry = _read_json_dict(frozen_registry_path)
    incumbents = _dict_value(frozen_registry, "incumbents")
    if any(not str(_dict_value(incumbents, seat).get("artifact_id") or "").strip()
           for seat in ("stable", "trend", "opportunistic", "explorer")):
        return _blocked("policy_raw_oos_frozen_incumbent_registry_missing_or_incomplete")
    request_path = sidecar_dir / "policy_raw_compare_request.json"
    replay_days = _resolve_formal_reference_replay_trading_days(evaluation_trading_days=evaluation_days)
    try:
        if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() == "research_iofast":
            if not replay_days:
                return _blocked("formal_reference_preroll_trading_day_not_ready")
            read_policy_raw_snapshot_input_receipt(start_date=replay_days[0], end_date=replay_days[-1])
        resolve_policy_raw_sidecar_snapshot_receipt(
            request_path=request_path, evaluation_days=evaluation_days, prior=None,
        )
        resolve_policy_raw_sidecar_risk_snapshot(request_path=request_path, prior=None)
        resolve_policy_raw_sidecar_risk_snapshot(request_path=request_path, prior=None, kind="policy")
    except (OSError, ValueError) as exc:
        return _blocked(str(exc))
    context["request_path"] = str(request_path.as_posix())
    output_path_keys = ("trader_rl_serving_registry_override_path", "incumbent_trader_rl_serving_registry_override_path",
        "current_incumbents_snapshot_override_path", "incumbent_current_incumbents_snapshot_override_path",
        "generated_plan_root_base", "incumbent_generated_plan_root_base",
        "trajectory_output_dir", "incumbent_trajectory_output_dir")

    def _path_guard(payload: Mapping[str, object]) -> JsonDict | None:
        account_root = str(payload.get("account_snapshot_root") or "")
        try:
            Path(account_root).resolve().relative_to((sidecar_dir / "research_accounts").resolve())
            if not _is_isolated_research_200k_account_root(account_root):
                raise ValueError("invalid_account_identity")
        except (ValueError, OSError):
            return _blocked("policy_raw_oos_research_account_identity_invalid", account_snapshot_root=account_root)
        for key in output_path_keys:
            target = str(payload.get(key) or "")
            try:
                if not target or Path(target).resolve() == sidecar_dir.resolve():
                    raise ValueError("missing_or_shared_output_root")
                Path(target).resolve().relative_to(sidecar_dir.resolve())
            except (ValueError, OSError):
                return _blocked("policy_raw_oos_output_path_outside_sidecar", path_key=key, path=target)
        return None

    if request_path.exists():
        existing = _read_json_dict(request_path)
        expected: JsonDict = {
            "run_id": run_id, "trader_type": trader_type, "artifact_id": artifact_id,
            "artifact_as_of_date": training_as_of_date, "training_as_of_date": training_as_of_date,
            "evaluation_end_date": evaluation_end, "evaluation_window_start": evaluation_days[0],
            "evaluation_window_end": evaluation_end, "evaluation_trading_days": evaluation_days,
            "replay_trading_days": replay_days,
            "promotion_metric_scope": "post_training_oos", "evaluation_target_source": "policy_raw_seat_local",
            "monitoring_only": bool(monitoring_only),
            "evaluation_seat_allocation_mode": "equal_seat", "alignment_mode": "formal-current",
            "replay_mode": "rebuild_all_with_current_incumbents", "horizons": [25],
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "selection_identity": _build_selection_identity(meta=metadata),
            "research_experiment_flags": {}, "trading_policy_override_path": "",
        }
        if any(existing.get(key, value if key in {"research_experiment_flags", "trading_policy_override_path"} else None) != value
               for key, value in expected.items()) or any(
            existing.get(key) is not value for key, value in
            (("refresh_derived", False), ("dry_run", False), ("prepare_only", False), ("write_reports", True))
        ) or any(not str(existing.get(key) or "").startswith("research_recheck_")
                 for key in ("runtime_channel", "incumbent_runtime_channel")):
            return _blocked("policy_raw_oos_existing_request_identity_mismatch")
        path_block = _path_guard(existing)
        if path_block:
            return path_block
        if _read_json_dict(Path(str(existing["incumbent_trader_rl_serving_registry_override_path"]))) != frozen_registry:
            return _blocked("policy_raw_oos_existing_frozen_incumbent_mismatch")
        return {**context, "status": "existing", "reason": "policy_raw_oos_request_already_exists"}
    if dry_run:
        return {**context, "status": "preflight_ready", "reason": "policy_raw_oos_preflight_only_not_executed"}
    compatibility_signature = _dict_value(metadata, "model_compatibility_signature") or _dict_value(metadata, "compatibility_signature")
    result = _build_policy_raw_compare_sidecar_contract(
        run_dir=resolved_run_dir, run_id=run_id, trader_type=trader_type,
        as_of_date=evaluation_end, artifact_id=artifact_id,
        challenger_compare_summary=_dict_value(metadata, "compare_summary"),
        challenger_compare_score=_safe_float_or_none(metadata.get("compare_score")) or 0.0,
        promotion_decision=_dict_value(metadata, "promotion_decision"),
        compatibility_signature=compatibility_signature,
        selection_as_of_date=evaluation_end, fair25d_trading_days=evaluation_days,
        model_artifact_store_base_dir=str(metadata.get("model_artifact_store_base_dir") or ""),
        formal_candidate_snapshot_binding=_dict_value(metadata, "formal_candidate_snapshot_binding"),
        frozen_incumbent_registry_path=str(metadata.get("frozen_incumbent_registry_path") or ""),
        selection_identity=_build_selection_identity(meta=metadata),
        promotion_minimum_profitability_delta=(
            _safe_float_or_none(_dict_value(metadata, "compare_config_effective").get("min_improvement_threshold")) or 0.0
        ),
        sidecar_dir_override=sidecar_dir, force_isolated_research_account=True,
    )
    built_request_path = _resolve_existing_path(str(result.get("request_path") or ""))
    if not isinstance(built_request_path, Path):
        return _blocked(str(result.get("reason") or "policy_raw_oos_request_not_written"))
    request_payload = _read_json_dict(built_request_path)
    path_block = _path_guard(request_payload)
    if path_block:
        return path_block
    request_payload.update({
        "training_as_of_date": training_as_of_date, "evaluation_end_date": evaluation_end,
        "promotion_metric_scope": "post_training_oos", "oos_qualification": "strict_post_training_window",
        "monitoring_only": bool(monitoring_only),
        "request_kind": (
            "research_only_policy_raw_post_training_oos_monitor"
            if monitoring_only
            else "research_only_policy_raw_post_training_oos"
        ),
        "request_source": "completed_training_run_oos_recheck_adapter", "facts_only": True,
    })
    notes = [str(item) for item in _list_value(request_payload, "notes") if str(item)]
    notes.extend(["strict_post_training_oos_only", "fresh_isolated_research_account_required",
                  "never_write_formal_registry_or_accounting"])
    if monitoring_only:
        notes.append("post_promotion_monitoring_only_no_auto_rollback")
    request_payload["notes"] = list(dict.fromkeys(notes))
    _write_json(built_request_path, request_payload)
    return {
        **dict(result),
        **context,
        "status": "planned",
        "reason": "policy_raw_oos_request_created",
        "request_path": str(built_request_path.as_posix()),
        "training_as_of_date": training_as_of_date, "evaluation_window_start": str(evaluation_days[0]),
        "evaluation_window_end": evaluation_end, "promotion_metric_scope": "post_training_oos", "facts_only": True,
    }


def _build_formal_reference_compare_summary(
    *,
    offline_eval_payload: Mapping[str, object],
    trader_type: str,
    artifact_id: str,
    fairness_window_qualification: Mapping[str, object] | None,
    replay_report: Mapping[str, object],
    formal_reference_eval: Mapping[str, object],
) -> JsonDict:
    result_key = f"{str(trader_type)}__25"
    results_payload = _dict_value(offline_eval_payload, "results")
    direct_result_raw = offline_eval_payload.get(result_key)
    nested_result_raw = results_payload.get(result_key)
    result_payload = direct_result_raw if isinstance(direct_result_raw, dict) else nested_result_raw if isinstance(nested_result_raw, dict) else {}
    candidate_payload = _dict_value(result_payload, "candidate")
    candidate_metrics = _dict_value(candidate_payload, "metrics")
    execution_diag = _dict_value(candidate_payload, "execution_diagnostics")
    cost_diag = _dict_value(execution_diag, "cost")
    fees_total = cost_diag.get("fees_total")
    final_value = candidate_metrics.get("final_value")
    total_return = candidate_metrics.get("total_return")
    max_drawdown = candidate_metrics.get("max_drawdown")
    win_rate = candidate_metrics.get("win_rate")
    profit_factor = candidate_metrics.get("profit_factor")
    sharpe_ratio = candidate_metrics.get("sharpe_ratio")
    window_start = str(result_payload.get("window_start") or "")
    window_end = str(result_payload.get("window_end") or offline_eval_payload.get("window_end") or "")
    plan_coverage_ratio = result_payload.get("plan_coverage_ratio")
    fairness = dict(fairness_window_qualification or {})
    temporal_oos = _dict_value(fairness, "temporal_oos_qualification")
    temporal_oos_status = str(
        temporal_oos.get("status") or fairness.get("temporal_oos_status") or ""
    ).strip().lower()
    fairness_allowed = fairness.get("can_be_used_for_replace_decision") is True
    explicit_scope = str(formal_reference_eval.get("promotion_metric_scope") or "").strip().lower()
    explicit_scope_facts = _dict_value(formal_reference_eval, "promotion_metric_scope_facts")
    explicit_recent_valid = (
        explicit_scope == "recent_fair25d"
        and str(explicit_scope_facts.get("freshness_status") or "").strip().lower() == "ok"
        and str(explicit_scope_facts.get("selection_policy") or "").strip().lower()
        == "pre_registered_single_candidate"
    )
    promotion_metric_scope = (
        "recent_fair25d" if explicit_recent_valid
        else "post_training_oos"
        if temporal_oos_status == "ok" and fairness_allowed
        else "overlap_diagnostic"
        if temporal_oos_status == "research_current_overlap"
        else "unavailable"
    )
    effective_evidence = _dict_value(result_payload, "effective_25d_evidence")
    effective_evidence_status = str(effective_evidence.get("status") or "missing").strip().lower()
    effective_evidence_ok = effective_evidence_status == "ok"
    evaluation_target_source = str(formal_reference_eval.get("evaluation_target_source") or "formal_current").strip().lower()
    expected_replay_mode = POLICY_RAW_ORDER_REPLAY_MODE if evaluation_target_source == "policy_raw_seat_local" else FORMAL_CURRENT_ORDER_REPLAY_MODE
    execution_semantics_ok = (
        str(candidate_payload.get("replay_mode") or "").strip() == expected_replay_mode and str(candidate_payload.get("execution_semantics") or "").strip() == NAMED_SEAT_EXECUTION_SEMANTICS
        and candidate_payload.get("buy_quantity_contract_version") == BUY_QUANTITY_CONTRACT_VERSION
    )
    # Full plan-file coverage is necessary but not sufficient. The offline evaluator
    # intentionally removes return metrics when the 25d signal evidence is weak;
    # never turn that diagnostic placeholder into a zero-return promotion baseline.
    can_replace = (fairness_allowed or explicit_recent_valid) and effective_evidence_ok and execution_semantics_ok
    trade_count = candidate_metrics.get("trade_count")
    turnover_cost_ratio: float | None = None
    turnover_cost_ratio_source = "unavailable_missing_or_invalid_fees_total_or_final_value"
    try:
        fees_value = (
            float(fees_total)
            if isinstance(fees_total, (int, float)) and not isinstance(fees_total, bool)
            else None
        )
        final_value_num = (
            float(final_value)
            if isinstance(final_value, (int, float)) and not isinstance(final_value, bool)
            else None
        )
        if (
            fees_value is not None
            and math.isfinite(fees_value)
            and fees_value >= 0.0
            and final_value_num is not None
            and math.isfinite(final_value_num)
            and final_value_num > 0.0
        ):
            turnover_cost_ratio = float(fees_value / final_value_num)
            turnover_cost_ratio_source = (
                "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value"
            )
    except (TypeError, ValueError, OverflowError, ZeroDivisionError):
        turnover_cost_ratio = None
    band_20_profitability = float(total_return) if isinstance(total_return, (int, float)) else None
    secondary_profitability = float(total_return) if isinstance(total_return, (int, float)) else band_20_profitability
    replay_results = _dict_value(replay_report, "results")
    summary: JsonDict = {
        "trader_type": str(trader_type),
        "artifact_id": str(artifact_id),
        "status": "ready" if can_replace else "degraded",
        "quality_gate_passed": bool(can_replace),
        "evidence_gate_passed": bool(can_replace),
        "effective_25d_evidence_status": str(effective_evidence_status),
        "effective_25d_evidence": dict(effective_evidence),
        "replay_mode": str(candidate_payload.get("replay_mode") or ""),
        "evaluation_target_source": evaluation_target_source,
        "execution_semantics": str(candidate_payload.get("execution_semantics") or ""),
        "execution_semantics_ok": bool(execution_semantics_ok),
        "profitability_mean": (float(total_return) if isinstance(total_return, (int, float)) else 0.0),
        "profitability_after_fee": (float(total_return) if isinstance(total_return, (int, float)) else None),
        "profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
        "profit_factor_mean": (float(profit_factor) if isinstance(profit_factor, (int, float)) else None),
        "risk_adjusted_return_mean": (float(sharpe_ratio) if isinstance(sharpe_ratio, (int, float)) else 0.0),
        "max_drawdown_mean": (float(max_drawdown) if isinstance(max_drawdown, (int, float)) else 0.0),
        "win_rate_mean": float(win_rate) if isinstance(win_rate, (int, float)) else None,
        "positive_day_rate_mean": float(win_rate) if isinstance(win_rate, (int, float)) else None,
        "trade_win_rate_mean": float(win_rate) if isinstance(win_rate, (int, float)) else None,
        "turnover_cost_ratio": turnover_cost_ratio,
        "turnover_cost_ratio_source": str(turnover_cost_ratio_source),
        "recent_horizon_window_days": int(result_payload.get("horizon") or 25),
        "recent_profitability_mean": (float(total_return) if isinstance(total_return, (int, float)) else 0.0),
        "recent_profitability_after_fee": (float(total_return) if isinstance(total_return, (int, float)) else None),
        "recent_profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
        "recent_compare_status": "ready" if can_replace else "degraded",
        "promotion_metric_scope": str(promotion_metric_scope),
        "promotion_metric_scope_facts": {
            **(dict(explicit_scope_facts) if explicit_recent_valid else {}),
            **(
                {
                    "temporal_status": str(
                        explicit_scope_facts.get("temporal_status")
                        or temporal_oos_status
                        or "missing"
                    )
                }
                if explicit_recent_valid
                else {"status": str(temporal_oos_status or "missing")}
            ),
            "training_cutoff": str(
                temporal_oos.get("challenger_training_as_of_date") or ""
            ),
            "evaluation_start": str(
                temporal_oos.get("compare_window_start") or window_start
            ),
            "evaluation_end": str(
                explicit_scope_facts.get("evaluation_end")
                or temporal_oos.get("compare_window_end")
                or window_end
            ),
            "facts_only": True,
        },
        "trader_window_band_eval_summaries": {
            "band_20d": _build_formal_reference_band_summary(
                profitability_after_fee=band_20_profitability,
                risk_adjusted_return_mean=(float(sharpe_ratio) if isinstance(sharpe_ratio, (int, float)) else None),
                max_drawdown_mean=(float(max_drawdown) if isinstance(max_drawdown, (int, float)) else None),
                win_rate_mean=float(win_rate) if isinstance(win_rate, (int, float)) else None,
                trade_win_rate_mean=float(win_rate) if isinstance(win_rate, (int, float)) else None,
                turnover_cost_ratio=turnover_cost_ratio,
                source="offline_eval.candidate.current_fair_window",
                window_days=20,
                min_window_days=18,
                max_window_days=22,
                member_window_days=[18, 19, 20, 21, 22],
            ),
            "band_10d": _build_formal_reference_band_summary(
                profitability_after_fee=secondary_profitability,
                risk_adjusted_return_mean=(float(sharpe_ratio) if isinstance(sharpe_ratio, (int, float)) else None),
                max_drawdown_mean=(float(max_drawdown) if isinstance(max_drawdown, (int, float)) else None),
                win_rate_mean=float(win_rate) if isinstance(win_rate, (int, float)) else None,
                trade_win_rate_mean=float(win_rate) if isinstance(win_rate, (int, float)) else None,
                turnover_cost_ratio=turnover_cost_ratio,
                source="offline_eval.candidate.current_fair_window",
                window_days=10,
                min_window_days=8,
                max_window_days=12,
                member_window_days=[8, 9, 10, 11, 12],
            ),
            "band_60d": _build_formal_reference_band_summary(
                profitability_after_fee=secondary_profitability,
                risk_adjusted_return_mean=(float(sharpe_ratio) if isinstance(sharpe_ratio, (int, float)) else None),
                max_drawdown_mean=(float(max_drawdown) if isinstance(max_drawdown, (int, float)) else None),
                win_rate_mean=float(win_rate) if isinstance(win_rate, (int, float)) else None,
                trade_win_rate_mean=float(win_rate) if isinstance(win_rate, (int, float)) else None,
                turnover_cost_ratio=turnover_cost_ratio,
                source="offline_eval.candidate.current_fair_window",
                window_days=60,
                min_window_days=55,
                max_window_days=65,
                member_window_days=[55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65],
            ),
        },
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "formal_reference_eval": dict(formal_reference_eval or {}),
        "evaluation_alignment_review": {
            "status": "production_reference_executed" if can_replace else "production_reference_partial",
            "facts_only": True,
            "current_eval_engine_family": "sb3_rollout_env",
            "current_eval_engine_scope": "training_post_eval_and_challenger_compare_summary",
            "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
            "production_reference_engine_scope": "formal_offline_eval_and_production_aligned_replay",
            "formal_reference_eval_status": str(formal_reference_eval.get("status") or ""),
            "formal_reference_eval_reason": str(formal_reference_eval.get("reason") or ""),
            "replay_window_coverage_facts": dict(fairness),
            "effective_plan_root": str(replay_results.get("effective_plan_root") or ""),
        },
        "errors": [] if can_replace else ["formal_reference_fairness_not_replace_ready"],
        "notes": [
            f"formal_reference_window={window_start}->{window_end}",
            f"plan_coverage_ratio={plan_coverage_ratio}",
            f"trade_count={trade_count}",
        ],
        "diagnostics_state": {
            "status": "ready" if can_replace else "degraded",
            "plan_coverage_ratio": plan_coverage_ratio,
            "replay_window_coverage_facts": dict(fairness),
            "window_start": window_start,
            "window_end": window_end,
            "trade_count": trade_count,
        },
    }
    return summary


def _extract_replay_offline_eval(
    replay_report: Mapping[str, object],
    *,
    expected_cost_snapshot: Mapping[str, object] | None = None,
) -> tuple[JsonDict, str, JsonDict]:
    replay_results = _dict_value(replay_report, "results")
    replay_offline_eval = _dict_value(replay_results, "offline_eval_replay")
    replay_items = _list_value(replay_offline_eval, "items")
    offline_eval_history_path = ""
    for item in reversed(replay_items):
        if not isinstance(item, dict):
            continue
        artifacts = _dict_value(item, "artifacts")
        path_text, report, _ = resolve_offline_eval_artifact_path(artifacts, view="active")
        offline_eval_history_path = str(path_text or "").strip()
        if report:
            if expected_cost_snapshot is not None:
                from zservices.trading.replay.index_service import replay_cost_model_snapshot_matches_execution

                if not replay_cost_model_snapshot_matches_execution(expected_cost_snapshot, report.get("config")):
                    return {}, offline_eval_history_path, {
                        "status": "unavailable",
                        "reason": "policy_raw_scorecard_cost_model_snapshot_mismatch",
                        "facts_only": True,
                    }
            return (
                report,
                offline_eval_history_path,
                resolve_replay_window_coverage_facts(replay_results),
            )
        if offline_eval_history_path:
            break
    return (
        {},
        str(offline_eval_history_path),
        resolve_replay_window_coverage_facts(replay_results),
    )


def _build_rolling_research_account_evidence(
    *,
    replay_report: Mapping[str, object],
    replay_trading_days: Sequence[str],
    evaluation_trading_days: Sequence[str],
) -> JsonDict:
    """Prove that a policy RAW lane used the canonical continuous account timeline."""
    replay_results = _dict_value(replay_report, "results")
    backfill = _dict_value(replay_results, "backfill")
    rolling_account = _dict_value(backfill, "rolling_research_account")
    expected_replay_days = [str(item) for item in replay_trading_days]
    expected_evaluation_days = [str(item) for item in evaluation_trading_days]
    execution_days = [dict(item) for item in _list_value(rolling_account, "execution_days") if isinstance(item, dict)]
    observed_execution_days = [str(item.get("execution_date") or "").strip() for item in execution_days]
    observed_execution_semantics = {str(item.get("execution_semantics") or "").strip() for item in execution_days}
    quantity_versions_current = all(
        _dict_value(item, "execution_input_identity").get("buy_quantity_contract_version") == BUY_QUANTITY_CONTRACT_VERSION for item in execution_days
    )
    account_root = _resolve_existing_path(str(rolling_account.get("account_snapshot_root") or ""))
    account_epoch = _read_json_dict(account_root / "account_epoch.json" if isinstance(account_root, Path) else None)
    history_root = (
        account_root if isinstance(account_root, Path) and account_root.name == "account_snapshot_history" else account_root / "account_snapshot_history" if isinstance(account_root, Path) else None
    )
    epoch_id = str(account_epoch.get("epoch_id") or "").strip()
    valid_snapshot_days: list[str] = []
    if isinstance(history_root, Path):
        for trading_day in expected_replay_days:
            snapshot = _read_json_dict(history_root / f"{trading_day}_account_snapshot.json")
            if str(snapshot.get("status") or "").strip().lower() == "ok" and str(snapshot.get("epoch_id") or "").strip() == epoch_id and str(snapshot.get("as_of_date") or "").strip() == trading_day:
                valid_snapshot_days.append(trading_day)

    observed_execution_day_count = _int_or_default(rolling_account.get("execution_day_count"), 0)
    execution_timeline_complete = (
        observed_execution_day_count == len(expected_evaluation_days) and observed_execution_days == expected_evaluation_days and observed_execution_semantics == {NAMED_SEAT_EXECUTION_SEMANTICS}
        and quantity_versions_current
    )
    epoch_ready = (
        str(account_epoch.get("source") or "").strip() == ROLLING_RESEARCH_SEED_SOURCE
        and bool(account_epoch.get("research_only"))
        and _int_or_default(account_epoch.get("schema_version"), 0) == 1
        and bool(epoch_id)
        and str(account_epoch.get("reset_at") or "").startswith(expected_replay_days[0] if expected_replay_days else "missing")
        and _safe_float_or_none(account_epoch.get("initial_capital")) == 200000.0
    )
    events_path = account_root / "account_events.jsonl" if isinstance(account_root, Path) else None
    timeline_ready = (
        str(rolling_account.get("status") or "").strip().lower() == "ok"
        and len(expected_evaluation_days) == 25
        and len(expected_replay_days) == 26
        and valid_snapshot_days == expected_replay_days
        and epoch_ready
        and isinstance(events_path, Path)
        and events_path.is_file()
        and execution_timeline_complete
    )
    identity_payload = {
        "semantics_version": "account_epoch_events_continuous_t1_v1",
        "account_epoch_schema_version": _int_or_default(account_epoch.get("schema_version"), 0),
        "account_epoch_source": str(account_epoch.get("source") or ""),
        "account_epoch_id": epoch_id,
        "account_epoch_reset_at": str(account_epoch.get("reset_at") or ""),
        "account_epoch_initial_capital": _safe_float_or_none(account_epoch.get("initial_capital")),
        "evaluation_trading_days": expected_evaluation_days,
        "replay_preroll_date": expected_replay_days[0] if expected_replay_days else "",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
        "required_execution_day_count": len(expected_evaluation_days),
        "required_snapshot_count": len(expected_replay_days),
    }
    identity_json = json.dumps(identity_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "status": "ok" if timeline_ready else "error",
        "reason": "ok" if timeline_ready else "rolling_research_account_continuity_invalid",
        **identity_payload,
        "continuity_contract_digest": hashlib.sha256(identity_json.encode("utf-8")).hexdigest()[:16],
        "observed_execution_day_count": int(observed_execution_day_count),
        "effective_execution_day_count": (len(expected_evaluation_days) if timeline_ready else 0),
        "validated_snapshot_count": len(valid_snapshot_days),
        "facts_only": True,
    }


def _validate_paired_rolling_account_evidence(
    *,
    challenger: Mapping[str, object],
    incumbent: Mapping[str, object],
) -> JsonDict:
    reasons: list[str] = []
    for label, evidence in (("challenger", challenger), ("incumbent", incumbent)):
        if str(evidence.get("status") or "") != "ok":
            reasons.append(f"{label}_rolling_research_account_invalid")
        if _int_or_default(evidence.get("effective_execution_day_count"), 0) != 25:
            reasons.append(f"{label}_rolling_research_account_day_count_invalid")
        if str(evidence.get("semantics_version") or "") != "account_epoch_events_continuous_t1_v1":
            reasons.append(f"{label}_rolling_research_account_semantics_invalid")
    challenger_digest = str(challenger.get("continuity_contract_digest") or "")
    incumbent_digest = str(incumbent.get("continuity_contract_digest") or "")
    if not challenger_digest or challenger_digest != incumbent_digest:
        reasons.append("paired_rolling_research_account_identity_mismatch")
    return {
        "status": "ok" if not reasons else "error",
        "reason": "ok" if not reasons else reasons[0],
        "reasons": reasons,
        "continuity_contract_digest": challenger_digest,
        "semantics_version": str(challenger.get("semantics_version") or ""),
        "effective_execution_day_count": _int_or_default(challenger.get("effective_execution_day_count"), 0),
        "facts_only": True,
    }


@hold_training_snapshot_read_lease()
def _build_formal_reference_eval_identity(
    *,
    reason: str,
    source: str,
    request_path: str,
    offline_eval_history_path: str,
    effective_plan_root: str,
    fairness_window_qualification: Mapping[str, object],
    account_snapshot_root: str,
    selector_snapshot_content_digest: str,
    account_seed_content_digest: str,
    account_seed_contract_version: str,
    shared_execution_condition_identity: Mapping[str, object],
    actual_execution_alignment: Mapping[str, object],
    evaluation_snapshot_input_receipt: Mapping[str, object],
    bound_market_env: Mapping[str, object],
    sector_calibration: Mapping[str, object],
    runtime_channel: str,
    evaluation_target_source: str,
    replay_mode: str,
    execution_semantics: str,
    trajectory_artifact: Mapping[str, object],
    replay_preroll_date: str,
    compare_window_start: str,
    compare_window_end: str,
    rolling_research_account_evidence: Mapping[str, object],
    promotion_metric_scope: str,
    promotion_metric_scope_facts: Mapping[str, object],
) -> JsonDict:
    """Build the shared identity portion of a paired formal reference result.

    Challenger and incumbent entries intentionally retain their caller-owned
    source/reason and window-end insertion order. This helper only removes the
    duplicate field assembly; it does not merge their distinct evidence roles.
    """
    return {
        "status": "executed",
        "reason": str(reason),
        "engine_family": "unified_training_evaluator_real_daily_backtest",
        "source": str(source),
        "facts_only": True,
        "request_path": str(request_path),
        "offline_eval_history_path": str(offline_eval_history_path),
        "effective_plan_root": str(effective_plan_root),
        "replay_window_coverage_facts": dict(fairness_window_qualification),
        "account_snapshot_root": str(account_snapshot_root),
        "selector_snapshot_content_digest": str(selector_snapshot_content_digest),
        "account_seed_content_digest": str(account_seed_content_digest),
        "account_seed_contract_version": str(account_seed_contract_version),
        "shared_execution_condition_identity": dict(shared_execution_condition_identity),
        "actual_execution_alignment": dict(actual_execution_alignment),
        "evaluation_snapshot_input_receipt": dict(evaluation_snapshot_input_receipt),
        "bound_market_env": dict(bound_market_env),
        "sector_calibration": dict(sector_calibration),
        "runtime_channel": str(runtime_channel),
        "evaluation_target_source": str(evaluation_target_source),
        "replay_mode": str(replay_mode),
        "execution_semantics": str(execution_semantics),
        "trajectory_artifact": dict(trajectory_artifact),
        "replay_preroll_date": str(replay_preroll_date),
        "compare_window_start": str(compare_window_start),
        **({"compare_window_end": str(compare_window_end)} if compare_window_end else {}),
        "rolling_research_account_evidence": dict(rolling_research_account_evidence),
        "promotion_metric_scope": str(promotion_metric_scope),
        "promotion_metric_scope_facts": dict(promotion_metric_scope_facts),
    }



def _bind_legacy_replay_sector_timeline(
    *, lanes: Mapping[str, JsonDict], plan_dates: Sequence[str],
) -> None:
    legacy = [
        (profiles, seat)
        for profiles in lanes.values()
        for seat in profiles
        if _dict_value(profiles, seat).get("binding_version") == "legacy_runtime_snapshot"
    ]
    if not legacy:
        return
    timeline = build_replay_sector_calibration_timeline(plan_dates=plan_dates)
    for profiles, seat in legacy:
        profiles[seat] = {"binding_version": "legacy_runtime_plan_date_v1", "by_plan_date": timeline}


def _build_policy_raw_sector_replay_inputs(
    *, request_payload: Mapping[str, object], lane_registries: Mapping[str, str],
    plan_dates: Sequence[str],
) -> dict[str, JsonDict]:
    traders = [str(item) for item in _list_value(request_payload, "trader_types")]
    previous = _dict_value(request_payload, "sector_calibration")
    resolved = {
        lane: build_replay_sector_calibration_identity(registry_path=path, trader_types=traders)
        for lane, path in lane_registries.items()
    }
    if previous:
        if not resolve_policy_raw_sector_calibration_digest(request_payload):
            raise ValueError("policy_raw_existing_sector_calibration_identity_invalid")
        for lane, identities in resolved.items():
            frozen = _dict_value(previous, lane)
            seats, _ = resolve_replay_sector_calibration_inputs(identity=frozen, plan_dates=plan_dates)
            for seat in seats:
                if _dict_value(identities, seat).get("binding_version") != "legacy_runtime_snapshot":
                    raise ValueError("policy_raw_sector_calibration_seats_mismatch")
                identities[seat] = frozen[seat]
        return {lane_registries[lane]: identities for lane, identities in resolved.items()}
    if (request_payload.get("promotion_metric_scope") == "recent_fair25d"
            and "incumbent" in lane_registries and not request_payload.get("monitoring_only")):
        _bind_legacy_replay_sector_timeline(lanes=resolved, plan_dates=plan_dates)
    return {lane_registries[lane]: identities for lane, identities in resolved.items()}


@hold_training_snapshot_read_lease()
def _execute_formal_reference_eval_sidecar_impl(
    *,
    runtime_dir: Path,
    request_path: Path,
    trader_type: str,
    artifact_id: str,
    request_payload: JsonDict | None = None,
) -> JsonDict:
    if request_payload is None:
        request_payload = _read_json_dict(request_path)
    if not request_payload:
        return {
            "status": "blocked",
            "reason": "formal_reference_request_missing_or_invalid",
            "request_path": str(request_path.as_posix()),
        }
    if str(request_payload.get("evaluation_target_source") or "") == "policy_raw_seat_local":
        candidate_manifest_guard = _validate_policy_raw_candidate_manifest_ready(
            request_payload=request_payload,
            trader_type=str(trader_type),
            artifact_id=str(artifact_id),
        )
        if str(candidate_manifest_guard.get("status") or "") != "ready":
            return {
                **dict(candidate_manifest_guard),
                "request_path": str(request_path.as_posix()),
                "engine_family": "unified_training_evaluator_real_daily_backtest",
            }
        incumbent_registry = _resolve_existing_path(
            str(request_payload.get("incumbent_trader_rl_serving_registry_override_path") or "")
        )
        if incumbent_registry is not None:
            incumbent_manifest_conflict = _find_policy_raw_incumbent_manifest_conflict(
                _dict_value(_read_json_dict(incumbent_registry), "incumbents"),
                [str(item) for item in _list_value(request_payload, "trader_types")],
            )
            if incumbent_manifest_conflict:
                return {
                    **incumbent_manifest_conflict,
                    "request_path": str(request_path.as_posix()),
                    "engine_family": "unified_training_evaluator_real_daily_backtest",
                }
    evaluation_trading_days = [str(item).strip() for item in _list_value(request_payload, "evaluation_trading_days") if str(item).strip()]
    replay_trading_days = [str(item).strip() for item in _list_value(request_payload, "replay_trading_days") if str(item).strip()]
    if (
        len(evaluation_trading_days) != 25
        or len(replay_trading_days) != 26
        or replay_trading_days[1:] != evaluation_trading_days
        or str(request_payload.get("start_date") or "") != replay_trading_days[0]
        or str(request_payload.get("end_date") or "") != evaluation_trading_days[-1]
        or str(request_payload.get("evaluation_window_start") or "") != evaluation_trading_days[0]
        or str(request_payload.get("evaluation_window_end") or "") != evaluation_trading_days[-1]
    ):
        return {
            "status": "error",
            "reason": "formal_reference_replay_window_contract_invalid",
            "request_path": str(request_path.as_posix()),
            "evaluation_trading_day_count": int(len(evaluation_trading_days)),
            "replay_trading_day_count": int(len(replay_trading_days)),
        }
    sidecar_dir = request_path.parent
    trajectory_output_dir = str(request_payload.get("trajectory_output_dir") or (sidecar_dir / "trajectories" / "challenger").as_posix())
    incumbent_trajectory_output_dir = str(request_payload.get("incumbent_trajectory_output_dir") or (sidecar_dir / "trajectories" / "incumbent").as_posix())

    def _run_replay(
        *,
        registry_override_path: str,
        current_incumbents_snapshot_override_path: str,
        runtime_channel: str,
        generated_plan_root_base: str,
        trajectory_output_dir: str,
    ) -> JsonDict:
        # A trajectory is written only after offline evaluation completes.  It is
        # therefore not a valid resume marker for an interrupted plan replay.
        use_resume = bool(request_payload.get("use_resume", True))
        account_snapshot_root = str(request_payload.get("account_snapshot_root") or "")
        _reject_formal_accounting_root(account_snapshot_root)
        selection_identity = _dict_value(request_payload, "selection_identity")
        if str(request_payload.get("evaluation_target_source") or "") == "policy_raw_seat_local":
            selection_identity = {**selection_identity, "bound_market_env": bound_identities[registry_override_path], "sector_calibration": sector_identities[registry_override_path]}
            if snapshot_receipt:
                selection_identity["evaluation_snapshot_input_receipt"] = snapshot_receipt
        report = generate_production_aligned_replay_report(
            start_date=str(request_payload.get("start_date") or ""),
            end_date=str(request_payload.get("end_date") or ""),
            trader_types=_list_value(request_payload, "trader_types"),
            horizons=_list_value(request_payload, "horizons"),
            replay_mode=str(request_payload.get("replay_mode") or "historical_artifacts_only"),
            window_sampling=str(request_payload.get("window_sampling") or "latest_only"),
            plan_root=str(request_payload.get("plan_root") or "reports/trader_plans"),
            snapshot_root=str(request_payload.get("snapshot_root") or "runtime_data/stock_selection_history"),
            generated_plan_root_base=str(generated_plan_root_base),
            account_snapshot_root=account_snapshot_root,
            write_reports=bool(request_payload.get("write_reports", True)),
            retention_days=_int_or_default(request_payload.get("retention_days"), 365),
            refresh_derived=bool(request_payload.get("refresh_derived", False)),
            dry_run=bool(request_payload.get("dry_run", False)),
            prepare_only=bool(request_payload.get("prepare_only", False)),
            use_resume=bool(use_resume),
            request_source=str(request_payload.get("request_source") or "rl_training_post_eval_sidecar_contract"),
            runtime_channel=str(runtime_channel),
            alignment_mode=str(request_payload.get("alignment_mode") or "formal-current"),
            evaluation_seat_allocation_mode=str(request_payload.get("evaluation_seat_allocation_mode") or "equal_seat"),
            evaluation_target_source=str(request_payload.get("evaluation_target_source") or "formal_current"),
            research_experiment_flags=_dict_value(request_payload, "research_experiment_flags"),
            selection_identity=selection_identity,
            evaluation_cost_model_snapshot=cost_snapshot,
            trading_policy_override_path=str(request_payload.get("trading_policy_override_path") or ""),
            current_incumbents_snapshot_override_path=str(current_incumbents_snapshot_override_path),
            trader_rl_serving_registry_override_path=str(registry_override_path),
            trajectory_output_dir=str(trajectory_output_dir),
            trace_id=str(request_payload.get("trace_id") or ""),
            parent_trace_id=str(request_payload.get("parent_trace_id") or ""),
        )
        if str(request_payload.get("evaluation_target_source") or "") == "policy_raw_seat_local" and str(report.get("status") or "") in {"ok", "partial_error"}:
            actual = _dict_value(_dict_value(report, "results"), "shared_execution_condition_identity")
            if actual.get("evaluation_risk_config_snapshot") != risk_snapshot:
                raise ValueError("policy_raw_actual_risk_snapshot_mismatch")
            if actual.get("evaluation_policy_config_snapshot") != policy_snapshot:
                raise ValueError("policy_raw_actual_policy_snapshot_mismatch")
            if cost_snapshot is not None and not request_payload.get("prepare_only") and not request_payload.get("dry_run"):
                from zservices.trading.replay.index_service import replay_cost_model_snapshot_matches_execution

                if not replay_cost_model_snapshot_matches_execution(cost_snapshot, actual):
                    raise ValueError("policy_raw_actual_cost_model_snapshot_mismatch")
            actual_selection = _dict_value(_dict_value(report, "request"), "selection_identity")
            if actual_selection.get("bound_market_env") != selection_identity.get("bound_market_env"):
                raise ValueError("policy_raw_actual_bound_market_env_identity_mismatch")
            if actual_selection.get("sector_calibration") != selection_identity.get("sector_calibration"):
                raise ValueError("policy_raw_actual_sector_calibration_identity_mismatch")
        return report

    incumbent_registry_override_path = str(request_payload.get("incumbent_trader_rl_serving_registry_override_path") or "").strip()
    incumbent_replay_report: JsonDict = {}
    cost_snapshot: JsonDict | None = None
    try:
        _ensure_replay_services_configured_for_sidecar()
        challenger_registry = str(request_payload.get("trader_rl_serving_registry_override_path") or "")
        raw = str(request_payload.get("evaluation_target_source") or "") == "policy_raw_seat_local"
        risk_snapshot = bind_policy_raw_risk_config_snapshot(request_path=request_path, request_payload=request_payload) if raw else None
        policy_snapshot = bind_policy_raw_risk_config_snapshot(request_path=request_path, request_payload=request_payload, kind="policy") if raw else None
        snapshot_receipt = bind_policy_raw_snapshot_input_receipt(
            request_path=request_path, request_payload=request_payload,
        ) if raw else {}
        lane_registries = {"challenger": challenger_registry}
        if incumbent_registry_override_path:
            lane_registries["incumbent"] = incumbent_registry_override_path
        sector_identities = _build_policy_raw_sector_replay_inputs(
            request_payload=request_payload, lane_registries=lane_registries, plan_dates=replay_trading_days,
        ) if raw else {}
        with use_bound_serving_risk_snapshot(risk_snapshot), use_bound_serving_policy_snapshot(policy_snapshot), freeze_replay_bound_market_env_inputs(
            registry_paths=([incumbent_registry_override_path] if incumbent_registry_override_path else []) + [challenger_registry] if raw else [],
            trader_types=[str(item) for item in _list_value(request_payload, "trader_types")],
            plan_dates=replay_trading_days,
            allow_research_bound_facts=raw,
        ) as bound_identities:
            if raw and incumbent_registry_override_path:
                bind_policy_raw_lane_identity(
                    request_path=request_path, request_payload=request_payload, field="sector_calibration",
                    identities={"challenger": sector_identities[challenger_registry],
                                "incumbent": sector_identities[incumbent_registry_override_path]},
                )
                bind_policy_raw_lane_identity(
                    request_path=request_path, request_payload=request_payload,
                    identities={"challenger": bound_identities[challenger_registry],
                                "incumbent": bound_identities[incumbent_registry_override_path]},
                )
                if (
                    request_payload.get("promotion_metric_scope") == "recent_fair25d"
                    and not request_payload.get("prepare_only")
                    and not request_payload.get("dry_run")
                    and not request_payload.get("monitoring_only")
                    and not resolve_policy_raw_bound_market_env_digest(
                        request_payload,
                        evaluation_window_start=evaluation_trading_days[0],
                        first_plan_date=replay_trading_days[0],
                    )
                ):
                    return {
                        "status": "blocked",
                        "reason": "policy_raw_bound_market_env_identity_invalid",
                        "request_path": str(request_path.as_posix()),
                        "facts_only": True,
                    }
            if raw and not (request_payload.get("prepare_only") or request_payload.get("dry_run")) and (
                request_payload.get("promotion_metric_scope") == "recent_fair25d"
                or "evaluation_cost_model_snapshot" in request_payload
            ):
                from zservices.trading.replay.index_service import resolve_replay_cost_model_snapshot

                cost_input = request_payload.get("evaluation_cost_model_snapshot")
                if not isinstance(cost_input, Mapping):
                    raise ValueError("policy_raw_recent_cost_model_snapshot_missing")
                cost_snapshot = resolve_replay_cost_model_snapshot(cost_input)
            if incumbent_registry_override_path:
                incumbent_replay_report = _run_replay(
                    registry_override_path=str(incumbent_registry_override_path),
                    current_incumbents_snapshot_override_path=str(request_payload.get("incumbent_current_incumbents_snapshot_override_path") or ""),
                    runtime_channel=str(request_payload.get("incumbent_runtime_channel") or ""),
                    generated_plan_root_base=str(request_payload.get("incumbent_generated_plan_root_base") or ""),
                    trajectory_output_dir=str(incumbent_trajectory_output_dir),
                )
            replay_report = _run_replay(
                registry_override_path=challenger_registry,
                current_incumbents_snapshot_override_path=str(request_payload.get("current_incumbents_snapshot_override_path") or ""),
                runtime_channel=str(request_payload.get("runtime_channel") or ""),
                generated_plan_root_base=str(request_payload.get("generated_plan_root_base") or ""),
                trajectory_output_dir=str(trajectory_output_dir),
            )
    except (TypeError, ValueError, OSError, RuntimeError) as exc:
        return {
            "status": "error",
            "reason": "formal_reference_replay_failed",
            "error": str(exc),
            "request_path": str(request_path.as_posix()),
        }
    replay_status = str(replay_report.get("status") or "").strip().lower()
    replay_reason = str(replay_report.get("reason") or "").strip()
    if replay_status and replay_status not in {"ok", "partial_error"}:
        return {
            "status": "error",
            "reason": "formal_reference_replay_not_ready",
            "request_path": str(request_path.as_posix()),
            "replay_report_status": str(replay_report.get("status") or ""),
            "replay_report_reason": str(replay_reason),
            "replay_report": replay_report,
        }
    offline_eval_payload, offline_eval_history_path, fairness_window_qualification = _extract_replay_offline_eval(
        replay_report, expected_cost_snapshot=cost_snapshot,
    )
    if not offline_eval_payload:
        return {
            "status": "error",
            "reason": (
                fairness_window_qualification.get("reason") if offline_eval_history_path else None
            ) or "formal_reference_offline_eval_missing",
            "request_path": str(request_path.as_posix()),
            "replay_report": replay_report,
            "replay_report_status": str(replay_report.get("status") or ""),
            "replay_report_reason": str(replay_reason),
            "offline_eval_history_path": str(offline_eval_history_path),
        }
    result_payload_raw = offline_eval_payload.get(f"{str(trader_type)}__25")
    results_payload = _dict_value(offline_eval_payload, "results")
    nested_result_payload_raw = results_payload.get(f"{str(trader_type)}__25")
    result_payload = result_payload_raw if isinstance(result_payload_raw, dict) else nested_result_payload_raw if isinstance(nested_result_payload_raw, dict) else {}
    requested_window_end = str(request_payload.get("end_date") or "").strip()
    requested_window_start = str(request_payload.get("evaluation_window_start") or "").strip()
    compare_window_start = str(result_payload.get("window_start") or offline_eval_payload.get("window_start") or "").strip()
    compare_window_end = str(result_payload.get("window_end") or offline_eval_payload.get("window_end") or "").strip()
    if (requested_window_start and compare_window_start != requested_window_start) or (requested_window_end and compare_window_end != requested_window_end):
        return {
            "status": "error",
            "reason": "formal_reference_offline_eval_window_mismatch",
            "request_path": str(request_path.as_posix()),
            "offline_eval_history_path": str(offline_eval_history_path),
            "requested_window_start": str(requested_window_start),
            "compare_window_start": str(compare_window_start),
            "requested_window_end": str(requested_window_end),
            "compare_window_end": str(compare_window_end),
            "replay_report": replay_report,
            "replay_report_status": str(replay_report.get("status") or ""),
            "replay_report_reason": str(replay_reason),
        }
    candidate_registry = _read_json_dict(_resolve_existing_path(str(request_payload.get("trader_rl_serving_registry_override_path") or "")))
    candidate_entry = _dict_value(_dict_value(candidate_registry, "incumbents"), str(trader_type))
    candidate_manifest = _read_json_dict(_resolve_existing_path(str(candidate_entry.get("manifest_path") or "")))
    fairness_window_qualification = _apply_temporal_oos_qualification(
        fairness_window_qualification=fairness_window_qualification,
        # The evaluation end date may be later than the model build date.  PIT
        # qualification must anchor to the artifact's recorded training cutoff,
        # not to the fair-window end date.
        challenger_training_as_of_date=str(
            request_payload.get("artifact_as_of_date")
            or request_payload.get("as_of_date")
            or ""
        ),
        compare_window_start=str(compare_window_start),
        compare_window_end=str(compare_window_end),
        sector_calibration_status=_resolve_sector_calibration_temporal_status(
            metadata=_dict_value(candidate_manifest, "metadata"),
            training_as_of_date=str(request_payload.get("artifact_as_of_date") or request_payload.get("as_of_date") or ""),
        ),
    )
    candidate_result_payload = _dict_value(result_payload, "candidate")
    candidate_trajectory_raw = candidate_result_payload.get("trajectory_artifact")
    candidate_trajectory = dict(candidate_trajectory_raw) if isinstance(candidate_trajectory_raw, dict) else {}
    replay_results = _dict_value(replay_report, "results")
    rolling_account_evidence = _build_rolling_research_account_evidence(
        replay_report=replay_report,
        replay_trading_days=replay_trading_days,
        evaluation_trading_days=evaluation_trading_days,
    )
    frozen_replay_inputs = _dict_value(replay_results, "frozen_replay_input_digests")
    account_seed_contract = _dict_value(replay_results, "policy_raw_equal_seat_account_contract")
    selector_snapshot_digest = _dict_value(frozen_replay_inputs, "selector_snapshot")
    account_seed_digest = _dict_value(frozen_replay_inputs, "account_seed")
    formal_reference_eval = _build_formal_reference_eval_identity(
        reason="formal_reference_replay_completed",
        source="research_only_formal_reference_sidecar",
        request_path=str(request_path.as_posix()),
        offline_eval_history_path=str(offline_eval_history_path),
        effective_plan_root=str(_dict_value(replay_report, "results").get("effective_plan_root") or ""),
        fairness_window_qualification=dict(fairness_window_qualification or {}),
        account_snapshot_root=str(request_payload.get("account_snapshot_root") or ""),
        selector_snapshot_content_digest=str(selector_snapshot_digest.get("content_digest") or ""),
        account_seed_content_digest=str(account_seed_digest.get("content_digest") or ""),
        account_seed_contract_version=str(account_seed_contract.get("contract_version") or ""),
        shared_execution_condition_identity=_dict_value(replay_results, "shared_execution_condition_identity"),
        actual_execution_alignment=_dict_value(
            _dict_value(replay_results, "lane_comparability_evidence"),
            "actual_execution_alignment",
        ),
        evaluation_snapshot_input_receipt=_dict_value(_dict_value(_dict_value(replay_report, "request"), "selection_identity"), "evaluation_snapshot_input_receipt"),
        bound_market_env=_dict_value(_dict_value(_dict_value(replay_report, "request"), "selection_identity"), "bound_market_env"),
        sector_calibration=_dict_value(_dict_value(_dict_value(replay_report, "request"), "selection_identity"), "sector_calibration"),
        runtime_channel=str(request_payload.get("runtime_channel") or ""),
        evaluation_target_source=str(request_payload.get("evaluation_target_source") or "formal_current"),
        replay_mode=str(candidate_result_payload.get("replay_mode") or ""),
        execution_semantics=str(candidate_result_payload.get("execution_semantics") or ""),
        trajectory_artifact=dict(candidate_trajectory),
        replay_preroll_date=str(replay_trading_days[0]),
        compare_window_start=str(compare_window_start),
        compare_window_end="",
        rolling_research_account_evidence=dict(rolling_account_evidence),
        promotion_metric_scope=str(request_payload.get("promotion_metric_scope") or ""),
        promotion_metric_scope_facts=_dict_value(request_payload, "promotion_metric_scope_facts"),
    )
    compare_summary = _build_formal_reference_compare_summary(
        offline_eval_payload=offline_eval_payload,
        trader_type=str(trader_type),
        artifact_id=str(artifact_id),
        fairness_window_qualification=dict(fairness_window_qualification or {}),
        replay_report=replay_report,
        formal_reference_eval=formal_reference_eval,
    )
    formal_reference_eval["compare_window_end"] = str(result_payload.get("window_end") or offline_eval_payload.get("window_end") or "")
    result: JsonDict = {
        **formal_reference_eval,
        "compare_summary": dict(compare_summary),
        "replay_report": replay_report,
    }
    if not incumbent_registry_override_path:
        return result

    incumbent_status = str(incumbent_replay_report.get("status") or "").strip().lower()
    if incumbent_status and incumbent_status not in {"ok", "partial_error"}:
        return {
            "status": "error",
            "reason": "formal_reference_incumbent_replay_not_ready",
            "request_path": str(request_path.as_posix()),
            "incumbent_replay_report_status": str(incumbent_replay_report.get("status") or ""),
            "incumbent_replay_report_reason": str(incumbent_replay_report.get("reason") or ""),
            "incumbent_replay_report": incumbent_replay_report,
        }
    (
        incumbent_offline_eval_payload,
        incumbent_offline_eval_history_path,
        incumbent_fairness_window_qualification,
    ) = _extract_replay_offline_eval(incumbent_replay_report, expected_cost_snapshot=cost_snapshot)
    if not incumbent_offline_eval_payload:
        return {
            "status": "error",
            "reason": (
                incumbent_fairness_window_qualification.get("reason") if incumbent_offline_eval_history_path else None
            ) or "formal_reference_incumbent_offline_eval_missing",
            "request_path": str(request_path.as_posix()),
            "incumbent_replay_report": incumbent_replay_report,
            "incumbent_offline_eval_history_path": str(incumbent_offline_eval_history_path),
        }
    incumbent_results_payload = _dict_value(incumbent_offline_eval_payload, "results")
    incumbent_result_raw = incumbent_offline_eval_payload.get(f"{str(trader_type)}__25")
    incumbent_nested_result_raw = incumbent_results_payload.get(f"{str(trader_type)}__25")
    incumbent_result = incumbent_result_raw if isinstance(incumbent_result_raw, dict) else incumbent_nested_result_raw if isinstance(incumbent_nested_result_raw, dict) else {}
    incumbent_window_end = str(incumbent_result.get("window_end") or incumbent_offline_eval_payload.get("window_end") or "").strip()
    incumbent_window_start = str(incumbent_result.get("window_start") or incumbent_offline_eval_payload.get("window_start") or "").strip()
    if incumbent_window_start != str(formal_reference_eval.get("compare_window_start") or "") or incumbent_window_end != str(formal_reference_eval.get("compare_window_end") or ""):
        return {
            "status": "error",
            "reason": "formal_reference_paired_window_mismatch",
            "request_path": str(request_path.as_posix()),
            "challenger_window_start": str(formal_reference_eval.get("compare_window_start") or ""),
            "incumbent_window_start": str(incumbent_window_start),
            "challenger_window_end": str(formal_reference_eval.get("compare_window_end") or ""),
            "incumbent_window_end": str(incumbent_window_end),
        }
    incumbent_registry_payload = _read_json_dict(_resolve_existing_path(incumbent_registry_override_path))
    incumbent_entry_raw = _dict_value(incumbent_registry_payload, "incumbents").get(str(trader_type))
    incumbent_entry = incumbent_entry_raw if isinstance(incumbent_entry_raw, dict) else {}
    incumbent_artifact_id = str(incumbent_entry.get("artifact_id") or "")
    incumbent_candidate_payload = _dict_value(incumbent_result, "candidate")
    incumbent_trajectory_raw = incumbent_candidate_payload.get("trajectory_artifact")
    incumbent_trajectory = dict(incumbent_trajectory_raw) if isinstance(incumbent_trajectory_raw, dict) else {}
    incumbent_replay_results = _dict_value(incumbent_replay_report, "results")
    incumbent_rolling_account_evidence = _build_rolling_research_account_evidence(
        replay_report=incumbent_replay_report,
        replay_trading_days=replay_trading_days,
        evaluation_trading_days=evaluation_trading_days,
    )
    incumbent_frozen_replay_inputs = _dict_value(incumbent_replay_results, "frozen_replay_input_digests")
    incumbent_account_seed_contract = _dict_value(incumbent_replay_results, "policy_raw_equal_seat_account_contract")
    paired_input_digest_validation = _validate_formal_reference_paired_input_digests(
        challenger_frozen_inputs=frozen_replay_inputs,
        incumbent_frozen_inputs=incumbent_frozen_replay_inputs,
        challenger_account_contract=account_seed_contract,
        incumbent_account_contract=incumbent_account_seed_contract,
        challenger_execution_evidence={
            **_dict_value(replay_results, "lane_comparability_evidence"),
            **{key: formal_reference_eval[key] for key in ("evaluation_snapshot_input_receipt", "compare_window_start", "compare_window_end")},
        },
        incumbent_execution_evidence={
            **_dict_value(incumbent_replay_results, "lane_comparability_evidence"),
            "evaluation_snapshot_input_receipt": _dict_value(_dict_value(_dict_value(incumbent_replay_report, "request"), "selection_identity"), "evaluation_snapshot_input_receipt"),
            "compare_window_start": incumbent_window_start, "compare_window_end": incumbent_window_end,
        },
        snapshot_receipt_required="evaluation_snapshot_input_receipt" in request_payload,
    )
    if str(paired_input_digest_validation.get("status") or "") != "ok":
        return {
            "status": "error",
            "reason": str(paired_input_digest_validation.get("reason") or "formal_reference_paired_input_digest_invalid"),
            "request_path": str(request_path.as_posix()),
            "paired_input_digest_validation": dict(paired_input_digest_validation),
        }
    paired_rolling_account_validation = _validate_paired_rolling_account_evidence(
        challenger=rolling_account_evidence,
        incumbent=incumbent_rolling_account_evidence,
    )
    if str(paired_rolling_account_validation.get("status") or "") != "ok":
        return {
            "status": "error",
            "reason": str(paired_rolling_account_validation.get("reason") or "formal_reference_paired_rolling_account_invalid"),
            "request_path": str(request_path.as_posix()),
            "paired_rolling_account_validation": dict(paired_rolling_account_validation),
        }
    incumbent_selector_snapshot_digest = _dict_value(incumbent_frozen_replay_inputs, "selector_snapshot")
    incumbent_account_seed_digest = _dict_value(incumbent_frozen_replay_inputs, "account_seed")
    incumbent_formal_reference_eval = _build_formal_reference_eval_identity(
        reason="formal_reference_incumbent_replay_completed",
        source="research_only_formal_reference_sidecar_paired_incumbent",
        request_path=str(request_path.as_posix()),
        offline_eval_history_path=str(incumbent_offline_eval_history_path),
        effective_plan_root=str(_dict_value(incumbent_replay_report, "results").get("effective_plan_root") or ""),
        fairness_window_qualification=dict(incumbent_fairness_window_qualification or {}),
        account_snapshot_root=str(request_payload.get("account_snapshot_root") or ""),
        selector_snapshot_content_digest=str(incumbent_selector_snapshot_digest.get("content_digest") or ""),
        account_seed_content_digest=str(incumbent_account_seed_digest.get("content_digest") or ""),
        account_seed_contract_version=str(incumbent_account_seed_contract.get("contract_version") or ""),
        shared_execution_condition_identity=_dict_value(incumbent_replay_results, "shared_execution_condition_identity"),
        actual_execution_alignment=_dict_value(
            _dict_value(incumbent_replay_results, "lane_comparability_evidence"),
            "actual_execution_alignment",
        ),
        evaluation_snapshot_input_receipt=_dict_value(_dict_value(_dict_value(incumbent_replay_report, "request"), "selection_identity"), "evaluation_snapshot_input_receipt"),
        bound_market_env=_dict_value(_dict_value(_dict_value(incumbent_replay_report, "request"), "selection_identity"), "bound_market_env"),
        sector_calibration=_dict_value(_dict_value(_dict_value(incumbent_replay_report, "request"), "selection_identity"), "sector_calibration"),
        runtime_channel=str(request_payload.get("incumbent_runtime_channel") or ""),
        evaluation_target_source=str(request_payload.get("evaluation_target_source") or "formal_current"),
        replay_mode=str(incumbent_candidate_payload.get("replay_mode") or ""),
        execution_semantics=str(incumbent_candidate_payload.get("execution_semantics") or ""),
        trajectory_artifact=dict(incumbent_trajectory),
        replay_preroll_date=str(replay_trading_days[0]),
        compare_window_start=str(incumbent_window_start),
        compare_window_end=str(incumbent_window_end),
        rolling_research_account_evidence=dict(incumbent_rolling_account_evidence),
        promotion_metric_scope=str(request_payload.get("promotion_metric_scope") or ""),
        promotion_metric_scope_facts=_dict_value(request_payload, "promotion_metric_scope_facts"),
    )
    incumbent_compare_summary = _build_formal_reference_compare_summary(
        offline_eval_payload=incumbent_offline_eval_payload,
        trader_type=str(trader_type),
        artifact_id=str(incumbent_artifact_id),
        fairness_window_qualification=dict(incumbent_fairness_window_qualification or {}),
        replay_report=incumbent_replay_report,
        formal_reference_eval=incumbent_formal_reference_eval,
    )
    result.update(
        {
            "evidence_source": "research_paired_fair25d_fallback",
            "paired_input_digest_validation": dict(paired_input_digest_validation),
            "paired_rolling_account_validation": dict(paired_rolling_account_validation),
            "incumbent_formal_reference_eval": dict(incumbent_formal_reference_eval),
            "incumbent_replay_report": incumbent_replay_report,
            "incumbent_compare_candidate": {
                "artifact_id": str(incumbent_artifact_id),
                "manifest_path": str(incumbent_entry.get("manifest_path") or ""),
                "summary": dict(incumbent_compare_summary),
                "compare_score": None,
            },
        }
    )
    return result


def _persist_formal_reference_eval_result(
    *,
    request_path: Path,
    outcome: Mapping[str, object],
) -> JsonDict:
    request_payload = _read_json_dict(request_path)
    try:
        request_sha256 = hashlib.sha256(json.dumps(request_payload, ensure_ascii=True, sort_keys=True).encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        request_sha256 = ""

    outcome_payload: JsonDict = dict(outcome)
    result_payload: JsonDict = {
        "schema_version": 1,
        "record_type": "research_only_formal_reference_sidecar_result",
        "request_path": str(request_path.as_posix()),
        "request_sha256": request_sha256,
        "facts_only": True,
        **outcome_payload,
    }
    result_path = request_path.parent / "formal_reference_eval_result.json"
    try:
        _write_json(result_path, result_payload)
    except (OSError, TypeError, ValueError):
        return outcome_payload

    outcome_payload["result_path"] = str(result_path.as_posix())
    return outcome_payload


def _persist_policy_raw_compare_result(
    *,
    request_path: Path,
    outcome: Mapping[str, object],
    evaluated_request: Mapping[str, object] | None = None,
) -> JsonDict:
    request_payload = _read_json_dict(request_path)
    try:
        request_json = json.dumps(request_payload, ensure_ascii=True, sort_keys=True)
        if evaluated_request is not None and request_json != json.dumps(evaluated_request, ensure_ascii=True, sort_keys=True):
            return {
                "status": "error",
                "reason": "policy_raw_compare_request_changed",
                "request_path": str(request_path.as_posix()),
                "facts_only": True,
            }
        request_sha256 = hashlib.sha256(request_json.encode("utf-8")).hexdigest()
    except (TypeError, ValueError):
        request_sha256 = ""

    outcome_payload: JsonDict = dict(outcome)
    shared_identity = _dict_value(outcome_payload, "shared_execution_condition_identity")
    execution_scopes = _dict_value(
        _dict_value(outcome_payload, "challenger_compare_summary"),
        "actual_execution_alignment",
    ).get("execution_identity_scopes")
    if not isinstance(execution_scopes, list):
        execution_scopes = _dict_value(
            _dict_value(outcome_payload, "compare_summary"),
            "policy_raw_execution_evidence",
        ).get("actual_execution_alignment", {})
        execution_scopes = execution_scopes.get("execution_identity_scopes") if isinstance(execution_scopes, Mapping) else []
    if not isinstance(execution_scopes, list):
        execution_scopes = []
    selector_snapshot = request_payload.get("selector_snapshot")
    selector_snapshot_digest = (
        _dict_value(selector_snapshot, "content_digest")
        if isinstance(selector_snapshot, Mapping)
        else ""
    )
    request_window_end = str(
        request_payload.get("evaluation_window_end")
        or request_payload.get("evaluation_end_date")
        or ""
    )
    report_identity: JsonDict = {
        "revision": "policy_raw_compare_report_v2",
        "channel": str(request_payload.get("runtime_channel") or outcome_payload.get("runtime_channel") or ""),
        "lane": "policy_raw",
        "window_end": str(outcome_payload.get("compare_window_end") or request_window_end),
        "generated_at": datetime.now(UTC).isoformat(),
        "run_id": str(request_payload.get("run_id") or outcome_payload.get("run_id") or ""),
        "trace_id": str(request_payload.get("trace_id") or outcome_payload.get("trace_id") or ""),
        "request_fingerprint": str(request_payload.get("request_fingerprint") or request_sha256),
        "request_fingerprint_source": "request.request_fingerprint" if request_payload.get("request_fingerprint") else "request_sha256",
        "artifact_id": str(outcome_payload.get("challenger_artifact_id") or request_payload.get("artifact_id") or ""),
        "report_content_digest": "",
        "policy_digest": str(request_payload.get("trading_policy_override_digest") or ""),
        "selector_digest": str(
            outcome_payload.get("selector_snapshot_content_digest")
            or request_payload.get("selector_snapshot_content_digest")
            or selector_snapshot_digest
            or ""
        ),
        "account_seed_digest": str(
            outcome_payload.get("account_seed_content_digest")
            or request_payload.get("account_seed_content_digest")
            or ""
        ),
        "cost_profile": {
            key: shared_identity.get(key)
            for key in ("commission", "slippage", "cost_model_id")
            if shared_identity.get(key) not in (None, "")
        },
        "execution_identity": {
            "scopes": [str(scope) for scope in execution_scopes if str(scope).strip()],
            "shared_condition_digest": str(
                shared_identity.get("content_digest") or ""
            ),
            "execution_semantics": str(
                shared_identity.get("execution_semantics")
                or outcome_payload.get("execution_semantics")
                or ""
            ),
        },
    }
    result_payload: JsonDict = {
        **outcome_payload,
        "schema_version": 1,
        "record_type": "research_only_policy_raw_compare_result",
        "request_path": str(request_path.as_posix()),
        "request_sha256": request_sha256,
        "facts_only": True,
    }
    identity_payload = dict(result_payload)
    identity_payload.pop("report_identity", None)
    identity_payload.pop("report_content_digest", None)
    identity_payload.pop("facts_only", None)
    encoded_identity_payload = json.dumps(
        identity_payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    report_identity["report_content_digest"] = hashlib.sha256(encoded_identity_payload).hexdigest()
    result_payload["report_identity"] = report_identity
    result_payload["report_content_digest"] = str(report_identity["report_content_digest"])
    result_path = request_path.parent / "policy_raw_compare_result.json"
    try:
        _write_json(result_path, result_payload)
    except (OSError, TypeError, ValueError):
        return outcome_payload

    outcome_payload["report_identity"] = dict(report_identity)
    outcome_payload["report_content_digest"] = str(report_identity["report_content_digest"])
    outcome_payload["request_path"] = result_payload["request_path"]
    outcome_payload["request_sha256"] = result_payload["request_sha256"]
    outcome_payload["result_path"] = str(result_path.as_posix())
    return outcome_payload


def _validate_policy_raw_compare_report_identity(
    payload: Mapping[str, object],
) -> JsonDict:
    """Validate the identity digest written into a policy-RAW compare result."""
    raw_identity = payload.get("report_identity")
    if not isinstance(raw_identity, Mapping):
        return {"status": "invalid", "reason": "policy_raw_report_identity_missing"}
    if str(raw_identity.get("revision") or "") != "policy_raw_compare_report_v2":
        return {"status": "invalid", "reason": "policy_raw_report_identity_revision_invalid"}
    if str(raw_identity.get("lane") or "") != "policy_raw":
        return {"status": "invalid", "reason": "policy_raw_report_identity_lane_invalid"}
    report_digest = str(payload.get("report_content_digest") or "")
    identity_digest = str(raw_identity.get("report_content_digest") or "")
    if not report_digest or report_digest != identity_digest:
        return {"status": "invalid", "reason": "policy_raw_report_identity_digest_missing"}
    identity_payload = dict(payload)
    identity_payload.pop("report_identity", None)
    identity_payload.pop("report_content_digest", None)
    identity_payload.pop("facts_only", None)
    try:
        encoded = json.dumps(
            identity_payload,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError):
        return {"status": "invalid", "reason": "policy_raw_report_identity_payload_invalid"}
    expected_digest = hashlib.sha256(encoded).hexdigest()
    if identity_digest != expected_digest:
        return {"status": "invalid", "reason": "policy_raw_report_identity_digest_mismatch"}
    return {
        "status": "ok",
        "revision": str(raw_identity.get("revision") or ""),
        "lane": str(raw_identity.get("lane") or ""),
        "report_content_digest": expected_digest,
    }


def _execute_formal_reference_eval_sidecar(
    *,
    runtime_dir: Path,
    request_path: Path,
    trader_type: str,
    artifact_id: str,
) -> JsonDict:
    outcome = _execute_formal_reference_eval_sidecar_impl(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type=trader_type,
        artifact_id=artifact_id,
    )
    return _persist_formal_reference_eval_result(
        request_path=request_path,
        outcome=outcome,
    )


def _execute_policy_raw_compare_sidecar(
    *,
    runtime_dir: Path,
    request_path: Path,
    trader_type: str,
    artifact_id: str,
) -> JsonDict:
    request_payload = _read_json_dict(request_path)

    def persist(outcome: Mapping[str, object]) -> JsonDict:
        return _persist_policy_raw_compare_result(
            request_path=request_path, outcome=outcome, evaluated_request=request_payload,
        )

    if str(request_payload.get("evaluation_target_source") or "") != "policy_raw_seat_local":
        return persist(
            {
                "status": "error",
                "reason": "policy_raw_compare_target_source_mismatch",
                "request_path": str(request_path.as_posix()),
                "facts_only": True,
            },
        )
    outcome = _execute_formal_reference_eval_sidecar_impl(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type=str(trader_type),
        artifact_id=str(artifact_id),
        request_payload=request_payload,
    )
    if str(outcome.get("status") or "") != "executed":
        return persist(
            dict(outcome),
        )
    challenger_summary = _dict_value(outcome, "compare_summary")
    challenger_execution_evidence = _dict_value(challenger_summary, "formal_reference_eval")
    challenger_temporal_diagnostic = _dict_value(
        resolve_replay_window_coverage_facts(challenger_execution_evidence),
        "temporal_oos_qualification",
    )
    challenger_summary.pop("formal_reference_eval", None)
    challenger_summary["policy_raw_execution_evidence"] = dict(challenger_execution_evidence)
    challenger_summary["temporal_overlap_diagnostic"] = dict(challenger_temporal_diagnostic)
    incumbent_candidate = _dict_value(outcome, "incumbent_compare_candidate")
    incumbent_summary = _dict_value(incumbent_candidate, "summary")
    incumbent_execution_evidence = _dict_value(incumbent_summary, "formal_reference_eval")
    incumbent_temporal_diagnostic = _dict_value(
        resolve_replay_window_coverage_facts(incumbent_execution_evidence),
        "temporal_oos_qualification",
    )
    incumbent_summary.pop("formal_reference_eval", None)
    incumbent_summary["policy_raw_execution_evidence"] = dict(incumbent_execution_evidence)
    incumbent_summary["temporal_overlap_diagnostic"] = dict(incumbent_temporal_diagnostic)
    incumbent_candidate["summary"] = dict(incumbent_summary)
    incumbent_policy_raw_execution = _dict_value(outcome, "incumbent_formal_reference_eval")
    outcome.pop("incumbent_formal_reference_eval", None)
    outcome["incumbent_policy_raw_execution_evidence"] = dict(incumbent_policy_raw_execution)
    outcome["compare_summary"] = dict(challenger_summary)
    outcome["incumbent_compare_candidate"] = dict(incumbent_candidate)
    paired_digest_validation = _dict_value(outcome, "paired_input_digest_validation")
    paired_rolling_account_validation = _dict_value(outcome, "paired_rolling_account_validation")
    if str(challenger_summary.get("evaluation_target_source") or "") != "policy_raw_seat_local" or str(incumbent_summary.get("evaluation_target_source") or "") != "policy_raw_seat_local":
        return persist(
            {
                **dict(outcome),
                "status": "error",
                "reason": "policy_raw_compare_target_source_mismatch",
                "evaluation_target_source": "policy_raw_seat_local",
                "facts_only": True,
            },
        )
    if challenger_summary.get("execution_semantics_ok") is not True or incumbent_summary.get("execution_semantics_ok") is not True:
        return persist(
            {
                **dict(outcome),
                "status": "error",
                "reason": "policy_raw_compare_execution_semantics_mismatch",
                "evaluation_target_source": "policy_raw_seat_local",
                "facts_only": True,
            },
        )
    if (
        str(outcome.get("status") or "") != "executed"
        or str(challenger_summary.get("effective_25d_evidence_status") or "") != "ok"
        or str(incumbent_summary.get("effective_25d_evidence_status") or "") != "ok"
        or str(paired_digest_validation.get("status") or "") != "ok"
        or str(paired_rolling_account_validation.get("status") or "") != "ok"
    ):
        outcome_reason = str(outcome.get("reason") or "")
        policy_reason = outcome_reason.replace("formal_reference_", "policy_raw_", 1) if outcome_reason.startswith("formal_reference_") else outcome_reason
        return persist(
            {
                **dict(outcome),
                "status": "error",
                "reason": str(policy_reason or "policy_raw_compare_evidence_not_ready"),
                "evaluation_target_source": "policy_raw_seat_local",
                "facts_only": True,
            },
        )
    challenger_return = _safe_float_or_none(challenger_summary.get("profitability_after_fee"))
    incumbent_return = _safe_float_or_none(incumbent_summary.get("profitability_after_fee"))
    if challenger_return is None or incumbent_return is None:
        return persist(
            {
                **dict(outcome),
                "status": "error",
                "reason": "policy_raw_compare_profitability_missing",
                "evaluation_target_source": "policy_raw_seat_local",
                "facts_only": True,
            },
        )
    promotion_metric_scope = str(
        challenger_summary.get("promotion_metric_scope") or "unavailable"
    ).strip().lower()
    if promotion_metric_scope == "post_training_oos":
        evidence_source = "research_paired_policy_raw_post_training_oos"
    elif promotion_metric_scope == "recent_fair25d":
        evidence_source = "research_paired_policy_raw_recent_fair25d"
    elif promotion_metric_scope == "overlap_diagnostic":
        evidence_source = "research_paired_fair25d_fallback"
    else:
        evidence_source = "research_paired_policy_raw_unqualified"
    return_delta = float(challenger_return - incumbent_return)
    minimum_profitability_delta = max(
        0.0,
        _safe_float_or_none(request_payload.get("promotion_minimum_profitability_delta")) or 0.0,
    )
    if return_delta > minimum_profitability_delta:
        winner = "challenger"
        compare_reason = "policy_raw_challenger_wins"
    elif return_delta < -minimum_profitability_delta:
        winner = "incumbent"
        compare_reason = "policy_raw_incumbent_wins"
    else:
        winner = "tie"
        compare_reason = "policy_raw_delta_below_minimum"
    challenger_summary["status"] = "ready"
    challenger_summary["quality_gate_passed"] = True
    challenger_summary["evidence_gate_passed"] = True
    incumbent_summary["status"] = "ready"
    incumbent_summary["quality_gate_passed"] = True
    incumbent_summary["evidence_gate_passed"] = True
    incumbent_candidate["summary"] = dict(incumbent_summary)
    # The replay producer keeps the evaluation window on the sidecar outcome,
    # while the nested compare summary carries the freshness facts. Bind both
    # before validating recent-F25D eligibility so a valid overlap is not
    # rejected merely because the nested summary omits the window fields.
    freshness_summary = {
        **dict(challenger_summary),
        "compare_window_start": str(outcome.get("compare_window_start") or ""),
        "compare_window_end": str(outcome.get("compare_window_end") or ""),
    }
    recent_fair25d_status, _ = _resolve_recent_fair25d_freshness_status(
        freshness_summary
    )
    result: JsonDict = {
        **dict(outcome),
        "status": "ready",
        "reason": str(compare_reason),
        "source": "research_only_paired_policy_raw",
        "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
        "shared_execution_condition_identity": _dict_value(paired_digest_validation, "shared_execution_condition_identity"),
        "evaluation_snapshot_input_receipt": _dict_value(paired_digest_validation, "evaluation_snapshot_input_receipt"),
        "bound_market_env": {
            "challenger": _dict_value(challenger_execution_evidence, "bound_market_env"),
            "incumbent": _dict_value(incumbent_execution_evidence, "bound_market_env"),
        },
        "sector_calibration": {
            "challenger": _dict_value(challenger_execution_evidence, "sector_calibration"),
            "incumbent": _dict_value(incumbent_execution_evidence, "sector_calibration"),
        },
        "evidence_source": evidence_source,
        "evaluation_target_source": "policy_raw_seat_local",
        "account_seed_contract_version": str(paired_digest_validation.get("account_seed_contract_version") or ""),
        "rolling_research_account_evidence": dict(paired_rolling_account_validation),
        "winner": str(winner),
        "primary_metric": "profitability_after_fee",
        "promotion_minimum_profitability_delta": float(minimum_profitability_delta),
        "policy_raw_fairness_qualification": {
            **build_policy_raw_qualification_facts(
                challenger_fairness=resolve_replay_window_coverage_facts(
                    challenger_execution_evidence
                ),
                incumbent_fairness=resolve_replay_window_coverage_facts(
                    incumbent_execution_evidence
                ),
                promotion_metric_scope=str(
                    challenger_summary.get("promotion_metric_scope") or "unavailable"
                ),
                recent_fair25d_status=recent_fair25d_status,
                recent_fair25d_reason=(
                    "recent_fair25d_fresh_and_pre_registered"
                    if recent_fair25d_status == "ok"
                    else "recent_fair25d_freshness_not_ready"
                ),
            ),
            "required_evidence": [
                "paired_same_window",
                "paired_same_selector_snapshot",
                "paired_same_account_seed",
                "policy_raw_equal_seat_200k_four_50k_account_contract",
                "continuous_account_epoch_event_timeline",
                "effective_25d_evidence",
                "policy_raw_target_source",
            ],
            "temporal_overlap_is_diagnostic_only": str(
                challenger_summary.get("promotion_metric_scope") or ""
            ) != "recent_fair25d",
        },
        "challenger_artifact_id": str(artifact_id),
        "incumbent_artifact_id": str(incumbent_candidate.get("artifact_id") or ""),
        "challenger": {
            "profitability_after_fee": float(challenger_return),
            "risk_adjusted_return": challenger_summary.get("risk_adjusted_return_mean"),
            "max_drawdown": challenger_summary.get("max_drawdown_mean"),
            "turnover_cost_ratio": challenger_summary.get("turnover_cost_ratio"),
        },
        "incumbent": {
            "profitability_after_fee": float(incumbent_return),
            "risk_adjusted_return": incumbent_summary.get("risk_adjusted_return_mean"),
            "max_drawdown": incumbent_summary.get("max_drawdown_mean"),
            "turnover_cost_ratio": incumbent_summary.get("turnover_cost_ratio"),
        },
        "deltas": {
            "profitability_after_fee": float(return_delta),
            "risk_adjusted_return": _optional_metric_delta(
                challenger_summary.get("risk_adjusted_return_mean"),
                incumbent_summary.get("risk_adjusted_return_mean"),
            ),
            "max_drawdown": _optional_metric_delta(
                challenger_summary.get("max_drawdown_mean"),
                incumbent_summary.get("max_drawdown_mean"),
            ),
            "turnover_cost_ratio": _optional_metric_delta(
                challenger_summary.get("turnover_cost_ratio"),
                incumbent_summary.get("turnover_cost_ratio"),
            ),
        },
        "promotion_metric_scope": promotion_metric_scope,
        "promotion_metric_scope_facts": _dict_value(challenger_summary, "promotion_metric_scope_facts"),
        "facts_only": True,
    }
    result["compare_summary"] = dict(challenger_summary)
    result["incumbent_compare_candidate"] = dict(incumbent_candidate)
    return persist(result)


def _refresh_candidate_lane_identity_snapshot(
    *,
    snapshot_path: Path,
    trader_type: str,
    artifact_id: str,
) -> None:
    """Freeze the candidate's final file identities immediately before replay.

    The completed manifest and artifact metadata receive their final promotion
    fields after the initial sidecar snapshot is written. Refreshing only the
    matching candidate row closes that write-order gap while preserving the
    path, artifact id, and all non-candidate incumbent identities.
    """
    if not snapshot_path.is_file():
        return
    payload = _read_json_dict(snapshot_path)
    rl_incumbents = payload.get("rl_incumbents")
    if not isinstance(rl_incumbents, dict):
        return
    by_trader = rl_incumbents.get("by_trader")
    if not isinstance(by_trader, dict):
        return
    row = by_trader.get(str(trader_type))
    if not isinstance(row, dict):
        return
    if str(row.get("artifact_id") or "") != str(artifact_id):
        return
    from zservices.trading.replay.index_service import _file_content_identity

    for field in (
        "manifest_content_identity",
        "model_content_identity",
        "metadata_content_identity",
    ):
        identity = row.get(field)
        if not isinstance(identity, dict):
            continue
        path_text = str(identity.get("path") or "").strip()
        if path_text:
            row[field] = _file_content_identity(Path(path_text))
    row["identity_refresh"] = {
        "status": "refreshed_before_replay",
        "reason": "candidate_finalization_write_order",
        "facts_only": True,
    }
    _write_json(snapshot_path, payload)


def _evaluate_policy_raw_promotion_decision(
    *,
    challenger_artifact_id: str,
    policy_raw_compare: Mapping[str, object],
    relative_cross_seed_context: Mapping[str, object] | None,
    validate_market_env_pit: bool = False,
) -> JsonDict:
    compare = dict(policy_raw_compare)
    incumbent_artifact_id = str(compare.get("incumbent_artifact_id") or "")
    reasons: list[str] = []
    if str(compare.get("rl_serving_date_semantics") or "") != RL_SERVING_DATE_SEMANTICS:
        reasons.append("policy_raw_serving_date_semantics_invalid")
    compare_identity = extract_policy_raw_consensus_identity(compare)
    execution_digest = compare_identity.get("shared_execution_condition_content_digest")
    snapshot_digest = compare_identity.get("evaluation_snapshot_input_content_digest")
    market_env_digest = compare_identity.get("bound_market_env_content_digest")
    sector_digest = compare_identity.get("sector_calibration_content_digest")
    if not sector_digest:
        reasons.append("policy_raw_sector_calibration_identity_invalid")
    pit_market_env_digest = (
        (
            resolve_recent_policy_raw_market_env_pit_digest(compare)
            if str(compare.get("promotion_metric_scope") or "").strip().lower() == "recent_fair25d"
            else resolve_policy_raw_bound_market_env_digest(
                compare, evaluation_window_start=compare_identity.get("window_start"),
            )
        )
        if validate_market_env_pit
        else market_env_digest
    )
    if not market_env_digest or pit_market_env_digest != market_env_digest:
        reasons.append("policy_raw_bound_market_env_identity_invalid")
    if not snapshot_digest:
        reasons.append("policy_raw_snapshot_input_receipt_invalid")
    if not execution_digest:
        reasons.append("policy_raw_execution_condition_identity_invalid")
    if str(compare.get("status") or "") != "ready":
        reasons.append("policy_raw_compare_not_ready")
    if str(compare.get("winner") or "") != "challenger":
        reasons.append("policy_raw_challenger_not_winner")
    evidence_source = str(
        compare.get("evidence_source") or compare.get("source") or ""
    ).strip().lower()
    if evidence_source in {
        "research_paired_fair25d_fallback",
        "research_only_paired_policy_raw_fair25d",
    }:
        reasons.append("policy_raw_compare_fallback_evidence_not_promotable")
    if str(compare.get("account_seed_contract_version") or "") != POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION:
        reasons.append("policy_raw_equal_seat_account_contract_invalid")
    rolling_account = _dict_value(compare, "rolling_research_account_evidence")
    if str(rolling_account.get("status") or "") != "ok":
        reasons.append("policy_raw_rolling_account_not_ready")
    if (
        str(rolling_account.get("semantics_version") or "") != "account_epoch_events_continuous_t1_v1"
        or _int_or_default(rolling_account.get("effective_execution_day_count"), 0) != 25
        or not str(rolling_account.get("continuity_contract_digest") or "").strip()
    ):
        reasons.append("policy_raw_rolling_account_contract_invalid")

    # Recent F25D can support promotion only when its frozen freshness facts
    # and pre-registered single-candidate policy are valid.
    promotion_metric_scope = str(compare.get("promotion_metric_scope") or "").strip().lower()
    if promotion_metric_scope == "recent_fair25d":
        if _resolve_recent_fair25d_freshness_status(compare)[0] != "ok":
            reasons.append("policy_raw_recent_fair25d_freshness_invalid")
    elif promotion_metric_scope != "recent_fair25d":
        reasons.append("policy_raw_compare_requires_recent_fair25d")

    repeat_context = _dict_value(relative_cross_seed_context or {}, "current")
    prior_context = _dict_value(relative_cross_seed_context or {}, "prior")
    confirmation_required = bool((relative_cross_seed_context or {}).get("confirmation_required"))
    promotion_final = bool((relative_cross_seed_context or {}).get("promotion_final"))
    prior_compare = _dict_value(prior_context, "policy_raw_compare")
    if not prior_compare:
        prior_decision = _dict_value(prior_context, "promotion_decision")
        prior_compare = _dict_value(prior_decision, "policy_raw_compare")
    if not confirmation_required:
        reasons.append("policy_raw_cross_seed_confirmation_required")
    elif not promotion_final:
        # Repeat 1 only earns the independent confirmation run. It has no prior
        # repeat to validate and is intentionally not promotion-authoritative.
        reasons.append("policy_raw_repeat_not_final")
    else:
        prior_compare_identity = extract_policy_raw_consensus_identity(prior_compare)
        prior_pit_market_env_digest = (
            (
                resolve_recent_policy_raw_market_env_pit_digest(prior_compare)
                if promotion_metric_scope == "recent_fair25d"
                else resolve_policy_raw_bound_market_env_digest(
                    prior_compare, evaluation_window_start=prior_compare_identity.get("window_start"),
                )
            )
            if validate_market_env_pit
            else prior_compare_identity.get("bound_market_env_content_digest")
        )
        prior_identity = _dict_value(prior_context, "identity")
        if promotion_metric_scope == "recent_fair25d":
            if _resolve_recent_fair25d_freshness_status(prior_compare)[0] != "ok":
                reasons.append("prior_policy_raw_recent_fair25d_freshness_invalid")
        prior_market_env_digest = prior_compare_identity.get("bound_market_env_content_digest")
        if not sector_digest or prior_compare_identity.get("sector_calibration_content_digest") != sector_digest:
            reasons.append("policy_raw_cross_seed_sector_calibration_identity_mismatch")
        if (
            not market_env_digest
            or pit_market_env_digest != market_env_digest
            or not prior_pit_market_env_digest
            or prior_pit_market_env_digest != prior_market_env_digest
            or prior_market_env_digest != market_env_digest
        ):
            reasons.append("policy_raw_cross_seed_bound_market_env_identity_mismatch")
        prior_execution_digest = prior_compare_identity.get("shared_execution_condition_content_digest")
        if not snapshot_digest or prior_compare_identity.get("evaluation_snapshot_input_content_digest") != snapshot_digest:
            reasons.append("policy_raw_cross_seed_snapshot_input_receipt_mismatch")
        if not prior_execution_digest or prior_execution_digest != execution_digest:
            reasons.append("policy_raw_cross_seed_execution_condition_identity_mismatch")
        if prior_compare_identity.get("execution_identity_scopes") != [
            "named_seat_execution_input_sha256_v2"
        ]:
            reasons.append("policy_raw_cross_seed_execution_identity_v2_required")
        if str(prior_context.get("provenance") or "") != "batch_policy_raw_repeat_result_v2":
            reasons.append("prior_policy_raw_repeat_provenance_invalid")
        if str(prior_compare.get("status") or "") != "ready":
            reasons.append("prior_policy_raw_compare_not_ready")
        elif str(prior_compare.get("winner") or "") != "challenger":
            reasons.append("prior_policy_raw_challenger_not_winner")
        if str(prior_compare.get("promotion_metric_scope") or "").strip().lower() != promotion_metric_scope:
            reasons.append("prior_policy_raw_compare_scope_mismatch")
        if promotion_metric_scope == "recent_fair25d":
            current_facts = _dict_value(
                _dict_value(compare, "compare_summary"), "promotion_metric_scope_facts"
            )
            prior_facts = _dict_value(
                _dict_value(prior_compare, "compare_summary"), "promotion_metric_scope_facts"
            )
            if not current_facts:
                current_facts = _dict_value(compare, "promotion_metric_scope_facts")
            if not prior_facts:
                prior_facts = _dict_value(prior_compare, "promotion_metric_scope_facts")
            if not current_facts or current_facts != prior_facts:
                reasons.append("policy_raw_cross_seed_recent_fair25d_facts_mismatch")
        prior_rolling_account = _dict_value(prior_compare, "rolling_research_account_evidence")
        if str(prior_rolling_account.get("status") or "") != "ok":
            reasons.append("prior_policy_raw_rolling_account_not_ready")
        if str(prior_rolling_account.get("semantics_version") or "") != "account_epoch_events_continuous_t1_v1" or _int_or_default(prior_rolling_account.get("effective_execution_day_count"), 0) != 25:
            reasons.append("prior_policy_raw_rolling_account_contract_invalid")
        for key in (
            "incumbent_artifact_id",
            "compare_window_start",
            "compare_window_end",
            "selector_snapshot_content_digest",
            "account_seed_content_digest",
            "account_seed_contract_version",
            "rl_serving_date_semantics",
        ):
            prior_value = str(prior_compare.get(key) or "")
            current_value = str(compare.get(key) or "")
            if not prior_value or prior_value != current_value:
                reasons.append(f"policy_raw_cross_seed_{key}_mismatch")
        prior_continuity_digest = str(prior_rolling_account.get("continuity_contract_digest") or "")
        current_continuity_digest = str(rolling_account.get("continuity_contract_digest") or "")
        if not prior_continuity_digest or prior_continuity_digest != current_continuity_digest:
            reasons.append("policy_raw_cross_seed_rolling_account_continuity_digest_mismatch")
        prior_identity = _dict_value(prior_context, "identity")
        for key in (
            "trader_type",
            "as_of_date",
            "repeat_group_id",
            "candidate_snapshot_as_of_date",
            "incumbent_artifact_id",
        ):
            prior_value = str(prior_identity.get(key) or "")
            current_value = str(repeat_context.get(key) or "")
            if not prior_value or prior_value != current_value:
                reasons.append(f"policy_raw_cross_seed_{key}_mismatch")
        prior_selection_identity = _dict_value(prior_identity, "selection_identity")
        current_selection_identity = _dict_value(repeat_context, "selection_identity")
        if not prior_selection_identity or not current_selection_identity:
            reasons.append("policy_raw_cross_seed_selection_identity_missing")
        elif json.dumps(
            prior_selection_identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ) != json.dumps(
            current_selection_identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ):
            reasons.append("policy_raw_cross_seed_selection_identity_mismatch")
        try:
            validate_cross_seed_training_input_identity(
                current=current_selection_identity,
                prior=prior_selection_identity,
            )
        except ValueError as exc:
            reasons.append(str(exc))
        try:
            _validate_formal_repeat_prepared_data_identity(meta={
                "schedule_mode": "formal", "repeat_index": 2,
                "formal_repeat_confirmation_required": True,
                "relative_cross_seed_prior": prior_context,
                "prepared_training_data_identity": _dict_value(current_selection_identity, "prepared_training_data_identity"),
            })
        except ValueError as exc:
            reasons.append(str(exc))
        if int(_safe_float_or_none(prior_identity.get("seed")) or -1) == int(_safe_float_or_none(repeat_context.get("seed")) or -1):
            reasons.append("policy_raw_cross_seed_not_independent")
    # Repeat 1 is a waiting state by design.  Once an actual final decision is
    # possible, the current lane must carry the same V2 named-seat scope as the
    # paired execution validator; unknown or legacy scopes fail closed.
    execution_scopes = compare_identity.get("execution_identity_scopes")
    if execution_scopes != ["named_seat_execution_input_sha256_v2"] and (
        not confirmation_required or promotion_final
    ):
        reasons.append("policy_raw_execution_identity_v2_required")
    promoted = not reasons
    reason = "policy_raw_challenger_wins" if promoted else str(reasons[0])
    return {
        "decision": "promote" if promoted else "keep_incumbent",
        "promoted": bool(promoted),
        "reason": str(reason),
        "decision_reasons": list(reasons or [reason]),
        "challenger_artifact_id": str(challenger_artifact_id),
        "incumbent_artifact_id": str(incumbent_artifact_id),
        "policy_raw_compare": dict(compare),
        "promotion_authority": "paired_policy_raw",
        "formal_profitability_authority": False,
        "cross_seed_confirmation_required": bool(confirmation_required),
        "cross_seed_promotion_final": bool(promotion_final),
        "cross_seed_prior_run_id": str(prior_context.get("run_id") or ""),
        "model_gate_passed": bool(promoted),
        "model_gate_reason": str(reason),
        "rollback_ready": True,
    }


def finalize_policy_raw_compare_after_artifact_ready(
    *,
    runtime_context: Mapping[str, object],
) -> PostArtifactPolicyRawResult:
    """Execute the existing sidecar after strict candidate serving is ready."""
    meta = _runtime_mapping(runtime_context, "meta")
    run_dir = _runtime_path(runtime_context, "run_dir")
    artifact_id = str(runtime_context.get("artifact_id") or "")
    trader_type = str(runtime_context.get("tt") or "")
    as_of_date = str(runtime_context.get("as_of_date") or "")
    seed = _runtime_int(runtime_context, "seed")
    challenger_compare_summary = _runtime_mapping(runtime_context, "challenger_compare_summary")
    policy_raw_compare = _dict_value(challenger_compare_summary, "policy_raw_compare")
    optimization_context = _runtime_mapping(runtime_context, "optimization_context")
    quality_gate_payload = _runtime_mapping(runtime_context, "quality_gate_payload")
    evidence_gate = _runtime_mapping(runtime_context, "evidence_gate")
    compare_incumbent_candidate = _runtime_optional_mapping(
        runtime_context,
        "compare_incumbent_candidate",
    )
    promotion_decision = _runtime_mapping(runtime_context, "promotion_decision")
    bootstrap_incumbent_decision = _runtime_mapping(
        runtime_context,
        "bootstrap_incumbent_decision",
    )
    final_artifact_metadata = _runtime_mapping(runtime_context, "final_artifact_metadata")
    request_path = _resolve_existing_path(str(policy_raw_compare.get("request_path") or ""))
    if not isinstance(request_path, Path):
        return {
            "executed": False,
            "optimization_context": optimization_context,
            "quality_gate_payload": quality_gate_payload,
            "evidence_gate": evidence_gate,
            "challenger_compare_summary": challenger_compare_summary,
            "challenger_compare_score": _runtime_float(runtime_context, "challenger_compare_score"),
            "compare_incumbent_candidate": compare_incumbent_candidate,
            "promotion_decision": promotion_decision,
            "bootstrap_incumbent_decision": bootstrap_incumbent_decision,
            "final_artifact_metadata": final_artifact_metadata,
        }

    request_payload = _read_json_dict(request_path)
    candidate_snapshot_path = _resolve_existing_path(
        str(request_payload.get("current_incumbents_snapshot_override_path") or "")
    )
    if isinstance(candidate_snapshot_path, Path):
        _refresh_candidate_lane_identity_snapshot(
            snapshot_path=candidate_snapshot_path,
            trader_type=trader_type,
            artifact_id=artifact_id,
        )

    executed_compare = _execute_policy_raw_compare_sidecar(
        runtime_dir=run_dir.parent.parent if len(run_dir.parents) >= 2 else Path("runtime_data"),
        request_path=request_path,
        trader_type=trader_type,
        artifact_id=artifact_id,
    )
    policy_raw_compare = dict(executed_compare)
    report_path = _resolve_existing_path(str(executed_compare.get("result_path") or ""))
    report_identity = _validate_policy_raw_compare_report_identity(
        _read_json_dict(report_path)
    ) if isinstance(report_path, Path) else {
        "status": "invalid",
        "reason": "policy_raw_report_result_missing",
    }
    if (
        report_identity.get("status") == "ok"
        and report_identity.get("report_content_digest") != executed_compare.get("report_content_digest")
    ):
        report_identity = {"status": "invalid", "reason": "policy_raw_report_result_changed"}
    if report_identity.get("status") != "ok":
        policy_raw_compare["status"] = "error"
        policy_raw_compare["reason"] = str(
            report_identity.get("reason") or "policy_raw_report_identity_invalid"
        )
        policy_raw_compare["report_identity_validation"] = report_identity
    if policy_raw_compare.get("status") == "ready":
        paired_incumbent = executed_compare.get("incumbent_compare_candidate")
        if isinstance(paired_incumbent, dict):
            compare_incumbent_candidate = dict(paired_incumbent)
        compare_summary = executed_compare.get("compare_summary")
        if isinstance(compare_summary, dict):
            challenger_compare_summary = dict(compare_summary)
        if isinstance(compare_incumbent_candidate, dict):
            optimization_context["compare_baseline_as_of_date"] = str(
                executed_compare.get("compare_window_end") or as_of_date
            )
            optimization_context["compare_baseline_source"] = "paired_policy_raw"
            optimization_context["compare_baseline_artifact_id"] = str(
                compare_incumbent_candidate.get("artifact_id") or ""
            )
            optimization_context["compare_baseline_manifest_path"] = str(
                compare_incumbent_candidate.get("manifest_path") or ""
            )
            optimization_context["optimization_summary_line"] = _build_optimization_summary_line(
                lane=str(optimization_context.get("optimization_lane") or "baseline"),
                pack_id=str(optimization_context.get("optimization_pack_id") or ""),
                compare_baseline_run_id=(
                    str(optimization_context.get("compare_baseline_run_id") or "") or None
                ),
                compare_baseline_artifact_id=(
                    str(optimization_context.get("compare_baseline_artifact_id") or "") or None
                ),
            )

    promotion_decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id=artifact_id,
        policy_raw_compare=policy_raw_compare,
        relative_cross_seed_context=_build_relative_cross_seed_context(
            meta=meta,
            trader_type=trader_type,
            as_of_date=as_of_date,
            seed=seed,
            incumbent_candidate=compare_incumbent_candidate,
        ),
        validate_market_env_pit=True,
    )
    promotion_decision = _apply_observation_schema_lifecycle_promotion_guard(
        promotion_decision=promotion_decision,
        observation_schema_lifecycle=str(meta.get("observation_schema_lifecycle") or ""),
    )
    challenger_compare_summary["policy_raw_compare"] = dict(policy_raw_compare)
    alignment_review = _dict_value(challenger_compare_summary, "evaluation_alignment_review")
    alignment_review.update(
        {
            "policy_raw_compare_status": str(policy_raw_compare.get("status") or ""),
            "policy_raw_compare_reason": str(policy_raw_compare.get("reason") or ""),
            "policy_raw_compare_request_path": str(policy_raw_compare.get("request_path") or ""),
            "policy_raw_compare_runtime_channel": str(policy_raw_compare.get("runtime_channel") or ""),
        }
    )
    challenger_compare_summary["evaluation_alignment_review"] = alignment_review
    challenger_compare_score = _compute_compare_score(
        challenger_compare_summary,
        _runtime_mapping(runtime_context, "compare_cfg"),
    )
    promotion_decision["compare_window"] = _build_promotion_compare_window_payload(
        as_of_date=as_of_date,
        window_days=_runtime_int(runtime_context, "window"),
        selection_mode=str(runtime_context.get("selection_mode") or ""),
        curriculum_plan=_runtime_mapping(runtime_context, "curriculum_plan"),
    )
    evaluate_bootstrap = cast(
        Callable[..., JsonDict],
        runtime_context["_evaluate_bootstrap_incumbent_decision"],
    )
    bootstrap_incumbent_decision = evaluate_bootstrap(
        incumbent_candidate=_runtime_optional_mapping(runtime_context, "incumbent_candidate"),
        incumbent_source=str(runtime_context.get("incumbent_source") or ""),
        promotion_decision=promotion_decision,
        challenger_summary=challenger_compare_summary,
        evidence_gate=evidence_gate,
        training_mode=str(runtime_context.get("training_mode") or ""),
        meta=meta,
    )
    bootstrap_incumbent_decision["challenger_artifact_id"] = artifact_id
    promotion_eligible = bool(promotion_decision.get("promoted"))
    authority = str(promotion_decision.get("promotion_authority") or "paired_policy_raw")
    quality_gate_payload.update(
        {
            "passed": promotion_eligible,
            "authority": authority,
            "promotion_eligible": promotion_eligible,
        }
    )
    evidence_gate.update(
        {
            "passed": promotion_eligible,
            "authority": authority,
            "promotion_eligible": promotion_eligible,
        }
    )
    final_artifact_metadata.update(
        {
            "metadata_state": "final",
            "optimization_context": dict(optimization_context),
            "compare_baseline_artifact_id": str(
                optimization_context.get("compare_baseline_artifact_id") or ""
            ),
            "compare_baseline_manifest_path": str(
                optimization_context.get("compare_baseline_manifest_path") or ""
            ),
            "compare_baseline_as_of_date": str(
                optimization_context.get("compare_baseline_as_of_date") or ""
            ),
            "compare_baseline_source": str(
                optimization_context.get("compare_baseline_source") or "none"
            ),
            "optimization_summary_line": str(
                optimization_context.get("optimization_summary_line") or ""
            ),
            "compare_summary": dict(challenger_compare_summary),
            "compare_score": float(challenger_compare_score),
            "policy_raw_compare": dict(policy_raw_compare),
            "evaluation_alignment_review": dict(alignment_review),
            "promotion_decision": dict(promotion_decision),
            "quality_gate": dict(quality_gate_payload),
            "evidence_gate": dict(evidence_gate),
        }
    )
    return {
        "executed": True,
        "optimization_context": optimization_context,
        "quality_gate_payload": quality_gate_payload,
        "evidence_gate": evidence_gate,
        "challenger_compare_summary": challenger_compare_summary,
        "challenger_compare_score": float(challenger_compare_score),
        "compare_incumbent_candidate": compare_incumbent_candidate,
        "promotion_decision": promotion_decision,
        "bootstrap_incumbent_decision": bootstrap_incumbent_decision,
        "final_artifact_metadata": final_artifact_metadata,
    }


def run_eval_once(
    *,
    seed0: int,
    eval_symbol_map: Mapping[str, object] | None,
    holdout_map_effective: Mapping[str, object],
    fine_map_effective: Mapping[str, object],
    build_training_env_fn: _BuildTrainingEnvFn,
    training_env_common_kwargs: Mapping[str, object],
    normalize_action_ids_fn: _NormalizeActionIdsFn,
    observation_contract: Mapping[str, object],
    action_space_identity: Mapping[str, object],
    env_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets_eff: list[float],
    meta: JsonDict,
    action_space_family: str,
    reward_mode_eff: str,
    turnover_penalty_coef_eff: float,
    invalid_action_penalty_eff: float,
    eval_episodes: int,
    model: BaseAlgorithm,
    initial_balance: float,
    reward_mode_uses_rate_only_fee_reward_fn: Callable[[str], bool],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    resolved_eval_symbol_map = _resolve_eval_symbol_map(
        eval_symbol_map=eval_symbol_map,
        holdout_map_effective=holdout_map_effective,
        fine_map_effective=fine_map_effective,
    )
    # Hash the exact input, including warmup, before environment construction.
    prepared_data_identity = _build_symbol_frame_map_content_digest(
        cast(dict[str, pd.DataFrame], resolved_eval_symbol_map),
        stage="post_training_eval",
    )
    requested_eval_episodes = max(1, int(eval_episodes))
    post_eval_semantics = meta.get("post_training_eval_semantics")
    post_eval_payload = post_eval_semantics if isinstance(post_eval_semantics, Mapping) else {}
    evaluation_mode = str(post_eval_payload.get("evaluation_mode") or "").strip()
    active_symbol_policy = str(
        post_eval_payload.get("active_symbol_permutation_policy") or meta.get("active_symbol_permutation_policy_effective") or meta.get("active_symbol_permutation_policy") or ""
    ).strip()
    effective_eval_episodes, effective_eval_reason = _resolve_eval_episode_contract(
        requested_eval_episodes=int(requested_eval_episodes),
        evaluation_mode=str(evaluation_mode),
        active_symbol_policy=str(active_symbol_policy),
        eval_symbol_count=len(resolved_eval_symbol_map),
        seat_symbol_count=int(seat_symbol_count),
    )
    eval_episodes = int(effective_eval_episodes)
    env_eval = build_training_env_fn(
        symbol_to_df=cast(dict[str, pd.DataFrame], resolved_eval_symbol_map),
        seed=seed0,
        **training_env_common_kwargs,
    )
    env_eval_consistency = _assert_env_matches_observation_contract(
        stage="eval_env",
        observation_contract=observation_contract,
        env=cast(_ObservationEnvLike, env_eval),
    )
    env_eval_action_consistency = _assert_env_matches_action_space_identity(
        stage="eval_env",
        action_space_identity=action_space_identity,
        env=cast(_ActionSpaceEnvLike, env_eval),
        env_family=str(env_family),
        seat_symbol_count=int(seat_symbol_count),
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
    )
    _update_observation_and_vector_env_consistency(
        meta=meta,
        env_consistency=env_eval_consistency,
        env_action_consistency=env_eval_action_consistency,
        env_family=str(env_family),
        action_space_family=str(action_space_family),
    )
    eval_diagnostics_contexts = _build_eval_diagnostics_contexts(
        seat_target_position_buckets=list(seat_target_position_buckets_eff),
        reward_mode_effective=str(reward_mode_eff),
        turnover_penalty_coef=float(turnover_penalty_coef_eff),
        invalid_action_penalty=float(invalid_action_penalty_eff),
        env_cost_proxy_notes=_build_env_cost_proxy_notes(reward_mode=str(reward_mode_eff)),
        env_family=str(env_family),
        action_space_family=str(action_space_family),
        seat_env_family_id=_SEAT_ENV_FAMILY_ID,
        bucket_action_space_family_id=_SEAT_BUCKET_ACTION_SPACE_FAMILY_ID,
        continuous_action_space_family_id=_SEAT_CONTINUOUS_ACTION_SPACE_FAMILY_ID,
        continuous_action_edge_epsilon=float(_CONTINUOUS_ACTION_EDGE_EPSILON),
        build_action_space_identity_fn=_build_action_space_identity,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    metrics_list = eval_diagnostics_contexts["metrics_list"]
    eval_action_max_id = int(eval_diagnostics_contexts["eval_action_max_id"])
    action_counts = eval_diagnostics_contexts["action_counts"]
    bucket_action_state = eval_diagnostics_contexts["bucket_action_state"]
    continuous_action_state = eval_diagnostics_contexts["continuous_action_state"]
    trade_diag = eval_diagnostics_contexts["trade_diag"]
    fee_diag = eval_diagnostics_contexts["fee_diag"]
    reward_step_state = eval_diagnostics_contexts["reward_step_state"]
    action_diag_context = eval_diagnostics_contexts["action_diag_context"]
    result_action_diag_context = eval_diagnostics_contexts["result_action_diag_context"]
    step_info_diagnostics_context = eval_diagnostics_contexts["step_info_diagnostics_context"]
    episodes_with_non_hold = int(eval_diagnostics_contexts["episodes_with_non_hold"])
    symbols_touched = eval_diagnostics_contexts["symbols_touched"]
    symbols_traded = eval_diagnostics_contexts["symbols_traded"]
    episodes_with_executed_trade = int(eval_diagnostics_contexts["episodes_with_executed_trade"])
    research_execution_trace_enabled = (
        str(meta.get("training_release_lane") or "").strip().lower() == "research_only"
    )
    research_execution_trace: list[JsonDict] | None = [] if research_execution_trace_enabled else None
    research_execution_trace_state: JsonDict | None = (
        {"truncated": False} if research_execution_trace_enabled else None
    )

    for i in range(int(eval_episodes)):
        obs, info0 = env_eval.reset(seed=seed0 + i)
        sym = _extract_eval_reset_symbol_and_update_touched(
            info=info0,
            symbols_touched=symbols_touched,
        )
        done = False
        ep_non_hold = False
        ep_executed_trade = False
        step_index = 0
        while not done:
            action, _ = model.predict(cast(np.ndarray, obs), deterministic=True)
            action_ids = normalize_action_ids_fn(
                action,
                max_action_id=int(eval_action_max_id),
            )
            obs, _reward, terminated, truncated, info = env_eval.step(action)
            if isinstance(info, dict):
                reward_values = np.asarray(_reward, dtype=np.float64).reshape(-1)
                step_non_hold, step_executed_trade, step_traded_symbols = _record_eval_step_info_diagnostics(
                    info=info,
                    action_ids=list(action_ids),
                    fallback_symbol=str(sym),
                    symbols_touched=symbols_touched,
                    action_counts=action_counts,
                    bucket_action_state=bucket_action_state,
                    continuous_action_state=continuous_action_state,
                    trade_diag=trade_diag,
                    fee_diag=fee_diag,
                    reward_step_state=reward_step_state,
                    reward_value=float(reward_values[0]) if reward_values.size else 0.0,
                    action_space_family=str(step_info_diagnostics_context["action_space_family"]),
                    bucket_action_space_family_id=str(step_info_diagnostics_context["bucket_action_space_family_id"]),
                    continuous_action_space_family_id=str(step_info_diagnostics_context["continuous_action_space_family_id"]),
                    seat_target_position_buckets=list(step_info_diagnostics_context["seat_target_position_buckets"]),
                    continuous_action_edge_epsilon=float(step_info_diagnostics_context["continuous_action_edge_epsilon"]),
                    fee_model_rate_only=step_info_diagnostics_context["fee_model_rate_only"],
                    fee_model_with_min=step_info_diagnostics_context["fee_model_with_min"],
                    order_cls=step_info_diagnostics_context["order_cls"],
                    trade_cls=step_info_diagnostics_context["trade_cls"],
                    dt_module=step_info_diagnostics_context["dt_module"],
                    execution_trace=research_execution_trace,
                    execution_trace_state=research_execution_trace_state,
                    execution_trace_episode=int(i),
                    execution_trace_step=int(step_index),
                )
                ep_non_hold, ep_executed_trade = _merge_eval_step_diagnostics_outcome(
                    episode_non_hold=bool(ep_non_hold),
                    episode_executed_trade=bool(ep_executed_trade),
                    symbols_traded=symbols_traded,
                    step_non_hold=bool(step_non_hold),
                    step_executed_trade=bool(step_executed_trade),
                    step_traded_symbols=list(step_traded_symbols),
                )
            done = bool(terminated) or bool(truncated)
            step_index += 1
            if done:
                non_hold_inc, executed_trade_inc = _record_eval_episode_completion(
                    metrics_list=metrics_list,
                    info=info if isinstance(info, dict) else {},
                    symbol=str(sym),
                    episode_non_hold=bool(ep_non_hold),
                    episode_executed_trade=bool(ep_executed_trade),
                )
                episodes_with_non_hold += int(non_hold_inc)
                episodes_with_executed_trade += int(executed_trade_inc)
    result = _build_eval_result_payload_from_context(
        action_diag_context=action_diag_context,
        result_action_diag_context=result_action_diag_context,
        env_eval=env_eval,
        eval_episodes=int(eval_episodes),
        metrics_list=list(metrics_list),
        initial_balance=float(initial_balance or 0.0),
        fee_diag=dict(fee_diag),
        reward_step_state=dict(reward_step_state),
        action_counts=dict(action_counts),
        bucket_action_state=dict(bucket_action_state),
        continuous_action_state=dict(continuous_action_state),
        trade_diag=dict(trade_diag),
        symbols_touched=set(symbols_touched),
        symbols_traded=set(symbols_traded),
        episodes_with_executed_trade=int(episodes_with_executed_trade),
        episodes_with_non_hold=int(episodes_with_non_hold),
        diagnostic_exceptions=diagnostic_exceptions,
    )
    result["eval_episodes_requested"] = int(requested_eval_episodes)
    result["eval_episodes_effective"] = int(effective_eval_episodes)
    result["eval_episodes_effective_reason"] = str(effective_eval_reason)
    result["prepared_training_data_identity"] = prepared_data_identity
    if research_execution_trace is not None:
        action_diagnostics = result.get("action_diagnostics")
        if isinstance(action_diagnostics, dict):
            action_diagnostics["research_execution_trace"] = {
                "schema_version": 2,
                "status": (
                    "truncated"
                    if bool((research_execution_trace_state or {}).get("truncated"))
                    else "ready"
                ),
                "max_rows": int(RESEARCH_EXECUTION_TRACE_MAX_ROWS),
                "row_count": int(len(research_execution_trace)),
                "rows": list(research_execution_trace),
                "limits": "research_only eval diagnostics; no reward, execution, registry, account, or order effect",
            }
    return result


def _build_trader_window_band_eval_metrics(
    *,
    trader_window_eval_metrics: Mapping[str, Mapping[str, object]],
    skip_empty_bands: bool = False,
) -> dict[str, JsonDict]:
    trader_window_band_eval_metrics: dict[str, JsonDict] = {}
    numeric_metric_keys = (
        "profitability_mean",
        "profitability_after_fee",
        "risk_adjusted_return_mean",
        "max_drawdown_mean",
        "win_rate_mean",
        "trade_win_rate_mean",
        "turnover_cost_ratio",
    )
    for band_key, band_label, member_days in (
        ("band_5d", "approx5d", (4, 5, 6)),
        ("band_10d", "approx10d", (8, 9, 10, 11, 12)),
        ("band_20d", "approx20d", (18, 19, 20, 21, 22)),
        ("band_60d", "approx60d", (55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65)),
    ):
        member_summaries: list[JsonDict] = []
        for day in member_days:
            payload = trader_window_eval_metrics.get(f"window_{int(day)}d")
            if not isinstance(payload, dict):
                continue
            metrics = payload.get("metrics")
            if not isinstance(metrics, dict):
                continue
            member_summaries.append(
                _build_eval_summary_payload(
                    eval_metrics=dict(metrics),
                    window_days=int(payload.get("window_days") or 0),
                    label=str(payload.get("label") or ""),
                )
            )
        if not member_summaries and bool(skip_empty_bands):
            continue
        aggregated_metrics: JsonDict = {"status": "ready", "errors": [], "notes": []}
        for metric_key in numeric_metric_keys:
            values: list[float] = []
            for summary in member_summaries:
                raw_value = summary.get(metric_key)
                if isinstance(raw_value, (int, float)):
                    values.append(float(raw_value))
            if values:
                aggregated_metrics[metric_key] = float(sum(values) / float(len(values)))
        profitability_sources = [str(summary.get("profitability_after_fee_source") or "").strip() for summary in member_summaries if str(summary.get("profitability_after_fee_source") or "").strip()]
        if profitability_sources:
            aggregated_metrics["profitability_after_fee_source"] = f"band_mean[{','.join(str(int(day)) + 'd' for day in member_days)}]"
        aggregated_metrics["notes"] = [
            f"band_member_window_days={','.join(str(int(day)) for day in member_days)}",
            "aggregation=mean",
        ]
        prepared_identities: JsonDict = {}
        for day in member_days:
            payload = trader_window_eval_metrics.get(f"window_{int(day)}d")
            if not isinstance(payload, Mapping):
                continue
            metrics = payload.get("metrics")
            if not isinstance(metrics, Mapping):
                continue
            identity = metrics.get("prepared_training_data_identity")
            if isinstance(identity, Mapping):
                prepared_identities[f"window_{int(day)}d"] = dict(identity)
        if prepared_identities:
            aggregated_metrics["prepared_training_data_identities"] = prepared_identities
        trader_window_band_eval_metrics[band_key] = {
            "label": band_label,
            "window_days": int(member_days[len(member_days) // 2]),
            "min_window_days": int(member_days[0]),
            "max_window_days": int(member_days[-1]),
            "member_window_days": list(member_days),
            "metrics": dict(aggregated_metrics),
        }
    return trader_window_band_eval_metrics


def run_post_training_eval_flow(
    *,
    seed: int,
    holdout_map: FrameMap,
    holdout_map_effective: FrameMap,
    broad_train_map_effective: FrameMap,
    fine_map_effective: FrameMap,
    fine_map: FrameMap,
    broad_train_map: FrameMap,
    build_training_env_fn: _BuildTrainingEnvFn,
    clip_symbol_map_to_recent_window_fn: _ClipSymbolMapToRecentWindowFn,
    training_env_common_kwargs: Mapping[str, object],
    normalize_action_ids_fn: _NormalizeActionIdsFn,
    observation_contract: Mapping[str, object],
    action_space_identity: Mapping[str, object],
    meta: JsonDict,
    manifest: _TrainingManifest,
    model: BaseAlgorithm,
    env_family: str,
    action_space_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets_eff: list[float],
    reward_mode_eff: str,
    turnover_penalty_coef_eff: float,
    invalid_action_penalty_eff: float,
    eval_episodes: int,
    initial_balance: float,
    selection_mode: str,
    min_rows_required: int,
    vector_env_config: Mapping[str, object],
    runtime_timing: JsonDict,
    compare_cfg: JsonDict,
    tt: str,
    curriculum_plan: Mapping[str, object],
    logger: _WarningLogger,
    training_mode: str,
    as_of_date: str,
    window: int,
    incumbent_candidate: Mapping[str, object] | None,
    incumbent_source: str,
    compare_incumbent_candidate: Mapping[str, object] | None,
    artifact_store: _ArtifactStore,
    run_id: str,
    run_dir: Path,
    stage1_actual_steps: int,
    stage2_actual_steps: int,
    stage1_budget_steps: int,
    stage2_budget_steps: int,
    broad_stats: Mapping[str, object],
    fine_stats: Mapping[str, object],
    algo_cls: _AlgoClassLike,
    algo_cfg_effective: Mapping[str, object],
    parent_artifact_id: str | None,
    parent_trader_type: str | None,
    optimization_context: JsonDict,
    compatibility_signature: Mapping[str, object],
    shadow_reset_policy: Mapping[str, object],
    disable_incumbent_resolution: bool,
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    enable_market_env_global_once: bool,
    enable_holding_age_context: bool,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    fundamental_analyzer: object | None,
    fundamental_config: Mapping[str, object] | None,
    state_std_eff: str,
    risk_params_override: Mapping[str, object],
    window_size: int,
    disable_dynamic_risk_scaling: bool,
    record_timing: Callable[..., None],
    append_vector_env_note: Callable[[str], None],
    write_progress: Callable[[Mapping[str, object]], None],
    utc_now_iso_fn: Callable[[], str],
    detach_env_fn: Callable[[BaseAlgorithm], None],
    build_learning_fields_shadow_artifact_fn: Callable[..., JsonDict],
    evaluate_bootstrap_incumbent_decision_fn: Callable[..., JsonDict],
    reward_mode_uses_rate_only_fee_reward_fn: Callable[[str], bool],
    diagnostic_exceptions: tuple[type[BaseException], ...],
    frozen_recent_window: RecentFair25dWindow | None = None,
) -> PostTrainingEvalFlowResult:
    write_progress({"status": "running", "stage": "eval", "updated_at_utc": utc_now_iso_fn()})
    task_aligned_eval_symbol_map = _resolve_task_aligned_dynamic_eval_symbol_map(
        training_env_common_kwargs=training_env_common_kwargs,
        fine_map_effective=fine_map_effective,
        meta=meta,
        window_size=int(window_size),
        seat_symbol_count=int(seat_symbol_count),
    )
    is_task_aligned_dynamic_eval = task_aligned_eval_symbol_map is not None
    long_eval_symbol_map: Mapping[str, object]
    recent_eval_symbol_map: Mapping[str, object]
    if task_aligned_eval_symbol_map is not None:
        long_eval_symbol_map = dict(task_aligned_eval_symbol_map)
        recent_eval_symbol_map = dict(task_aligned_eval_symbol_map)
    else:
        long_eval_symbol_map, recent_eval_symbol_map = _build_eval_symbol_maps(
            holdout_map=holdout_map,
            holdout_map_effective=holdout_map_effective,
            broad_train_map_effective=broad_train_map_effective,
            fine_map_effective=fine_map_effective,
        )

    def _run_eval_with_common(*, seed0: int, eval_symbol_map: Mapping[str, object]) -> JsonDict:
        return run_eval_once(
            seed0=int(seed0),
            eval_symbol_map=eval_symbol_map,
            holdout_map_effective=holdout_map_effective,
            fine_map_effective=fine_map_effective,
            build_training_env_fn=build_training_env_fn,
            training_env_common_kwargs=training_env_common_kwargs,
            normalize_action_ids_fn=normalize_action_ids_fn,
            observation_contract=observation_contract,
            action_space_identity=action_space_identity,
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets_eff=list(seat_target_position_buckets_eff),
            meta=meta,
            action_space_family=str(action_space_family),
            reward_mode_eff=str(reward_mode_eff),
            turnover_penalty_coef_eff=float(turnover_penalty_coef_eff),
            invalid_action_penalty_eff=float(invalid_action_penalty_eff),
            eval_episodes=int(eval_episodes),
            model=model,
            initial_balance=float(initial_balance),
            reward_mode_uses_rate_only_fee_reward_fn=reward_mode_uses_rate_only_fee_reward_fn,
            diagnostic_exceptions=diagnostic_exceptions,
        )

    is_smoke_precheck = str(training_mode) == "smoke_precheck"
    trader_window_eval_metrics: dict[str, JsonDict] = {}
    eval_started = time.perf_counter()
    long_eval_started = time.perf_counter()
    eval_metrics = _run_eval_with_common(
        seed0=seed + 99,
        eval_symbol_map=long_eval_symbol_map,
    )
    effective_eval_episodes = _int_or_default(
        eval_metrics.get("eval_episodes_effective"),
        eval_episodes,
    )
    meta["eval_episodes_requested"] = _int_or_default(
        eval_metrics.get("eval_episodes_requested"),
        eval_episodes,
    )
    meta["eval_episodes_effective"] = int(effective_eval_episodes)
    meta["eval_episodes_effective_reason"] = str(
        eval_metrics.get("eval_episodes_effective_reason")
        or "requested_eval_episodes_used"
    )
    if is_task_aligned_dynamic_eval:
        eval_metrics["evaluation_semantics"] = _dict_value(
            meta,
            "post_training_eval_semantics",
        )
    long_eval_total_sec = float(max(0.0, time.perf_counter() - long_eval_started))
    record_timing(
        "eval_long_horizon_total",
        long_eval_started,
        episodes=int(effective_eval_episodes),
        selection_mode=str(selection_mode),
    )
    if is_task_aligned_dynamic_eval:
        recent_eval_metrics = dict(eval_metrics)
        recent_eval_total_sec = 0.0
    else:
        recent_eval_started = time.perf_counter()
        recent_eval_metrics = _run_eval_with_common(
            seed0=seed + 199,
            eval_symbol_map=recent_eval_symbol_map,
        )
        recent_effective_eval_episodes = _int_or_default(
            recent_eval_metrics.get("eval_episodes_effective"),
            eval_episodes,
        )
        recent_eval_total_sec = float(max(0.0, time.perf_counter() - recent_eval_started))
        record_timing(
            "eval_recent_horizon_total",
            recent_eval_started,
            episodes=int(recent_effective_eval_episodes),
            selection_mode=str(selection_mode),
        )
    if not is_smoke_precheck and not is_task_aligned_dynamic_eval:
        trader_window_keep_days = (
            4,
            5,
            6,
            8,
            9,
            10,
            11,
            12,
            18,
            19,
            20,
            21,
            22,
            55,
            56,
            57,
            58,
            59,
            60,
            61,
            62,
            63,
            64,
            65,
        )
        for idx, keep_days in enumerate(trader_window_keep_days, start=1):
            eval_map_window, _window_stats = clip_symbol_map_to_recent_window_fn(
                holdout_map if holdout_map else fine_map_effective,
                keep_days=int(keep_days),
                min_rows_required=int(min_rows_required),
            )
            if not eval_map_window:
                eval_map_window = dict(holdout_map_effective if holdout_map_effective else fine_map_effective)
            window_metrics = _run_eval_with_common(
                seed0=seed + 199 + idx,
                eval_symbol_map=eval_map_window,
            )
            trader_window_eval_metrics[f"window_{int(keep_days)}d"] = {
                "label": f"{int(keep_days)}d",
                "window_days": int(keep_days),
                "metrics": dict(window_metrics),
            }
    trader_window_band_eval_metrics = _build_trader_window_band_eval_metrics(
        trader_window_eval_metrics=trader_window_eval_metrics,
        skip_empty_bands=bool(is_task_aligned_dynamic_eval),
    )
    eval_total_sec = float(max(0.0, time.perf_counter() - eval_started))
    record_timing(
        "eval_total",
        eval_started,
        episodes=int(effective_eval_episodes),
        selection_mode=str(selection_mode),
    )
    _record_eval_runtime_timing_metadata(
        runtime_timing=runtime_timing,
        meta=meta,
        eval_total_sec=float(eval_total_sec),
        long_eval_total_sec=float(long_eval_total_sec),
        recent_eval_total_sec=float(recent_eval_total_sec),
        diagnostic_exceptions=diagnostic_exceptions,
    )
    if bool(vector_env_config.get("enabled_effective")):
        append_vector_env_note("eval_env_kept_single_env_for_contract_stability")

    reward_decomposition_report, reward_knob_influence_audit = _apply_post_eval_reward_diagnostics_metadata(
        manifest_metadata=manifest.metadata,
        eval_metrics=eval_metrics,
        reward_mode_effective=str(reward_mode_eff),
        state_standardization_mode_effective=str(state_std_eff),
        turnover_penalty_coef=float(turnover_penalty_coef_eff),
        invalid_action_penalty=float(invalid_action_penalty_eff),
        reward_params_effective=_dict_value(meta, "reward_params_effective"),
        algo_cfg_effective=_dict_value(meta, "algo_cfg_effective"),
        utc_now_iso_fn=utc_now_iso_fn,
        reward_mode_uses_rate_only_fee_reward_fn=reward_mode_uses_rate_only_fee_reward_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )

    (
        quality_passed,
        quality_reasons,
        quality_gate_payload,
        evidence_gate,
        member_snapshot_fallback_used,
        (member_snapshot_earliest_anchor_used),
        challenger_compare_summary,
        challenger_compare_score,
    ) = _build_post_eval_gate_and_compare_payloads(
        eval_metrics=eval_metrics,
        recent_eval_metrics=recent_eval_metrics,
        trader_window_eval_metrics=trader_window_eval_metrics,
        trader_window_band_eval_metrics=trader_window_band_eval_metrics,
        trader_type=str(tt),
        meta=meta,
        compare_cfg=compare_cfg,
        min_profitability=0.001,
        min_win_rate=0.01,
        build_eval_summary_payload_fn=_build_eval_summary_payload,
        curriculum_plan=curriculum_plan,
    )
    _log_post_eval_gate_warnings(
        logger=logger,
        member_snapshot_fallback_used=bool(member_snapshot_fallback_used),
        member_snapshot_earliest_anchor_used=bool(member_snapshot_earliest_anchor_used),
        quality_passed=bool(quality_passed),
        quality_gate_payload=dict(quality_gate_payload),
    )

    model_key = f"trader_rl_{tt}_{as_of_date}_{run_id}"
    effective_compare_incumbent_candidate = dict(compare_incumbent_candidate or {}) if isinstance(compare_incumbent_candidate, dict) else None
    relative_cross_seed_context = _build_relative_cross_seed_context(
        meta=meta,
        trader_type=str(tt),
        as_of_date=str(as_of_date),
        seed=int(seed),
        incumbent_candidate=effective_compare_incumbent_candidate,
    )
    promotion_decision = _evaluate_promotion_decision(
        challenger_artifact_id=str(model_key),
        challenger_summary=challenger_compare_summary,
        incumbent_candidate=effective_compare_incumbent_candidate,
        compare_cfg=compare_cfg,
        training_release_lane=str(meta.get("training_release_lane") or ""),
        release_gate_version=str(meta.get("scratch_challenger_replace_gate_version") or ""),
        relative_cross_seed_context=relative_cross_seed_context,
    )
    if str(training_mode) == "shadow_reset_candidate":
        shadow_would_promote = bool(promotion_decision.get("promoted"))
        shadow_original = dict(promotion_decision)
        promotion_decision = {
            **dict(promotion_decision),
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "shadow_reset_candidate_observation_only",
            "decision_reasons": ["shadow_reset_candidate_observation_only"],
            "shadow_candidate_would_promote": bool(shadow_would_promote),
            "shadow_candidate_original_decision": dict(shadow_original),
        }
    promotion_decision = _apply_observation_schema_lifecycle_promotion_guard(
        promotion_decision=dict(promotion_decision),
        observation_schema_lifecycle=str(meta.get("observation_schema_lifecycle") or ""),
    )
    if is_smoke_precheck:
        # Smoke validates that a candidate can train and roll out; it never supplies promotion evidence.
        smoke_would_promote = bool(promotion_decision.get("promoted"))
        promotion_decision = {
            **dict(promotion_decision),
            "decision": "keep_incumbent",
            "promoted": False,
            "reason": "smoke_precheck_not_promotion_evidence",
            "decision_reasons": ["smoke_precheck_not_promotion_evidence"],
            "smoke_precheck_would_promote": smoke_would_promote,
        }
    bootstrap_incumbent_decision = evaluate_bootstrap_incumbent_decision_fn(
        incumbent_candidate=incumbent_candidate,
        incumbent_source=str(incumbent_source or ""),
        promotion_decision=promotion_decision,
        challenger_summary=challenger_compare_summary,
        evidence_gate=dict(evidence_gate),
        training_mode=str(training_mode),
        meta=meta,
    )
    promotion_decision["compare_window"] = _build_promotion_compare_window_payload(
        as_of_date=as_of_date,
        window_days=int(window),
        selection_mode=str(selection_mode),
        curriculum_plan=dict(curriculum_plan),
    )
    provisional_promotion_decision = {
        **dict(promotion_decision),
        "decision": "keep_incumbent",
        "promoted": False,
        "reason": "artifact_metadata_pending_policy_raw_finalization",
        "decision_reasons": ["artifact_metadata_pending_policy_raw_finalization"],
        "diagnostic_would_promote": bool(promotion_decision.get("promoted")),
        "metadata_state": "provisional_fail_closed",
    }
    provisional_quality_gate = {
        **dict(quality_gate_payload),
        "passed": False,
        "diagnostic_passed": bool(quality_gate_payload.get("passed")),
        "authority": "diagnostic_only",
        "promotion_eligible": False,
    }
    provisional_evidence_gate = {
        **dict(evidence_gate),
        "passed": False,
        "diagnostic_passed": bool(evidence_gate.get("passed")),
        "authority": "diagnostic_only",
        "promotion_eligible": False,
    }
    detach_env_fn(model)
    artifact_save_started = time.perf_counter()
    artifact_metadata_payload = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type=tt,
        run_id=run_id,
        as_of_date=as_of_date,
        window_days=int(window),
        seed=int(seed),
        stage="broad_then_fine",
        algo=algo_cls.__name__,
        algo_cfg=dict(algo_cfg_effective),
        broad_stats=broad_stats,
        fine_stats=fine_stats,
        manifest_path=run_dir / "manifest.json",
        training_mode=str(training_mode),
        parent_artifact_id=parent_artifact_id,
        parent_trader_type=parent_trader_type,
        incumbent_artifact_id_before_run=str(meta.get("incumbent_artifact_id_before_run") or ""),
        optimization_context=dict(optimization_context),
        compatibility_signature=dict(compatibility_signature),
        shadow_reset_policy=dict(shadow_reset_policy),
        training_budget_effective=_dict_value(meta, "training_budget_effective"),
        curriculum_window_plan=dict(curriculum_plan),
        challenger_compare_summary=dict(challenger_compare_summary),
        challenger_compare_score=float(challenger_compare_score),
        compare_score_formula=dict(_build_compare_formula_payload(compare_cfg)),
        promotion_decision=dict(provisional_promotion_decision),
        quality_gate=dict(provisional_quality_gate),
        evidence_gate=dict(provisional_evidence_gate),
        warm_start=dict(getattr(manifest, "warm_start", {}) or {}),
        disable_incumbent_resolution=bool(disable_incumbent_resolution),
    )
    artifact_metadata_payload["metadata_state"] = "provisional_fail_closed"
    artifact_metadata_payload["post_training_eval_semantics"] = _dict_value(
        meta,
        "post_training_eval_semantics",
    )
    artifact_id = artifact_store.save_model(
        model_key=model_key,
        model_obj=model,
        metadata=artifact_metadata_payload,
    )
    manifest.stages = {
        **dict(manifest.stages or {}),
        "artifact": {
            "model_key": str(model_key),
            "artifact_id": str(artifact_id),
            "metadata_state": "provisional_fail_closed",
        },
    }
    record_timing("artifact_save", artifact_save_started)
    promotion_decision["challenger_artifact_id"] = str(artifact_id)
    bootstrap_incumbent_decision["challenger_artifact_id"] = str(artifact_id)
    policy_raw_compare_sidecar: JsonDict = {
        "status": "not_run",
        "reason": "smoke_precheck_not_promotion_evidence",
        "facts_only": True,
    }
    if not is_smoke_precheck:
        promotion_scope = str(meta.get("promotion_metric_scope") or "").strip().lower()
        evaluation_end = str(meta.get("evaluation_end_date") or as_of_date)
        evaluation_days_raw = meta.get("evaluation_trading_days")
        evaluation_days = (
            [str(item) for item in evaluation_days_raw]
            if isinstance(evaluation_days_raw, list) else None
        )
        repeat_prior = (
            _dict_value(meta, "relative_cross_seed_prior")
            if meta.get("formal_repeat_promotion_final") else None
        )
        recent_facts: JsonDict = {}
        frozen_bound_market_env: JsonDict = {}
        frozen_sector_calibration: JsonDict = {}
        frozen_cost_model_snapshot: JsonDict | None = None
        first_plan_day = ""
        if promotion_scope == "recent_fair25d":
            recent_window = frozen_recent_window or _resolve_recent_fair25d_request_window(
                metadata=meta, relative_cross_seed_prior=repeat_prior,
            )
            evaluation_days = []
            if recent_window is not None:
                first_plan_day, *evaluation_days = recent_window.replay_days
                recent_facts = recent_window.scope_facts
                frozen_bound_market_env = recent_window.bound_market_env
                frozen_sector_calibration = recent_window.sector_calibration
                frozen_cost_model_snapshot = recent_window.cost_model_snapshot
            evaluation_end = evaluation_days[-1] if evaluation_days else ""
        if promotion_scope == "recent_fair25d" and not evaluation_end:
            policy_raw_compare_sidecar = {
                "status": "blocked", "reason": "recent_fair25d_window_unavailable", "facts_only": True,
            }
        else:
            use_start_config = frozen_recent_window is not None and repeat_prior is None
            policy_raw_compare_sidecar = _build_policy_raw_compare_sidecar_contract(
                run_dir=run_dir,
                run_id=str(run_id),
                trader_type=str(tt),
                as_of_date=str(as_of_date),
                artifact_id=str(artifact_id),
                challenger_compare_summary=dict(challenger_compare_summary),
                challenger_compare_score=float(challenger_compare_score),
                promotion_decision=dict(promotion_decision),
                compatibility_signature=dict(compatibility_signature),
                selection_as_of_date=str(meta.get("candidate_snapshot_as_of_date") or ""),
                fair25d_trading_days=evaluation_days,
                evaluation_end_date=(
                    evaluation_end
                    if promotion_scope in {"post_training_oos", "recent_fair25d"} or evaluation_end != str(as_of_date)
                    else ""
                ),
                model_artifact_store_base_dir=str(meta.get("model_artifact_store_base_dir") or ""),
                formal_candidate_snapshot_binding=_dict_value(meta, "formal_candidate_snapshot_binding"),
                frozen_incumbent_registry_path=str(meta.get("frozen_incumbent_registry_path") or ""),
                selection_identity=_build_selection_identity(meta=meta),
                relative_cross_seed_prior=repeat_prior,
                promotion_minimum_profitability_delta=(
                    _safe_float_or_none(compare_cfg.get("min_improvement_threshold")) or 0.0
                ),
                promotion_metric_scope=str(meta.get("promotion_metric_scope") or ""),
                expected_first_plan_day=first_plan_day,
                frozen_bound_market_env=frozen_bound_market_env,
                frozen_sector_calibration=frozen_sector_calibration,
                frozen_cost_model_snapshot=frozen_cost_model_snapshot,
                frozen_risk_config_snapshot=(
                    _dict_value(meta, "training_risk_config_snapshot") if use_start_config else None
                ),
                frozen_policy_config_snapshot=(
                    _dict_value(meta, "training_policy_config_snapshot") if use_start_config else None
                ),
                promotion_metric_scope_facts=recent_facts or _build_recent_fair25d_scope_facts(
                    metadata=meta,
                    evaluation_window_start=(evaluation_days[0] if evaluation_days else ""),
                    evaluation_end_date=evaluation_end,
                    selection_policy=str(meta.get("promotion_candidate_selection_policy") or ""),
                ),
            )
        promotion_decision = _evaluate_policy_raw_promotion_decision(
            challenger_artifact_id=str(artifact_id),
            policy_raw_compare=dict(policy_raw_compare_sidecar),
            relative_cross_seed_context=_build_relative_cross_seed_context(
                meta=meta,
                trader_type=str(tt),
                as_of_date=str(as_of_date),
                seed=int(seed),
                incumbent_candidate=effective_compare_incumbent_candidate,
            ),
            validate_market_env_pit=True,
        )
    challenger_compare_summary["policy_raw_compare"] = dict(policy_raw_compare_sidecar)
    raw_evaluation_alignment_review = challenger_compare_summary.get("evaluation_alignment_review")
    evaluation_alignment_review = dict(raw_evaluation_alignment_review) if isinstance(raw_evaluation_alignment_review, dict) else {}
    evaluation_alignment_review["policy_raw_compare_status"] = str(policy_raw_compare_sidecar.get("status") or "")
    evaluation_alignment_review["policy_raw_compare_reason"] = str(policy_raw_compare_sidecar.get("reason") or "")
    evaluation_alignment_review["policy_raw_compare_request_path"] = str(policy_raw_compare_sidecar.get("request_path") or "")
    evaluation_alignment_review["policy_raw_compare_runtime_channel"] = str(policy_raw_compare_sidecar.get("runtime_channel") or "")
    challenger_compare_summary["evaluation_alignment_review"] = dict(evaluation_alignment_review)
    challenger_compare_score = _compute_compare_score(
        challenger_compare_summary,
        compare_cfg,
    )
    promotion_decision["compare_window"] = _build_promotion_compare_window_payload(
        as_of_date=as_of_date,
        window_days=int(window),
        selection_mode=str(selection_mode),
        curriculum_plan=dict(curriculum_plan),
    )
    bootstrap_incumbent_decision = evaluate_bootstrap_incumbent_decision_fn(
        incumbent_candidate=incumbent_candidate,
        incumbent_source=str(incumbent_source or ""),
        promotion_decision=promotion_decision,
        challenger_summary=challenger_compare_summary,
        evidence_gate=dict(evidence_gate),
        training_mode=str(training_mode),
        meta=meta,
    )
    bootstrap_incumbent_decision["challenger_artifact_id"] = str(artifact_id)
    artifact_promotion_eligible = bool(promotion_decision.get("promoted"))
    final_gate_authority = str(
        promotion_decision.get("promotion_authority")
        or ("smoke_precheck" if is_smoke_precheck else "paired_policy_raw")
    )
    final_artifact_quality_gate = {
        **dict(quality_gate_payload),
        "passed": artifact_promotion_eligible,
        "diagnostic_passed": bool(quality_gate_payload.get("passed")),
        "authority": final_gate_authority,
        "promotion_eligible": artifact_promotion_eligible,
    }
    final_artifact_evidence_gate = {
        **dict(evidence_gate),
        "passed": artifact_promotion_eligible,
        "diagnostic_passed": bool(evidence_gate.get("passed")),
        "authority": final_gate_authority,
        "promotion_eligible": artifact_promotion_eligible,
    }
    final_artifact_metadata = dict(artifact_metadata_payload)
    final_artifact_metadata.update(
        {
            "metadata_state": "final",
            "optimization_context": dict(optimization_context),
            "compare_baseline_artifact_id": str(
                optimization_context.get("compare_baseline_artifact_id") or ""
            ),
            "compare_baseline_manifest_path": str(
                optimization_context.get("compare_baseline_manifest_path") or ""
            ),
            "compare_baseline_as_of_date": str(
                optimization_context.get("compare_baseline_as_of_date") or ""
            ),
            "compare_baseline_source": str(
                optimization_context.get("compare_baseline_source") or "none"
            ),
            "optimization_summary_line": str(
                optimization_context.get("optimization_summary_line") or ""
            ),
            "compare_summary": dict(challenger_compare_summary),
            "compare_score": float(challenger_compare_score),
            "policy_raw_compare": dict(policy_raw_compare_sidecar),
            "evaluation_alignment_review": dict(evaluation_alignment_review),
            "promotion_decision": dict(promotion_decision),
            "quality_gate": dict(final_artifact_quality_gate),
            "evidence_gate": dict(final_artifact_evidence_gate),
            "post_training_eval_semantics": _dict_value(
                meta,
                "post_training_eval_semantics",
            ),
        }
    )
    learning_fields_shadow_path = run_dir / "learning_fields_shadow.json"
    shadow_started = time.perf_counter()
    try:
        shadow_symbol_map = fine_map if fine_map else (holdout_map if holdout_map else broad_train_map)
        ready_for_learned_fields, blocked_reasons = _resolve_learning_fields_shadow_readiness(
            quality_passed=bool(quality_passed),
            evidence_gate=dict(evidence_gate),
        )
        learning_fields_shadow_summary = build_learning_fields_shadow_artifact_fn(
            model=model,
            symbol_to_df=dict(fine_map_effective if fine_map_effective else shadow_symbol_map or {}),
            trader_type=str(tt),
            run_id=str(run_id),
            as_of_date=as_of_date,
            manifest_path=run_dir / "manifest.json",
            out_path=learning_fields_shadow_path,
            artifact_id=str(artifact_id),
            initial_balance=float(initial_balance),
            window_size=int(window_size),
            risk_params_override=dict(risk_params_override or {}),
            disable_dynamic_risk_scaling=bool(disable_dynamic_risk_scaling),
            enable_fundamental=bool(enable_fundamental),
            enable_sector_features=bool(enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(enable_sector_raw_facts),
            enable_cyq_features=bool(enable_cyq_features),
            enable_market_env_features=bool(enable_market_env_features),
            enable_market_env_probe_features=bool(enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            enable_market_env_global_once=bool(enable_market_env_global_once),
            enable_holding_age_context=bool(enable_holding_age_context),
            enable_execution_lot_context=bool(enable_execution_lot_context),
            enable_execution_quantity_context=bool(enable_execution_quantity_context),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
            fundamental_analyzer=fundamental_analyzer,
            fundamental_config=fundamental_config,
            state_standardization_mode=str(state_std_eff),
            ready_for_learned_fields=bool(ready_for_learned_fields),
            blocked_reasons=list(blocked_reasons),
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            action_space_family=str(action_space_family),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
    except diagnostic_exceptions as exc:
        learning_fields_shadow_summary = _build_learning_fields_shadow_error_summary(
            out_path=learning_fields_shadow_path,
            error=exc,
        )
    record_timing(
        "learning_fields_shadow",
        shadow_started,
        status=str((learning_fields_shadow_summary or {}).get("status") or "unknown"),
    )
    _raise_if_learning_fields_shadow_failed(
        meta=meta,
        manifest=manifest,
        learning_fields_shadow_summary=dict(learning_fields_shadow_summary or {}),
    )
    completed_manifest_stages = _build_completed_manifest_stages(
        stage1_steps=int(stage1_actual_steps),
        stage2_steps=int(stage2_actual_steps),
        stage1_budget_steps=int(stage1_budget_steps),
        stage2_budget_steps=int(stage2_budget_steps),
        broad_stats=broad_stats,
        fine_stats=fine_stats,
        model_key=model_key,
        artifact_id=str(artifact_id),
    )
    completed_manifest_metrics = _build_completed_manifest_metrics(
        eval_metrics=eval_metrics,
        quality_gate_payload=dict(quality_gate_payload),
        evidence_gate=dict(evidence_gate),
        challenger_compare_summary=dict(challenger_compare_summary),
        challenger_compare_score=float(challenger_compare_score),
        incumbent_candidate=(dict(compare_incumbent_candidate or {}) if isinstance(compare_incumbent_candidate, dict) else None),
        optimization_context=dict(optimization_context),
        promotion_decision=dict(promotion_decision),
    )
    meta_out = dict(meta)
    manifest_meta = manifest.metadata if isinstance(manifest.metadata, dict) else {}
    for diagnostics_key in ("reward_decomposition_report", "reward_knob_influence_audit"):
        if diagnostics_key in manifest_meta:
            meta_out[diagnostics_key] = manifest_meta[diagnostics_key]
    return {
        "meta": meta_out,
        "optimization_context": dict(optimization_context),
        "eval_metrics": dict(eval_metrics),
        "recent_eval_metrics": dict(recent_eval_metrics),
        "trader_window_eval_metrics": dict(trader_window_eval_metrics),
        "trader_window_band_eval_metrics": dict(trader_window_band_eval_metrics),
        "reward_decomposition_report": reward_decomposition_report,
        "reward_knob_influence_audit": reward_knob_influence_audit,
        "quality_passed": bool(artifact_promotion_eligible),
        "quality_reasons": list(quality_reasons),
        "quality_gate_payload": dict(final_artifact_quality_gate),
        "evidence_gate": dict(final_artifact_evidence_gate),
        "member_snapshot_fallback_used": bool(member_snapshot_fallback_used),
        "member_snapshot_earliest_anchor_used": bool(member_snapshot_earliest_anchor_used),
        "challenger_compare_summary": dict(challenger_compare_summary),
        "challenger_compare_score": float(challenger_compare_score),
        "compare_incumbent_candidate": (dict(effective_compare_incumbent_candidate) if isinstance(effective_compare_incumbent_candidate, dict) else None),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
        "artifact_id": str(artifact_id),
        "final_artifact_metadata": dict(final_artifact_metadata),
        "learning_fields_shadow_path": learning_fields_shadow_path,
        "learning_fields_shadow_summary": dict(learning_fields_shadow_summary or {}),
        "completed_manifest_stages": completed_manifest_stages,
        "completed_manifest_metrics": completed_manifest_metrics,
    }


def run_post_training_eval_flow_from_runtime_context(
    *,
    runtime_context: Mapping[str, object],
) -> PostTrainingEvalFlowResult:
    recent_window = runtime_context.get("frozen_recent_window")
    return run_post_training_eval_flow(
        frozen_recent_window=recent_window if isinstance(recent_window, RecentFair25dWindow) else None,
        seed=_runtime_int(runtime_context, "seed"),
        holdout_map=_runtime_frame_map(runtime_context, "holdout_map"),
        holdout_map_effective=_runtime_frame_map(runtime_context, "holdout_map_effective"),
        broad_train_map_effective=_runtime_frame_map(runtime_context, "broad_train_map_effective"),
        fine_map_effective=_runtime_frame_map(runtime_context, "fine_map_effective"),
        fine_map=_runtime_frame_map(runtime_context, "fine_map"),
        broad_train_map=_runtime_frame_map(runtime_context, "broad_train_map"),
        build_training_env_fn=cast(_BuildTrainingEnvFn, runtime_context["_build_training_env"]),
        clip_symbol_map_to_recent_window_fn=cast(
            _ClipSymbolMapToRecentWindowFn,
            runtime_context["_clip_symbol_map_to_recent_window"],
        ),
        training_env_common_kwargs=_runtime_mapping(runtime_context, "training_env_common_kwargs"),
        normalize_action_ids_fn=cast(_NormalizeActionIdsFn, runtime_context["_normalize_action_ids"]),
        observation_contract=_runtime_mapping(runtime_context, "observation_contract"),
        action_space_identity=_runtime_mapping(runtime_context, "action_space_identity"),
        meta=_runtime_mapping(runtime_context, "meta"),
        manifest=cast(_TrainingManifest, runtime_context["manifest"]),
        model=cast(BaseAlgorithm, runtime_context["model"]),
        env_family=str(runtime_context["env_family"]),
        action_space_family=str(runtime_context["action_space_family"]),
        seat_symbol_count=_runtime_int(runtime_context, "seat_symbol_count"),
        seat_target_position_buckets_eff=_runtime_float_list(runtime_context, "seat_target_position_buckets_eff"),
        reward_mode_eff=str(runtime_context["reward_mode_eff"]),
        turnover_penalty_coef_eff=_runtime_float(runtime_context, "turnover_penalty_coef_eff"),
        invalid_action_penalty_eff=_runtime_float(runtime_context, "invalid_action_penalty_eff"),
        eval_episodes=_runtime_int(runtime_context, "eval_episodes"),
        initial_balance=_runtime_float(runtime_context, "initial_balance"),
        selection_mode=str(runtime_context["selection_mode"]),
        min_rows_required=_runtime_int(runtime_context, "min_rows_required"),
        vector_env_config=_runtime_mapping(runtime_context, "vector_env_config"),
        runtime_timing=_runtime_mapping(runtime_context, "runtime_timing"),
        compare_cfg=_runtime_mapping(runtime_context, "compare_cfg"),
        tt=str(runtime_context["tt"]),
        curriculum_plan=_runtime_mapping(runtime_context, "curriculum_plan"),
        logger=cast(_WarningLogger, runtime_context["logger"]),
        training_mode=str(runtime_context["training_mode"]),
        as_of_date=str(runtime_context["as_of_date"]),
        window=_runtime_int(runtime_context, "window"),
        incumbent_candidate=_runtime_optional_mapping(runtime_context, "incumbent_candidate"),
        incumbent_source=str(runtime_context["incumbent_source"] or ""),
        compare_incumbent_candidate=_runtime_optional_mapping(runtime_context, "compare_incumbent_candidate"),
        artifact_store=cast(_ArtifactStore, runtime_context["store"]),
        run_id=str(runtime_context["run_id"]),
        run_dir=_runtime_path(runtime_context, "run_dir"),
        stage1_actual_steps=_runtime_int(runtime_context, "stage1_actual_steps"),
        stage2_actual_steps=_runtime_int(runtime_context, "stage2_actual_steps"),
        stage1_budget_steps=_runtime_int(runtime_context, "stage1_budget_steps"),
        stage2_budget_steps=_runtime_int(runtime_context, "stage2_budget_steps"),
        broad_stats=_runtime_mapping(runtime_context, "broad_stats"),
        fine_stats=_runtime_mapping(runtime_context, "fine_stats"),
        algo_cls=cast(_AlgoClassLike, runtime_context["algo_cls"]),
        algo_cfg_effective=_runtime_mapping(runtime_context, "algo_cfg_effective"),
        parent_artifact_id=_runtime_str_or_none(runtime_context, "parent_artifact_id"),
        parent_trader_type=_runtime_str_or_none(runtime_context, "parent_trader_type"),
        optimization_context=_runtime_mapping(runtime_context, "optimization_context"),
        compatibility_signature=_runtime_mapping(runtime_context, "compatibility_signature"),
        shadow_reset_policy=_runtime_mapping(runtime_context, "shadow_reset_policy"),
        disable_incumbent_resolution=bool(runtime_context["disable_incumbent_resolution"]),
        enable_fundamental=bool(runtime_context["enable_fundamental"]),
        enable_sector_features=bool(runtime_context["enable_sector_features"]),
        enable_sector_weak_moneyflow_features=bool(runtime_context["enable_sector_weak_moneyflow_features"]),
        enable_sector_raw_facts=bool(runtime_context["enable_sector_raw_facts"]),
        enable_cyq_features=bool(runtime_context["enable_cyq_features"]),
        enable_market_env_features=bool(runtime_context["enable_market_env_features"]),
        enable_market_env_probe_features=bool(runtime_context["enable_market_env_probe_features"]),
        enable_market_env_raw_facts=bool(runtime_context["enable_market_env_raw_facts"]),
        enable_market_env_raw_breadth=bool(runtime_context["enable_market_env_raw_breadth"]),
        enable_market_env_global_once=bool(runtime_context["enable_market_env_global_once"]),
        enable_holding_age_context=bool(runtime_context["enable_holding_age_context"]),
        enable_execution_lot_context=bool(runtime_context["enable_execution_lot_context"]),
        enable_execution_quantity_context=bool(runtime_context.get("enable_execution_quantity_context")),
        enable_stock_behavior_features=bool(runtime_context["enable_stock_behavior_features"]),
        enable_distribution_risk_candidate_features=bool(runtime_context["enable_distribution_risk_candidate_features"]),
        fundamental_analyzer=runtime_context["fundamental_analyzer"],
        fundamental_config=_runtime_optional_mapping(runtime_context, "fundamental_config"),
        state_std_eff=str(runtime_context["state_std_eff"]),
        risk_params_override=_runtime_mapping(runtime_context, "risk_params_override"),
        window_size=_runtime_int(runtime_context, "window_size"),
        disable_dynamic_risk_scaling=bool(runtime_context["disable_dynamic_risk_scaling"]),
        record_timing=cast(Callable[..., None], runtime_context["_record_timing"]),
        append_vector_env_note=cast(Callable[[str], None], runtime_context["_append_vector_env_note"]),
        write_progress=cast(Callable[[Mapping[str, object]], None], runtime_context["_best_effort_write_progress"]),
        utc_now_iso_fn=cast(Callable[[], str], runtime_context["_utc_now_iso"]),
        detach_env_fn=cast(Callable[[BaseAlgorithm], None], runtime_context["_detach_env"]),
        build_learning_fields_shadow_artifact_fn=cast(
            Callable[..., JsonDict],
            runtime_context["_build_learning_fields_shadow_artifact"],
        ),
        evaluate_bootstrap_incumbent_decision_fn=cast(
            Callable[..., JsonDict],
            runtime_context["_evaluate_bootstrap_incumbent_decision"],
        ),
        reward_mode_uses_rate_only_fee_reward_fn=cast(
            Callable[[str], bool],
            runtime_context["_reward_mode_uses_rate_only_fee_reward"],
        ),
        diagnostic_exceptions=cast(tuple[type[BaseException], ...], runtime_context["RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS"]),
    )

"""
文件路径：zservices/training/rl_training_runtime_finalize_helpers.py
文件名：rl_training_runtime_finalize_helpers.py
文件职责：承接 rl_training_runtime 中 prepared-cache 兼容写盘与训练完成/失败收口 helper。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol, TypedDict, cast

import pandas as pd

from zinfra.utils.run_receipts import RunReceiptWriter

JsonDict = dict[str, object]


class _PostArtifactPolicyRawResult(TypedDict):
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


def _mapping_value(payload: Mapping[str, object], key: str) -> JsonDict:
    value = payload.get(key)
    return dict(value) if isinstance(value, Mapping) else {}


class _PreparedCachePruneFn(Protocol):
    def __call__(self, kind: str, *, keep_target_ratio: float = ...) -> dict[str, int]: ...


class _PreparedCacheRuntimeDataHelpersLike(Protocol):
    _prune_rl_training_prepared_cache_dir: _PreparedCachePruneFn
    _write_rl_training_prepared_cache_pickle: Callable[..., None]


class _CompletedManifest(Protocol):
    status: str
    finished_at_utc: str | None
    metadata: JsonDict
    stages: JsonDict
    metrics: JsonDict


class _FailedManifest(Protocol):
    status: str
    finished_at_utc: str | None
    error: str | None
    metadata: JsonDict
    stages: JsonDict


def preserve_completed_registry_commit_on_interrupt(
    *,
    manifest: _CompletedManifest,
    manifest_path: Path,
    exc: BaseException,
    write_manifest_fn: Callable[..., None],
) -> bool:
    if manifest.metadata.get("registry_write_applied") is not True:
        return False
    failure: JsonDict = {
        "stage": "interrupted_after_registry_commit",
        "exception_type": type(exc).__name__,
        "error": str(exc),
    }
    observability: JsonDict = {
        "status": "degraded",
        "run_completion_preserved": True,
        "registry_write_applied": True,
        "failures": [failure],
    }
    manifest.metadata["post_commit_observability"] = observability
    try:
        write_manifest_fn(manifest=manifest, manifest_path=manifest_path)
    except Exception as write_exc:  # noqa: BLE001 - preserve completed state after the commit point.
        failures = cast(list[JsonDict], observability["failures"])
        failures.append(
            {
                "stage": "manifest_diagnostic_write",
                "exception_type": type(write_exc).__name__,
                "error": str(write_exc),
            }
        )
    return True


def _write_rl_training_prepared_cache_pickle(
    *,
    cache_path: Path,
    payload: pd.DataFrame,
    kind: str,
    runtime_data_helpers: _PreparedCacheRuntimeDataHelpersLike,
    prune_fn: _PreparedCachePruneFn,
) -> None:
    """Keep the historical rl_training_runtime patch surface for prepared-cache tests."""

    original_prune = runtime_data_helpers._prune_rl_training_prepared_cache_dir
    runtime_data_helpers._prune_rl_training_prepared_cache_dir = prune_fn
    try:
        write_pickle = runtime_data_helpers._write_rl_training_prepared_cache_pickle
        write_pickle(
            cache_path=cache_path,
            payload=payload,
            kind=kind,
        )
    finally:
        runtime_data_helpers._prune_rl_training_prepared_cache_dir = original_prune


def _finalize_completed_training_run(
    *,
    manifest: _CompletedManifest,
    runtime_metadata: Mapping[str, object],
    started_at_dt: datetime,
    started_at_utc: str,
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    manifest_path: Path,
    history_path: Path,
    artifact_id: str,
    eval_metrics: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
    selection_fact: Mapping[str, object] | None,
    receipt_id: str,
    progress_path: Path | None,
    write_progress: Callable[..., None],
    stage1_steps: int,
    stage2_steps: int,
    eval_episodes: int,
    quality_passed: bool,
    write_manifest_fn: Callable[..., None],
    build_completed_history_entry_from_context_fn: Callable[..., JsonDict],
    append_history_fn: Callable[..., None],
    resolve_training_finish_timing_fn: Callable[..., tuple[str | None, int | None]],
    best_effort_write_run_receipt_fn: RunReceiptWriter,
    build_run_receipt_finish_payload_fn: Callable[..., JsonDict],
    build_training_progress_finish_payload_fn: Callable[..., JsonDict],
    build_completed_training_result_payload_fn: Callable[..., JsonDict],
    build_completed_training_history_entry_fn: Callable[..., JsonDict],
    registry_write_applied: bool = False,
    initial_post_commit_failures: Sequence[Mapping[str, object]] | None = None,
    diagnostic_exceptions: tuple[type[BaseException], ...] = (OSError, TypeError, ValueError),
) -> JsonDict:
    # Registry publication is the formal commit point. Completion records after
    # that point must not turn a committed run into a failed run, but every
    # failure still needs to be returned and persisted when manifest I/O works.
    post_commit_failures: list[JsonDict] = [
        {str(key): value for key, value in failure.items()}
        for failure in (initial_post_commit_failures or [])
        if isinstance(failure, Mapping)
    ]

    def record_post_commit_failure(stage: str, exc: BaseException) -> None:
        post_commit_failures.append(
            {
                "stage": str(stage),
                "exception_type": type(exc).__name__,
                "error": str(exc),
            }
        )

    critical_without_registry = {
        "manifest_write",
        "history_payload",
        "finish_timing",
        "result_payload",
    }

    def handle_completion_failure(stage: str, exc: Exception) -> None:
        if not bool(registry_write_applied):
            if stage in critical_without_registry or not isinstance(exc, diagnostic_exceptions):
                raise exc
            return
        record_post_commit_failure(stage, exc)

    try:
        write_manifest_fn(manifest=manifest, manifest_path=manifest_path)
    except Exception as exc:  # noqa: BLE001 - committed runs degrade; uncommitted critical failures propagate.
        handle_completion_failure("manifest_write", exc)

    hist_entry: JsonDict | None = None
    try:
        hist_entry = build_completed_history_entry_from_context_fn(
            manifest=manifest,
            runtime_metadata=runtime_metadata,
            run_id=run_id,
            trader_type=trader_type,
            window_days=int(window_days),
            as_of_date=as_of_date,
            run_dir=run_dir,
            manifest_path=manifest_path,
            artifact_id=str(artifact_id),
            eval_metrics=eval_metrics,
            promotion_decision=dict(promotion_decision),
            selection_fact=selection_fact,
            build_completed_training_history_entry_fn=build_completed_training_history_entry_fn,
        )
    except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
        handle_completion_failure("history_payload", exc)
    if hist_entry is not None:
        try:
            append_history_fn(history_path=history_path, entry=hist_entry)
        except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
            handle_completion_failure("history_write", exc)

    try:
        finished_at_utc, duration_sec = resolve_training_finish_timing_fn(
            manifest=manifest,
            started_at_dt=started_at_dt,
        )
    except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
        handle_completion_failure("finish_timing", exc)
        finished_at_utc, duration_sec = manifest.finished_at_utc, None

    receipt_payload: JsonDict | None = None
    try:
        receipt_payload = build_run_receipt_finish_payload_fn(
            run_id=run_id,
            trader_type=trader_type,
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            manifest_path=manifest_path,
            artifact_id=str(artifact_id),
            quality_gate_passed=bool(quality_passed),
            evidence_gate=dict(evidence_gate),
            eval_metrics=dict(eval_metrics or {}),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
            progress_path=progress_path,
        )
    except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
        handle_completion_failure("receipt_payload", exc)
    if receipt_payload is not None:
        try:
            best_effort_write_run_receipt_fn(
                tool="rl_training_runtime",
                kind="trader_rl_training",
                stage="finish",
                receipt_id=receipt_id,
                root_dir=str(run_dir.parent.parent / "tmp" / "run_receipts"),
                payload=receipt_payload,
            )
        except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
            handle_completion_failure("receipt_write", exc)

    progress_payload: JsonDict | None = None
    try:
        progress_payload = build_training_progress_finish_payload_fn(
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            eval_episodes=int(eval_episodes),
            artifact_id=str(artifact_id),
            quality_gate_passed=bool(quality_passed),
            evidence_gate=dict(evidence_gate),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
        )
    except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
        handle_completion_failure("progress_payload", exc)
    if progress_payload is not None:
        try:
            write_progress(progress_payload)
        except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
            handle_completion_failure("progress_write", exc)

    try:
        result = build_completed_training_result_payload_fn(
            run_id=run_id,
            trader_type=trader_type,
            artifact_id=str(artifact_id),
            manifest_path=manifest_path,
            history_path=history_path,
            eval_metrics=eval_metrics,
            evidence_gate=dict(evidence_gate),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
        )
    except Exception as exc:  # noqa: BLE001 - see handle_completion_failure.
        handle_completion_failure("result_payload", exc)
        result = {
            "success": True,
            "run_id": str(run_id),
            "trader_type": str(trader_type),
            "artifact_id": str(artifact_id),
            "manifest_path": str(manifest_path.as_posix()),
            "history_path": str(history_path.as_posix()),
            "metrics": {"eval": dict(eval_metrics)},
            "evidence_gate": dict(evidence_gate),
            "promotion_decision": dict(promotion_decision),
            "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
        }

    result["registry_write_applied"] = bool(registry_write_applied)
    if not registry_write_applied:
        result["registry_write_skip_reason"] = str(
            manifest.metadata.get("registry_write_skip_reason") or "registry_write_not_applied"
        )

    if post_commit_failures:
        diagnostic_payload: JsonDict = {
            "status": "degraded",
            "run_completion_preserved": True,
            "registry_write_applied": bool(registry_write_applied),
            "failures": list(post_commit_failures),
        }
        result["post_commit_observability"] = diagnostic_payload
        try:
            manifest.metadata["post_commit_observability"] = diagnostic_payload
            write_manifest_fn(manifest=manifest, manifest_path=manifest_path)
        except Exception as exc:  # noqa: BLE001 - diagnostics cannot reverse an authoritative commit.
            handle_completion_failure("manifest_diagnostic_write", exc)
            diagnostic_payload["failures"] = list(post_commit_failures)

    return result


def apply_completed_run_artifacts_and_publish(
    *,
    manifest: _CompletedManifest,
    runtime_metadata: JsonDict,
    runtime_timing: JsonDict,
    stage1_actual_steps: int,
    stage2_actual_steps: int,
    stage1_budget_steps: int,
    stage2_budget_steps: int,
    broad_stats: Mapping[str, object],
    fine_stats: Mapping[str, object],
    model_key: str,
    artifact_id: str,
    final_artifact_metadata: Mapping[str, object],
    eval_metrics: Mapping[str, object],
    quality_gate_payload: Mapping[str, object],
    evidence_gate: Mapping[str, object],
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    compare_incumbent_candidate: Mapping[str, object] | None,
    optimization_context: Mapping[str, object],
    promotion_decision: Mapping[str, object],
    bootstrap_incumbent_decision: Mapping[str, object],
    learning_fields_shadow_path: Path,
    learning_fields_shadow_summary: Mapping[str, object],
    training_mode: str,
    parent_artifact_id: str | None,
    parent_trader_type: str | None,
    incumbent_artifact_id_before_run: str,
    compatibility_signature: Mapping[str, object],
    disable_incumbent_resolution: bool,
    run_total_started: float,
    record_timing: Callable[..., None],
    apply_completed_vector_runtime_timing_metadata_fn: Callable[..., None],
    apply_completed_manifest_metadata_fn: Callable[..., None],
    build_completed_manifest_stages_fn: Callable[..., JsonDict],
    build_completed_manifest_metrics_fn: Callable[..., JsonDict],
    write_manifest_fn: Callable[..., None],
    update_artifact_metadata_fn: Callable[..., None],
    finalize_policy_raw_compare_after_artifact_ready_fn: Callable[..., _PostArtifactPolicyRawResult],
    policy_raw_runtime_context: Mapping[str, object],
    registry_publish_completed_incumbent_and_serving_snapshots_fn: Callable[..., tuple[JsonDict, JsonDict | None]],
    evaluate_registry_write_gate_fn: Callable[..., JsonDict],
    build_incumbent_registry_path_fn: Callable[..., Path],
    build_bootstrap_incumbent_registry_path_fn: Callable[..., Path],
    build_incumbent_registry_lock_path_fn: Callable[..., Path],
    build_bootstrap_incumbent_registry_lock_path_fn: Callable[..., Path],
    acquire_runtime_process_lock_with_retry_fn: Callable[..., object],
    load_incumbent_registry_fn: Callable[..., JsonDict],
    load_bootstrap_incumbent_registry_fn: Callable[..., JsonDict],
    write_incumbent_registry_fn: Callable[..., None],
    write_bootstrap_incumbent_registry_fn: Callable[..., None],
    build_incumbent_registry_entry_payload_fn: Callable[..., JsonDict],
    emit_registry_write_gate_audit_fn: Callable[..., None],
    sync_rl_serving_model_snapshots_for_trader_fn: Callable[..., JsonDict],
    build_serving_model_snapshots_metadata_fn: Callable[..., JsonDict],
    apply_serving_model_snapshots_metadata_fn: Callable[..., None],
    runtime_dir: Path,
    run_dir: Path,
    trader_type: str,
    as_of_date: str,
    registry_write_enabled: bool,
    utc_now_iso_fn: Callable[[], str],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    manifest.status = "completed"
    manifest.finished_at_utc = utc_now_iso_fn()
    manifest.stages = build_completed_manifest_stages_fn(
        stage1_steps=int(stage1_actual_steps),
        stage2_steps=int(stage2_actual_steps),
        stage1_budget_steps=int(stage1_budget_steps),
        stage2_budget_steps=int(stage2_budget_steps),
        broad_stats=broad_stats,
        fine_stats=fine_stats,
        model_key=model_key,
        artifact_id=str(artifact_id),
    )
    manifest.metrics = build_completed_manifest_metrics_fn(
        eval_metrics=eval_metrics,
        quality_gate_payload=dict(quality_gate_payload),
        evidence_gate=dict(evidence_gate),
        challenger_compare_summary=dict(challenger_compare_summary),
        challenger_compare_score=float(challenger_compare_score),
        incumbent_candidate=(
            dict(compare_incumbent_candidate or {}) if isinstance(compare_incumbent_candidate, dict) else None
        ),
        optimization_context=dict(optimization_context),
        promotion_decision=dict(promotion_decision),
    )
    record_timing("total_runtime", run_total_started)
    try:
        apply_completed_vector_runtime_timing_metadata_fn(
            runtime_timing=runtime_timing,
            runtime_metadata=runtime_metadata,
            stage1_actual_steps=int(stage1_actual_steps),
            stage2_actual_steps=int(stage2_actual_steps),
        )
    except diagnostic_exceptions:
        pass
    apply_completed_manifest_metadata_fn(
        manifest_metadata=manifest.metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=learning_fields_shadow_path,
        learning_fields_shadow_summary=dict(learning_fields_shadow_summary or {}),
        training_mode=str(training_mode),
        parent_artifact_id=parent_artifact_id,
        parent_trader_type=parent_trader_type,
        incumbent_artifact_id_before_run=incumbent_artifact_id_before_run,
        optimization_context=dict(optimization_context),
        compatibility_signature=dict(compatibility_signature),
        challenger_compare_summary=dict(challenger_compare_summary),
        challenger_compare_score=float(challenger_compare_score),
        promotion_decision=dict(promotion_decision),
        bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
        disable_incumbent_resolution=bool(disable_incumbent_resolution),
    )
    # Snapshot sync reads the manifest from disk, so publish the completed
    # state before registry/snapshot finalization copies the recovery bundle.
    write_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")
    effective_final_artifact_metadata = dict(final_artifact_metadata)
    update_artifact_metadata_fn(
        artifact_id=str(artifact_id),
        metadata=effective_final_artifact_metadata,
    )
    policy_raw_result = finalize_policy_raw_compare_after_artifact_ready_fn(
        runtime_context=policy_raw_runtime_context,
    )
    if policy_raw_result.get("executed") is True:
        optimization_context = dict(policy_raw_result["optimization_context"])
        quality_gate_payload = dict(policy_raw_result["quality_gate_payload"])
        evidence_gate = dict(policy_raw_result["evidence_gate"])
        challenger_compare_summary = dict(policy_raw_result["challenger_compare_summary"])
        challenger_compare_score = float(policy_raw_result["challenger_compare_score"])
        raw_compare_incumbent = policy_raw_result.get("compare_incumbent_candidate")
        compare_incumbent_candidate = (
            dict(raw_compare_incumbent) if isinstance(raw_compare_incumbent, Mapping) else None
        )
        promotion_decision = dict(policy_raw_result["promotion_decision"])
        bootstrap_incumbent_decision = dict(policy_raw_result["bootstrap_incumbent_decision"])
        effective_final_artifact_metadata = dict(policy_raw_result["final_artifact_metadata"])
        apply_completed_manifest_metadata_fn(
            manifest_metadata=manifest.metadata,
            runtime_metadata=runtime_metadata,
            learned_fields_artifact_path=learning_fields_shadow_path,
            learning_fields_shadow_summary=dict(learning_fields_shadow_summary or {}),
            training_mode=str(training_mode),
            parent_artifact_id=parent_artifact_id,
            parent_trader_type=parent_trader_type,
            incumbent_artifact_id_before_run=incumbent_artifact_id_before_run,
            optimization_context=dict(optimization_context),
            compatibility_signature=dict(compatibility_signature),
            challenger_compare_summary=dict(challenger_compare_summary),
            challenger_compare_score=float(challenger_compare_score),
            promotion_decision=dict(promotion_decision),
            bootstrap_incumbent_decision=dict(bootstrap_incumbent_decision),
            disable_incumbent_resolution=bool(disable_incumbent_resolution),
        )
        manifest.metrics = build_completed_manifest_metrics_fn(
            eval_metrics=eval_metrics,
            quality_gate_payload=dict(quality_gate_payload),
            evidence_gate=dict(evidence_gate),
            challenger_compare_summary=dict(challenger_compare_summary),
            challenger_compare_score=float(challenger_compare_score),
            incumbent_candidate=compare_incumbent_candidate,
            optimization_context=dict(optimization_context),
            promotion_decision=dict(promotion_decision),
        )
        write_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")
        update_artifact_metadata_fn(
            artifact_id=str(artifact_id),
            metadata=effective_final_artifact_metadata,
        )
    registry_write_gate, snapshot_sync_result = registry_publish_completed_incumbent_and_serving_snapshots_fn(
        runtime_dir=runtime_dir,
        run_dir=run_dir,
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        artifact_id=str(artifact_id),
        registry_write_enabled=bool(registry_write_enabled),
        compatibility_signature=dict(compatibility_signature),
        challenger_compare_summary=dict(challenger_compare_summary),
        challenger_compare_score=float(challenger_compare_score),
        promotion_decision=dict(promotion_decision),
        evaluate_registry_write_gate_fn=evaluate_registry_write_gate_fn,
        build_incumbent_registry_path_fn=build_incumbent_registry_path_fn,
        build_bootstrap_incumbent_registry_path_fn=build_bootstrap_incumbent_registry_path_fn,
        build_incumbent_registry_lock_path_fn=build_incumbent_registry_lock_path_fn,
        build_bootstrap_incumbent_registry_lock_path_fn=build_bootstrap_incumbent_registry_lock_path_fn,
        acquire_runtime_process_lock_with_retry_fn=acquire_runtime_process_lock_with_retry_fn,
        load_incumbent_registry_fn=load_incumbent_registry_fn,
        load_bootstrap_incumbent_registry_fn=load_bootstrap_incumbent_registry_fn,
        write_incumbent_registry_fn=write_incumbent_registry_fn,
        write_bootstrap_incumbent_registry_fn=write_bootstrap_incumbent_registry_fn,
        build_incumbent_registry_entry_payload_fn=build_incumbent_registry_entry_payload_fn,
        emit_registry_write_gate_audit_fn=emit_registry_write_gate_audit_fn,
        sync_rl_serving_model_snapshots_for_trader_fn=sync_rl_serving_model_snapshots_for_trader_fn,
        build_serving_model_snapshots_metadata_fn=build_serving_model_snapshots_metadata_fn,
        apply_serving_model_snapshots_metadata_fn=apply_serving_model_snapshots_metadata_fn,
        write_manifest_fn=write_manifest_fn,
        utc_now_iso_fn=utc_now_iso_fn,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    registry_write_applied = manifest.metadata.get("registry_write_applied") is True
    publish_failures: list[JsonDict] = []

    def append_metadata_failure(stage: str, payload: object) -> None:
        if not isinstance(payload, Mapping) or str(payload.get("status") or "") != "error":
            return
        publish_failures.append(
            {
                "stage": str(stage),
                "exception_type": str(payload.get("exception_type") or "RuntimeError"),
                "error": str(payload.get("reason") or "unknown completion diagnostic failure"),
            }
        )

    if registry_write_applied:
        append_metadata_failure(
            "registry_write_confirmation",
            manifest.metadata.get("registry_write_confirmation"),
        )
        append_metadata_failure("registry_lock_release", manifest.metadata.get("registry_lock_release"))
        append_metadata_failure(
            "registry_commit_manifest_write",
            manifest.metadata.get("registry_commit_manifest_write"),
        )
        append_metadata_failure(
            "registry_commit_manifest_retry",
            manifest.metadata.get("registry_commit_manifest_retry"),
        )
        append_metadata_failure(
            "bootstrap_registry_cleanup",
            manifest.metadata.get("bootstrap_cleanup_after_registry_publish"),
        )
        append_metadata_failure(
            "bootstrap_registry_lock_release",
            manifest.metadata.get("bootstrap_registry_lock_release"),
        )
        append_metadata_failure("serving_snapshot_sync", snapshot_sync_result)
        append_metadata_failure(
            "serving_snapshot_metadata_apply",
            manifest.metadata.get("serving_snapshot_metadata_apply"),
        )
    return {
        "manifest": manifest,
        "registry_write_gate": registry_write_gate,
        "snapshot_sync_result": snapshot_sync_result,
        "registry_write_applied": bool(registry_write_applied),
        "optimization_context": dict(optimization_context),
        "quality_gate_payload": dict(quality_gate_payload),
        "evidence_gate": dict(evidence_gate),
        "challenger_compare_summary": dict(challenger_compare_summary),
        "challenger_compare_score": float(challenger_compare_score),
        "compare_incumbent_candidate": (
            dict(compare_incumbent_candidate)
            if isinstance(compare_incumbent_candidate, Mapping)
            else None
        ),
        "promotion_decision": dict(promotion_decision),
        "bootstrap_incumbent_decision": dict(bootstrap_incumbent_decision),
        "post_commit_failures": list(publish_failures),
    }


def _finalize_failed_training_run(
    *,
    exc: Exception,
    manifest: _FailedManifest,
    runtime_metadata: JsonDict,
    runtime_timing: JsonDict,
    record_timing: Callable[..., None],
    run_total_started: float,
    started_at_dt: datetime,
    started_at_utc: str,
    run_id: str,
    trader_type: str,
    window_days: int,
    as_of_date: str,
    run_dir: Path,
    history_path: Path,
    selection_fact: Mapping[str, object] | None,
    receipt_id: str,
    progress_path: Path | None,
    write_progress: Callable[..., None],
    stage1_steps: int,
    stage2_steps: int,
    artifact_id: str,
    update_artifact_metadata_fn: Callable[..., None] | None,
    apply_failed_manifest_state_fn: Callable[..., Path],
    write_manifest_fn: Callable[..., None],
    build_failed_history_entry_from_context_fn: Callable[..., JsonDict],
    append_history_fn: Callable[..., None],
    resolve_training_finish_timing_fn: Callable[..., tuple[str | None, int | None]],
    best_effort_write_run_receipt_fn: RunReceiptWriter,
    build_run_receipt_exception_payload_fn: Callable[..., JsonDict],
    build_training_progress_exception_payload_fn: Callable[..., JsonDict],
    build_failed_training_result_payload_fn: Callable[..., JsonDict],
    build_failed_training_history_entry_fn: Callable[..., JsonDict],
    utc_now_iso_fn: Callable[[], str],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> JsonDict:
    normalized_artifact_id = str(artifact_id or "").strip()
    if normalized_artifact_id and callable(update_artifact_metadata_fn):
        try:
            update_artifact_metadata_fn(
                artifact_id=normalized_artifact_id,
                metadata={
                    "metadata_state": "failed_run_ineligible",
                    "failed_run_error": str(exc),
                    "promotion_decision": {
                        "decision": "keep_incumbent",
                        "promoted": False,
                        "reason": "failed_run_ineligible",
                        "decision_reasons": ["failed_run_ineligible"],
                    },
                    "quality_gate": {
                        "passed": False,
                        "authority": "failed_run",
                        "promotion_eligible": False,
                    },
                    "evidence_gate": {
                        "passed": False,
                        "authority": "failed_run",
                        "promotion_eligible": False,
                    },
                },
            )
            runtime_metadata["failed_artifact_metadata"] = {
                "status": "marked_ineligible",
                "artifact_id": normalized_artifact_id,
            }
        except diagnostic_exceptions as metadata_exc:
            runtime_metadata["failed_artifact_metadata"] = {
                "status": "update_failed",
                "artifact_id": normalized_artifact_id,
                "error": str(metadata_exc),
            }
    manifest_path = apply_failed_manifest_state_fn(
        exc=exc,
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        runtime_timing=runtime_timing,
        record_timing_fn=record_timing,
        run_total_started=float(run_total_started),
        utc_now_iso_fn=utc_now_iso_fn,
        run_dir=run_dir,
    )
    write_manifest_fn(manifest=manifest, manifest_path=manifest_path)
    hist_entry = build_failed_history_entry_from_context_fn(
        exc=exc,
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        run_id=run_id,
        trader_type=trader_type,
        window_days=int(window_days),
        as_of_date=as_of_date,
        run_dir=run_dir,
        manifest_path=manifest_path,
        selection_fact=selection_fact,
        build_failed_training_history_entry_fn=build_failed_training_history_entry_fn,
    )
    try:
        append_history_fn(history_path=history_path, entry=hist_entry)
    except (OSError, TypeError, ValueError):
        pass
    finished_at_utc, duration_sec = resolve_training_finish_timing_fn(
        manifest=manifest,
        started_at_dt=started_at_dt,
    )

    best_effort_write_run_receipt_fn(
        tool="rl_training_runtime",
        kind="trader_rl_training",
        stage="exception",
        receipt_id=receipt_id,
        root_dir=str(run_dir.parent.parent / "tmp" / "run_receipts"),
        payload=build_run_receipt_exception_payload_fn(
            run_id=run_id,
            trader_type=trader_type,
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            error=str(exc),
            manifest_path=manifest_path,
            progress_path=progress_path,
        ),
    )
    write_progress(
        build_training_progress_exception_payload_fn(
            started_at_utc=started_at_utc,
            finished_at_utc=finished_at_utc,
            duration_sec=duration_sec,
            stage1_steps=int(stage1_steps),
            stage2_steps=int(stage2_steps),
            error=str(exc),
        )
    )
    return build_failed_training_result_payload_fn(
        error=str(exc),
        run_id=run_id,
        trader_type=trader_type,
        manifest_path=manifest_path,
        history_path=history_path,
    )


def close_training_envs(*, envs: list[object]) -> None:
    seen_env_ids: set[int] = set()
    for env_obj in envs:
        if env_obj is None:
            continue
        env_id = id(env_obj)
        if env_id in seen_env_ids:
            continue
        seen_env_ids.add(env_id)
        close = getattr(env_obj, "close", None)
        if not callable(close):
            continue
        try:
            close()
        except (RuntimeError, OSError, TypeError, ValueError):
            pass


def _runtime_value(runtime_context: Mapping[str, object], key: str) -> object:
    return runtime_context[key]


def _runtime_callable(runtime_context: Mapping[str, object], key: str) -> Callable[..., object]:
    value = _runtime_value(runtime_context, key)
    if not callable(value):
        raise TypeError(f"runtime_context[{key!r}] must be callable")
    return cast(Callable[..., object], value)


def _runtime_json_dict(runtime_context: Mapping[str, object], key: str) -> JsonDict:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, Mapping):
        raise TypeError(f"runtime_context[{key!r}] must be a mapping")
    return dict(value)


def _runtime_mutable_json_dict(runtime_context: Mapping[str, object], key: str) -> JsonDict:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, dict):
        raise TypeError(f"runtime_context[{key!r}] must be a dict")
    return cast(JsonDict, value)


def _runtime_optional_json_dict(runtime_context: Mapping[str, object], key: str) -> JsonDict:
    value = _runtime_value(runtime_context, key)
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"runtime_context[{key!r}] must be a mapping or None")
    return dict(value)


def _runtime_mapping(runtime_context: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, Mapping):
        raise TypeError(f"runtime_context[{key!r}] must be a mapping")
    return cast(Mapping[str, object], value)


def _runtime_optional_mapping(runtime_context: Mapping[str, object], key: str) -> Mapping[str, object] | None:
    value = _runtime_value(runtime_context, key)
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise TypeError(f"runtime_context[{key!r}] must be a mapping or None")
    return cast(Mapping[str, object], value)


def _runtime_path(runtime_context: Mapping[str, object], key: str) -> Path:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, Path):
        raise TypeError(f"runtime_context[{key!r}] must be a Path")
    return value


def _runtime_optional_path(runtime_context: Mapping[str, object], key: str) -> Path | None:
    value = _runtime_value(runtime_context, key)
    if value is None:
        return None
    if not isinstance(value, Path):
        raise TypeError(f"runtime_context[{key!r}] must be a Path or None")
    return value


def _runtime_int(runtime_context: Mapping[str, object], key: str) -> int:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, (str, int, float)):
        raise TypeError(f"runtime_context[{key!r}] must be int-like")
    return int(value)


def _runtime_float(runtime_context: Mapping[str, object], key: str) -> float:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, (str, int, float)):
        raise TypeError(f"runtime_context[{key!r}] must be float-like")
    return float(value)


def _runtime_bool(runtime_context: Mapping[str, object], key: str) -> bool:
    return bool(_runtime_value(runtime_context, key))


def _runtime_exception_types(runtime_context: Mapping[str, object], key: str) -> tuple[type[BaseException], ...]:
    value = _runtime_value(runtime_context, key)
    if not isinstance(value, tuple) or not all(isinstance(item, type) and issubclass(item, BaseException) for item in value):
        raise TypeError(f"runtime_context[{key!r}] must be exception types")
    return cast(tuple[type[BaseException], ...], value)


def finalize_completed_run_from_runtime_context(
    *,
    runtime_context: Mapping[str, object],
    emit_registry_write_gate_audit_fn: Callable[..., None],
) -> JsonDict:
    run_dir = _runtime_path(runtime_context, "run_dir")
    manifest_path = run_dir / "manifest.json"
    runtime_metadata = _runtime_mutable_json_dict(runtime_context, "meta")
    runtime_timing = _runtime_mutable_json_dict(runtime_context, "runtime_timing")
    artifact_store = _runtime_value(runtime_context, "store")
    update_artifact_metadata = getattr(artifact_store, "update_metadata", None)
    if not callable(update_artifact_metadata):
        raise TypeError("runtime_context['store'] must provide update_metadata")
    finalize_completed_training_run_fn = cast(
        Callable[..., JsonDict],
        _runtime_callable(runtime_context, "_finalize_completed_training_run"),
    )
    started_at_dt = cast(datetime, _runtime_value(runtime_context, "started_at_dt"))
    started_at_utc = str(_runtime_value(runtime_context, "started_at"))
    run_id = str(_runtime_value(runtime_context, "run_id"))
    trader_type = str(_runtime_value(runtime_context, "tt"))
    window_days = _runtime_int(runtime_context, "window")
    as_of_date = str(_runtime_value(runtime_context, "as_of_date"))
    artifact_id = str(_runtime_value(runtime_context, "artifact_id"))
    history_path = _runtime_path(runtime_context, "history_path")
    selection_fact = _runtime_optional_mapping(runtime_context, "selection_fact")
    receipt_id = str(_runtime_value(runtime_context, "receipt_id"))
    progress_path = _runtime_optional_path(runtime_context, "progress_path")
    write_progress = cast(Callable[..., None], _runtime_callable(runtime_context, "_best_effort_write_progress"))
    stage1_steps = _runtime_int(runtime_context, "stage1_steps")
    stage2_steps = _runtime_int(runtime_context, "stage2_steps")
    eval_episodes = _runtime_int(runtime_context, "eval_episodes")
    diagnostic_exceptions = _runtime_exception_types(runtime_context, "RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS")
    completed_publish_result = apply_completed_run_artifacts_and_publish(
        manifest=cast(_CompletedManifest, _runtime_value(runtime_context, "manifest")),
        runtime_metadata=runtime_metadata,
        runtime_timing=runtime_timing,
        stage1_actual_steps=_runtime_int(runtime_context, "stage1_actual_steps"),
        stage2_actual_steps=_runtime_int(runtime_context, "stage2_actual_steps"),
        stage1_budget_steps=_runtime_int(runtime_context, "stage1_budget_steps"),
        stage2_budget_steps=_runtime_int(runtime_context, "stage2_budget_steps"),
        broad_stats=_runtime_mapping(runtime_context, "broad_stats"),
        fine_stats=_runtime_mapping(runtime_context, "fine_stats"),
        model_key=str(_runtime_value(runtime_context, "model_key")),
        artifact_id=artifact_id,
        final_artifact_metadata=_runtime_json_dict(runtime_context, "final_artifact_metadata"),
        eval_metrics=_runtime_json_dict(runtime_context, "eval_metrics"),
        quality_gate_payload=_runtime_json_dict(runtime_context, "quality_gate_payload"),
        evidence_gate=_runtime_json_dict(runtime_context, "evidence_gate"),
        challenger_compare_summary=_runtime_json_dict(runtime_context, "challenger_compare_summary"),
        challenger_compare_score=_runtime_float(runtime_context, "challenger_compare_score"),
        compare_incumbent_candidate=_runtime_optional_mapping(runtime_context, "compare_incumbent_candidate"),
        optimization_context=_runtime_json_dict(runtime_context, "optimization_context"),
        promotion_decision=_runtime_json_dict(runtime_context, "promotion_decision"),
        bootstrap_incumbent_decision=_runtime_json_dict(runtime_context, "bootstrap_incumbent_decision"),
        learning_fields_shadow_path=_runtime_path(runtime_context, "learning_fields_shadow_path"),
        learning_fields_shadow_summary=_runtime_optional_json_dict(runtime_context, "learning_fields_shadow_summary"),
        training_mode=str(_runtime_value(runtime_context, "training_mode")),
        parent_artifact_id=cast(str | None, _runtime_value(runtime_context, "parent_artifact_id")),
        parent_trader_type=cast(str | None, _runtime_value(runtime_context, "parent_trader_type")),
        incumbent_artifact_id_before_run=str(_runtime_value(runtime_context, "incumbent_artifact_id_before_run")),
        compatibility_signature=_runtime_json_dict(runtime_context, "compatibility_signature"),
        disable_incumbent_resolution=_runtime_bool(runtime_context, "disable_incumbent_resolution"),
        run_total_started=_runtime_float(runtime_context, "run_total_started"),
        record_timing=cast(Callable[..., None], _runtime_callable(runtime_context, "_record_timing")),
        apply_completed_vector_runtime_timing_metadata_fn=cast(
            Callable[..., None],
            _runtime_callable(runtime_context, "_apply_completed_vector_runtime_timing_metadata"),
        ),
        apply_completed_manifest_metadata_fn=cast(
            Callable[..., None],
            _runtime_callable(runtime_context, "_apply_completed_manifest_metadata"),
        ),
        build_completed_manifest_stages_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_build_completed_manifest_stages"),
        ),
        build_completed_manifest_metrics_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_build_completed_manifest_metrics"),
        ),
        write_manifest_fn=cast(
            Callable[..., None],
            _runtime_callable(runtime_context, "_finalization_write_training_run_manifest"),
        ),
        update_artifact_metadata_fn=cast(Callable[..., None], update_artifact_metadata),
        finalize_policy_raw_compare_after_artifact_ready_fn=cast(
            Callable[..., _PostArtifactPolicyRawResult],
            _runtime_callable(
                runtime_context,
                "_finalize_policy_raw_compare_after_artifact_ready",
            ),
        ),
        policy_raw_runtime_context=runtime_context,
        registry_publish_completed_incumbent_and_serving_snapshots_fn=cast(
            Callable[..., tuple[JsonDict, JsonDict | None]],
            _runtime_callable(runtime_context, "_registry_publish_completed_incumbent_and_serving_snapshots"),
        ),
        evaluate_registry_write_gate_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_evaluate_registry_write_gate"),
        ),
        build_incumbent_registry_path_fn=cast(
            Callable[..., Path],
            _runtime_callable(runtime_context, "_build_incumbent_registry_path"),
        ),
        build_bootstrap_incumbent_registry_path_fn=cast(
            Callable[..., Path],
            _runtime_callable(runtime_context, "_build_bootstrap_incumbent_registry_path"),
        ),
        build_incumbent_registry_lock_path_fn=cast(
            Callable[..., Path],
            _runtime_callable(runtime_context, "_build_incumbent_registry_lock_path"),
        ),
        build_bootstrap_incumbent_registry_lock_path_fn=cast(
            Callable[..., Path],
            _runtime_callable(runtime_context, "_build_bootstrap_incumbent_registry_lock_path"),
        ),
        acquire_runtime_process_lock_with_retry_fn=_runtime_callable(
            runtime_context, "_acquire_runtime_process_lock_with_retry"
        ),
        load_incumbent_registry_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_load_incumbent_registry"),
        ),
        load_bootstrap_incumbent_registry_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_load_bootstrap_incumbent_registry"),
        ),
        write_incumbent_registry_fn=cast(
            Callable[..., None],
            _runtime_callable(runtime_context, "_write_incumbent_registry"),
        ),
        write_bootstrap_incumbent_registry_fn=cast(
            Callable[..., None],
            _runtime_callable(runtime_context, "_write_bootstrap_incumbent_registry"),
        ),
        build_incumbent_registry_entry_payload_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_build_incumbent_registry_entry_payload"),
        ),
        emit_registry_write_gate_audit_fn=emit_registry_write_gate_audit_fn,
        sync_rl_serving_model_snapshots_for_trader_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "sync_rl_serving_model_snapshots_for_trader"),
        ),
        build_serving_model_snapshots_metadata_fn=cast(
            Callable[..., JsonDict],
            _runtime_callable(runtime_context, "_build_serving_model_snapshots_metadata"),
        ),
        apply_serving_model_snapshots_metadata_fn=cast(
            Callable[..., None],
            _runtime_callable(runtime_context, "_apply_serving_model_snapshots_metadata"),
        ),
        runtime_dir=_runtime_path(runtime_context, "runtime_dir"),
        run_dir=run_dir,
        trader_type=trader_type,
        as_of_date=as_of_date,
        registry_write_enabled=_runtime_bool(runtime_context, "registry_write_enabled"),
        utc_now_iso_fn=cast(Callable[[], str], _runtime_callable(runtime_context, "_utc_now_iso")),
        diagnostic_exceptions=diagnostic_exceptions,
    )
    manifest = cast(_CompletedManifest, completed_publish_result["manifest"])
    raw_publish_failures = completed_publish_result.get("post_commit_failures")
    publish_failures = (
        [dict(item) for item in raw_publish_failures if isinstance(item, Mapping)]
        if isinstance(raw_publish_failures, Sequence) and not isinstance(raw_publish_failures, (str, bytes))
        else []
    )
    result = finalize_completed_training_run_fn(
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        started_at_dt=started_at_dt,
        started_at_utc=started_at_utc,
        run_id=run_id,
        trader_type=trader_type,
        window_days=window_days,
        as_of_date=as_of_date,
        run_dir=run_dir,
        artifact_id=artifact_id,
        manifest_path=manifest_path,
        history_path=history_path,
        eval_metrics=_runtime_json_dict(runtime_context, "eval_metrics"),
        evidence_gate=_mapping_value(completed_publish_result, "evidence_gate"),
        promotion_decision=_mapping_value(completed_publish_result, "promotion_decision"),
        bootstrap_incumbent_decision=_mapping_value(
            completed_publish_result,
            "bootstrap_incumbent_decision",
        ),
        selection_fact=selection_fact,
        receipt_id=receipt_id,
        progress_path=progress_path,
        write_progress=write_progress,
        stage1_steps=stage1_steps,
        stage2_steps=stage2_steps,
        eval_episodes=eval_episodes,
        quality_passed=bool(
            _mapping_value(completed_publish_result, "quality_gate_payload").get("passed")
        ),
        registry_write_applied=bool(completed_publish_result.get("registry_write_applied")),
        initial_post_commit_failures=publish_failures,
        diagnostic_exceptions=diagnostic_exceptions,
    )
    return dict(result) if isinstance(result, dict) else {}


def finalize_failed_run_from_runtime_context(*, runtime_context: Mapping[str, object], exc: Exception) -> JsonDict:
    artifact_store = runtime_context.get("store")
    update_artifact_metadata = getattr(artifact_store, "update_metadata", None)
    manifest = cast(_FailedManifest, _runtime_value(runtime_context, "manifest"))
    artifact_id = str(runtime_context.get("artifact_id") or "").strip()
    if not artifact_id:
        artifact_stage = manifest.stages.get("artifact")
        if isinstance(artifact_stage, Mapping):
            artifact_id = str(artifact_stage.get("artifact_id") or "").strip()
    result = cast(Callable[..., JsonDict], _runtime_callable(runtime_context, "_finalize_failed_training_run"))(
        exc=exc,
        manifest=manifest,
        runtime_metadata=_runtime_mutable_json_dict(runtime_context, "meta"),
        runtime_timing=_runtime_mutable_json_dict(runtime_context, "runtime_timing"),
        record_timing=cast(Callable[..., None], _runtime_callable(runtime_context, "_record_timing")),
        run_total_started=_runtime_float(runtime_context, "run_total_started"),
        started_at_dt=cast(datetime, _runtime_value(runtime_context, "started_at_dt")),
        started_at_utc=str(_runtime_value(runtime_context, "started_at")),
        run_id=str(_runtime_value(runtime_context, "run_id")),
        trader_type=str(_runtime_value(runtime_context, "tt")),
        window_days=_runtime_int(runtime_context, "window"),
        as_of_date=str(_runtime_value(runtime_context, "as_of_date")),
        run_dir=_runtime_path(runtime_context, "run_dir"),
        history_path=_runtime_path(runtime_context, "history_path"),
        selection_fact=_runtime_optional_mapping(runtime_context, "selection_fact"),
        receipt_id=str(_runtime_value(runtime_context, "receipt_id")),
        progress_path=_runtime_optional_path(runtime_context, "progress_path"),
        write_progress=cast(Callable[..., None], _runtime_callable(runtime_context, "_best_effort_write_progress")),
        stage1_steps=_runtime_int(runtime_context, "stage1_steps"),
        stage2_steps=_runtime_int(runtime_context, "stage2_steps"),
        artifact_id=str(artifact_id),
        update_artifact_metadata_fn=(
            cast(Callable[..., None], update_artifact_metadata)
            if callable(update_artifact_metadata)
            else None
        ),
        diagnostic_exceptions=_runtime_exception_types(runtime_context, "RL_RUNTIME_DIAGNOSTIC_EXCEPTIONS"),
    )
    return dict(result) if isinstance(result, dict) else {}

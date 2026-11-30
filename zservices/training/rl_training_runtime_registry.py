"""
文件路径：zservices/training/rl_training_runtime_registry.py
文件名：rl_training_runtime_registry.py
文件职责：
- 承接 `rl_training_runtime.py` 中 registry 基础设施 helper；
- 仅处理路径、JSON 读写、进程锁重试与 registry gate 审计，不改变 incumbent 选择或发布语义。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol, cast

from share.types.core.base_enums import AuditLevel
from share.utils.runtime_parse_utils import read_json_dict
from zinfra.base.audit import AuditAction

JsonDict = dict[str, object]


class _SupportsRelease(Protocol):
    def release(self) -> None: ...


class _AuditLogger(Protocol):
    def log(
        self,
        *,
        action: AuditAction,
        resource: str,
        level: AuditLevel,
        details: dict[str, object],
    ) -> None: ...


class _CompletedManifest(Protocol):
    metadata: JsonDict
    finished_at_utc: str | None


def _build_incumbent_registry_path(runtime_dir: Path) -> Path:
    return runtime_dir / "trader_rl_incumbent_registry.json"


def _build_bootstrap_incumbent_registry_path(runtime_dir: Path) -> Path:
    return runtime_dir / "trader_rl_bootstrap_incumbent_registry.json"


def _empty_incumbent_registry_payload() -> JsonDict:
    return {"schema_version": 1, "updated_at_utc": None, "incumbents": {}}


def _safe_dict(value: object) -> JsonDict:
    return cast(JsonDict, value) if isinstance(value, dict) else {}


def _load_incumbent_registry_payload(path: Path) -> JsonDict:
    payload = read_json_dict(path)
    if isinstance(payload, dict):
        payload.setdefault("schema_version", 1)
        payload.setdefault("incumbents", {})
        return payload
    return _empty_incumbent_registry_payload()


def _load_incumbent_registry(path: Path) -> JsonDict:
    return _load_incumbent_registry_payload(path)


def _load_bootstrap_incumbent_registry(path: Path) -> JsonDict:
    return _load_incumbent_registry_payload(path)


def _write_registry_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def freeze_training_incumbent_registry(
    *, source_path: Path, snapshot_path: Path, batch_id: str, require_existing: bool = False,
) -> JsonDict:
    """Reuse a batch baseline; callers hold the existing training owner lock."""
    if snapshot_path.resolve() == source_path.resolve():
        raise ValueError("formal_batch_snapshot_must_not_overwrite_registry")
    existing = snapshot_path.exists()
    if require_existing and not existing:
        raise RuntimeError("formal_batch_frozen_registry_unavailable")
    payload = read_json_dict(snapshot_path if existing else source_path)
    frozen = dict(payload) if isinstance(payload, dict) else {}
    incumbents = frozen.get("incumbents")
    if not isinstance(incumbents, dict) or not incumbents:
        raise RuntimeError("formal_batch_incumbent_registry_missing_or_empty")
    if existing:
        if not batch_id or frozen.get("frozen_for_batch_id") != batch_id:
            raise ValueError("formal_batch_frozen_registry_identity_mismatch")
        return frozen
    frozen["frozen_for_batch_id"] = batch_id
    frozen["frozen_source_path"] = source_path.as_posix()
    _write_registry_json_atomic(snapshot_path, frozen)
    return frozen


def frozen_training_incumbent_matches_current(
    *,
    frozen_path: Path | None,
    current_path: Path,
    trader_type: str,
    expected_artifact_id: str,
) -> bool:
    """Compare the target seat only, against the incumbent that seed 1 evaluated."""
    if not expected_artifact_id or frozen_path is None or frozen_path.resolve() == current_path.resolve():
        return False
    frozen = _load_incumbent_registry_payload(frozen_path)
    current = _load_incumbent_registry_payload(current_path)
    frozen_entry = _safe_dict(_safe_dict(frozen.get("incumbents")).get(trader_type))
    current_entry = _safe_dict(_safe_dict(current.get("incumbents")).get(trader_type))
    return (
        str(frozen_entry.get("artifact_id") or "") == expected_artifact_id
        and json.dumps(frozen_entry, sort_keys=True) == json.dumps(current_entry, sort_keys=True)
    )


def _write_incumbent_registry(path: Path, payload: Mapping[str, object]) -> None:
    _write_registry_json_atomic(path, payload)


def _write_bootstrap_incumbent_registry(path: Path, payload: Mapping[str, object]) -> None:
    _write_registry_json_atomic(path, payload)


def _build_incumbent_registry_lock_path(runtime_dir: Path) -> Path:
    return runtime_dir / "tmp" / "locks" / "trader_rl_incumbent_registry.lock"


def _build_bootstrap_incumbent_registry_lock_path(runtime_dir: Path) -> Path:
    return runtime_dir / "tmp" / "locks" / "trader_rl_bootstrap_incumbent_registry.lock"


def _acquire_runtime_process_lock_with_retry(
    *,
    path: Path,
    timeout_seconds: float = 30.0,
    poll_seconds: float = 0.1,
    try_acquire_process_lock_fn: Callable[..., _SupportsRelease | None],
    process_lock_busy_exc: type[Exception],
    sleep_fn: Callable[[float], None] = time.sleep,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> _SupportsRelease:
    deadline = monotonic_fn() + max(float(timeout_seconds), 0.0)
    last_path = str(path.as_posix())
    while True:
        lock = try_acquire_process_lock_fn(path=last_path)
        if lock is not None:
            return lock
        if monotonic_fn() >= deadline:
            raise process_lock_busy_exc(f"process_lock_busy:{last_path}")
        sleep_fn(max(float(poll_seconds), 0.01))


def _emit_registry_write_gate_audit(
    *,
    trader_type: str,
    artifact_id: str,
    promotion_decision: Mapping[str, object] | None,
    challenger_summary: Mapping[str, object] | None,
    registry_write_gate: Mapping[str, object] | None,
    audit_logger_obj: _AuditLogger,
    generate_trace_id_fn: Callable[[], str],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> None:
    gate = registry_write_gate if isinstance(registry_write_gate, dict) else {}
    if str(gate.get("reason") or "") not in {
        "compare_summary_not_ready",
        "formal_challenger_policy_raw_qualification_missing",
        "compare_baseline_as_of_date_mismatch",
        "formal_registry_expected_incumbent_missing",
        "formal_registry_incumbent_changed_before_publish",
    }:
        return
    promotion_decision = promotion_decision if isinstance(promotion_decision, dict) else {}
    challenger_summary = challenger_summary if isinstance(challenger_summary, dict) else {}
    try:
        audit_logger_obj.log(
            action=AuditAction.EXECUTE,
            resource="rl_training_registry_write_gate",
            level=AuditLevel.WARNING,
            details={
                "trace_id": generate_trace_id_fn(),
                "event": "registry_write_gate_blocked",
                "trader_type": str(trader_type),
                "artifact_id": str(artifact_id),
                "gate": dict(gate),
                "promotion_decision_reason": str(promotion_decision.get("reason") or ""),
                "promotion_decision": str(promotion_decision.get("decision") or ""),
                "compare_summary_status": str(challenger_summary.get("status") or ""),
                "compare_summary_errors": [
                    str(x) for x in list(challenger_summary.get("errors") or []) if str(x)
                ],
            },
        )
    except diagnostic_exceptions:
        return


def _release_lock_best_effort(
    lock: _SupportsRelease,
    *,
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> BaseException | None:
    try:
        lock.release()
    except Exception as exc:  # noqa: BLE001 - cleanup cannot reverse an authoritative registry write.
        return exc
    return None


def _registry_points_to_artifact(
    *,
    registry_path: Path,
    trader_type: str,
    artifact_id: str,
    load_incumbent_registry_fn: Callable[[Path], JsonDict],
) -> bool:
    try:
        registry_payload = load_incumbent_registry_fn(registry_path)
    except Exception:  # noqa: BLE001 - verification is used only after an interrupted atomic write.
        return False
    incumbents = _safe_dict(registry_payload.get("incumbents"))
    incumbent = _safe_dict(incumbents.get(str(trader_type)))
    return str(incumbent.get("artifact_id") or "") == str(artifact_id)


def _validate_formal_registry_incumbent_before_publish(
    *,
    registry_payload: Mapping[str, object],
    trader_type: str,
    promotion_decision: Mapping[str, object],
    runtime_metadata: Mapping[str, object],
) -> JsonDict:
    if str(runtime_metadata.get("training_release_lane") or "").strip().lower() != "formal_challenger":
        return {"status": "not_applicable", "allowed": True}
    expected_artifact_id = str(promotion_decision.get("incumbent_artifact_id") or "").strip()
    incumbents = _safe_dict(registry_payload.get("incumbents"))
    current = _safe_dict(incumbents.get(str(trader_type)))
    current_artifact_id = str(current.get("artifact_id") or "").strip()
    if not expected_artifact_id:
        return {
            "status": "blocked",
            "allowed": False,
            "reason": "formal_registry_expected_incumbent_missing",
            "expected_incumbent_artifact_id": "",
            "current_incumbent_artifact_id": str(current_artifact_id),
        }
    if current_artifact_id != expected_artifact_id:
        return {
            "status": "blocked",
            "allowed": False,
            "reason": "formal_registry_incumbent_changed_before_publish",
            "expected_incumbent_artifact_id": str(expected_artifact_id),
            "current_incumbent_artifact_id": str(current_artifact_id),
        }
    return {
        "status": "ready",
        "allowed": True,
        "reason": "formal_registry_incumbent_unchanged",
        "expected_incumbent_artifact_id": str(expected_artifact_id),
        "current_incumbent_artifact_id": str(current_artifact_id),
    }


def _publish_completed_incumbent_and_serving_snapshots(
    *,
    runtime_dir: Path,
    run_dir: Path,
    manifest: _CompletedManifest,
    runtime_metadata: JsonDict,
    trader_type: str,
    as_of_date: str,
    artifact_id: str,
    registry_write_enabled: bool,
    compatibility_signature: Mapping[str, object],
    challenger_compare_summary: Mapping[str, object],
    challenger_compare_score: float,
    promotion_decision: Mapping[str, object],
    evaluate_registry_write_gate_fn: Callable[..., JsonDict],
    build_incumbent_registry_path_fn: Callable[[Path], Path],
    build_bootstrap_incumbent_registry_path_fn: Callable[[Path], Path],
    build_incumbent_registry_lock_path_fn: Callable[[Path], Path],
    build_bootstrap_incumbent_registry_lock_path_fn: Callable[[Path], Path],
    acquire_runtime_process_lock_with_retry_fn: Callable[..., _SupportsRelease],
    load_incumbent_registry_fn: Callable[[Path], JsonDict],
    load_bootstrap_incumbent_registry_fn: Callable[[Path], JsonDict],
    write_incumbent_registry_fn: Callable[[Path, Mapping[str, object]], None],
    write_bootstrap_incumbent_registry_fn: Callable[[Path, Mapping[str, object]], None],
    build_incumbent_registry_entry_payload_fn: Callable[..., JsonDict],
    emit_registry_write_gate_audit_fn: Callable[..., None],
    sync_rl_serving_model_snapshots_for_trader_fn: Callable[..., JsonDict],
    build_serving_model_snapshots_metadata_fn: Callable[..., JsonDict],
    apply_serving_model_snapshots_metadata_fn: Callable[..., None],
    write_manifest_fn: Callable[..., None],
    utc_now_iso_fn: Callable[[], str],
    diagnostic_exceptions: tuple[type[BaseException], ...],
) -> tuple[JsonDict, JsonDict | None]:
    registry_write_gate = evaluate_registry_write_gate_fn(
        promotion_decision=dict(promotion_decision),
        challenger_summary=dict(challenger_compare_summary),
        runtime_metadata=dict(runtime_metadata),
    )
    manifest.metadata["registry_write_gate"] = dict(registry_write_gate)
    runtime_metadata["registry_write_gate"] = dict(registry_write_gate)

    registry_path = build_incumbent_registry_path_fn(runtime_dir)
    bootstrap_registry_path = build_bootstrap_incumbent_registry_path_fn(runtime_dir)
    registry_write_applied = False
    committed_manifest_persisted = False
    if bool(registry_write_enabled) and bool(registry_write_gate.get("allowed")):
        registry_lock = acquire_runtime_process_lock_with_retry_fn(
            path=build_incumbent_registry_lock_path_fn(runtime_dir)
        )
        try:
            registry_payload = load_incumbent_registry_fn(registry_path)
            compare_and_swap = _validate_formal_registry_incumbent_before_publish(
                registry_payload=registry_payload,
                trader_type=str(trader_type),
                promotion_decision=promotion_decision,
                runtime_metadata=runtime_metadata,
            )
            if compare_and_swap.get("allowed") is not True:
                registry_write_gate = {
                    **dict(registry_write_gate),
                    **dict(compare_and_swap),
                }
                manifest.metadata["registry_write_gate"] = dict(registry_write_gate)
                runtime_metadata["registry_write_gate"] = dict(registry_write_gate)
            else:
                incumbents = _safe_dict(registry_payload.get("incumbents"))
                incumbents[str(trader_type)] = build_incumbent_registry_entry_payload_fn(
                    artifact_id=str(artifact_id),
                    trader_type=str(trader_type),
                    as_of_date=str(as_of_date),
                    manifest_path=run_dir / "manifest.json",
                    signature=dict(compatibility_signature),
                    summary=dict(challenger_compare_summary),
                    compare_score=float(challenger_compare_score),
                    promotion_decision=dict(promotion_decision),
                    updated_at_utc=str(manifest.finished_at_utc or utc_now_iso_fn()),
                )
                registry_payload["incumbents"] = dict(incumbents)
                registry_payload["updated_at_utc"] = str(manifest.finished_at_utc or utc_now_iso_fn())
                try:
                    write_incumbent_registry_fn(registry_path, registry_payload)
                    registry_write_applied = True
                except BaseException as exc:
                    registry_write_applied = _registry_points_to_artifact(
                        registry_path=registry_path,
                        trader_type=str(trader_type),
                        artifact_id=str(artifact_id),
                        load_incumbent_registry_fn=load_incumbent_registry_fn,
                    )
                    if not registry_write_applied or not isinstance(exc, Exception):
                        raise
                    for metadata in (manifest.metadata, runtime_metadata):
                        metadata["registry_write_confirmation"] = {
                            "status": "error",
                            "reason": str(exc),
                            "exception_type": type(exc).__name__,
                            "commit_confirmed": True,
                            "authority": "diagnostic_only",
                        }
        finally:
            if registry_write_applied:
                for metadata in (manifest.metadata, runtime_metadata):
                    metadata["registry_write_applied"] = True
            registry_lock_release_error = _release_lock_best_effort(
                registry_lock,
                diagnostic_exceptions=diagnostic_exceptions,
            )
            if registry_lock_release_error is not None:
                for metadata in (manifest.metadata, runtime_metadata):
                    metadata["registry_lock_release"] = {
                        "status": "error",
                        "reason": str(registry_lock_release_error),
                        "exception_type": type(registry_lock_release_error).__name__,
                        "authority": "diagnostic_only",
                    }
        if registry_write_applied:
            for metadata in (manifest.metadata, runtime_metadata):
                metadata.pop("registry_write_skipped", None)
                metadata.pop("registry_write_skip_reason", None)
            manifest.metadata["incumbent_registry_path"] = str(registry_path.as_posix())
            runtime_metadata["incumbent_registry_path"] = str(registry_path.as_posix())
            try:
                write_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")
                committed_manifest_persisted = True
            except Exception as exc:  # noqa: BLE001 - registry is already the formal commit point.
                for metadata in (manifest.metadata, runtime_metadata):
                    metadata["registry_commit_manifest_write"] = {
                        "status": "error",
                        "reason": str(exc),
                        "exception_type": type(exc).__name__,
                        "authority": "diagnostic_only",
                    }
            try:
                bootstrap_lock = acquire_runtime_process_lock_with_retry_fn(
                    path=build_bootstrap_incumbent_registry_lock_path_fn(runtime_dir)
                )
                try:
                    bootstrap_payload = load_bootstrap_incumbent_registry_fn(bootstrap_registry_path)
                    bootstrap_incumbents = _safe_dict(bootstrap_payload.get("incumbents"))
                    if str(trader_type) in bootstrap_incumbents:
                        bootstrap_incumbents.pop(str(trader_type), None)
                        bootstrap_payload["incumbents"] = dict(bootstrap_incumbents)
                        bootstrap_payload["updated_at_utc"] = str(manifest.finished_at_utc or utc_now_iso_fn())
                        write_bootstrap_incumbent_registry_fn(bootstrap_registry_path, bootstrap_payload)
                finally:
                    bootstrap_lock_release_error = _release_lock_best_effort(
                        bootstrap_lock,
                        diagnostic_exceptions=diagnostic_exceptions,
                    )
                    if bootstrap_lock_release_error is not None:
                        for metadata in (manifest.metadata, runtime_metadata):
                            metadata["bootstrap_registry_lock_release"] = {
                                "status": "error",
                                "reason": str(bootstrap_lock_release_error),
                                "exception_type": type(bootstrap_lock_release_error).__name__,
                                "authority": "diagnostic_only",
                            }
            except Exception as exc:  # noqa: BLE001 - registry is already the formal commit point.
                for metadata in (manifest.metadata, runtime_metadata):
                    metadata["bootstrap_cleanup_after_registry_publish"] = {
                        "status": "error",
                        "reason": str(exc),
                        "exception_type": type(exc).__name__,
                        "authority": "diagnostic_only",
                    }
    if not registry_write_applied:
        skip_reason = (
            "registry_write_disabled"
            if not bool(registry_write_enabled)
            else str(registry_write_gate.get("reason") or "registry_write_gate_blocked")
        )
        manifest.metadata["registry_write_skipped"] = True
        runtime_metadata["registry_write_skipped"] = True
        manifest.metadata["registry_write_applied"] = False
        runtime_metadata["registry_write_applied"] = False
        manifest.metadata["registry_write_skip_reason"] = str(skip_reason)
        runtime_metadata["registry_write_skip_reason"] = str(skip_reason)
        manifest.metadata["bootstrap_incumbent_registry_path"] = str(bootstrap_registry_path.as_posix())
        runtime_metadata["bootstrap_incumbent_registry_path"] = str(bootstrap_registry_path.as_posix())
        if bool(registry_write_enabled):
            try:
                emit_registry_write_gate_audit_fn(
                    trader_type=str(trader_type),
                    artifact_id=str(artifact_id),
                    promotion_decision=dict(promotion_decision),
                    challenger_summary=dict(challenger_compare_summary),
                    registry_write_gate=dict(registry_write_gate),
                )
            except Exception as exc:  # noqa: BLE001 - audit I/O cannot change completed-run semantics.
                for metadata in (manifest.metadata, runtime_metadata):
                    metadata["registry_write_gate_audit"] = {
                        "status": "error",
                        "reason": str(exc),
                        "exception_type": type(exc).__name__,
                        "authority": "diagnostic_only",
                    }

    if bool(registry_write_applied) and not bool(committed_manifest_persisted):
        try:
            write_manifest_fn(manifest=manifest, manifest_path=run_dir / "manifest.json")
            committed_manifest_persisted = True
        except Exception as exc:  # noqa: BLE001 - one bounded recovery retry after the formal commit.
            for metadata in (manifest.metadata, runtime_metadata):
                metadata["registry_commit_manifest_retry"] = {
                    "status": "error",
                    "reason": str(exc),
                    "exception_type": type(exc).__name__,
                    "authority": "diagnostic_only",
                }

    if bool(registry_write_enabled) and bool(registry_write_applied) and bool(committed_manifest_persisted):
        try:
            snapshot_sync_result = sync_rl_serving_model_snapshots_for_trader_fn(
                trader_type=str(trader_type),
                runtime_dir=runtime_dir,
            )
        except Exception as exc:  # noqa: BLE001 - registry commit remains authoritative.
            try:
                snapshot_sync_result = build_serving_model_snapshots_metadata_fn(
                    status="error",
                    reason=str(exc),
                    trader_type=str(trader_type),
                )
            except Exception as metadata_exc:  # noqa: BLE001 - preserve the original serving failure.
                snapshot_sync_result = {
                    "status": "error",
                    "reason": str(exc),
                    "trader_type": str(trader_type),
                    "metadata_builder_error": str(metadata_exc),
                    "metadata_builder_exception_type": type(metadata_exc).__name__,
                }
            snapshot_sync_result["exception_type"] = type(exc).__name__
    elif bool(registry_write_applied):
        snapshot_sync_result = {
            "status": "error",
            "reason": "registry_commit_manifest_write_failed",
            "trader_type": str(trader_type),
            "exception_type": str(
                _safe_dict(manifest.metadata.get("registry_commit_manifest_write")).get("exception_type")
                or "RuntimeError"
            ),
        }
    elif bool(registry_write_enabled):
        snapshot_sync_result = build_serving_model_snapshots_metadata_fn(
            status="skipped",
            reason=str(registry_write_gate.get("reason") or "registry_write_gate_blocked"),
            trader_type=str(trader_type),
        )
    else:
        snapshot_sync_result = build_serving_model_snapshots_metadata_fn(
            status="skipped",
            reason="registry_write_disabled",
            trader_type=str(trader_type),
        )
    try:
        apply_serving_model_snapshots_metadata_fn(
            manifest_metadata=manifest.metadata,
            runtime_metadata=runtime_metadata,
            snapshot_sync_result=snapshot_sync_result,
        )
    except Exception as exc:  # noqa: BLE001 - metadata enrichment is diagnostic after the commit decision.
        for metadata in (manifest.metadata, runtime_metadata):
            metadata["serving_snapshot_metadata_apply"] = {
                "status": "error",
                "reason": str(exc),
                "exception_type": type(exc).__name__,
                "authority": "diagnostic_only",
            }
    return registry_write_gate, snapshot_sync_result

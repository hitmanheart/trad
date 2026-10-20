"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_registry.py
文件名：test_rl_training_runtime_registry.py
文件职责：验证 RL 冠军 registry 发布时的元数据语义一致性。
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from zservices.training.rl_training_runtime_registry import (
    _publish_completed_incumbent_and_serving_snapshots,
    freeze_training_incumbent_registry,
)


@pytest.mark.parametrize("existing", ["none", "valid", "wrong_batch", "malformed", "empty"])
def test_training_baseline_snapshot_preserves_original_or_rejects(
    tmp_path: Path, existing: str,
) -> None:
    source = tmp_path / "registry.json"
    snapshot = tmp_path / "batch.json"
    source.write_text(json.dumps({"incumbents": {"stable": {"artifact_id": "current"}}}), encoding="utf-8")
    if existing != "none":
        payload = {"incumbents": {"stable": {"artifact_id": "original"}},
                   "frozen_for_batch_id": "other" if existing == "wrong_batch" else "batch"}
        if existing == "empty":
            payload["incumbents"] = {}
        snapshot.write_text("{" if existing == "malformed" else json.dumps(payload), encoding="utf-8")
    before = snapshot.read_bytes() if snapshot.exists() else None
    source_before = source.read_bytes()
    if existing in {"wrong_batch", "malformed", "empty"}:
        with pytest.raises((ValueError, RuntimeError)):
            freeze_training_incumbent_registry(source_path=source, snapshot_path=snapshot, batch_id="batch")
        assert snapshot.read_bytes() == before
    else:
        frozen = freeze_training_incumbent_registry(source_path=source, snapshot_path=snapshot, batch_id="batch")
        assert frozen["incumbents"] == {"stable": {"artifact_id": "original" if existing == "valid" else "current"}}
        if before is not None:
            assert snapshot.read_bytes() == before
    assert source.read_bytes() == source_before
    with pytest.raises(ValueError, match="must_not_overwrite"):
        freeze_training_incumbent_registry(source_path=source, snapshot_path=source, batch_id="batch")


class _Lock:
    def release(self) -> None:
        return None


def test_registry_publish_clears_stale_skip_metadata_after_gate_allows(tmp_path: Path) -> None:
    manifest = SimpleNamespace(
        metadata={
            "registry_write_skipped": True,
            "registry_write_skip_reason": "formal_reference_pending",
        },
        finished_at_utc="2026-07-27T01:00:00Z",
    )
    runtime_metadata: dict[str, object] = dict(manifest.metadata)
    registry_path = tmp_path / "trader_rl_incumbent_registry.json"
    written: dict[str, object] = {}

    gate, _ = _publish_completed_incumbent_and_serving_snapshots(
        runtime_dir=tmp_path,
        run_dir=tmp_path / "training_runs" / "challenger",
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        trader_type="trend",
        as_of_date="2026-07-24",
        artifact_id="trader_rl_trend_test",
        registry_write_enabled=True,
        compatibility_signature={"observation_schema_version": "test"},
        challenger_compare_summary={"status": "ready"},
        challenger_compare_score=0.2,
        promotion_decision={"promoted": True},
        evaluate_registry_write_gate_fn=lambda **_: {"allowed": True, "reason": "promotion_ready"},
        build_incumbent_registry_path_fn=lambda _: registry_path,
        build_bootstrap_incumbent_registry_path_fn=lambda root: root / "bootstrap.json",
        build_incumbent_registry_lock_path_fn=lambda root: root / "registry.lock",
        build_bootstrap_incumbent_registry_lock_path_fn=lambda root: root / "bootstrap.lock",
        acquire_runtime_process_lock_with_retry_fn=lambda **kwargs: (
            (_ for _ in ()).throw(OSError("bootstrap lock unavailable"))
            if Path(str(kwargs.get("path") or "")).name == "bootstrap.lock"
            else _Lock()
        ),
        load_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        load_bootstrap_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        write_incumbent_registry_fn=lambda _, payload: written.update(dict(payload)),
        write_bootstrap_incumbent_registry_fn=lambda *_: None,
        build_incumbent_registry_entry_payload_fn=lambda **kwargs: dict(kwargs),
        emit_registry_write_gate_audit_fn=lambda **_: None,
        sync_rl_serving_model_snapshots_for_trader_fn=lambda **_: {"status": "ready"},
        build_serving_model_snapshots_metadata_fn=lambda **kwargs: dict(kwargs),
        apply_serving_model_snapshots_metadata_fn=lambda **_: None,
        write_manifest_fn=lambda **_: None,
        utc_now_iso_fn=lambda: "2026-07-27T01:00:00Z",
        diagnostic_exceptions=(OSError,),
    )

    assert gate["allowed"] is True
    assert "registry_write_skipped" not in manifest.metadata
    assert "registry_write_skip_reason" not in manifest.metadata
    assert "registry_write_skipped" not in runtime_metadata
    assert "registry_write_skip_reason" not in runtime_metadata
    assert written["incumbents"]["trend"]["artifact_id"] == "trader_rl_trend_test"
    assert manifest.metadata["bootstrap_cleanup_after_registry_publish"]["status"] == "error"


def test_formal_registry_publish_rejects_changed_incumbent_under_lock(tmp_path: Path) -> None:
    manifest = SimpleNamespace(metadata={}, finished_at_utc="2026-08-06T00:00:00Z")
    runtime_metadata: dict[str, object] = {"training_release_lane": "formal_challenger"}
    written: dict[str, object] = {}
    audits: list[dict[str, object]] = []

    gate, snapshot = _publish_completed_incumbent_and_serving_snapshots(
        runtime_dir=tmp_path,
        run_dir=tmp_path / "training_runs" / "challenger",
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        trader_type="trend",
        as_of_date="2026-08-04",
        artifact_id="challenger-artifact",
        registry_write_enabled=True,
        compatibility_signature={"observation_schema_version": "v11"},
        challenger_compare_summary={"status": "ready"},
        challenger_compare_score=1.0,
        promotion_decision={
            "promoted": True,
            "incumbent_artifact_id": "frozen-incumbent",
        },
        evaluate_registry_write_gate_fn=lambda **_: {"allowed": True, "reason": "promotion_ready"},
        build_incumbent_registry_path_fn=lambda root: root / "registry.json",
        build_bootstrap_incumbent_registry_path_fn=lambda root: root / "bootstrap.json",
        build_incumbent_registry_lock_path_fn=lambda root: root / "registry.lock",
        build_bootstrap_incumbent_registry_lock_path_fn=lambda root: root / "bootstrap.lock",
        acquire_runtime_process_lock_with_retry_fn=lambda **_: _Lock(),
        load_incumbent_registry_fn=lambda _: {
            "schema_version": 1,
            "incumbents": {"trend": {"artifact_id": "newer-incumbent"}},
        },
        load_bootstrap_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        write_incumbent_registry_fn=lambda _, payload: written.update(dict(payload)),
        write_bootstrap_incumbent_registry_fn=lambda *_: None,
        build_incumbent_registry_entry_payload_fn=lambda **kwargs: dict(kwargs),
        emit_registry_write_gate_audit_fn=lambda **kwargs: audits.append(dict(kwargs)),
        sync_rl_serving_model_snapshots_for_trader_fn=lambda **_: {"status": "ready"},
        build_serving_model_snapshots_metadata_fn=lambda **kwargs: dict(kwargs),
        apply_serving_model_snapshots_metadata_fn=lambda **_: None,
        write_manifest_fn=lambda **_: None,
        utc_now_iso_fn=lambda: "2026-08-06T00:00:00Z",
        diagnostic_exceptions=(OSError,),
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_registry_incumbent_changed_before_publish"
    assert gate["expected_incumbent_artifact_id"] == "frozen-incumbent"
    assert gate["current_incumbent_artifact_id"] == "newer-incumbent"
    assert written == {}
    assert manifest.metadata["registry_write_skipped"] is True
    assert manifest.metadata["registry_write_skip_reason"] == gate["reason"]
    assert snapshot["status"] == "skipped"
    assert audits


def test_registry_publish_preserves_commit_on_unlisted_snapshot_exception(tmp_path: Path) -> None:
    manifest = SimpleNamespace(metadata={}, finished_at_utc="2026-08-17T01:00:00Z")
    runtime_metadata: dict[str, object] = {}
    written: dict[str, object] = {}
    persisted_manifest_metadata: list[dict[str, object]] = []

    gate, snapshot = _publish_completed_incumbent_and_serving_snapshots(
        runtime_dir=tmp_path,
        run_dir=tmp_path / "training_runs" / "challenger",
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        trader_type="trend",
        as_of_date="2026-08-14",
        artifact_id="challenger-artifact",
        registry_write_enabled=True,
        compatibility_signature={"observation_schema_version": "v11"},
        challenger_compare_summary={"status": "ready"},
        challenger_compare_score=1.0,
        promotion_decision={"promoted": True},
        evaluate_registry_write_gate_fn=lambda **_: {"allowed": True, "reason": "promotion_ready"},
        build_incumbent_registry_path_fn=lambda root: root / "registry.json",
        build_bootstrap_incumbent_registry_path_fn=lambda root: root / "bootstrap.json",
        build_incumbent_registry_lock_path_fn=lambda root: root / "registry.lock",
        build_bootstrap_incumbent_registry_lock_path_fn=lambda root: root / "bootstrap.lock",
        acquire_runtime_process_lock_with_retry_fn=lambda **_: _Lock(),
        load_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        load_bootstrap_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        write_incumbent_registry_fn=lambda _, payload: written.update(dict(payload)),
        write_bootstrap_incumbent_registry_fn=lambda *_: None,
        build_incumbent_registry_entry_payload_fn=lambda **kwargs: dict(kwargs),
        emit_registry_write_gate_audit_fn=lambda **_: None,
        sync_rl_serving_model_snapshots_for_trader_fn=lambda **_: (_ for _ in ()).throw(
            AssertionError("forced_unlisted_snapshot_failure")
        ),
        build_serving_model_snapshots_metadata_fn=lambda **kwargs: dict(kwargs),
        apply_serving_model_snapshots_metadata_fn=lambda **_: None,
        write_manifest_fn=lambda **_: persisted_manifest_metadata.append(dict(manifest.metadata)),
        utc_now_iso_fn=lambda: "2026-08-17T01:00:00Z",
        diagnostic_exceptions=(OSError,),
    )

    assert gate["allowed"] is True
    assert written["incumbents"]["trend"]["artifact_id"] == "challenger-artifact"
    assert manifest.metadata["registry_write_applied"] is True
    assert runtime_metadata["registry_write_applied"] is True
    assert persisted_manifest_metadata[0]["registry_write_applied"] is True
    assert snapshot["status"] == "error"
    assert snapshot["exception_type"] == "AssertionError"
    assert snapshot["reason"] == "forced_unlisted_snapshot_failure"


@pytest.mark.parametrize(
    ("manifest_failures", "expected_snapshot_calls"),
    [(1, ["trend"]), (2, [])],
)
def test_registry_publish_retries_manifest_before_recovery_snapshot(
    tmp_path: Path,
    manifest_failures: int,
    expected_snapshot_calls: list[str],
) -> None:
    manifest = SimpleNamespace(metadata={}, finished_at_utc="2026-08-17T01:00:00Z")
    runtime_metadata: dict[str, object] = {}
    manifest_write_attempts: list[int] = []
    snapshot_calls: list[str] = []

    def _write_manifest(**_kwargs: object) -> None:
        manifest_write_attempts.append(len(manifest_write_attempts) + 1)
        if len(manifest_write_attempts) <= manifest_failures:
            raise OSError("forced_transient_manifest_failure")

    gate, snapshot = _publish_completed_incumbent_and_serving_snapshots(
        runtime_dir=tmp_path,
        run_dir=tmp_path / "training_runs" / "challenger",
        manifest=manifest,
        runtime_metadata=runtime_metadata,
        trader_type="trend",
        as_of_date="2026-08-14",
        artifact_id="challenger-artifact",
        registry_write_enabled=True,
        compatibility_signature={"observation_schema_version": "v11"},
        challenger_compare_summary={"status": "ready"},
        challenger_compare_score=1.0,
        promotion_decision={"promoted": True},
        evaluate_registry_write_gate_fn=lambda **_: {"allowed": True, "reason": "promotion_ready"},
        build_incumbent_registry_path_fn=lambda root: root / "registry.json",
        build_bootstrap_incumbent_registry_path_fn=lambda root: root / "bootstrap.json",
        build_incumbent_registry_lock_path_fn=lambda root: root / "registry.lock",
        build_bootstrap_incumbent_registry_lock_path_fn=lambda root: root / "bootstrap.lock",
        acquire_runtime_process_lock_with_retry_fn=lambda **_: _Lock(),
        load_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        load_bootstrap_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
        write_incumbent_registry_fn=lambda *_: None,
        write_bootstrap_incumbent_registry_fn=lambda *_: None,
        build_incumbent_registry_entry_payload_fn=lambda **kwargs: dict(kwargs),
        emit_registry_write_gate_audit_fn=lambda **_: None,
        sync_rl_serving_model_snapshots_for_trader_fn=lambda **kwargs: (
            snapshot_calls.append(str(kwargs.get("trader_type") or "")) or {"status": "ready"}
        ),
        build_serving_model_snapshots_metadata_fn=lambda **kwargs: dict(kwargs),
        apply_serving_model_snapshots_metadata_fn=lambda **_: None,
        write_manifest_fn=_write_manifest,
        utc_now_iso_fn=lambda: "2026-08-17T01:00:00Z",
        diagnostic_exceptions=(OSError,),
    )

    assert gate["allowed"] is True
    assert manifest_write_attempts == [1, 2]
    assert snapshot_calls == expected_snapshot_calls
    if expected_snapshot_calls:
        assert snapshot == {"status": "ready"}
    else:
        assert snapshot["status"] == "error"
        assert snapshot["reason"] == "registry_commit_manifest_write_failed"
        assert manifest.metadata["registry_commit_manifest_retry"]["status"] == "error"
    assert manifest.metadata["registry_commit_manifest_write"]["status"] == "error"


def test_registry_publish_recovers_commit_identity_when_atomic_writer_is_interrupted(tmp_path: Path) -> None:
    manifest = SimpleNamespace(metadata={}, finished_at_utc="2026-08-17T01:00:00Z")
    runtime_metadata: dict[str, object] = {}
    written: dict[str, object] = {}

    def _write_then_interrupt(_: Path, payload: object) -> None:
        assert isinstance(payload, dict)
        written.update(payload)
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        _publish_completed_incumbent_and_serving_snapshots(
            runtime_dir=tmp_path,
            run_dir=tmp_path / "training_runs" / "challenger",
            manifest=manifest,
            runtime_metadata=runtime_metadata,
            trader_type="trend",
            as_of_date="2026-08-14",
            artifact_id="challenger-artifact",
            registry_write_enabled=True,
            compatibility_signature={"observation_schema_version": "v11"},
            challenger_compare_summary={"status": "ready"},
            challenger_compare_score=1.0,
            promotion_decision={"promoted": True},
            evaluate_registry_write_gate_fn=lambda **_: {"allowed": True, "reason": "promotion_ready"},
            build_incumbent_registry_path_fn=lambda root: root / "registry.json",
            build_bootstrap_incumbent_registry_path_fn=lambda root: root / "bootstrap.json",
            build_incumbent_registry_lock_path_fn=lambda root: root / "registry.lock",
            build_bootstrap_incumbent_registry_lock_path_fn=lambda root: root / "bootstrap.lock",
            acquire_runtime_process_lock_with_retry_fn=lambda **_: _Lock(),
            load_incumbent_registry_fn=lambda _: dict(written) or {"schema_version": 1, "incumbents": {}},
            load_bootstrap_incumbent_registry_fn=lambda _: {"schema_version": 1, "incumbents": {}},
            write_incumbent_registry_fn=_write_then_interrupt,
            write_bootstrap_incumbent_registry_fn=lambda *_: None,
            build_incumbent_registry_entry_payload_fn=lambda **kwargs: dict(kwargs),
            emit_registry_write_gate_audit_fn=lambda **_: None,
            sync_rl_serving_model_snapshots_for_trader_fn=lambda **_: {},
            build_serving_model_snapshots_metadata_fn=lambda **kwargs: dict(kwargs),
            apply_serving_model_snapshots_metadata_fn=lambda **_: None,
            write_manifest_fn=lambda **_: None,
            utc_now_iso_fn=lambda: "2026-08-17T01:00:00Z",
            diagnostic_exceptions=(OSError,),
        )

    assert written["incumbents"]["trend"]["artifact_id"] == "challenger-artifact"
    assert manifest.metadata["registry_write_applied"] is True
    assert runtime_metadata["registry_write_applied"] is True

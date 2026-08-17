"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_registry.py
文件名：test_rl_training_runtime_registry.py
文件职责：验证 RL 冠军 registry 发布时的元数据语义一致性。
"""

from pathlib import Path
from types import SimpleNamespace

from zservices.training.rl_training_runtime_registry import (
    _publish_completed_incumbent_and_serving_snapshots,
)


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

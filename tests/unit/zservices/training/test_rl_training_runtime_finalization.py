"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_finalization.py
文件名：test_rl_training_runtime_finalization.py
文件职责：验证 RL manifest 收尾写入的基础落盘语义。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from zservices.training import rl_training_runtime_finalization
from zservices.training.rl_training_runtime_finalize_helpers import (
    _finalize_completed_training_run,
    preserve_completed_registry_commit_on_interrupt,
)


def test_internal_runtime_helpers_preserve_seed_and_selection_artifact_contract() -> None:
    from zservices.training import rl_training_runtime as runtime

    seed_contract = runtime._build_training_seed_contract(
        canonical_seed=7,
        algorithm_seed=11,
        selection_reuse_required=True,
    )
    assert seed_contract["canonical_run_seed"] == 7
    assert seed_contract["algorithm_seed"] == 11
    assert seed_contract["algorithm_seed_decoupled"] is True
    assert seed_contract["selection_reuse_required"] is True
    assert seed_contract["promotion_eligible"] is False

    research_seed_contract = runtime._build_training_seed_contract(
        canonical_seed=7,
        algorithm_seed=7,
        research_only=True,
    )
    assert research_seed_contract["algorithm_seed_decoupled"] is False
    assert research_seed_contract["promotion_eligible"] is False

    formal_seed_contract = runtime._build_training_seed_contract(
        canonical_seed=7,
        algorithm_seed=7,
    )
    assert formal_seed_contract["promotion_eligible"] is True

    artifact = runtime._build_selection_artifact_payload(
        run_id="rl_test_1",
        trader_type="stable",
        as_of_date="2026-09-04",
        seed=7,
        selection_mode="reused_artifact",
        selection_reuse_run_id="rl_source_1",
        selection_reuse_effective_path=Path("runtime_data/source/selection_symbols.json"),
        candidate_snapshot_facts={
            "candidate_snapshot_requested_traders": ["stable"],
            "candidate_snapshot_trader_counts": {"stable": 2},
            "candidate_snapshot_is_partial": False,
        },
        selector_replay_identity={},
        fine_selection_policy={"preserve_candidate_order": True},
        training_symbol_holdout_scope="stage1_only",
        training_symbol_holdout={"excluded_from_fine_count": 0},
        broad_symbols=["000001.SZ"],
        broad_train_symbols=["000001.SZ"],
        holdout_symbols=[],
        fine_symbols=["000001.SZ"],
    )
    assert artifact["schema_version"] == 1
    assert artifact["selection_reuse_run_id"] == "rl_source_1"
    assert artifact["candidate_snapshot_requested_traders"] == ["stable"]
    assert artifact["fine_symbols"] == ["000001.SZ"]


def test_runtime_finish_timing_uses_current_global_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime as runtime

    manifest = SimpleNamespace(finished_at_utc="2026-08-17T01:00:00Z")
    started_at = datetime(2026, 8, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(runtime, "_finalization_elapsed_seconds_since", lambda _: 41)
    assert runtime._resolve_training_finish_timing(
        manifest=manifest, started_at_dt=started_at
    ) == (manifest.finished_at_utc, 41)

    def resolve_timing(**kwargs: object) -> tuple[str | None, int | None]:
        assert kwargs["manifest"] is manifest
        assert kwargs["started_at_dt"] is started_at
        assert kwargs["elapsed_seconds_since_fn"] is runtime._finalization_elapsed_seconds_since
        return "patched", 73

    monkeypatch.setattr(runtime, "_finalization_resolve_training_finish_timing", resolve_timing)
    assert runtime._resolve_training_finish_timing(
        manifest=manifest, started_at_dt=started_at
    ) == ("patched", 73)


def test_write_training_run_manifest_replaces_payload(tmp_path: Path) -> None:
    manifest_path = tmp_path / "run" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    manifest_path.write_text('{"status":"completed","version":1}\n', encoding="utf-8")

    rl_training_runtime_finalization._write_training_run_manifest(
        manifest=SimpleNamespace(status="completed", version=2),
        manifest_path=manifest_path,
    )

    assert json.loads(manifest_path.read_text(encoding="utf-8")) == {
        "status": "completed",
        "version": 2,
    }


def test_write_training_run_manifest_keeps_previous_payload_when_replace_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest_path = tmp_path / "run" / "manifest.json"
    manifest_path.parent.mkdir(parents=True)
    original = '{"status":"completed","version":1}\n'
    manifest_path.write_text(original, encoding="utf-8")

    def _raise_replace_error(_self: Path, _target: Path) -> Path:
        raise OSError("forced_atomic_replace_failure")

    monkeypatch.setattr(Path, "replace", _raise_replace_error)

    with pytest.raises(OSError, match="forced_atomic_replace_failure"):
        rl_training_runtime_finalization._write_training_run_manifest(
            manifest=SimpleNamespace(status="completed", version=2),
            manifest_path=manifest_path,
        )

    assert manifest_path.read_text(encoding="utf-8") == original


def test_post_commit_observability_failures_do_not_fail_completed_run(tmp_path: Path) -> None:
    manifest_path = tmp_path / "run" / "manifest.json"
    history_path = tmp_path / "history.json"
    manifest = SimpleNamespace(
        status="completed",
        finished_at_utc="2026-08-17T01:00:00Z",
        metadata={},
    )

    def _raise_runtime_error(**_kwargs: object) -> object:
        raise RuntimeError("forced_post_commit_diagnostic_failure")

    result = _finalize_completed_training_run(
        manifest=manifest,
        runtime_metadata={},
        started_at_dt=datetime(2026, 8, 17, tzinfo=timezone.utc),
        started_at_utc="2026-08-17T00:00:00Z",
        run_id="completed-run",
        trader_type="trend",
        window_days=25,
        as_of_date="2026-08-14",
        run_dir=tmp_path / "run",
        manifest_path=manifest_path,
        history_path=history_path,
        artifact_id="artifact-final",
        eval_metrics={"net_return": 0.01},
        evidence_gate={"passed": True},
        promotion_decision={"promote": True},
        bootstrap_incumbent_decision={},
        selection_fact=None,
        receipt_id="receipt-id",
        progress_path=tmp_path / "progress.json",
        write_progress=_raise_runtime_error,
        stage1_steps=100,
        stage2_steps=200,
        eval_episodes=1,
        quality_passed=True,
        write_manifest_fn=_raise_runtime_error,
        build_completed_history_entry_from_context_fn=_raise_runtime_error,
        append_history_fn=_raise_runtime_error,
        resolve_training_finish_timing_fn=_raise_runtime_error,
        best_effort_write_run_receipt_fn=_raise_runtime_error,
        build_run_receipt_finish_payload_fn=_raise_runtime_error,
        build_training_progress_finish_payload_fn=_raise_runtime_error,
        build_completed_training_result_payload_fn=_raise_runtime_error,
        build_completed_training_history_entry_fn=_raise_runtime_error,
        registry_write_applied=True,
        diagnostic_exceptions=(RuntimeError,),
    )

    assert result["success"] is True
    assert result["run_id"] == "completed-run"
    assert result["registry_write_applied"] is True
    observability = result["post_commit_observability"]
    assert result["registry_write_applied"] is True
    assert isinstance(observability, dict)
    assert observability["status"] == "degraded"
    assert observability["run_completion_preserved"] is True
    assert observability["registry_write_applied"] is True
    assert {item["stage"] for item in observability["failures"]} == {
        "manifest_write",
        "history_payload",
        "finish_timing",
        "receipt_payload",
        "progress_payload",
        "result_payload",
        "manifest_diagnostic_write",
    }
    assert manifest.metadata["post_commit_observability"] is observability
    assert manifest.status == "completed"


def test_snapshot_and_manifest_failures_remain_visible_after_registry_commit(tmp_path: Path) -> None:
    manifest = SimpleNamespace(
        status="completed",
        finished_at_utc="2026-08-17T01:00:00Z",
        metadata={},
    )

    def _raise_assertion_error(**_kwargs: object) -> object:
        raise AssertionError("forced_manifest_failure")

    result = _finalize_completed_training_run(
        manifest=manifest,
        runtime_metadata={},
        started_at_dt=datetime(2026, 8, 17, tzinfo=timezone.utc),
        started_at_utc="2026-08-17T00:00:00Z",
        run_id="committed-run",
        trader_type="trend",
        window_days=25,
        as_of_date="2026-08-14",
        run_dir=tmp_path / "run",
        manifest_path=tmp_path / "run" / "manifest.json",
        history_path=tmp_path / "history.json",
        artifact_id="artifact-final",
        eval_metrics={"net_return": 0.01},
        evidence_gate={"passed": True},
        promotion_decision={"promote": True},
        bootstrap_incumbent_decision={},
        selection_fact=None,
        receipt_id="receipt-id",
        progress_path=None,
        write_progress=lambda *_args, **_kwargs: None,
        stage1_steps=100,
        stage2_steps=200,
        eval_episodes=1,
        quality_passed=True,
        write_manifest_fn=_raise_assertion_error,
        build_completed_history_entry_from_context_fn=lambda **_: {},
        append_history_fn=lambda **_: None,
        resolve_training_finish_timing_fn=lambda **_: ("2026-08-17T01:00:00Z", 3600),
        best_effort_write_run_receipt_fn=lambda **_: None,
        build_run_receipt_finish_payload_fn=lambda **_: {},
        build_training_progress_finish_payload_fn=lambda **_: {},
        build_completed_training_result_payload_fn=lambda **_: {"success": True},
        build_completed_training_history_entry_fn=lambda **_: {},
        registry_write_applied=True,
        initial_post_commit_failures=[
            {
                "stage": "serving_snapshot_sync",
                "exception_type": "AssertionError",
                "error": "forced_snapshot_failure",
            }
        ],
        diagnostic_exceptions=(AssertionError,),
    )

    observability = result["post_commit_observability"]
    assert observability["run_completion_preserved"] is True
    assert observability["registry_write_applied"] is True
    assert {item["stage"] for item in observability["failures"]} == {
        "serving_snapshot_sync",
        "manifest_write",
        "manifest_diagnostic_write",
    }
    assert manifest.status == "completed"


def test_uncommitted_result_payload_failure_does_not_fallback_to_success(tmp_path: Path) -> None:
    manifest = SimpleNamespace(
        status="completed",
        finished_at_utc="2026-08-17T01:00:00Z",
        metadata={},
    )

    with pytest.raises(RuntimeError, match="forced_result_payload_failure"):
        _finalize_completed_training_run(
            manifest=manifest,
            runtime_metadata={},
            started_at_dt=datetime(2026, 8, 17, tzinfo=timezone.utc),
            started_at_utc="2026-08-17T00:00:00Z",
            run_id="uncommitted-run",
            trader_type="trend",
            window_days=25,
            as_of_date="2026-08-14",
            run_dir=tmp_path / "run",
            manifest_path=tmp_path / "run" / "manifest.json",
            history_path=tmp_path / "history.json",
            artifact_id="artifact-final",
            eval_metrics={"net_return": 0.01},
            evidence_gate={"passed": True},
            promotion_decision={"promote": True},
            bootstrap_incumbent_decision={},
            selection_fact=None,
            receipt_id="receipt-id",
            progress_path=None,
            write_progress=lambda *_args, **_kwargs: None,
            stage1_steps=100,
            stage2_steps=200,
            eval_episodes=1,
            quality_passed=True,
            write_manifest_fn=lambda **_: None,
            build_completed_history_entry_from_context_fn=lambda **_: {},
            append_history_fn=lambda **_: None,
            resolve_training_finish_timing_fn=lambda **_: ("2026-08-17T01:00:00Z", 3600),
            best_effort_write_run_receipt_fn=lambda **_: None,
            build_run_receipt_finish_payload_fn=lambda **_: {},
            build_training_progress_finish_payload_fn=lambda **_: {},
            build_completed_training_result_payload_fn=lambda **_: (_ for _ in ()).throw(
                RuntimeError("forced_result_payload_failure")
            ),
            build_completed_training_history_entry_fn=lambda **_: {},
            registry_write_applied=False,
            diagnostic_exceptions=(RuntimeError,),
        )


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), SystemExit(2)])
def test_committed_interrupt_preserves_completed_manifest_and_is_not_swallowed(
    tmp_path: Path,
    exc: BaseException,
) -> None:
    writes: list[str] = []
    manifest = SimpleNamespace(
        status="completed",
        finished_at_utc="2026-08-17T01:00:00Z",
        metadata={"registry_write_applied": True},
    )

    preserved = preserve_completed_registry_commit_on_interrupt(
        manifest=manifest,
        manifest_path=tmp_path / "manifest.json",
        exc=exc,
        write_manifest_fn=lambda **_: writes.append("written"),
    )

    assert preserved is True
    assert manifest.status == "completed"
    assert writes == ["written"]
    observability = manifest.metadata["post_commit_observability"]
    assert observability["registry_write_applied"] is True
    assert observability["failures"][0]["exception_type"] == type(exc).__name__

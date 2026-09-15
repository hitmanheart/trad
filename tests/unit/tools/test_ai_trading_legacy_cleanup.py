"""
文件路径：tests/unit/tools/test_ai_trading_legacy_cleanup.py
文件名：test_ai_trading_legacy_cleanup.py
文件职责：验证 AI legacy 清理的固定范围、闭环门禁、回滚和幂等语义。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tools import run_ai_trading_legacy_cleanup as cleanup


def _workspace(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "project"
    research = root / "ai_trading" / "runtime"
    for relative in cleanup.TARGETS:
        target = research / relative
        target.mkdir(parents=True)
        (target / "evidence.json").write_text('{"legacy": true}\n', encoding="utf-8")
    account = research / "accounts" / "A"
    account.mkdir(parents=True)
    for name in ("account_epoch.json", "account_snapshot_last.json"):
        (account / name).write_text("{}\n", encoding="utf-8")
    (account / "account_events.jsonl").write_text("", encoding="utf-8")
    (research / "locks").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root, research


def _allow_closure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        cleanup,
        "_find_completed_unified_closure",
        lambda **_kwargs: ({"request_id": "atd_fixture", "execution_date": "2026-09-15"}, []),
    )
    monkeypatch.setattr(cleanup, "_canonical_readback", lambda *_args: (True, []))


def test_incomplete_closure_writes_waiting_without_deleting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    monkeypatch.setattr(
        cleanup,
        "_find_completed_unified_closure",
        lambda **_kwargs: (None, ["v21_or_later_validated_selection_missing"]),
    )

    result = cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert result["status"] == "waiting"
    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)
    receipt = json.loads(
        (research / "automation" / "legacy_cleanup_last.json").read_text(encoding="utf-8")
    )
    assert receipt["write_performed"] is False


def test_dry_run_never_writes_or_deletes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    _allow_closure(monkeypatch)

    result = cleanup.run_cleanup(project_root=root, research_root=research, dry_run=True)

    assert result["status"] == "ready"
    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)
    assert not (research / "automation" / "legacy_cleanup_last.json").exists()


def test_success_deletes_only_allowlist_and_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    protected = research / "plans" / "A" / "validated" / "keep.json"
    protected.parent.mkdir(parents=True)
    protected.write_text("{}\n", encoding="utf-8")
    _allow_closure(monkeypatch)

    first = cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)
    second = cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert first["status"] == "deleted"
    assert second["status"] == "completed"
    assert all(not (research / relative).exists() for relative in cleanup.TARGETS)
    assert protected.is_file()
    assert (research / "automation" / "legacy_cleanup_completed.json").is_file()


def test_completed_receipt_cleans_empty_interrupted_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    _allow_closure(monkeypatch)
    cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)
    staging = research / "_tmp" / "legacy_cleanup_staging_v1"
    staging.mkdir(parents=True)
    (staging / "manifest.json").write_text(
        json.dumps(
            {
                "status": "ready_to_delete",
                "targets": list(cleanup.TARGETS),
            }
        ),
        encoding="utf-8",
    )

    result = cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert result["status"] == "completed"
    assert not staging.exists()


def test_readback_failure_restores_every_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    monkeypatch.setattr(
        cleanup,
        "_find_completed_unified_closure",
        lambda **_kwargs: ({"request_id": "atd_fixture"}, []),
    )
    monkeypatch.setattr(cleanup, "_canonical_readback", lambda *_args: (False, ["ui_failed"]))

    with pytest.raises(RuntimeError, match="canonical_readback_failed"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)
    assert not (research / "_tmp" / "legacy_cleanup_staging_v1").exists()


def test_git_tracked_target_refuses_before_any_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    tracked = research / cleanup.TARGETS[0] / "evidence.json"
    subprocess.run(["git", "add", "-f", str(tracked)], cwd=root, check=True)
    _allow_closure(monkeypatch)

    with pytest.raises(RuntimeError, match="legacy_preflight_failed"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)


def test_unexpected_tracked_reference_refuses_before_any_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    consumer = root / "consumer.py"
    consumer.write_text(f'PATH = "{cleanup.TARGETS[1]}"\n', encoding="utf-8")
    subprocess.run(["git", "add", "consumer.py"], cwd=root, check=True)
    _allow_closure(monkeypatch)

    with pytest.raises(RuntimeError, match="unexpected_references"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)


def test_unexpected_untracked_reference_refuses_before_any_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    consumer = root / "zservices" / "untracked_consumer.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text(f'PATH = "{cleanup.TARGETS[1]}"\n', encoding="utf-8")
    _allow_closure(monkeypatch)

    with pytest.raises(RuntimeError, match="unexpected_references"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)


def test_unexpected_ignored_reference_refuses_before_any_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    consumer = root / "zservices" / "ignored_consumer.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text(f'PATH = "{cleanup.TARGETS[1]}"\n', encoding="utf-8")
    (root / ".git" / "info" / "exclude").write_text(
        "zservices/ignored_consumer.py\n",
        encoding="utf-8",
    )
    _allow_closure(monkeypatch)

    with pytest.raises(RuntimeError, match="unexpected_references"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert all((research / relative).is_dir() for relative in cleanup.TARGETS)


def test_missing_target_without_completed_receipt_is_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    shutil_target = research / cleanup.TARGETS[-1]
    for child in shutil_target.iterdir():
        child.unlink()
    shutil_target.rmdir()
    _allow_closure(monkeypatch)

    with pytest.raises(RuntimeError, match="legacy_target_missing_without_receipt"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)


def test_invalid_completed_receipt_never_authorizes_missing_targets(
    tmp_path: Path,
) -> None:
    root, research = _workspace(tmp_path)
    automation = research / "automation"
    automation.mkdir(parents=True)
    (automation / "legacy_cleanup_completed.json").write_text(
        json.dumps(
            {
                "schema_version": cleanup.SCHEMA_VERSION,
                "status": "deleted",
                "deleted_targets": [],
                "target_count": 0,
                "target_sha256": {},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        RuntimeError,
        match="completed_receipt_conflicts_with_existing_target",
    ):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)


def test_ready_to_delete_resume_rejects_staged_digest_drift(
    tmp_path: Path,
) -> None:
    root, research = _workspace(tmp_path)
    targets = cleanup._resolved_targets(research)
    staging = research / "_tmp" / "legacy_cleanup_staging_v1"
    staging.mkdir(parents=True)
    target_sha256 = {
        relative: cleanup._tree_digest(source)
        for relative, source in zip(cleanup.TARGETS, targets, strict=True)
    }
    for index, source in enumerate(targets):
        source.rename(staging / f"{index:02d}")
    (staging / "00" / "evidence.json").write_text(
        '{"legacy": "changed"}\n',
        encoding="utf-8",
    )
    (staging / "manifest.json").write_text(
        json.dumps(
            {
                "status": "ready_to_delete",
                "targets": list(cleanup.TARGETS),
                "target_sha256": target_sha256,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="legacy_cleanup_staged_digest_mismatch"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)


def test_ready_to_delete_resume_rechecks_new_consumer(
    tmp_path: Path,
) -> None:
    root, research = _workspace(tmp_path)
    targets = cleanup._resolved_targets(research)
    staging = research / "_tmp" / "legacy_cleanup_staging_v1"
    staging.mkdir(parents=True)
    target_sha256 = {
        relative: cleanup._tree_digest(source)
        for relative, source in zip(cleanup.TARGETS, targets, strict=True)
    }
    for index, source in enumerate(targets):
        source.rename(staging / f"{index:02d}")
    (staging / "manifest.json").write_text(
        json.dumps(
            {
                "status": "ready_to_delete",
                "targets": list(cleanup.TARGETS),
                "target_sha256": target_sha256,
            }
        ),
        encoding="utf-8",
    )
    consumer = root / "zservices" / "new_consumer.py"
    consumer.parent.mkdir(parents=True)
    consumer.write_text(f'PATH = "{cleanup.TARGETS[0]}"\n', encoding="utf-8")

    with pytest.raises(RuntimeError, match="legacy_cleanup_resume_preflight_failed"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=False)

    assert staging.is_dir()
    assert all(not source.exists() for source in targets)


def test_v20_selection_is_not_a_unified_cleanup_candidate(tmp_path: Path) -> None:
    _, research = _workspace(tmp_path)
    root = research / "execution_selections" / "A"
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "immutable": True,
        "status": "sealed",
        "selection_source": "validated",
        "track_id": "A",
        "policy_version": "ai_trading_decision_p1_20260911_v20_example",
    }
    (root / "2026-09-14.json").write_text(json.dumps(payload), encoding="utf-8")

    assert cleanup._closure_candidates(research) == []
    payload["policy_version"] = "ai_trading_decision_p1_20260914_v21_example"
    (root / "2026-09-15.json").write_text(json.dumps(payload), encoding="utf-8")
    assert len(cleanup._closure_candidates(research)) == 1


def test_closure_requires_matching_ledger_for_planned_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, research = _workspace(tmp_path)
    request_id = "atd_1234567890abcdef1234567890abcdef"
    policy_version = "ai_trading_decision_p1_20260914_v21_fixture"
    selection = {
        "plan_date": "2026-09-14",
        "execution_date": "2026-09-15",
        "request_id": request_id,
        "policy_version": policy_version,
        "account_epoch_id": "unified_epoch",
        "selected_plan_path": f"plans/A/validated/2026-09-14/{request_id}",
    }
    history = research / "history" / "2026-09-14" / request_id
    history.mkdir(parents=True)
    (history / "manifest.json").write_text(
        json.dumps(
            {
                "status": "validated",
                "request_id": request_id,
                "policy_version": policy_version,
            }
        ),
        encoding="utf-8",
    )
    (history / "response.validated.json").write_text(
        json.dumps(
            {
                "schema_version": "trading_decision_v2",
                "status": "ready",
                "portfolio_targets": [],
            }
        ),
        encoding="utf-8",
    )
    (history / "target_portfolio.json").write_text(
        json.dumps(
            {
                "status": "ready",
                "portfolio_target_merge_policy": "ai_account_portfolio_v2",
            }
        ),
        encoding="utf-8",
    )
    plan = research / "plans" / "A" / "validated" / "2026-09-14" / request_id
    plan.mkdir(parents=True)
    (plan / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "trading_plan": {
                    "orders": [{"symbol": "600000.SH", "action": "buy"}]
                }
            }
        ),
        encoding="utf-8",
    )
    snapshot = research / "accounts" / "A" / "account_snapshot_history"
    snapshot.mkdir(parents=True)
    (snapshot / "2026-09-15_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-09-15",
                "status": "ok",
                "epoch_id": "unified_epoch",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cleanup, "_ui_readback", lambda **_kwargs: (True, []))
    monkeypatch.setattr(
        cleanup,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: None,
    )

    invalid, errors, _ = cleanup._validate_closure(
        project_root=root, research_root=research, selection=selection
    )
    assert invalid is False
    assert "execution_date_ledger_not_advanced" in errors

    event = {
        "type": "fill",
        "payload": {
            "source_execution_date": "2026-09-15",
            "source_plan_path": (
                "ai_trading/runtime/plans/A/validated/2026-09-14/"
                f"{request_id}/trading_plan_final.json"
            ),
            "source_plan_sha256": cleanup._file_digest(
                plan / "trading_plan_final.json"
            ),
            "symbol": "600000.SH",
            "side": "buy",
        },
    }
    (research / "accounts" / "A" / "account_events.jsonl").write_text(
        json.dumps(event) + "\n", encoding="utf-8"
    )
    valid, errors, evidence = cleanup._validate_closure(
        project_root=root, research_root=research, selection=selection
    )
    assert valid is True
    assert errors == []
    assert evidence["matching_fill_count"] == 1

    monkeypatch.setattr(
        cleanup,
        "validate_rolling_research_account_snapshot_provenance",
        lambda **_kwargs: "account_snapshot_source_event_count_mismatch",
    )
    stale_snapshot_valid, stale_snapshot_errors, _ = cleanup._validate_closure(
        project_root=root, research_root=research, selection=selection
    )
    assert stale_snapshot_valid is False
    assert (
        "execution_date_account_snapshot_provenance_invalid:"
        "account_snapshot_source_event_count_mismatch"
    ) in stale_snapshot_errors


def test_noncanonical_research_root_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "project"
    research = root / "other-runtime"
    research.mkdir(parents=True)

    with pytest.raises(ValueError, match="research_root_must_be_canonical"):
        cleanup.run_cleanup(project_root=root, research_root=research, dry_run=True)

"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_epoch_recovery_service.py
文件名：test_ai_trading_decision_epoch_recovery_service.py
文件职责：验证A轨纪元恢复的归档、切换、回滚和无写入计划边界。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.preflight import ai_trading_decision_epoch_recovery_service as svc


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _roots(tmp_path: Path) -> tuple[Path, Path]:
    research = tmp_path / "ai_trading" / "test" / "research"
    formal = tmp_path / "formal"
    (research / "accounts" / "A").mkdir(parents=True)
    (research / "plans" / "A" / "fallback" / "2026-10-16").mkdir(parents=True)
    _write(research / "accounts" / "A" / "old.json", {"old": True})
    _write(research / "plans" / "A" / "fallback" / "2026-10-16" / "old.json", {"old": True})
    _write(
        research / "inbox" / "old-request" / "runner_receipt.json",
        {"status": "success"},
    )
    _write(
        formal / "account_snapshot_history" / "2026-10-16_account_snapshot.json",
        {
            "status": "ok",
            "as_of_date": "2026-10-16",
            "positions": {"000001.SZ": {}},
        },
    )
    _write(formal / "account_epoch.json", {"epoch_id": "formal"})
    return research, formal


def _ready_plan(formal: Path) -> dict[str, object]:
    snapshot_path = formal / "account_snapshot_history" / "2026-10-16_account_snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    return {
        "status": "ready",
        "research_only": True,
        "write_performed": False,
        "formal_snapshot_sha256": svc._sha256_file(snapshot_path),
        "seed_state_digest": svc._seed_state_digest(snapshot),
    }


def _drift_seed_digest_after_plan(formal: Path) -> dict[str, object]:
    plan = _ready_plan(formal)
    snapshot_path = formal / "account_snapshot_history" / "2026-10-16_account_snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["positions"]["000001.SZ"]["shares"] = 1
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    return plan


def _write_fake_seed(output_root: Path, seed_account_root: Path) -> None:
    source_path = seed_account_root / "account_snapshot_history" / "2026-10-16_account_snapshot.json"
    source_snapshot = json.loads(source_path.read_text(encoding="utf-8"))
    seed_digest = svc._seed_state_digest(source_snapshot)
    _write(
        output_root / "account_epoch.json",
        {
            "epoch_id": "new",
            "seed_state_digest": seed_digest,
            "initial_state_source": {"snapshot_sha256": svc._sha256_file(source_path)},
        },
    )
    _write(
        output_root / "account_snapshot_history" / "2026-10-16_account_snapshot.json",
        {
            "status": "ok",
            "as_of_date": "2026-10-16",
            "evidence": {"source": f"ssot({(output_root / 'account_events.jsonl').as_posix()})"},
        },
    )


def test_plan_is_read_only_and_reports_seed_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    research, formal = _roots(tmp_path)
    snapshot = {"status": "ok", "as_of_date": "2026-10-16", "positions": {"000001.SZ": {}}}
    monkeypatch.setattr(svc, "_validate_seed", lambda **_kwargs: (snapshot, "seed-digest"))
    before = sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*"))
    result = svc.plan_ai_trading_decision_epoch_recovery(
        project_root=tmp_path,
        research_root=research,
        formal_account_root=formal,
        seed_date="2026-10-16",
        execution_date="2026-10-19",
        recovery_id="test-recovery",
    )
    after = sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*"))
    assert result["status"] == "ready"
    assert result["write_performed"] is False
    assert result["seed_state_digest"] == "seed-digest"
    assert before == after


def test_apply_rejects_formal_seed_changed_after_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    research, formal = _roots(tmp_path)
    real_plan = svc.plan_ai_trading_decision_epoch_recovery
    seed_snapshot = json.loads(
        (formal / "account_snapshot_history" / "2026-10-16_account_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    monkeypatch.setattr(
        svc,
        "_validate_seed",
        lambda **_kwargs: (seed_snapshot, svc._seed_state_digest(seed_snapshot)),
    )

    def drift_after_plan(**kwargs: object) -> dict[str, object]:
        result = real_plan(**kwargs)
        snapshot_path = formal / "account_snapshot_history" / "2026-10-16_account_snapshot.json"
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        snapshot_path.write_text(json.dumps(snapshot, indent=4), encoding="utf-8")
        return result

    monkeypatch.setattr(svc, "plan_ai_trading_decision_epoch_recovery", drift_after_plan)
    with pytest.raises(RuntimeError, match="formal_seed_changed_after_plan"):
        svc.execute_ai_trading_decision_epoch_recovery(
            project_root=tmp_path,
            research_root=research,
            formal_account_root=formal,
            seed_date="2026-10-16",
            execution_date="2026-10-19",
            recovery_id="test-seed-drift",
        )
    assert (research / "accounts/A/old.json").is_file()
    assert not (research / "accounts/.A.epoch_recovery_test-seed-drift.staging").exists()


def test_apply_rejects_formal_seed_digest_changed_after_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    research, formal = _roots(tmp_path)
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _drift_seed_digest_after_plan(
            Path(kwargs["formal_account_root"])
        ),
    )
    with pytest.raises(RuntimeError, match="formal_seed_changed_after_plan"):
        svc.execute_ai_trading_decision_epoch_recovery(
            project_root=tmp_path,
            research_root=research,
            formal_account_root=formal,
            seed_date="2026-10-16",
            execution_date="2026-10-19",
            recovery_id="test-seed-digest-drift",
        )
    assert (research / "accounts/A/old.json").is_file()
    assert not (research / "accounts/.A.epoch_recovery_test-seed-digest-drift.staging").exists()


@pytest.mark.parametrize("identity_field", ["snapshot_sha256", "seed_state_digest"])
def test_apply_rejects_staged_seed_identity_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identity_field: str
) -> None:
    research, formal = _roots(tmp_path)
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _ready_plan(Path(kwargs["formal_account_root"])),
    )

    def fake_prepare(*, output_root: Path, **_kwargs: object) -> None:
        _write_fake_seed(output_root, Path(_kwargs["seed_account_root"]))
        epoch_path = output_root / "account_epoch.json"
        epoch = json.loads(epoch_path.read_text(encoding="utf-8"))
        if identity_field == "snapshot_sha256":
            epoch["initial_state_source"]["snapshot_sha256"] = "0" * 64
        else:
            epoch["seed_state_digest"] = "0" * 64
        epoch_path.write_text(json.dumps(epoch), encoding="utf-8")

    monkeypatch.setattr(svc, "prepare_rolling_research_account", fake_prepare)
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {"research_account_identity": {"epoch_id": "new"}},
    )
    with pytest.raises(RuntimeError, match="seed_identity_mismatch"):
        svc.execute_ai_trading_decision_epoch_recovery(
            project_root=tmp_path,
            research_root=research,
            formal_account_root=formal,
            seed_date="2026-10-16",
            execution_date="2026-10-19",
            recovery_id="test-staged-mismatch",
        )
    assert (research / "accounts/A/old.json").is_file()
    assert not (research / "accounts/.A.epoch_recovery_test-staged-mismatch.staging").exists()


def test_apply_archives_old_lane_and_installs_new_seed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    research, formal = _roots(tmp_path)
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _ready_plan(Path(kwargs["formal_account_root"])),
    )

    def fake_prepare(*, output_root: Path, **_kwargs: object) -> None:
        _write_fake_seed(output_root, Path(_kwargs["seed_account_root"]))

    monkeypatch.setattr(svc, "prepare_rolling_research_account", fake_prepare)
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {"research_account_identity": {"epoch_id": "new"}},
    )
    result = svc.execute_ai_trading_decision_epoch_recovery(
        project_root=tmp_path,
        research_root=research,
        formal_account_root=formal,
        seed_date="2026-10-16",
        execution_date="2026-10-19",
        recovery_id="test-apply",
    )
    assert result["status"] == "completed"
    assert (research / "accounts/A/account_epoch.json").is_file()
    assert (research / "epoch_recovery_archives/test-apply/original/accounts/A/old.json").is_file()
    snapshot = json.loads(
        (research / "accounts/A/account_snapshot_history/2026-10-16_account_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    assert snapshot["evidence"]["source"] == f"ssot({(research / 'accounts/A/account_events.jsonl').as_posix()})"
    assert not (research / "inbox/old-request").exists()
    assert not (research / "plans/A/fallback/2026-10-16").exists()


def test_apply_restores_old_lane_when_postcheck_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    research, formal = _roots(tmp_path)
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _ready_plan(Path(kwargs["formal_account_root"])),
    )

    def fake_prepare(*, output_root: Path, **_kwargs: object) -> None:
        _write_fake_seed(output_root, Path(_kwargs["seed_account_root"]))

    calls = 0

    def fake_config(**_kwargs: object) -> dict[str, object]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"research_account_identity": {"epoch_id": "new"}}
        raise ValueError("postcheck_failed")

    monkeypatch.setattr(svc, "prepare_rolling_research_account", fake_prepare)
    monkeypatch.setattr(svc, "build_account_config_from_rolling_snapshot", fake_config)
    with pytest.raises(RuntimeError, match="postcheck_failed"):
        svc.execute_ai_trading_decision_epoch_recovery(
            project_root=tmp_path,
            research_root=research,
            formal_account_root=formal,
            seed_date="2026-10-16",
            execution_date="2026-10-19",
            recovery_id="test-rollback",
        )
    assert json.loads((research / "accounts/A/old.json").read_text(encoding="utf-8"))["old"] is True
    assert (research / "plans/A/fallback/2026-10-16/old.json").is_file()
    assert (research / "inbox/old-request/runner_receipt.json").is_file()
    assert not (research / "accounts/.A.epoch_recovery_test-rollback.staging").exists()


def test_repeated_apply_does_not_overwrite_completed_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    research, formal = _roots(tmp_path)
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _ready_plan(Path(kwargs["formal_account_root"])),
    )

    def fake_prepare(*, output_root: Path, **_kwargs: object) -> None:
        _write_fake_seed(output_root, Path(_kwargs["seed_account_root"]))

    monkeypatch.setattr(svc, "prepare_rolling_research_account", fake_prepare)
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {"research_account_identity": {"epoch_id": "new"}},
    )
    kwargs = {
        "project_root": tmp_path,
        "research_root": research,
        "formal_account_root": formal,
        "seed_date": "2026-10-16",
        "execution_date": "2026-10-19",
        "recovery_id": "test-repeat",
    }
    first = svc.execute_ai_trading_decision_epoch_recovery(**kwargs)
    manifest_path = research / "epoch_recovery_archives/test-repeat/epoch_recovery_manifest.json"
    before = manifest_path.read_text(encoding="utf-8")
    assert first["status"] == "completed"
    with pytest.raises(RuntimeError, match="FileExistsError"):
        svc.execute_ai_trading_decision_epoch_recovery(**kwargs)
    assert manifest_path.read_text(encoding="utf-8") == before


def test_preexisting_staging_is_not_removed_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    research, formal = _roots(tmp_path)
    staging = research / "accounts/.A.epoch_recovery_test-staging.staging"
    _write(staging / "marker.json", {"owned_by": "caller"})
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _ready_plan(Path(kwargs["formal_account_root"])),
    )
    with pytest.raises(RuntimeError, match="ai_epoch_recovery_staging_exists"):
        svc.execute_ai_trading_decision_epoch_recovery(
            project_root=tmp_path,
            research_root=research,
            formal_account_root=formal,
            seed_date="2026-10-16",
            execution_date="2026-10-19",
            recovery_id="test-staging",
        )
    assert (staging / "marker.json").is_file()
    failure = json.loads(
        (research / "epoch_recovery_archives/test-staging/epoch_recovery_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert failure["status"] == "failed"


@pytest.mark.parametrize("failure_mode", ["partial_delete", "corrupt_archive", "prepare_failed"])
def test_failure_restores_exact_original_trees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_mode: str
) -> None:
    research, formal = _roots(tmp_path)
    _write(research / "accounts/A/retained.json", {"retained": True})
    sources = [research / "accounts/A", research / "plans/A/fallback/2026-10-16", research / "inbox/old-request"]
    before = {path: svc._tree_digest(path) for path in sources}
    monkeypatch.setattr(
        svc,
        "plan_ai_trading_decision_epoch_recovery",
        lambda **kwargs: _ready_plan(Path(kwargs["formal_account_root"])),
    )

    def fake_prepare(*, output_root: Path, **_kwargs: object) -> None:
        _write_fake_seed(output_root, Path(_kwargs["seed_account_root"]))
        if failure_mode == "prepare_failed":
            raise ValueError("prepare_failed")

    monkeypatch.setattr(svc, "prepare_rolling_research_account", fake_prepare)
    monkeypatch.setattr(svc, "build_account_config_from_rolling_snapshot", lambda **_kwargs: {})
    real_remove = svc._remove_path
    failed_once = False

    def partial_remove(path: Path, *, root: Path) -> None:
        nonlocal failed_once
        if path == research / "accounts/A" and not failed_once:
            failed_once = True
            (path / "old.json").unlink()
            raise OSError("partial_delete")
        real_remove(path, root=root)

    real_copy = svc.shutil.copytree

    def corrupt_copy(source: Path, destination: Path, **kwargs: object) -> Path:
        result = real_copy(source, destination, **kwargs)
        if destination.name == "A":
            (destination / "old.json").write_text("corrupt", encoding="utf-8")
        return result

    if failure_mode == "partial_delete":
        monkeypatch.setattr(svc, "_remove_path", partial_remove)
    elif failure_mode == "corrupt_archive":
        monkeypatch.setattr(svc.shutil, "copytree", corrupt_copy)
    with pytest.raises(RuntimeError):
        svc.execute_ai_trading_decision_epoch_recovery(
            project_root=tmp_path,
            research_root=research,
            formal_account_root=formal,
            seed_date="2026-10-16",
            execution_date="2026-10-19",
            recovery_id="test-failure",
        )
    assert {path: svc._tree_digest(path) for path in sources} == before
    assert not (research / "accounts/.A.epoch_recovery_test-failure.staging").exists()
    failure = json.loads(
        (research / "epoch_recovery_archives/test-failure/epoch_recovery_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert failure["rollback_status"] == "ok"
    if failure_mode == "corrupt_archive":
        assert "archive_digest_mismatch" in failure["error"]

"""
文件路径：tests/unit/test_cleanup_rl_training_artifacts.py
文件名：test_cleanup_rl_training_artifacts.py
文件职责：验证 RL 训练产物清理脚本不会把当前 incumbent registry 引用的 run 标成删除候选，
且不会把 registry 内的历史 promotion_decision 说明串误当成当前锚点。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from tools import cleanup_rl_training_artifacts as tool


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_cleanup_dry_run_keeps_only_current_incumbent_registry_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runs_dir = runtime_dir / "training_runs"
    incumbent_run = runs_dir / "rl_stable_current_incumbent"
    stale_run = runs_dir / "rl_stable_stale_unreferenced"
    previous_incumbent_run = runs_dir / "rl_stable_20260426_072704_288"
    history_run = runs_dir / "rl_trend_20260419_034146_1044"

    for run_dir in (incumbent_run, previous_incumbent_run, history_run, stale_run):
        run_dir.mkdir(parents=True)
        (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
        os.utime(run_dir, (1000, 1000))

    _write_json(
        runtime_dir / "trader_rl_incumbent_registry.json",
        {
            "schema_version": 1,
            "incumbents": {
                "stable": {
                    "artifact_id": "trader_rl_stable_current",
                    "manifest_path": "/app/runtime_data/training_runs/rl_stable_current_incumbent/manifest.json",
                    "promotion_decision": {
                        "incumbent_artifact_id": "trader_rl_stable_2026-04-26_rl_stable_20260426_072704_288"
                    },
                }
            },
        },
    )
    _write_json(
        runtime_dir / "training_history.json",
        {
            "items": [
                {
                    "run_id": "rl_trend_20260419_034146_1044",
                    "manifest_path": "/app/runtime_data/training_runs/rl_trend_20260419_034146_1044/manifest.json",
                }
            ]
        },
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "1",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))

    assert "rl_stable_current_incumbent" in receipt["keep"]["run_ids_from_incumbent_registry"]
    assert "rl_stable_20260426_072704_288" not in receipt["keep"]["run_ids_from_incumbent_registry"]
    assert "rl_trend_20260419_034146_1044" in receipt["keep"]["run_ids_from_training_history"]
    assert str(incumbent_run.as_posix()) in receipt["keep"]["run_dirs"]
    assert str(previous_incumbent_run.as_posix()) in receipt["delete"]["run_dirs"]
    assert str(history_run.as_posix()) in receipt["keep"]["run_dirs"]
    assert str(incumbent_run.as_posix()) not in receipt["delete"]["run_dirs"]
    assert str(history_run.as_posix()) not in receipt["delete"]["run_dirs"]
    assert str(stale_run.as_posix()) in receipt["delete"]["run_dirs"]


def test_cleanup_current_baseline_reset_ignores_history_docs_and_manual_compat_refs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    runs_dir = runtime_dir / "training_runs"
    incumbent_run = runs_dir / "rl_stable_current_incumbent"
    history_run = runs_dir / "rl_trend_history_anchor"
    docs_run = runs_dir / "rl_explorer_docs_anchor"
    manual_run = runs_dir / "rl_opportunistic_manual_anchor"
    stale_run = runs_dir / "rl_stable_stale_unreferenced"

    for run_dir in (incumbent_run, history_run, docs_run, manual_run, stale_run):
        run_dir.mkdir(parents=True)
        (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
        os.utime(run_dir, (1000, 1000))

    _write_json(
        runtime_dir / "trader_rl_incumbent_registry.json",
        {
            "schema_version": 1,
            "incumbents": {
                "stable": {
                    "artifact_id": "trader_rl_stable_current",
                    "manifest_path": "/app/runtime_data/training_runs/rl_stable_current_incumbent/manifest.json",
                }
            },
        },
    )
    _write_json(
        runtime_dir / "training_history.json",
        {
            "items": [
                {
                    "run_id": "rl_trend_history_anchor",
                    "manifest_path": "/app/runtime_data/training_runs/rl_trend_history_anchor/manifest.json",
                }
            ]
        },
    )
    _write_json(
        runtime_dir / "tmp" / "rl_high_budget_training_last.json",
        {
            "inner_batch_result_path": "runtime_data/tmp/rl_training_batch/manual_anchor.json",
            "manifest_path": "/app/runtime_data/training_runs/rl_opportunistic_manual_anchor/manifest.json",
        },
    )
    _write_json(
        runtime_dir / "tmp" / "rl_training_batch" / "manual_anchor.json",
        {
            "mode": "formal",
            "results_by_trader_type": {
                "opportunistic": {
                    "result": {"run_id": "rl_opportunistic_manual_anchor"}
                }
            },
        },
    )
    docs = tmp_path / "docs" / "howto" / "rl_tmp_refs.md"
    docs.parent.mkdir(parents=True, exist_ok=True)
    docs.write_text(
        "\n".join(
            [
                "`runtime_data/tmp/rl_training_batch/docs_anchor.json`",
                "/app/runtime_data/training_runs/rl_explorer_docs_anchor/manifest.json",
            ]
        ),
        encoding="utf-8",
    )
    _write_json(
        runtime_dir / "tmp" / "rl_training_batch" / "docs_anchor.json",
        {
            "mode": "formal",
            "results_by_trader_type": {
                "explorer": {
                    "result": {"run_id": "rl_explorer_docs_anchor"}
                }
            },
        },
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "0",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
            "--retention-profile",
            "current_baseline_reset",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))

    assert receipt["rules"]["retention_profile"] == "current_baseline_reset"
    assert receipt["rules"]["keep_training_history_refs"] is False
    assert receipt["rules"]["keep_manual_compat_tmp_refs"] is False
    assert receipt["rules"]["keep_docs_pinned_tmp_refs"] is False

    assert receipt["keep"]["run_ids_from_incumbent_registry"] == ["rl_stable_current_incumbent"]
    assert "rl_trend_history_anchor" in receipt["keep"]["run_ids_from_training_history"]

    assert str(incumbent_run.as_posix()) in receipt["keep"]["run_dirs"]
    assert str(history_run.as_posix()) in receipt["delete"]["run_dirs"]
    assert str(docs_run.as_posix()) in receipt["delete"]["run_dirs"]
    assert str(manual_run.as_posix()) in receipt["delete"]["run_dirs"]
    assert str(stale_run.as_posix()) in receipt["delete"]["run_dirs"]

    assert receipt["keep"]["batch_files_from_docs"] == []
    assert receipt["keep"]["batch_files_from_manual_compat"] == []


def test_cleanup_apply_only_run_dirs_leaves_tmp_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    stale_run = runtime_dir / "training_runs" / "rl_stable_stale_unreferenced"
    stale_run.mkdir(parents=True)
    (stale_run / "manifest.json").write_text("{}", encoding="utf-8")
    os.utime(stale_run, (1000, 1000))

    stale_batch = runtime_dir / "tmp" / "rl_training_batch" / "old_batch.json"
    _write_json(stale_batch, {"mode": "formal", "results_by_trader_type": {}})
    os.utime(stale_batch, (1000, 1000))

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "0",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
            "--only-run-dirs",
            "--apply",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))

    assert not stale_run.exists()
    assert stale_batch.exists()
    assert receipt["only_run_dirs"] is True
    assert receipt["applied_delete"]["run_dirs"] == [str(stale_run.as_posix())]
    assert receipt["applied_delete"]["tmp_files"] == []


def test_cleanup_dry_run_keeps_tmp_files_referenced_by_active_high_budget_and_docs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    batch_dir = runtime_dir / "tmp" / "rl_training_batch"
    homo_dir = runtime_dir / "tmp" / "rl_training_homogeneity"
    handoff_dir = runtime_dir / "tmp" / "rl_training_handoff"
    manual_report_dir = runtime_dir / "tmp" / "rl_manual_compat_training"

    active_batch = batch_dir / "active_batch.json"
    high_budget_batch = batch_dir / "high_budget_batch.json"
    manual_compat_batch = batch_dir / "manual_compat_batch.json"
    docs_batch = batch_dir / "docs_batch.json"
    stale_batch = batch_dir / "stale_batch.json"
    for path in (active_batch, high_budget_batch, manual_compat_batch, docs_batch, stale_batch):
        _write_json(path, {"mode": "formal", "results_by_trader_type": {}})
        os.utime(path, (1000, 1000))

    active_homo = homo_dir / "active_homo.json"
    high_budget_homo = homo_dir / "high_budget_homo.json"
    manual_compat_homo = homo_dir / "manual_compat_homo.json"
    docs_homo = homo_dir / "docs_homo.json"
    stale_homo = homo_dir / "stale_homo.json"
    for path in (active_homo, high_budget_homo, manual_compat_homo, docs_homo, stale_homo):
        _write_json(path, {"batch_id": path.stem})
        os.utime(path, (1000, 1000))

    _write_json(
        high_budget_batch,
        {
            "mode": "formal",
            "results_by_trader_type": {},
            "homogeneity_report_path": "runtime_data/tmp/rl_training_homogeneity/high_budget_homo.json",
        },
    )
    os.utime(high_budget_batch, (1000, 1000))

    _write_json(
        runtime_dir / "tmp" / "rl_manual_compat_training_last.json",
        {
            "inner_batch_result_path": "runtime_data/tmp/rl_training_batch/manual_compat_batch.json",
        },
    )
    _write_json(
        manual_report_dir / "manual_report.json",
        {
            "status": "success",
            "inner_batch_result_path": "runtime_data/tmp/rl_training_batch/manual_compat_batch.json",
            "homogeneity_report_path": "runtime_data/tmp/rl_training_homogeneity/manual_compat_homo.json",
        },
    )
    os.utime(manual_report_dir / "manual_report.json", (1000, 1000))

    docs_handoff = handoff_dir / "docs_handoff.md"
    stale_handoff = handoff_dir / "stale_handoff.md"
    docs_handoff.parent.mkdir(parents=True, exist_ok=True)
    for path in (docs_handoff, stale_handoff):
        path.write_text("# handoff\n", encoding="utf-8")
        os.utime(path, (1000, 1000))

    _write_json(
        runtime_dir / "tmp" / "active_training_tasks.json",
        {
            "tasks": {
                "rl_formal_training:active_batch": {
                    "status": "running",
                    "result_path": "runtime_data/tmp/rl_training_batch/active_batch.json",
                    "homogeneity_report_path": "runtime_data/tmp/rl_training_homogeneity/active_homo.json",
                }
            }
        },
    )
    _write_json(
        runtime_dir / "tmp" / "rl_high_budget_training_last.json",
        {
            "inner_batch_result_path": "runtime_data/tmp/rl_training_batch/high_budget_batch.json",
        },
    )
    docs = tmp_path / "docs" / "howto" / "rl_tmp_refs.md"
    docs.parent.mkdir(parents=True, exist_ok=True)
    docs.write_text(
        "\n".join(
            [
                "`runtime_data/tmp/rl_training_batch/docs_batch.json`",
                "`runtime_data/tmp/rl_training_homogeneity/docs_homo.json`",
                "`runtime_data/tmp/rl_training_handoff/docs_handoff.md`",
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "0",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))

    for path in (active_batch, high_budget_batch, manual_compat_batch, docs_batch):
        assert str(path.as_posix()) in receipt["keep"]["tmp_files"]
        assert str(path.as_posix()) not in receipt["delete"]["tmp_files"]
    assert str(stale_batch.as_posix()) in receipt["delete"]["tmp_files"]

    for path in (active_homo, high_budget_homo, manual_compat_homo, docs_homo):
        assert str(path.as_posix()) in receipt["keep"]["homogeneity_files"]
        assert str(path.as_posix()) not in receipt["delete"]["homogeneity_files"]
    assert str(stale_homo.as_posix()) in receipt["delete"]["homogeneity_files"]

    assert str(docs_handoff.as_posix()) in receipt["keep"]["handoff_files"]
    assert str(docs_handoff.as_posix()) not in receipt["delete"]["handoff_files"]
    assert str(stale_handoff.as_posix()) in receipt["delete"]["handoff_files"]


def test_cleanup_dry_run_reviews_progress_and_run_receipts_without_apply_deletion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    receipts_dir = runtime_dir / "tmp" / "run_receipts"

    recent_progress = progress_dir / "rl_stable_recent.json"
    stale_progress = progress_dir / "rl_stable_stale.json"
    protected_receipt = receipts_dir / "20260416T005938Z__run_rl_training_from_schedule__rl_training_batch__start__active_batch.json"
    stale_receipt = receipts_dir / "20260416T005938Z__run_rl_training_from_schedule__rl_training_batch__start__old_batch.json"

    _write_json(recent_progress, {"status": "running"})
    _write_json(stale_progress, {"status": "finished"})
    _write_json(protected_receipt, {"receipt": {"receipt_id": "active_batch"}})
    _write_json(stale_receipt, {"receipt": {"receipt_id": "old_batch"}})

    os.utime(recent_progress, None)
    for path in (stale_progress, protected_receipt, stale_receipt):
        os.utime(path, (1000, 1000))

    _write_json(
        runtime_dir / "tmp" / "active_training_tasks.json",
        {
            "tasks": {
                "rl_formal_training:active_batch": {
                    "status": "running",
                    "result_path": "runtime_data/tmp/rl_training_batch/active_batch.json",
                }
            }
        },
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "1",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
            "--apply",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))

    assert str(recent_progress.as_posix()) in receipt["review"]["progress_files"]["keep"]
    assert str(stale_progress.as_posix()) in receipt["review"]["progress_files"]["cleanup_candidates"]
    assert str(protected_receipt.as_posix()) in receipt["review"]["run_receipt_files"]["keep"]
    assert str(stale_receipt.as_posix()) in receipt["review"]["run_receipt_files"]["cleanup_candidates"]

    assert recent_progress.exists()
    assert stale_progress.exists()
    assert protected_receipt.exists()
    assert stale_receipt.exists()
    assert "progress_files" not in receipt["applied_delete"]
    assert "run_receipt_files" not in receipt["applied_delete"]


def test_cleanup_keeps_tmp_and_review_evidence_for_retained_run_ids(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    batch_dir = runtime_dir / "tmp" / "rl_training_batch"
    homo_dir = runtime_dir / "tmp" / "rl_training_homogeneity"
    handoff_dir = runtime_dir / "tmp" / "rl_training_handoff"
    progress_dir = runtime_dir / "tmp" / "rl_training_progress"
    receipts_dir = runtime_dir / "tmp" / "run_receipts"

    retained_batch = batch_dir / "retained_batch.json"
    stale_batch = batch_dir / "stale_batch.json"
    retained_homo = homo_dir / "retained_batch.json"
    stale_homo = homo_dir / "stale_batch.json"
    retained_handoff = handoff_dir / "retained_batch.md"
    stale_handoff = handoff_dir / "stale_batch.md"
    retained_progress = progress_dir / "rl_stable_20260426_072704_288.json"
    stale_progress = progress_dir / "rl_stable_20260401_000000_1.json"
    retained_receipt = (
        receipts_dir
        / "20260426T000000Z__rl_training_runtime__trader_rl_training__finish__retained_receipt.json"
    )
    stale_receipt = receipts_dir / "20260401T000000Z__rl_training_runtime__trader_rl_training__finish__stale_receipt.json"

    _write_json(
        retained_batch,
        {
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {
                    "result": {
                        "run_id": "rl_stable_20260426_072704_288",
                        "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260426_072704_288/manifest.json",
                    }
                }
            },
        },
    )
    _write_json(
        stale_batch,
        {
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {"result": {"run_id": "rl_stable_20260401_000000_1"}}
            },
        },
    )
    _write_json(retained_homo, {"batch_id": "retained_batch"})
    _write_json(stale_homo, {"batch_id": "stale_batch"})
    retained_handoff.parent.mkdir(parents=True, exist_ok=True)
    retained_handoff.write_text("# retained\n", encoding="utf-8")
    stale_handoff.write_text("# stale\n", encoding="utf-8")
    _write_json(
        retained_progress,
        {
            "status": "finished",
            "run_id": "rl_stable_20260426_072704_288",
            "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260426_072704_288/manifest.json",
        },
    )
    _write_json(stale_progress, {"status": "finished", "run_id": "rl_stable_20260401_000000_1"})
    _write_json(
        retained_receipt,
        {
            "payload": {
                "run_id": "rl_stable_20260426_072704_288",
                "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260426_072704_288/manifest.json",
            }
        },
    )
    _write_json(stale_receipt, {"payload": {"run_id": "rl_stable_20260401_000000_1"}})

    for path in (
        retained_batch,
        stale_batch,
        retained_homo,
        stale_homo,
        retained_handoff,
        stale_handoff,
        retained_progress,
        stale_progress,
        retained_receipt,
        stale_receipt,
    ):
        os.utime(path, (1000, 1000))

    _write_json(
        runtime_dir / "trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "stable": {
                    "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260426_072704_288/manifest.json"
                }
            }
        },
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "1",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))

    assert str(retained_batch.as_posix()) in receipt["keep"]["batch_files_from_retained_run_ids"]
    assert str(retained_batch.as_posix()) in receipt["keep"]["tmp_files"]
    assert str(retained_batch.as_posix()) not in receipt["delete"]["tmp_files"]
    assert str(stale_batch.as_posix()) in receipt["delete"]["tmp_files"]

    assert str(retained_homo.as_posix()) in receipt["keep"]["homogeneity_files_from_retained_run_ids"]
    assert str(retained_homo.as_posix()) in receipt["keep"]["homogeneity_files"]
    assert str(retained_homo.as_posix()) not in receipt["delete"]["homogeneity_files"]
    assert str(stale_homo.as_posix()) in receipt["delete"]["homogeneity_files"]

    assert str(retained_handoff.as_posix()) in receipt["keep"]["handoff_files_from_retained_run_ids"]
    assert str(retained_handoff.as_posix()) in receipt["keep"]["handoff_files"]
    assert str(retained_handoff.as_posix()) not in receipt["delete"]["handoff_files"]
    assert str(stale_handoff.as_posix()) in receipt["delete"]["handoff_files"]

    assert str(retained_progress.as_posix()) in receipt["review"]["progress_files"]["keep"]
    assert str(retained_progress.as_posix()) not in receipt["review"]["progress_files"]["cleanup_candidates"]
    assert str(stale_progress.as_posix()) in receipt["review"]["progress_files"]["cleanup_candidates"]

    assert str(retained_receipt.as_posix()) in receipt["review"]["run_receipt_files"]["keep"]
    assert str(retained_receipt.as_posix()) not in receipt["review"]["run_receipt_files"]["cleanup_candidates"]
    assert str(stale_receipt.as_posix()) in receipt["review"]["run_receipt_files"]["cleanup_candidates"]


def test_cleanup_reviews_only_ordinary_rl_run_receipt_candidates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    receipts_dir = runtime_dir / "tmp" / "run_receipts"

    ordinary_start = (
        receipts_dir
        / "20260401T000000Z__rl_training_runtime__trader_rl_training__start__old_start.json"
    )
    ordinary_finish = (
        receipts_dir
        / "20260401T010000Z__rl_training_runtime__trader_rl_training__finish__old_finish.json"
    )
    exception_receipt = (
        receipts_dir
        / "20260401T020000Z__rl_training_runtime__trader_rl_training__exception__old_exception.json"
    )
    reward_regression = (
        receipts_dir
        / "20260401T030000Z__run_rl_training_from_schedule__rl_reward_regression__finish__old_regression.json"
    )
    batch_start = (
        receipts_dir
        / "20260401T040000Z__run_rl_training_from_schedule__rl_training_batch__start__old_batch.json"
    )
    retained_ordinary = (
        receipts_dir
        / "20260401T050000Z__rl_training_runtime__trader_rl_training__finish__retained.json"
    )

    for path in (
        ordinary_start,
        ordinary_finish,
        exception_receipt,
        reward_regression,
        batch_start,
        retained_ordinary,
    ):
        _write_json(path, {"status": "success", "note": "runtime-only run receipt; do not treat as SSOT"})
        os.utime(path, (1000, 1000))

    _write_json(
        retained_ordinary,
        {
            "status": "success",
            "payload": {
                "run_id": "rl_stable_20260426_072704_288",
                "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260426_072704_288/manifest.json",
            },
        },
    )
    os.utime(retained_ordinary, (1000, 1000))
    _write_json(
        runtime_dir / "trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "stable": {
                    "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260426_072704_288/manifest.json"
                }
            }
        },
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cleanup_rl_training_artifacts.py",
            "--runtime-dir",
            str(runtime_dir),
            "--keep-days",
            "1",
            "--keep-last-formal",
            "0",
            "--keep-last-smoke",
            "0",
            "--review-ordinary-run-receipts",
            "--apply",
        ],
    )

    assert tool.main() == 0
    stdout = json.loads(capsys.readouterr().out)
    receipt = json.loads(Path(stdout["receipt_path"]).read_text(encoding="utf-8"))
    run_receipts = receipt["review"]["run_receipt_files"]

    assert str(ordinary_start.as_posix()) in run_receipts["ordinary_training_start_finish_cleanup_candidates"]
    assert str(ordinary_finish.as_posix()) in run_receipts["ordinary_training_start_finish_cleanup_candidates"]
    assert str(exception_receipt.as_posix()) in run_receipts["deferred_cleanup_candidates"]
    assert str(reward_regression.as_posix()) in run_receipts["deferred_cleanup_candidates"]
    assert str(batch_start.as_posix()) in run_receipts["deferred_cleanup_candidates"]
    assert str(retained_ordinary.as_posix()) in run_receipts["keep"]
    assert str(retained_ordinary.as_posix()) not in run_receipts["ordinary_training_start_finish_cleanup_candidates"]

    for path in (
        ordinary_start,
        ordinary_finish,
        exception_receipt,
        reward_regression,
        batch_start,
        retained_ordinary,
    ):
        assert path.exists()
    assert "run_receipt_files" not in receipt["applied_delete"]

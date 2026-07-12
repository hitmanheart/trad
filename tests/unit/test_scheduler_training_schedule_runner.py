"""
文件路径：tests/unit/test_scheduler_training_schedule_runner.py
文件名：test_scheduler_training_schedule_runner.py
文件职责：验证 training_schedule_runner 已收口到统一 RL 批次入口，而不是继续拆成 per-trader 任务。
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


class _Scheduler(DataUpdateSchedulerTrainingMixin):
    pass


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def test_execute_training_schedule_runner_task_runs_unified_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    result_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "batch123.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps(
            {
                "status": "finished",
                "batch_id": "batch123",
                "results_by_trader_type": {
                    "stable": {"status": "done"},
                    "trend": {"status": "done"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot",
        lambda: {"ready": True, "reason": ""},
    )

    captured: dict[str, object] = {}

    def _fake_run(
        command: Sequence[str],
        capture_output: bool,
        text: bool,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        _ = capture_output, text, check
        captured["command"] = list(command)
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=json.dumps({"status": "success", "batch_id": "batch123", "result_path": str(result_path)}),
            stderr="",
        )

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_rl_training.subprocess.run",
        _fake_run,
    )

    task = DataUpdateTask(
        task_id="runner_1",
        task_type=DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER,
        metadata={"as_of_date": "2026-03-22", "max_parallel_traders": 4},
    )

    ok = _Scheduler()._execute_training_schedule_runner_task(task, "trace-1")

    assert ok is True
    assert captured["command"] == [
        "python",
        "tools/run_rl_training_from_schedule.py",
        "--mode",
        "formal",
        "--schedule-path",
        "config/training_schedule.json",
        "--as-of-date",
        "2026-03-22",
        "--max-parallel-traders",
        "4",
    ]
    meta = _require_mapping(task.metadata["training_schedule_runner"])
    assert meta["ok"] is True
    assert meta["batch_id"] == "batch123"
    assert meta["completed_traders"] == ["stable", "trend"]


def test_execute_training_schedule_runner_task_blocks_when_sector_not_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot",
        lambda: {"ready": False, "reason": "sector_missing"},
    )
    task = DataUpdateTask(
        task_id="runner_2",
        task_type=DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER,
        metadata={"require_sector_env_calibration_ready": True},
    )

    ok = _Scheduler()._execute_training_schedule_runner_task(task, "trace-2")

    assert ok is False
    assert task.error_message == "training_schedule_runner_blocked:sector_missing"


def test_execute_training_schedule_runner_task_triggers_training_post_eval_cloud_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    result_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "batch456.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps(
            {
                "status": "finished",
                "batch_id": "batch456",
                "results_by_trader_type": {
                    "stable": {"status": "done"},
                    "trend": {"status": "done"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.load_sector_env_calibration_snapshot",
        lambda: {"ready": True, "reason": ""},
    )

    captured: dict[str, object] = {}

    def _fake_run(
        command: Sequence[str],
        capture_output: bool,
        text: bool,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        _ = capture_output, text, check
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=json.dumps({"status": "success", "batch_id": "batch456", "result_path": str(result_path)}),
            stderr="",
        )

    def _fake_cloud_review(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"status": "ok", "review_scene": "training_post_eval"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_rl_training.subprocess.run",
        _fake_run,
    )
    monkeypatch.setattr(
        "zservices.review.cloud_review_auto_service.run_cloud_review_auto_if_source_fresh",
        _fake_cloud_review,
    )

    task = DataUpdateTask(
        task_id="runner_3",
        task_type=DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER,
        metadata={"as_of_date": "2026-03-29", "max_parallel_traders": 4},
    )

    ok = _Scheduler()._execute_training_schedule_runner_task(task, "trace-3")

    assert ok is True
    assert captured["as_of_date"] == "2026-03-29"
    assert captured["review_scene"] == "training_post_eval"
    assert captured["producer_task_type"] == "training_post_eval"
    assert captured["source_signature"] == "2026-03-29|batch456|stable,trend"
    assert captured["source_meta"] == {
        "batch_id": "batch456",
        "result_path": str(result_path),
        "completed_traders": ["stable", "trend"],
        "trigger_source": "training_schedule_runner",
    }
    assert task.metadata["cloud_review_training_post_eval"] == {
        "generated": True,
        "status": "ok",
        "review_scene": "training_post_eval",
    }


def test_execute_training_schedule_runner_task_dispatches_periodic_scratch_challenger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    report_path = tmp_path / "runtime_data" / "tmp" / "rl_periodic_scratch_challenger" / "psc.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    batch_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "batch789.json"
    batch_path.parent.mkdir(parents=True, exist_ok=True)
    batch_path.write_text(
        json.dumps(
            {
                "status": "finished",
                "batch_id": "batch789",
                "results_by_trader_type": {
                    "stable": {"status": "done"},
                    "trend": {"status": "done"},
                    "opportunistic": {"status": "done"},
                    "explorer": {"status": "done"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    report_path.write_text(
        json.dumps(
            {
                "status": "finished",
                "execution": {
                    "stdout": json.dumps(
                        {"status": "success", "batch_id": "batch789", "result_path": str(batch_path)}
                    )
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    captured: dict[str, object] = {}

    def _fake_run(
        command: Sequence[str],
        capture_output: bool,
        text: bool,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        _ = capture_output, text, check
        captured["command"] = list(command)
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=json.dumps({"status": "finished", "report_path": str(report_path)}),
            stderr="",
        )

    def _fake_cloud_review(**kwargs: object) -> dict[str, object]:
        captured["cloud_review"] = dict(kwargs)
        return {"status": "ok", "review_scene": "training_post_eval"}

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_rl_training.subprocess.run",
        _fake_run,
    )
    monkeypatch.setattr(
        "zservices.review.cloud_review_auto_service.run_cloud_review_auto_if_source_fresh",
        _fake_cloud_review,
    )

    task = DataUpdateTask(
        task_id="runner_periodic_1",
        task_type=DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER,
        metadata={
            "training_release_lane": "periodic_scratch_challenger",
            "schedule_variant": "periodic_scratch_challenger",
            "schedule_date": "2026-05-12",
            "as_of_date": "2026-05-12",
            "scratch_challenger_cadence_weeks": 6,
            "scratch_challenger_cycle_anchor_date": "2026-05-12",
            "requested_max_parallel_traders": 4,
            "scratch_challenger_expected_container": "scheduler_iofast",
            "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            "training_schedule_trigger_source": "periodic_scratch_challenger",
        },
    )

    ok = _Scheduler()._execute_training_schedule_runner_task(task, "trace-periodic-1")

    assert ok is True
    assert captured["command"] == [
        "python",
        "tools/run_rl_periodic_scratch_challenger.py",
        "--as-of-date",
        "2026-05-12",
        "--cycle-id",
        "psc_auto_20260512",
        "--max-parallel-traders",
        "4",
        "--expected-container",
        "scheduler_iofast",
        "--stage1-timesteps",
        "1000000",
        "--stage2-timesteps",
        "400000",
        "--trader-types",
        "stable,trend,opportunistic,explorer",
    ]
    meta = _require_mapping(task.metadata["training_schedule_runner"])
    assert meta["ok"] is True
    assert meta["schedule_variant"] == "periodic_scratch_challenger"
    assert meta["batch_id"] == "batch789"
    assert meta["completed_traders"] == ["explorer", "opportunistic", "stable", "trend"]
    assert meta["training_release_lane"] == "periodic_scratch_challenger"
    periodic_schedule = _require_mapping(task.metadata["periodic_scratch_challenger_schedule"])
    assert periodic_schedule["due"] is True
    assert task.metadata["cloud_review_training_post_eval"] == {
        "generated": True,
        "status": "ok",
        "review_scene": "training_post_eval",
    }


def test_execute_training_schedule_runner_task_skips_periodic_scratch_challenger_when_not_due(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def _fake_run(
        command: Sequence[str],
        capture_output: bool,
        text: bool,
        check: bool,
    ) -> subprocess.CompletedProcess[str]:
        _ = capture_output, text, check
        captured["called"] = True
        return subprocess.CompletedProcess(args=command, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_rl_training.subprocess.run",
        _fake_run,
    )

    task = DataUpdateTask(
        task_id="runner_periodic_2",
        task_type=DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER,
        metadata={
            "training_release_lane": "periodic_scratch_challenger",
            "schedule_variant": "periodic_scratch_challenger",
            "schedule_date": "2026-05-19",
            "scratch_challenger_cadence_weeks": 6,
            "scratch_challenger_cycle_anchor_date": "2026-05-12",
        },
    )

    ok = _Scheduler()._execute_training_schedule_runner_task(task, "trace-periodic-2")

    assert ok is True
    assert captured == {}
    meta = _require_mapping(task.metadata["training_schedule_runner"])
    assert meta["ok"] is True
    assert meta["status"] == "skipped"
    assert meta["reason"] == "cadence_gate"

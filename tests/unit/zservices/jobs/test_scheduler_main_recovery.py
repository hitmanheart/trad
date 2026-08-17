"""
文件路径：tests/unit/zservices/jobs/test_scheduler_main_recovery.py
文件名：test_scheduler_main_recovery.py
文件职责：验证 scheduler 重启时只收口被中断的 formal 任务历史，不影响独立 iofast runner。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import zservices.jobs.data_update_scheduler.__main__ as scheduler_main
from zservices.jobs.data_update_scheduler.__main__ import (
    _recover_interrupted_task_histories,
    _scheduler_source_fingerprint,
    _write_scheduler_heartbeat,
)


def _write_history(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


@pytest.mark.parametrize(
    ("argv", "exit_code"),
    [(["--help"], 0), (["--unknown-scheduler-option"], 2)],
)
def test_scheduler_cli_exits_before_startup_for_help_or_unknown_args(
    argv: list[str],
    exit_code: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _unexpected_startup() -> tuple[str, int]:
        raise AssertionError("scheduler startup must not run for CLI-only requests")

    monkeypatch.setattr(scheduler_main, "_scheduler_source_fingerprint", _unexpected_startup)
    with pytest.raises(SystemExit) as exc_info:
        scheduler_main.main(argv)

    assert exc_info.value.code == exit_code


def test_recover_interrupted_task_histories_only_closes_formal_running_tasks(tmp_path: Path) -> None:
    formal = tmp_path / "formal_running.json"
    iofast = tmp_path / "iofast_running.json"
    completed = tmp_path / "completed.json"
    _write_history(formal, {"status": "running", "metadata": {"workflow_id": "formal"}})
    _write_history(
        iofast,
        {
            "status": "running",
            "metadata": {"execution_lane": "research_iofast", "workflow_id": "research"},
        },
    )
    _write_history(completed, {"status": "completed", "metadata": {}})

    assert _recover_interrupted_task_histories(
        history_dir=tmp_path,
        recovered_at_utc="2026-07-17T18:30:00+00:00",
    ) == 1

    formal_payload = json.loads(formal.read_text(encoding="utf-8"))
    assert formal_payload["status"] == "failed"
    assert formal_payload["error_message"] == "scheduler_interrupted_before_task_completion"
    assert formal_payload["completed_at"] == "2026-07-17T18:30:00+00:00"
    assert formal_payload["metadata"]["scheduler_restart_recovery"] == {
        "status": "interrupted",
        "recovered_at_utc": "2026-07-17T18:30:00+00:00",
    }
    assert json.loads(iofast.read_text(encoding="utf-8"))["status"] == "running"
    assert json.loads(completed.read_text(encoding="utf-8"))["status"] == "completed"


def test_scheduler_heartbeat_marks_source_drift_as_reload_required(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "scheduler_source"
    source_root.mkdir()
    source_file = source_root / "worker.py"
    source_file.write_text("VALUE = 1\n", encoding="utf-8")
    loaded_fingerprint, _ = _scheduler_source_fingerprint(source_root=source_root)

    runtime_root = tmp_path / "runtime_data" / "background_services"
    source_file.write_text("VALUE = 2\n", encoding="utf-8")
    _write_scheduler_heartbeat(
        started_at_utc="2026-08-06T00:00:00+00:00",
        boot_id="boot-test",
        loaded_source_fingerprint=loaded_fingerprint,
        source_root=source_root,
        heartbeat_root=runtime_root,
    )

    payload = json.loads((runtime_root / "scheduler.json").read_text(encoding="utf-8"))
    assert payload["status"] == "reload_required"
    assert payload["reload_required"] is True
    assert payload["observed_source_root"] == str(source_root)
    assert payload["loaded_source_fingerprint"] != payload["current_source_fingerprint"]


def test_scheduler_import_contract_accepts_required_symbols(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Module:
        def __getattr__(self, name: str) -> object:
            return lambda: None

    monkeypatch.setattr(scheduler_main.importlib, "import_module", lambda _name: _Module())
    scheduler_main._validate_scheduler_import_contract()


def test_scheduler_import_contract_fails_closed_on_import_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise(_name: str) -> object:
        raise ImportError("stale module")

    monkeypatch.setattr(scheduler_main.importlib, "import_module", _raise)
    with pytest.raises(RuntimeError, match="scheduler_import_contract_failed"):
        scheduler_main._validate_scheduler_import_contract()

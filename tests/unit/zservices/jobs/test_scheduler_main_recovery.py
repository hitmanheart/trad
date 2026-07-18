"""
文件路径：tests/unit/zservices/jobs/test_scheduler_main_recovery.py
文件名：test_scheduler_main_recovery.py
文件职责：验证 scheduler 重启时只收口被中断的 formal 任务历史，不影响独立 iofast runner。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.jobs.data_update_scheduler.__main__ import _recover_interrupted_task_histories


def _write_history(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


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

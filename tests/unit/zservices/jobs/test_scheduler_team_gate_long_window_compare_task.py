"""
文件路径：tests/unit/zservices/jobs/test_scheduler_team_gate_long_window_compare_task.py
文件名：test_scheduler_team_gate_long_window_compare_task.py
文件职责：验证 scheduler 的 Team Gate 长窗 compare handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_team_gate_long_window_compare_task_writes_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.team_gate_long_window_compare_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs["sandbox_root"] == "temp/team_gate_apply_18m/run2"
        assert kwargs["start_date"] == "2026-02-02"
        assert kwargs["mode"] == "decision_fast"
        assert kwargs["resume"] is True
        assert kwargs["reuse_existing_artifacts"] is True
        assert kwargs["stop_after_stage"] == "generate_per_trader_plans"
        assert kwargs["request_id"] == "req_tg_1"
        assert kwargs["request_source"] == "cli:team_gate_long_window_compare:opportunistic_held_add_c2"
        assert kwargs["request_purpose"] == "opportunistic_held_add_c2"
        assert kwargs["request_preset"] == "opportunistic_held_add_c2"
        return {
            "generated_at": "2026-03-08T12:00:00Z",
            "window_end": "2026-03-06",
            "artifacts": {"final_summary_path": "temp/team_gate_apply_18m/run2/final_summary.json"},
            "results": {
                "off": {"total_return": 0.01},
                "apply": {"total_return": 0.015},
                "diff": {"total_return_delta": 0.005},
            },
        }

    monkeypatch.setattr(svc, "generate_team_gate_long_window_compare_report", _fake_report)

    task = DataUpdateTask(
        task_id="tg1",
        task_type=DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE,
        priority=TaskPriority.LOW,
        metadata={
            "sandbox_root": "temp/team_gate_apply_18m/run2",
            "months": 18,
            "start_date": "2026-02-02",
            "end_date": "2026-03-06",
            "update_every_trading_days": 5,
            "warmup_trading_days": 60,
            "trader_types": ["stable", "trend"],
            "mode": "decision_fast",
            "resume": True,
            "reuse_existing_artifacts": True,
            "stop_after_stage": "generate_per_trader_plans",
            "request_id": "req_tg_1",
            "request_source": "cli:team_gate_long_window_compare:opportunistic_held_add_c2",
            "request_purpose": "opportunistic_held_add_c2",
            "request_preset": "opportunistic_held_add_c2",
        },
    )

    ok = _Host()._execute_team_gate_long_window_compare(task, trace_id="t1")
    assert ok is True
    meta = cast(dict[str, Any], task.metadata.get("team_gate_long_window_compare") or {})
    assert meta.get("generated") is True
    assert meta.get("output_path") == "temp/team_gate_apply_18m/run2/final_summary.json"
    assert meta.get("start_date") == "2026-02-02"
    assert meta.get("total_return_delta") == 0.005
    assert meta.get("mode") == "decision_fast"
    assert meta.get("resume") is True
    assert meta.get("reuse_existing_artifacts") is True
    assert meta.get("stop_after_stage") == "generate_per_trader_plans"
    assert meta.get("request_id") == "req_tg_1"
    assert meta.get("request_source") == "cli:team_gate_long_window_compare:opportunistic_held_add_c2"
    assert meta.get("request_purpose") == "opportunistic_held_add_c2"
    assert meta.get("request_preset") == "opportunistic_held_add_c2"


def test_scheduler_team_gate_long_window_compare_uses_default_numbers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.team_gate_long_window_compare_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs["months"] == 18
        assert kwargs["update_every_trading_days"] == 5
        assert kwargs["warmup_trading_days"] == 60
        return {"artifacts": {}, "results": {}}

    monkeypatch.setattr(svc, "generate_team_gate_long_window_compare_report", _fake_report)
    task = DataUpdateTask(
        task_id="tg-default",
        task_type=DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE,
        priority=TaskPriority.LOW,
    )

    assert _Host()._execute_team_gate_long_window_compare(task, trace_id="t1") is True
    meta = cast(dict[str, Any], task.metadata.get("team_gate_long_window_compare") or {})
    assert meta.get("generated") is True
    assert meta.get("months") == 18


def test_scheduler_team_gate_long_window_compare_keeps_invalid_number_failure() -> None:
    task = DataUpdateTask(
        task_id="tg-invalid",
        task_type=DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE,
        priority=TaskPriority.LOW,
        metadata={"months": "not-a-number"},
    )

    assert _Host()._execute_team_gate_long_window_compare(task, trace_id="t1") is True
    meta = cast(dict[str, Any], task.metadata.get("team_gate_long_window_compare") or {})
    assert meta.get("generated") is False
    assert "invalid literal" in str(meta.get("error"))

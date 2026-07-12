"""
文件路径：tests/unit/zservices/jobs/test_scheduler_max_position_size_offline_compare_task.py
文件名：test_scheduler_max_position_size_offline_compare_task.py
文件职责：验证 scheduler 的单票仓位上限离线对照 handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from typing import Any, TypeGuard

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_max_position_size_offline_compare_task_writes_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.max_position_size_offline_compare_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs["window_end"] == "2026-03-06"
        assert kwargs["position_sizes"] == ["0.10", "0.15", "0.20", "0.25", "0.30"]
        assert kwargs["account_snapshot_root"] == "runtime_data/accounting"
        assert kwargs["research_initial_cash"] == 200000.0
        assert kwargs["skip_plan_generation"] is True
        assert kwargs["plan_generation_workers"] == 3
        return {
            "status": "ok",
            "generated_at": "2026-03-10T12:00:00+00:00",
            "window_end": "2026-03-06",
            "reason_metrics": {"best_total_return_position_size": "0.2"},
        }

    monkeypatch.setattr(svc, "generate_max_position_size_offline_compare_report", _fake_report)

    task = DataUpdateTask(
        task_id="mps1",
        task_type=DataUpdateTaskType.MAX_POSITION_SIZE_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={
            "window_end": "2026-03-06",
            "eval_horizon_trading_days": 60,
            "position_sizes": ["0.10", "0.15", "0.20", "0.25", "0.30"],
            "account_snapshot_root": "runtime_data/accounting",
            "research_initial_cash": 200000.0,
            "skip_plan_generation": True,
            "plan_generation_workers": 3,
        },
    )

    ok = _Host()._execute_max_position_size_offline_compare(task, trace_id="t1")
    assert ok is True
    meta = task.metadata["max_position_size_offline_compare"]
    assert _is_json_dict(meta)
    assert meta.get("generated") is True
    assert meta.get("output_path") == "runtime_data/max_position_size_offline_compare_last.json"
    assert meta.get("window_end") == "2026-03-06"

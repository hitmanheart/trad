"""
文件路径：tests/unit/zservices/jobs/test_scheduler_fundamental_analysis_boundary.py
文件名：test_scheduler_fundamental_analysis_boundary.py
文件职责：保护 scheduler 的 fundamental_analysis 任务已退役为 tombstone 留痕，不误接入正式赚钱主链。
"""

from __future__ import annotations

import logging
from typing import cast

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import (
    DataUpdateSchedulerTrainingMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def test_scheduler_fundamental_analysis_writes_retired_tombstone_metadata() -> None:
    task = DataUpdateTask(
        task_id="fa_1",
        task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
        priority=TaskPriority.LOW,
        metadata={"max_fundamental_symbols": 2, "top_n": 1, "as_of_date": "2026-03-31"},
    )

    ok = _Host()._execute_fundamental_analysis(task, "trace-fa-1")

    assert ok is True
    meta = _require_mapping(task.metadata["fundamental_summary"])
    assert meta["chain_boundary"] == "historical_task_retired"
    assert meta["mainline_affects_formal_selection"] is False
    assert meta["mainline_affects_formal_rl_training"] is False
    assert meta["mainline_affects_formal_trading_plan"] is False
    assert meta["fundamental_data_mode"] == "retired"
    assert meta["analysis_backend"] == "retired_tombstone"
    assert meta["status"] == "retired_noop"
    assert meta["analyzed_count"] == 0
    assert meta["top_symbols"] == []
    assert meta["ranked_symbols"] == []
    assert "fundamental_analysis_task_retired" in str(meta["reason"])


def test_scheduler_fundamental_analysis_logs_failure_when_metadata_is_invalid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    task = DataUpdateTask(
        task_id="fa_invalid_meta",
        task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
        priority=TaskPriority.LOW,
        metadata=cast(dict[str, object], None),
    )

    ok = _Host()._execute_fundamental_analysis(task, "trace-fa-err")

    assert ok is False
    assert task.error_message == "'NoneType' object has no attribute 'get'"
    assert "[trace-fa-err] 基本面分析任务执行失败" in caplog.text

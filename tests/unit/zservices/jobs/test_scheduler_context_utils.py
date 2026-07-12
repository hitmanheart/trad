"""
文件路径：tests/unit/zservices/jobs/test_scheduler_context_utils.py
文件名：test_scheduler_context_utils.py
文件职责：验证 scheduler context helper 的 completed task metadata 查找契约。
"""

from __future__ import annotations

from dataclasses import dataclass

from zservices.jobs.data_update_scheduler.context_utils import (
    CompletedTaskLike,
    find_completed_task_metadata,
)


@dataclass
class _Task:
    task_type: object
    metadata: dict[str, object]


def test_scheduler_trader_plan_export_imports_context_helpers() -> None:
    from zservices.jobs.data_update_scheduler import scheduler_trader_plan_export

    assert CompletedTaskLike is not None
    assert scheduler_trader_plan_export.CompletedTaskLike is CompletedTaskLike


def test_find_completed_task_metadata_matches_workflow_and_task_type() -> None:
    task_type = object()
    metadata: dict[str, object] = {"workflow_id": "wf-1", "result": "ok"}
    completed_tasks: dict[object, CompletedTaskLike] = {
        "other": _Task(task_type=object(), metadata={"workflow_id": "wf-1"}),
        "match": _Task(task_type=task_type, metadata=metadata),
    }

    assert (
        find_completed_task_metadata(
            completed_tasks,
            workflow_id="wf-1",
            task_type=task_type,
        )
        == metadata
    )


def test_find_completed_task_metadata_returns_none_when_missing() -> None:
    task_type = object()
    completed_tasks: dict[object, CompletedTaskLike] = {
        "task": _Task(task_type=task_type, metadata={"workflow_id": "wf-2"})
    }

    assert (
        find_completed_task_metadata(
            completed_tasks,
            workflow_id="wf-1",
            task_type=task_type,
        )
        is None
    )

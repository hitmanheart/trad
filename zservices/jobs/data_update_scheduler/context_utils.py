from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol


class CompletedTaskLike(Protocol):
    task_type: object
    metadata: dict[str, object]


def dedup_keep_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def find_completed_task_metadata(
    completed_tasks: dict[object, CompletedTaskLike],
    *,
    workflow_id: str,
    task_type: object,
) -> dict[str, object] | None:
    for completed_task in completed_tasks.values():
        if completed_task.task_type != task_type:
            continue
        meta = completed_task.metadata or {}
        if meta.get("workflow_id") != workflow_id:
            continue
        return meta
    return None

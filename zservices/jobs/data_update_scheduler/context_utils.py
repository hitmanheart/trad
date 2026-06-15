from __future__ import annotations

from collections.abc import Iterable
from typing import Any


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
    completed_tasks: dict[Any, Any],
    *,
    workflow_id: str,
    task_type: object,
) -> dict[str, Any] | None:
    for completed_task in completed_tasks.values():
        if getattr(completed_task, "task_type", None) != task_type:
            continue
        meta = getattr(completed_task, "metadata", {}) or {}
        if meta.get("workflow_id") != workflow_id:
            continue
        return meta
    return None

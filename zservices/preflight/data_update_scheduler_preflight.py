"""DataUpdateScheduler preflight (fail-fast guardrails).

本模块用于在任务真正执行前做"最小必需"的一致性检查。
当前实现只做轻量校验：保证关键字段存在，避免隐式 None 导致静默异常。
"""

from __future__ import annotations

from typing import Any


def run_data_update_task_preflight(*, scheduler: Any, task: Any, context: Any) -> None:
    if scheduler is None:
        raise ValueError("scheduler is required")
    if task is None:
        raise ValueError("task is required")
    if context is None:
        raise ValueError("context is required")

    metadata = getattr(context, "metadata", None)
    if not isinstance(metadata, dict):
        raise ValueError("context.metadata must be a dict")

    trace_id = metadata.get("trace_id")
    if not trace_id:
        raise ValueError("context.metadata.trace_id is required")

    logger = getattr(scheduler, "logger", None)
    if logger is not None:
        try:
            logger.debug("[%s] preflight ok for task=%s", trace_id, getattr(task, "task_type", "?"))
        except (AttributeError, TypeError, ValueError, RuntimeError):
            pass

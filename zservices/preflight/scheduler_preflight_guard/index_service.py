"""
文件路径：zservices/preflight/scheduler_preflight_guard/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/scheduler_preflight_guard 子域的 canonical 入口；
- 承接 data_update_scheduler 执行前的最小 fail-fast guard；
- 不改变任何调度、任务执行或正式消费者语义。
"""

from __future__ import annotations


def run_data_update_task_preflight(
    *, scheduler: object, task: object, context: object
) -> None:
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


__all__ = ["run_data_update_task_preflight"]

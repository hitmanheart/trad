"""DataUpdateScheduler 的 preflight 门禁（最小实现）。"""

from __future__ import annotations

import logging
from typing import Any

from share.tasks.task_scheduler import TaskContext

logger = logging.getLogger(__name__)


def run_data_update_task_preflight(*, scheduler: Any, task: Any, context: TaskContext) -> None:
    trace_id = None
    try:
        trace_id = (context.metadata or {}).get("trace_id")
    except Exception:
        trace_id = None

    if trace_id:
        logger.debug("[%s] preflight pass: %s", trace_id, getattr(task, "task_type", None))


__all__ = ["run_data_update_task_preflight"]

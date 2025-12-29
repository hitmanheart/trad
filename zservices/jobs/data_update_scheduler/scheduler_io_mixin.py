"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_io_mixin.py
文件名：scheduler_io_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""

from __future__ import annotations

"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""

from __future__ import annotations

import datetime
import json
import logging
import math
import os
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config.path_manager import get_path_manager
from share.tasks.task_scheduler import BaseTaskScheduler
from share.types import TaskStatus
from zservices.governance.service_orchestrator import ServiceOrchestrator

from .context_utils import dedup_keep_order, find_completed_task_metadata
from .defaults import (
    DEFAULT_HISTORY_DIR,
    DEFAULT_HISTORY_RETENTION_DAYS,
    DEFAULT_MAX_CONCURRENT_TASKS,
    DEFAULT_MAX_FUNDAMENTAL_SYMBOLS,
    DEFAULT_QUEUE_CHECK_INTERVAL,
    DEFAULT_RETRY_DELAY,
    DEFAULT_SCHEDULE_CONFIG,
    DEFAULT_SIGNAL_OUTPUT_DIR,
    DEFAULT_TASK_TIMEOUT,
    DEFAULT_TOP_N_SELECTIONS,
)
from .runner import enqueue_task, get_runnable_tasks, start_task_execution
from .scheduler_settings_service import is_daily_scheduler_enabled
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, DataUpdateTaskType, TaskPriority

logger = logging.getLogger(__name__)




class DataUpdateSchedulerIOMixin:
    @staticmethod
    def _json_safe(value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (str, int, bool)):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if isinstance(value, datetime.datetime):
            return value.isoformat()
        if isinstance(value, datetime.date):
            return value.isoformat()
        if isinstance(value, Path):
            return str(value).replace("\\", "/")
        if hasattr(value, "value"):
            try:
                return DataUpdateScheduler._json_safe(value.value)
            except Exception:
                return str(value)
        if isinstance(value, dict):
            return {str(k): DataUpdateScheduler._json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [DataUpdateScheduler._json_safe(v) for v in value]
        return str(value)

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

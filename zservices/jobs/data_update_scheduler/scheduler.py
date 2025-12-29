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



from .scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from .scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
from .scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from .scheduler_selection_mixin import DataUpdateSchedulerSelectionMixin
from .scheduler_io_mixin import DataUpdateSchedulerIOMixin

class DataUpdateSchedulerConfig:
    """数据更新调度器配置"""

    def __init__(
        self,
        max_concurrent_tasks: int = DEFAULT_MAX_CONCURRENT_TASKS,
        history_dir: str = DEFAULT_HISTORY_DIR,
        schedule_config: dict[str, str] | None = None,
        queue_check_interval: int = DEFAULT_QUEUE_CHECK_INTERVAL,
        task_timeout: int = DEFAULT_TASK_TIMEOUT,
        enable_retry: bool = True,
        retry_delay: int = DEFAULT_RETRY_DELAY,
        history_retention_days: int = DEFAULT_HISTORY_RETENTION_DAYS,
    ) -> None:
        self.max_concurrent_tasks = max_concurrent_tasks
        self.history_dir = history_dir
        self.schedule_config = (
            dict(schedule_config) if schedule_config else dict(DEFAULT_SCHEDULE_CONFIG)
        )
        self.queue_check_interval = queue_check_interval
        self.task_timeout = task_timeout
        self.enable_retry = enable_retry
        self.retry_delay = retry_delay
        self.history_retention_days = history_retention_days




class DataUpdateScheduler(
    DataUpdateSchedulerCoreMixin,
    DataUpdateSchedulerHandlersMixin,
    DataUpdateSchedulerTrainingMixin,
    DataUpdateSchedulerSelectionMixin,
    DataUpdateSchedulerIOMixin,
    BaseTaskScheduler,
):
    """数据更新调度器（组合类）

    说明：
    - 具体实现拆分在同目录的 *mixin.py 中；此类仅负责组合与对外稳定入口。
    - BaseTaskScheduler 位于 MRO 末尾，供 mixin super() 链调用。
    """

    pass

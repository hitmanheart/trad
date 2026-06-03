#!/usr/bin/env python3
"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_config.py
文件名：scheduler_config.py
主要职责：DataUpdateSchedulerConfig 的单一权威定义（避免 scheduler.py 与 mixin 循环依赖）。
"""

from __future__ import annotations

from .defaults import (
    DEFAULT_HISTORY_DIR,
    DEFAULT_HISTORY_RETENTION_DAYS,
    DEFAULT_MAX_CONCURRENT_TASKS,
    DEFAULT_QUEUE_CHECK_INTERVAL,
    DEFAULT_RETRY_DELAY,
    DEFAULT_SCHEDULE_CONFIG,
    DEFAULT_SCHEDULE_MISFIRE_GRACE_TIME,
    DEFAULT_TASK_TIMEOUT,
)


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
        schedule_misfire_grace_time: int = DEFAULT_SCHEDULE_MISFIRE_GRACE_TIME,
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
        self.schedule_misfire_grace_time = schedule_misfire_grace_time

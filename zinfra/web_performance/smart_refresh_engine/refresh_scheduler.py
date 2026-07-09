"""Refresh scheduler.

Minimal, clean ASCII implementation to manage refresh tasks with
priorities and simple scheduling.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from share.types import TaskStatus

JsonDict = dict[str, object]

REFRESH_SCHEDULER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

REFRESH_SCHEDULER_NON_RECOVERABLE_EXCEPTIONS = (
    KeyboardInterrupt,
    SystemExit,
    GeneratorExit,
)
_REFRESH_SCHEDULER_INSTANCES: weakref.WeakSet[RefreshScheduler] = weakref.WeakSet()


class TaskType(Enum):
    IMMEDIATE = "immediate"
    DELAYED = "delayed"
    PERIODIC = "periodic"
    CONDITIONAL = "conditional"


@dataclass
class RefreshTask:
    task_id: str
    component_id: str
    task_type: TaskType
    priority: int
    callback: Callable[[], object]

    scheduled_time: datetime
    delay: float = 0.0
    interval: float = 0.0
    max_retries: int = 3

    status: TaskStatus = TaskStatus.PENDING
    created_time: datetime = field(default_factory=datetime.now)
    start_time: datetime | None = None
    end_time: datetime | None = None
    retry_count: int = 0

    result: object | None = None
    error: BaseException | None = None
    metadata: JsonDict = field(default_factory=dict)


@dataclass
class SchedulerStats:
    total_tasks: int = 0
    pending_tasks: int = 0
    running_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    cancelled_tasks: int = 0

    total_execution_time: float = 0.0
    average_execution_time: float = 0.0
    tasks_per_second: float = 0.0
    success_rate: float = 0.0

    start_time: datetime = field(default_factory=datetime.now)
    last_update_time: datetime = field(default_factory=datetime.now)


class RefreshScheduler:
    def __init__(self, config: Mapping[str, object] | None = None) -> None:
        self.config: JsonDict = dict(config or {})
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        self.max_workers = self._int_config_value("max_workers", 4)
        self.check_interval = self._float_config_value("check_interval", 0.1)

        self.task_queue: list[RefreshTask] = []
        self.running_tasks: dict[str, RefreshTask] = {}
        self.completed_tasks: dict[str, RefreshTask] = {}

        self.executor = ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix="RefreshScheduler",
        )

        self.is_running = False
        self.scheduler_thread: threading.Thread | None = None

        self.stats = SchedulerStats()
        self.stats_lock = threading.Lock()
        self.queue_lock = threading.Lock()
        _REFRESH_SCHEDULER_INSTANCES.add(self)

    def _int_config_value(self, key: str, default: int) -> int:
        value = self.config.get(key)
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                return default
        return default

    def _float_config_value(self, key: str, default: float) -> float:
        value = self.config.get(key)
        if isinstance(value, bool):
            return default
        if isinstance(value, int | float):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return default
        return default

    def start(self) -> None:
        if self.is_running:
            return
        self.is_running = True
        self.stats.start_time = datetime.now()
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self.scheduler_thread.start()
        self.logger.info("RefreshScheduler started")

    def stop(self) -> None:
        if not self.is_running:
            return
        self.is_running = False
        if self.scheduler_thread:
            self.scheduler_thread.join(timeout=5.0)
        self.executor.shutdown(wait=True)
        self.logger.info("RefreshScheduler stopped")

    def schedule_task(
        self,
        component_id: str,
        callback: Callable[[], object],
        task_type: TaskType = TaskType.IMMEDIATE,
        priority: int = 1,
        delay: float = 0.0,
        interval: float = 0.0,
        max_retries: int = 3,
        metadata: Mapping[str, object] | None = None,
    ) -> str:
        task_id = f"{component_id}_{task_type.value}_{int(time.time() * 1000)}"
        scheduled_time = datetime.now() + timedelta(seconds=delay)
        task = RefreshTask(
            task_id=task_id,
            component_id=component_id,
            task_type=task_type,
            priority=priority,
            callback=callback,
            scheduled_time=scheduled_time,
            delay=delay,
            interval=interval,
            max_retries=max_retries,
            metadata=dict(metadata or {}),
        )
        with self.queue_lock:
            self.task_queue.append(task)
        with self.stats_lock:
            self.stats.total_tasks += 1
            self.stats.pending_tasks += 1
        return task_id

    def get_component_tasks(self, component_id: str) -> list[RefreshTask]:
        with self.queue_lock:
            queued = [t for t in self.task_queue if t.component_id == component_id]
        running = [t for t in self.running_tasks.values() if t.component_id == component_id]
        completed = [t for t in self.completed_tasks.values() if t.component_id == component_id]
        return queued + running + completed

    def cancel_task(self, task_id: str) -> bool:
        with self.queue_lock:
            for i, t in enumerate(self.task_queue):
                if t.task_id == task_id and t.status == TaskStatus.PENDING:
                    t.status = TaskStatus.CANCELLED
                    del self.task_queue[i]
                    with self.stats_lock:
                        self.stats.pending_tasks = max(0, self.stats.pending_tasks - 1)
                        self.stats.cancelled_tasks += 1
                    return True
        return False

    def _scheduler_loop(self) -> None:
        while self.is_running:
            try:
                now = datetime.now()
                ready: list[RefreshTask] = []
                with self.queue_lock:
                    for t in list(self.task_queue):
                        if t.status == TaskStatus.PENDING and now >= t.scheduled_time:
                            ready.append(t)
                            self.task_queue.remove(t)
                for task in ready:
                    self._execute_task(task)
                time.sleep(self.check_interval)
            except REFRESH_SCHEDULER_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error("Scheduler loop error: %s", e)
                time.sleep(0.5)

    def _execute_task(self, task: RefreshTask) -> None:
        task.status = TaskStatus.RUNNING
        task.start_time = datetime.now()
        self.running_tasks[task.task_id] = task

        def run_task() -> None:
            try:
                result = task.callback()
                task.result = result
                task.status = TaskStatus.COMPLETED
            except REFRESH_SCHEDULER_RECOVERABLE_EXCEPTIONS as e:
                task.error = e
                task.status = TaskStatus.FAILED
            except REFRESH_SCHEDULER_NON_RECOVERABLE_EXCEPTIONS as e:
                task.error = e
                task.status = TaskStatus.FAILED
                raise
            finally:
                task.end_time = datetime.now()
                self.completed_tasks[task.task_id] = task
                self.running_tasks.pop(task.task_id, None)
                with self.stats_lock:
                    self.stats.pending_tasks = max(0, self.stats.pending_tasks - 1)
                    if task.status == TaskStatus.COMPLETED:
                        self.stats.completed_tasks += 1
                    elif task.status == TaskStatus.FAILED:
                        self.stats.failed_tasks += 1

        self.executor.submit(run_task)


def shutdown_all_refresh_schedulers_for_tests() -> None:
    """Stop RefreshScheduler instances left behind by tests."""
    for scheduler in list(_REFRESH_SCHEDULER_INSTANCES):
        try:
            if scheduler.is_running:
                scheduler.stop()
            else:
                scheduler.executor.shutdown(wait=False, cancel_futures=True)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            continue

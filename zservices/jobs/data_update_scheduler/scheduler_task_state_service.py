"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_task_state_service.py
文件名：scheduler_task_state_service.py
主要职责：为 DataUpdateScheduler 提供任务状态 owner（队列 / 运行中 / 已完成 / pending workflow / 历史落盘），
在不改变对外入口的前提下，逐步收口 scheduler_core_mixin 的共享状态复杂度。
"""

from __future__ import annotations

import datetime
import json
import os
import uuid
from collections import deque
from dataclasses import fields
from threading import Lock
from typing import Protocol

from zinfra.utils.atomic_file_writer import AtomicFileWriter

from .research_iofast_runner import ResearchJobStore, is_research_iofast_task
from .runner import enqueue_task
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, DataUpdateTaskType, TaskPriority

TaskQueueMap = dict[TaskPriority, deque[DataUpdateTask]]
TaskMap = dict[str, DataUpdateTask]
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _LoggerLike(Protocol):
    def info(self, msg: str, *args: object, **kwargs: object) -> object: ...

    def warning(self, msg: str, *args: object, **kwargs: object) -> object: ...

    def error(self, msg: str, *args: object, **kwargs: object) -> object: ...


class _SchedulerConfigLike(Protocol):
    history_dir: str
    history_retention_days: int


class _LockLike(Protocol):
    def __enter__(self) -> object: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: object,
    ) -> object: ...


class _SchedulerTaskStateHost(Protocol):
    logger: _LoggerLike
    lock: _LockLike
    config: _SchedulerConfigLike
    task_queues: TaskQueueMap
    running_tasks: TaskMap
    completed_tasks: TaskMap
    pending_workflow_tasks: TaskMap
    scheduler_boot_id: str
    scheduler_started_at_utc: str


class SchedulerTaskStateService:
    """Task-state owner for DataUpdateScheduler.

    设计约束：
    - 仍保留 scheduler 实例上的兼容属性：`task_queues/running_tasks/completed_tasks/pending_workflow_tasks`
    - 这样 runner、helper、测试可以继续按旧入口消费，不要求本轮一起大改。
    """

    def __init__(self, *, host: _SchedulerTaskStateHost) -> None:
        self._host = host
        self._history_write_lock = Lock()

    def build_initial_state(self) -> dict[str, object]:
        return {
            "task_queues": {
                TaskPriority.EMERGENCY: deque(),
                TaskPriority.HIGH: deque(),
                TaskPriority.NORMAL: deque(),
                TaskPriority.LOW: deque(),
            },
            "running_tasks": {},
            "completed_tasks": {},
            "pending_workflow_tasks": {},
        }

    def initialize_state(self) -> None:
        host = self._host
        state = self.build_initial_state()
        task_queues = state["task_queues"]
        running_tasks = state["running_tasks"]
        completed_tasks = state["completed_tasks"]
        pending_workflow_tasks = state["pending_workflow_tasks"]
        host.task_queues = task_queues if isinstance(task_queues, dict) else {}
        host.running_tasks = running_tasks if isinstance(running_tasks, dict) else {}
        host.completed_tasks = completed_tasks if isinstance(completed_tasks, dict) else {}
        host.pending_workflow_tasks = (
            pending_workflow_tasks if isinstance(pending_workflow_tasks, dict) else {}
        )

    def ensure_pending_workflow_tasks(self) -> TaskMap:
        host = self._host
        pending = host.pending_workflow_tasks
        if not isinstance(pending, dict):
            pending = {}
            host.pending_workflow_tasks = pending
        return pending

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: JsonDict | None = None,
        **kwargs: object,
    ) -> str:
        host = self._host
        task_field_names = {field.name for field in fields(DataUpdateTask)}
        task_field_overrides: JsonDict = {}
        extra_metadata: JsonDict = {}
        for key, value in kwargs.items():
            if key in task_field_names and key not in {"task_id", "task_type", "priority", "metadata", "depends_on"}:
                task_field_overrides[key] = value
            else:
                extra_metadata[key] = value

        merged_metadata: JsonDict = dict(_TASK_TYPE_PARAMS.get(task_type, _DEFAULT_TASK_PARAMS))
        merged_metadata.update(extra_metadata)
        merged_metadata.update(metadata or {})
        merged_metadata["scheduler_boot_id"] = str(
            getattr(host, "scheduler_boot_id", "") or ""
        )
        merged_metadata["scheduler_started_at_utc"] = str(
            getattr(host, "scheduler_started_at_utc", "") or ""
        )

        task_id = str(uuid.uuid4())
        task = DataUpdateTask(
            task_id=task_id,
            task_type=task_type,
            priority=priority,
            metadata=merged_metadata,
            depends_on=depends_on or [],
        )
        for key, value in task_field_overrides.items():
            setattr(task, key, value)
        if is_research_iofast_task(task.metadata):
            job_result = ResearchJobStore().submit(task)
            task.metadata["research_runner"] = dict(job_result)
            if bool(job_result.get("created")):
                self.persist_task_history(task)
            host.logger.info(
                "研究任务已交给显式 runner: task=%s job=%s created=%s",
                task.task_id,
                job_result.get("job_id"),
                job_result.get("created"),
            )
            return str(job_result.get("job_id") or task.task_id)
        with host.lock:
            enqueue_task(host, task)
            if task.depends_on:
                self.ensure_pending_workflow_tasks()[task.task_id] = task
        self.persist_task_history(task)
        host.logger.info("创建任务: %s (%s), 优先级: %s", task.task_id, task.task_type, task.priority)
        return task_id

    def cancel_task(self, task_id: str) -> bool:
        host = self._host
        with host.lock:
            if task_id in host.running_tasks:
                del host.running_tasks[task_id]
                host.logger.info("运行任务已取消: %s", task_id)
                return True
            for queue in host.task_queues.values():
                for task in list(queue):
                    if task.task_id == task_id:
                        queue.remove(task)
                        host.logger.info("排队任务已取消: %s", task_id)
                        return True
        host.logger.warning("未找到需要取消的任务: %s", task_id)
        return False

    def get_task_status(self, task_id: str) -> JsonDict | None:
        host = self._host
        with host.lock:
            for queue in host.task_queues.values():
                for task in queue:
                    if task.task_id == task_id:
                        return self.task_to_dict(task)
            if task_id in host.running_tasks:
                return self.task_to_dict(host.running_tasks[task_id])
            if task_id in host.completed_tasks:
                return self.task_to_dict(host.completed_tasks[task_id])
        return None

    def list_tasks(
        self,
        *,
        task_type: DataUpdateTaskType | None = None,
        limit: int = 50,
    ) -> JsonRows:
        host = self._host
        limit = max(int(limit), 0)
        with host.lock:
            tasks: list[DataUpdateTask] = []
            for queue in host.task_queues.values():
                tasks.extend(list(queue))
            tasks.extend(list(host.running_tasks.values()))
            tasks.extend(list(host.completed_tasks.values()))

        if task_type is not None:
            tasks = [task for task in tasks if task.task_type == task_type]

        tasks.sort(key=lambda task: task.created_at, reverse=True)
        if limit:
            tasks = tasks[:limit]
        return [self.task_to_dict(task) for task in tasks]

    def task_to_dict(self, task: DataUpdateTask) -> JsonDict:
        return {
            "task_id": task.task_id,
            "task_type": task.task_type.value,
            "priority": task.priority.value,
            "status": task.status.value,
            "created_at": task.created_at.isoformat(),
            "started_at": task.started_at.isoformat() if task.started_at else None,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            "scheduled_at": task.scheduled_at.isoformat() if task.scheduled_at else None,
            "metadata": task.metadata,
            "error_message": task.error_message,
            "retry_count": task.retry_count,
            "max_retries": task.max_retries,
            "depends_on": task.depends_on,
            "dependent_tasks": task.dependent_tasks,
        }

    def persist_task_history(self, task: DataUpdateTask, *, strict: bool = False) -> None:
        host = self._host
        try:
            history_file = os.path.join(host.config.history_dir, f"{task.task_id}.json")
            # Serialize inside the same lock as the write so a stale record
            # cannot replace a receipt persisted by the background snapshot hook.
            with self._history_write_lock:
                record = self.task_to_dict(task)
                record["metadata"] = task.metadata.copy()
                AtomicFileWriter.write_text(
                    history_file,
                    json.dumps(record, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                    backup=False,
                )
            host.logger.info("任务历史记录已保存: %s", history_file)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            if strict:
                raise
            host.logger.error("保存任务历史记录失败: %s", e)

    def clear_task_history(self) -> int:
        host = self._host
        deleted = 0
        try:
            now = datetime.datetime.now()
            for file in os.listdir(host.config.history_dir):
                file_path = os.path.join(host.config.history_dir, file)
                if os.path.isfile(file_path):
                    file_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
                    if (now - file_time).days > host.config.history_retention_days:
                        os.remove(file_path)
                        deleted += 1
            host.logger.info("清理历史记录完成, 删除 %s 条记录", deleted)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            host.logger.error("清理历史记录失败: %s", e)
        return deleted


__all__ = ["SchedulerTaskStateService"]

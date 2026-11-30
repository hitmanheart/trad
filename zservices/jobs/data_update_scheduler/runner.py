"""调度器执行/重试逻辑拆分，实现保持不变。"""

from __future__ import annotations

import datetime
import os
import threading
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import nullcontext
from typing import Protocol, TypeAlias, cast, overload

from share.tasks.task_scheduler import TaskContext
from share.types import DataType, TaskStatus
from zinfra.base.audit import generate_trace_id
from zservices.governance.alerting.alert_ssot import write_alert_fact
from zservices.preflight.scheduler_preflight_guard.index_service import (
    run_data_update_task_preflight,
)

from .defaults import resolve_task_timeout_seconds
from .scheduler_config import DataUpdateSchedulerConfig
from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority

TaskHandler = Callable[[DataUpdateTask, TaskContext], None]
TaskCallback: TypeAlias = Callable[[DataUpdateTask, TaskContext], None]


class _SchedulerLogger(Protocol):
    def info(self, msg: object, *args: object, **kwargs: object) -> None: ...
    def warning(self, msg: object, *args: object, **kwargs: object) -> None: ...
    def error(self, msg: object, *args: object, **kwargs: object) -> None: ...
    def debug(self, msg: object, *args: object, **kwargs: object) -> None: ...


class _TaskQueue(Protocol):
    def __bool__(self) -> bool: ...
    def popleft(self) -> DataUpdateTask: ...
    def append(self, task: DataUpdateTask) -> None: ...
    def appendleft(self, task: DataUpdateTask) -> None: ...


class _TaskExecutor(Protocol):
    def submit(
        self,
        fn: Callable[[_LegacySchedulerRunnerHost, DataUpdateTask], None],
        scheduler: _LegacySchedulerRunnerHost,
        task: DataUpdateTask,
    ) -> Future[object]: ...


class _SchedulerLock(Protocol):
    def __enter__(self) -> object: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: object,
    ) -> object: ...


class _SchedulerRunnerHost(Protocol):
    TaskStatus: type[TaskStatus]
    completed_tasks: dict[str, DataUpdateTask]
    config: DataUpdateSchedulerConfig
    executor: _TaskExecutor
    lock: _SchedulerLock
    logger: _SchedulerLogger
    pending_workflow_tasks: dict[str, DataUpdateTask]
    running_tasks: dict[str, DataUpdateTask]
    task_callbacks: dict[str, list[TaskCallback]]
    task_queues: dict[TaskPriority, _TaskQueue]

    def get_task_handler(self, task_type: DataUpdateTaskType) -> TaskHandler | None: ...
    def persist_task_history(self, task: DataUpdateTask, *, strict: bool = False) -> None: ...


class _LegacySchedulerRunnerHost(_SchedulerRunnerHost, Protocol):
    def _persist_task_history(self, task: DataUpdateTask) -> None: ...

SCHEDULER_RUNNER_TASK_EXECUTION_EXCEPTIONS = (
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)
SCHEDULER_RUNNER_CALLBACK_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _prepare_reliable_daily_retry_scope(task: DataUpdateTask) -> list[str] | None:
    """Promote a complete blocking-type report into a bounded daily retry.

    A retry is targeted only when the failed type list is a non-empty, unique
    subset of the original selected types.  Any malformed or missing lineage
    keeps the conservative full retry behavior.
    """
    if task.task_type != DataUpdateTaskType.STOCK_PRICE:
        return None
    if not str(task.error_message or "").startswith("daily_data_collection_incomplete:"):
        return None
    metadata = task.metadata
    if "download_mode" in metadata:
        download_mode = metadata.get("download_mode")
        if not isinstance(download_mode, str) or not download_mode.strip():
            return None
    else:
        download_mode = "daily"
    if download_mode.strip() != "daily":
        return None
    data_collection = metadata.get("data_collection")
    if not isinstance(data_collection, dict):
        return None
    if data_collection.get("success") is not False:
        return None
    failed_raw = data_collection.get("blocking_failed_types")
    selected_raw = data_collection.get("selected_data_types")
    if not isinstance(failed_raw, list) or not isinstance(selected_raw, list):
        return None
    failed = [str(value).strip() for value in failed_raw]
    selected = [str(value).strip() for value in selected_raw]
    if not failed or any(not value for value in failed) or any(not value for value in selected):
        return None
    known_types = {data_type.value for data_type in DataType}
    if (
        len(set(failed)) != len(failed)
        or len(set(selected)) != len(selected)
        or any(value not in known_types for value in failed)
        or any(value not in known_types for value in selected)
    ):
        return None
    if not set(failed).issubset(set(selected)):
        return None
    try:
        from config.data_download_config import DAILY_UPDATE_DATA_TYPES

        canonical_order = [data_type.value for data_type in DAILY_UPDATE_DATA_TYPES]
    except (ImportError, AttributeError, TypeError, ValueError):
        return None
    # Explicit technical requests still support narrow retries outside the default scope.
    canonical_order.append(DataType.STOCK_TECHNICAL.value)
    ordered_failed = [value for value in canonical_order if value in set(failed)]
    if len(ordered_failed) != len(failed):
        return None
    original_raw = metadata.get("data_types")
    if not isinstance(original_raw, list):
        return None
    original = [str(value).strip() for value in original_raw]
    if (
        not original
        or len(set(original)) != len(original)
        or any(value not in known_types for value in original)
        or set(original) != set(selected)
    ):
        return None
    original = [value for value in canonical_order if value in set(original)] + [
        value for value in original if value not in canonical_order
    ]
    data_collection.setdefault("retry_original_data_types", original)
    data_collection.setdefault(
        "retry_original_force_download", bool(metadata.get("force_download", False))
    )
    metadata["data_types"] = ordered_failed
    # A failed snapshot may already have a partial/empty file.  A targeted
    # retry must force the provider call instead of treating that file as done.
    metadata["force_download"] = True
    data_collection["retry_scope"] = ordered_failed
    data_collection["retry_scope_source"] = "blocking_failed_types"
    data_collection["retry_scope_mode"] = "targeted"
    return ordered_failed


def _restore_full_daily_retry_scope(task: DataUpdateTask) -> None:
    """Restore the original request after a targeted retry loses certainty."""
    data_collection = task.metadata.get("data_collection")
    if not isinstance(data_collection, dict):
        return
    original_raw = data_collection.get("retry_original_data_types")
    if not isinstance(original_raw, list) or not original_raw:
        return
    original = [str(value).strip() for value in original_raw]
    known_types = {data_type.value for data_type in DataType}
    if any(not value or value not in known_types for value in original):
        return
    try:
        from config.data_download_config import DAILY_UPDATE_DATA_TYPES

        canonical_order = [data_type.value for data_type in DAILY_UPDATE_DATA_TYPES]
        original = [value for value in canonical_order if value in set(original)] + [
            value for value in original if value not in canonical_order
        ]
    except (ImportError, AttributeError, TypeError, ValueError):
        return
    task.metadata["data_types"] = original
    task.metadata["force_download"] = bool(
        data_collection.get("retry_original_force_download", False)
    )
    data_collection["retry_scope_mode"] = "full_conservative"


def _persist_task_history(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> None:
    persist: object = getattr(scheduler, "persist_task_history", None)
    if callable(persist):
        persist(task)
        return
    scheduler._persist_task_history(task)  # noqa: SLF001 - compatibility with existing scheduler fakes


def _get_task_handler(
    scheduler: _LegacySchedulerRunnerHost, task_type: DataUpdateTaskType
) -> TaskHandler | None:
    get_handler: object = getattr(scheduler, "get_task_handler", None)
    if callable(get_handler):
        handler = get_handler(task_type)
        return cast(TaskHandler | None, handler)
    handlers: object = getattr(scheduler, "_task_handlers", {})  # noqa: SLF001 - compatibility with existing scheduler fakes
    get: object = getattr(handlers, "get", None)
    if callable(get):
        handler = get(task_type)
        return cast(TaskHandler | None, handler)
    return None


def expire_timed_out_running_tasks(scheduler: _LegacySchedulerRunnerHost) -> list[DataUpdateTask]:
    now = datetime.datetime.now()
    expired = []
    running = getattr(scheduler, "running_tasks", {})
    default_timeout = int(getattr(getattr(scheduler, "config", None), "task_timeout", 0) or 0)
    for task_id, task in list(running.items()):
        metadata = getattr(task, "metadata", None)
        timeout_seconds = resolve_task_timeout_seconds(
            metadata if isinstance(metadata, dict) else None,
            default_timeout=default_timeout,
        )
        if timeout_seconds <= 0:
            continue
        started_at = getattr(task, "started_at", None)
        if started_at is None:
            continue
        try:
            elapsed = (now - started_at).total_seconds()
        except (TypeError, ValueError, OverflowError):
            continue
        if elapsed <= float(timeout_seconds):
            continue

        error = f"scheduler_task_timeout:{int(elapsed)}s>{int(timeout_seconds)}s"
        task.status = scheduler.TaskStatus.FAILED
        task.completed_at = now
        task.error_message = error
        metadata = getattr(task, "metadata", None)
        if not isinstance(metadata, dict):
            metadata = {}
            task.metadata = metadata
        metadata["scheduler_timeout"] = {
            "timed_out": True,
            "timeout_seconds": int(timeout_seconds),
            "elapsed_seconds": float(elapsed),
            "checked_at": now.replace(microsecond=0).isoformat(),
            "policy": "fail_closed_no_downstream",
        }
        running.pop(task_id, None)
        scheduler.completed_tasks[task_id] = task
        _persist_task_history(scheduler, task)
        scheduler.logger.error("任务执行超时并已失败收口: %s, elapsed=%.1fs", task_id, elapsed)
        try:
            task_type = getattr(task.task_type, "value", str(task.task_type))
            write_alert_fact(
                level="error",
                source="data_update_scheduler.task",
                title="\u540e\u53f0\u4efb\u52a1\u6267\u884c\u8d85\u65f6",
                message=f"task_type={task_type}; task_id={task_id}; error={error}",
                dedupe_key=f"scheduler_task_timeout:{task_id}",
                evidence={
                    "task_id": str(task_id),
                    "task_type": task_type,
                    "error_message": error,
                    "timeout_seconds": int(timeout_seconds),
                    "elapsed_seconds": float(elapsed),
                },
            )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            scheduler.logger.debug("emit_alert_task_timeout", exc_info=True)
        expired.append(task)
    return expired


def get_runnable_tasks(
    scheduler: _LegacySchedulerRunnerHost,
    *,
    stock_price_worker_busy: bool = False,
    formal_export_worker_busy: bool = False,
) -> list[DataUpdateTask]:
    expire_timed_out_running_tasks(scheduler)
    occupied_types: set[DataUpdateTaskType] = set()
    if stock_price_worker_busy:
        occupied_types.add(DataUpdateTaskType.STOCK_PRICE)
    if formal_export_worker_busy:
        occupied_types.add(DataUpdateTaskType.TRADER_PLAN_EXPORT)
    runnable_tasks: list[DataUpdateTask] = []
    for priority in scheduler.task_queues:
        queue = scheduler.task_queues[priority]
        waiting_workers: list[DataUpdateTask] = []
        try:
            while queue and len(runnable_tasks) < scheduler.config.max_concurrent_tasks:
                task = queue.popleft()
                if _should_skip_task_for_execution_lane(scheduler, task):
                    metadata = getattr(task, "metadata", None) or {}
                    if isinstance(metadata, dict) and bool(metadata.get("lane_guard_remove_from_formal_queue")):
                        continue
                    queue.append(task)
                    break
                if task.task_type in occupied_types:
                    waiting_workers.append(task)
                    continue
                if not _are_dependencies_met(scheduler, task):
                    queue.append(task)
                    break
                runnable_tasks.append(task)
                if task.task_type in (DataUpdateTaskType.STOCK_PRICE, DataUpdateTaskType.TRADER_PLAN_EXPORT):
                    occupied_types.add(task.task_type)
        finally:
            for task in reversed(waiting_workers):
                queue.appendleft(task)
    return runnable_tasks


def _current_execution_lane() -> str:
    return str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "formal").strip() or "formal"


def _should_skip_task_for_execution_lane(
    scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask
) -> bool:
    metadata = getattr(task, "metadata", None) or {}
    if not isinstance(metadata, dict):
        return False

    required_lane = str(metadata.get("execution_lane") or "").strip()
    if not required_lane:
        return False

    current_lane = _current_execution_lane()
    if current_lane == required_lane:
        return False

    if required_lane == "research_iofast":
        try:
            from .research_iofast_runner import ResearchJobStore

            job_result = ResearchJobStore().submit(task)
            metadata["research_runner"] = dict(job_result)
            metadata["lane_guard_status"] = "research_runner_enqueued"
            metadata["lane_guard_remove_from_formal_queue"] = True
            _persist_task_history(scheduler, task)
            return True
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            metadata["lane_guard_handoff_error"] = str(exc)

    metadata["lane_guard_status"] = "deferred"
    metadata["lane_guard_reason"] = "execution_lane_mismatch"
    metadata["lane_guard_required"] = required_lane
    metadata["lane_guard_current"] = current_lane
    metadata["lane_guard_preferred_container"] = str(
        metadata.get("preferred_container") or ""
    ).strip()
    metadata["lane_guard_checked_at"] = datetime.datetime.now(
        datetime.timezone.utc
    ).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    try:
        _persist_task_history(scheduler, task)
    except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
        pass
    scheduler.logger.info(
        "任务因 execution_lane 不匹配而延后: %s (%s), required=%s current=%s preferred=%s",
        getattr(task, "task_id", ""),
        getattr(task, "task_type", ""),
        required_lane,
        current_lane,
        metadata.get("lane_guard_preferred_container") or "",
    )
    return True


def start_task_execution(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> Future[object]:
    task.status = scheduler.TaskStatus.RUNNING
    task.started_at = datetime.datetime.now()
    scheduler.running_tasks[task.task_id] = task
    _persist_task_history(scheduler, task)
    return scheduler.executor.submit(execute_task, scheduler, task)


def execute_task(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> None:
    logger = scheduler.logger
    logger.info("开始执行任务: %s (%s)", task.task_id, task.task_type)
    # 使用 TaskContext 作为通用上下文载体，将 trace_id 放入 metadata 中
    trace_id = generate_trace_id()
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": trace_id})
    handler = _get_task_handler(scheduler, task.task_type)
    completion_committed = False
    post_success = None
    try:
        _trigger_callbacks(scheduler, "on_task_start", task, context)
        if handler:
            # 统一数据就绪性门禁：对会影响生产决策的 consumer 任务 fail-fast
            run_data_update_task_preflight(scheduler=scheduler, task=task, context=context)
            handler(task, context)
            post_success = context.metadata.get("stock_price_post_success")
            publish = task.task_type == DataUpdateTaskType.STOCK_PRICE and callable(post_success)
            # Share the watchdog lock only for collection tasks that will publish.
            with scheduler.lock if publish else nullcontext():
                if task.timed_out:
                    logger.warning("任务已被超时收口，忽略迟到完成结果: %s", task.task_id)
                    return
                if task.status != scheduler.TaskStatus.SKIPPED:
                    task.status = scheduler.TaskStatus.COMPLETED
                task.completed_at = datetime.datetime.now()
                if publish and task.status == scheduler.TaskStatus.COMPLETED:
                    scheduler.persist_task_history(task, strict=True)
                    scheduler.running_tasks.pop(task.task_id, None)
                    scheduler.completed_tasks[task.task_id] = task
                    completion_committed = True
            if task.status == scheduler.TaskStatus.SKIPPED:
                logger.warning(
                    "任务按门禁跳过: %s, reason=%s",
                    task.task_id,
                    task.metadata.get("scheduler_skip_reason")
                    if isinstance(task.metadata, dict)
                    else "",
                )
            else:
                logger.info("任务完成: %s", task.task_id)
        else:
            task.status = scheduler.TaskStatus.FAILED
            task.error_message = f"未知的任务类型: {task.task_type}"
            logger.error(task.error_message)
        _trigger_callbacks(scheduler, "on_task_complete", task, context)
        _process_dependent_tasks(scheduler, task)
        if not completion_committed:
            scheduler.running_tasks.pop(task.task_id, None)
            scheduler.completed_tasks[task.task_id] = task
            _persist_task_history(scheduler, task)
        # Plan B: emit a facts-only alert when a task ends FAILED (including unknown handler path).
        try:
            status = getattr(task.status, "value", str(task.status)).lower()
            if status in {"failed", "error"}:
                task_type = getattr(task.task_type, "value", str(task.task_type))
                write_alert_fact(
                    level="error",
                    source="data_update_scheduler.task",
                    title="\u540e\u53f0\u4efb\u52a1\u5931\u8d25",
                    message=f"task_type={task_type}; task_id={task.task_id}; error={task.error_message}",
                    dedupe_key=f"scheduler_task_failed:{task.task_id}",
                    evidence={
                        "task_id": task.task_id,
                        "task_type": task_type,
                        "error_message": task.error_message,
                        "trace_id": trace_id,
                    },
                )
            elif (
                status == "skipped"
                and isinstance(task.metadata, dict)
                and bool(task.metadata.get("skip_downstream"))
                and str(task.metadata.get("scheduler_skip_reason") or "").strip()
            ):
                task_type = getattr(task.task_type, "value", str(task.task_type))
                skip_reason = str(task.metadata.get("scheduler_skip_reason") or "").strip()
                write_alert_fact(
                    level="warning",
                    source="data_update_scheduler.task",
                    title="后台任务跳过并阻断下游",
                    message=f"task_type={task_type}; task_id={task.task_id}; reason={skip_reason}",
                    dedupe_key=f"scheduler_task_skipped_downstream:{task.task_id}",
                    evidence={
                        "task_id": task.task_id,
                        "task_type": task_type,
                        "skip_reason": skip_reason,
                        "skip_downstream": True,
                        "trace_id": trace_id,
                    },
                )
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            logger.debug("emit_alert_task_failed", exc_info=True)
    except SCHEDULER_RUNNER_TASK_EXECUTION_EXCEPTIONS as e:  # pragma: no cover - 保留原兜底
        if completion_committed:
            logger.error("日更终态已提交，后续交接失败: %s, error=%s", task.task_id, e)
            return
        if task.timed_out:
            logger.warning("任务已被超时收口，忽略迟到异常结果: %s, error=%s", task.task_id, e)
            return
        logger.error("任务执行失败: %s, 错误: %s", task.task_id, e)
        task.status = scheduler.TaskStatus.FAILED
        task.error_message = str(e)
        _trigger_callbacks(scheduler, "on_task_fail", task, context)
        scheduler.running_tasks.pop(task.task_id, None)
        scheduled = _handle_task_retry(scheduler, task)
        if not scheduled:
            # Persist final failure for observability and emit alert SSOT (best-effort).
            try:
                task.completed_at = datetime.datetime.now()
            except (RuntimeError, TypeError, ValueError, AttributeError):
                pass
            scheduler.completed_tasks[task.task_id] = task
            _persist_task_history(scheduler, task)
            try:
                task_type = getattr(task.task_type, "value", str(task.task_type))
                write_alert_fact(
                    level="error",
                    source="data_update_scheduler.task",
                    title="\u540e\u53f0\u4efb\u52a1\u5931\u8d25",
                    message=f"task_type={task_type}; task_id={task.task_id}; error={task.error_message}",
                    dedupe_key=f"scheduler_task_failed:{task.task_id}",
                    evidence={
                        "task_id": task.task_id,
                        "task_type": task_type,
                        "error_message": task.error_message,
                        "trace_id": trace_id,
                    },
                )
            except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
                logger.debug("emit_alert_task_failed_final", exc_info=True)
    else:
        if completion_committed and callable(post_success):
            try:
                post_success()
            except SCHEDULER_RUNNER_CALLBACK_EXCEPTIONS as e:
                logger.warning("日更收尾失败: %s, error=%s", task.task_id, e)


def _trigger_callbacks(
    scheduler: _LegacySchedulerRunnerHost, event: str, task: DataUpdateTask, context: TaskContext
) -> None:
    callbacks = scheduler.task_callbacks.get(event, [])
    for callback in callbacks:
        try:
            callback(task, context)
        except SCHEDULER_RUNNER_CALLBACK_EXCEPTIONS as e:
            scheduler.logger.warning("回调执行失败: %s, 错误: %s", event, e)


def _handle_task_retry(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> bool:
    """Return True if a retry was scheduled, False otherwise."""
    if scheduler.config.enable_retry and task.retry_count < task.max_retries:
        retry_scope = _prepare_reliable_daily_retry_scope(task)
        if retry_scope is None:
            _restore_full_daily_retry_scope(task)
        task.retry_count += 1
        retry_scheduled_at = datetime.datetime.now(datetime.timezone.utc)
        next_retry_at = retry_scheduled_at + datetime.timedelta(
            seconds=float(scheduler.config.retry_delay)
        )
        task.status = scheduler.TaskStatus.PENDING
        task.metadata["retry_scheduled"] = True
        task.metadata["retry_scheduled_at"] = retry_scheduled_at.replace(
            microsecond=0
        ).isoformat().replace("+00:00", "Z")
        task.metadata["next_retry_at"] = next_retry_at.replace(
            microsecond=0
        ).isoformat().replace("+00:00", "Z")
        scheduler.logger.info(
            "任务重试: %s, 重试次数: %d/%d, retry_delay=%s",
            task.task_id,
            task.retry_count,
            task.max_retries,
            scheduler.config.retry_delay,
        )
        if retry_scope is not None:
            scheduler.logger.info(
                "每日数据任务采用定向重试: %s, data_types=%s",
                task.task_id,
                retry_scope,
            )
        # Persist the pending retry immediately. Otherwise a failed task remains
        # visible as running until the timer fires, blocking health checks with a
        # stale snapshot and obscuring the actual retry state.
        _persist_task_history(scheduler, task)
        threading.Timer(scheduler.config.retry_delay, _retry_task, args=[scheduler, task]).start()
        return True
    else:
        scheduler.logger.warning("任务重试达到上限或重试未启用: %s", task.task_id)


    return False


def _retry_task(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> None:
    with scheduler.lock:
        if scheduler.pending_workflow_tasks.get(task.task_id) is task:
            scheduler.pending_workflow_tasks.pop(task.task_id)
        task.status = scheduler.TaskStatus.PENDING
        task.error_message = None
        task.metadata["retry_scheduled"] = False
        task.metadata.pop("next_retry_at", None)
        enqueue_task(scheduler, task)
        scheduler.logger.info("任务已重新入队: %s", task.task_id)
    _persist_task_history(scheduler, task)


def _process_dependent_tasks(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> None:
    # Allow upstream tasks to explicitly abort downstream execution (e.g. daily_workflow
    # data_collection on non-trading days). This prevents noisy failures and SSOT pollution.
    try:
        md = getattr(task, "metadata", None) or {}
        if isinstance(md, dict) and bool(md.get("skip_downstream")):
            return
    except (RuntimeError, TypeError, ValueError, AttributeError):
        pass
    for dependent_task_id in task.dependent_tasks:
        dependent_task = scheduler.pending_workflow_tasks.get(dependent_task_id)
        if dependent_task and _are_dependencies_met(scheduler, dependent_task):
            enqueue_task(scheduler, dependent_task)
            scheduler.pending_workflow_tasks.pop(dependent_task_id, None)


def _are_dependencies_met(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> bool:
    if not task.depends_on:
        return True
    for dep_id in task.depends_on:
        if dep_id in scheduler.running_tasks or dep_id in scheduler.completed_tasks:
            continue
        return False
    return True


@overload
def enqueue_task(scheduler: _LegacySchedulerRunnerHost, task: DataUpdateTask) -> None: ...


@overload
def enqueue_task(scheduler: object, task: DataUpdateTask) -> None: ...


def enqueue_task(scheduler: object, task: DataUpdateTask) -> None:
    host = cast(_LegacySchedulerRunnerHost, scheduler)
    queue = host.task_queues.get(task.priority)
    if queue is not None:
        queue.append(task)
        host.logger.info(
            "任务入队: %s (%s), 优先级: %s",
            task.task_id,
            task.task_type,
            task.priority,
        )
    else:
        host.logger.error("未知的任务优先级: %s", task.priority)


__all__ = [
    "expire_timed_out_running_tasks",
    "get_runnable_tasks",
    "start_task_execution",
    "execute_task",
    "enqueue_task",
    "_should_skip_task_for_execution_lane",
]

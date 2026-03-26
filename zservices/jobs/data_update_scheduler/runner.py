"""调度器执行/重试逻辑拆分，实现保持不变。"""

from __future__ import annotations

import datetime
import threading

from share.tasks.task_scheduler import TaskContext
from zinfra.base.audit import generate_trace_id
from zservices.preflight.data_update_scheduler_preflight import run_data_update_task_preflight
from zservices.governance.alerting.alert_ssot import write_alert_fact


def get_runnable_tasks(scheduler) -> list:
    runnable_tasks = []
    for priority in scheduler.task_queues:
        queue = scheduler.task_queues[priority]
        while queue and len(runnable_tasks) < scheduler.config.max_concurrent_tasks:
            task = queue.popleft()
            if _are_dependencies_met(scheduler, task):
                runnable_tasks.append(task)
            else:
                queue.append(task)
                break
    return runnable_tasks


def start_task_execution(scheduler, task) -> None:
    task.status = scheduler.TaskStatus.RUNNING
    task.started_at = datetime.datetime.now()
    scheduler.running_tasks[task.task_id] = task
    scheduler._persist_task_history(task)
    scheduler.executor.submit(execute_task, scheduler, task)


def execute_task(scheduler, task) -> None:
    logger = scheduler.logger
    logger.info(f"开始执行任务: {task.task_id} ({task.task_type})")
    # 使用 TaskContext 作为通用上下文载体，将 trace_id 放入 metadata 中
    trace_id = generate_trace_id()
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": trace_id})
    handler = scheduler._task_handlers.get(task.task_type)
    try:
        _trigger_callbacks(scheduler, "on_task_start", task, context)
        if handler:
            # 统一数据就绪性门禁：对会影响生产决策的 consumer 任务 fail-fast
            run_data_update_task_preflight(scheduler=scheduler, task=task, context=context)
            handler(task, context)
            task.status = scheduler.TaskStatus.COMPLETED
            task.completed_at = datetime.datetime.now()
            logger.info(f"任务完成: {task.task_id}")
        else:
            task.status = scheduler.TaskStatus.FAILED
            task.error_message = f"未知的任务类型: {task.task_type}"
            logger.error(task.error_message)
        _trigger_callbacks(scheduler, "on_task_complete", task, context)
        _process_dependent_tasks(scheduler, task)
        scheduler.running_tasks.pop(task.task_id, None)
        scheduler.completed_tasks[task.task_id] = task
        scheduler._persist_task_history(task)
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
        except Exception:
            logger.debug("emit_alert_task_failed", exc_info=True)
    except Exception as e:  # pragma: no cover - 保留原兜底
        logger.error(f"任务执行失败: {task.task_id}, 错误: {e}")
        task.status = scheduler.TaskStatus.FAILED
        task.error_message = str(e)
        _trigger_callbacks(scheduler, "on_task_fail", task, context)
        scheduler.running_tasks.pop(task.task_id, None)
        scheduled = _handle_task_retry(scheduler, task)
        if not scheduled:
            # Persist final failure for observability and emit alert SSOT (best-effort).
            try:
                task.completed_at = datetime.datetime.now()
            except Exception:
                pass
            scheduler.completed_tasks[task.task_id] = task
            scheduler._persist_task_history(task)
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
            except Exception:
                logger.debug("emit_alert_task_failed_final", exc_info=True)


def _trigger_callbacks(scheduler, event: str, task, context: TaskContext) -> None:
    callbacks = scheduler.task_callbacks.get(event, [])
    for callback in callbacks:
        try:
            callback(task, context)
        except Exception as e:
            scheduler.logger.warning(f"回调执行失败: {event}, 错误: {e}")


def _handle_task_retry(scheduler, task) -> bool:
    """Return True if a retry was scheduled, False otherwise."""
    if scheduler.config.enable_retry and task.retry_count < task.max_retries:
        task.retry_count += 1
        scheduler.logger.info(
            f"任务重试: {task.task_id}, 重试次数: {task.retry_count}/{task.max_retries}, "
            f"{scheduler.config.retry_delay=}"
        )
        threading.Timer(scheduler.config.retry_delay, _retry_task, args=[scheduler, task]).start()
        return True
    else:
        scheduler.logger.warning(f"任务重试达到上限或重试未启用: {task.task_id}")


    return False


def _retry_task(scheduler, task) -> None:
    with scheduler.lock:
        task.status = scheduler.TaskStatus.PENDING
        task.error_message = None
        enqueue_task(scheduler, task)
        scheduler.logger.info(f"任务已重新入队: {task.task_id}")
    scheduler._persist_task_history(task)


def _process_dependent_tasks(scheduler, task) -> None:
    # Allow upstream tasks to explicitly abort downstream execution (e.g. daily_workflow
    # data_collection on non-trading days). This prevents noisy failures and SSOT pollution.
    try:
        md = getattr(task, "metadata", None) or {}
        if isinstance(md, dict) and bool(md.get("skip_downstream")):
            return
    except Exception:
        pass
    for dependent_task_id in task.dependent_tasks:
        dependent_task = scheduler.pending_workflow_tasks.get(dependent_task_id)
        if dependent_task and _are_dependencies_met(scheduler, dependent_task):
            enqueue_task(scheduler, dependent_task)
            scheduler.pending_workflow_tasks.pop(dependent_task_id, None)


def _are_dependencies_met(scheduler, task) -> bool:
    if not task.depends_on:
        return True
    for dep_id in task.depends_on:
        if dep_id in scheduler.running_tasks or dep_id in scheduler.completed_tasks:
            continue
        return False
    return True


def enqueue_task(scheduler, task) -> None:
    queue = scheduler.task_queues.get(task.priority)
    if queue is not None:
        queue.append(task)
        scheduler.logger.info(
            f"任务入队: {task.task_id} ({task.task_type}), 优先级: {task.priority}"
        )
    else:
        scheduler.logger.error(f"未知的任务优先级: {task.priority}")


__all__ = [
    "get_runnable_tasks",
    "start_task_execution",
    "execute_task",
    "enqueue_task",
]

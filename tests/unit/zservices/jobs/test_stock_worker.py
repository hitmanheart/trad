"""文件路径：tests/unit/zservices/jobs/test_stock_worker.py
文件名：test_stock_worker.py
文件职责：验证股票价格任务在超时 worker 实际退出前不启动下一次写入。
"""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event, Lock
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler import runner
from zservices.jobs.data_update_scheduler.scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


@pytest.mark.parametrize("arrives_with_first", [True, False])
def test_wait_for_download_worker_even_after_timeout(arrives_with_first):
    def task(task_id, task_type):
        return DataUpdateTask(task_id=task_id, task_type=task_type, priority=TaskPriority.HIGH)

    first = task("history", DataUpdateTaskType.STOCK_PRICE)
    daily = task("daily", DataUpdateTaskType.STOCK_PRICE)
    read = task("unrelated", DataUpdateTaskType.NEWS_DATA)
    first_started = Event()
    release_first = Event()
    read_started = Event()
    daily_started = Event()
    calls = []

    def handler(value, _context):
        calls.append(value.task_id)
        if value is first:
            first_started.set()
            if not release_first.wait(4):
                raise RuntimeError("probe did not release its first worker")
        elif value is daily:
            daily_started.set()
        else:
            read_started.set()

    queue = deque([first, daily, read] if arrives_with_first else [first])
    with ThreadPoolExecutor(max_workers=3) as executor, patch.object(
        runner, "run_data_update_task_preflight"
    ), patch.object(runner, "write_alert_fact"):
        scheduler = SimpleNamespace(
            TaskStatus=TaskStatus, lock=Lock(), executor=executor,
            _stock_price_worker=None, task_queues={TaskPriority.HIGH: queue},
            config=SimpleNamespace(max_concurrent_tasks=3, task_timeout=60, enable_retry=False),
            get_task_handler=lambda _type: handler, persist_task_history=lambda _task: None,
            running_tasks={}, completed_tasks={}, task_callbacks={}, pending_workflow_tasks={},
            logger=SimpleNamespace(info=lambda *_: None, warning=lambda *_: None,
                                   error=lambda *_: None, debug=lambda *_: None),
        )
        dispatch = DataUpdateSchedulerCoreMixin._process_task_queues
        try:
            dispatch(scheduler)
            assert first_started.wait(2)
            if not arrives_with_first:
                queue.extend([daily, read])
            dispatch(scheduler)
            assert read_started.wait(2)
            assert daily.status == TaskStatus.PENDING and list(queue) == [daily]
            first.started_at = datetime.now() - timedelta(seconds=120)
            dispatch(scheduler)
            assert first.timed_out and first.status == TaskStatus.FAILED
            assert first.task_id not in scheduler.running_tasks
            assert daily.status == TaskStatus.PENDING and list(queue) == [daily]
            assert not daily_started.is_set()
            release_first.set()
            scheduler._stock_price_worker.result(timeout=2)
            dispatch(scheduler)
            assert daily_started.wait(2)
            scheduler._stock_price_worker.result(timeout=2)
            assert daily.status == TaskStatus.COMPLETED
            assert calls.count(daily.task_id) == 1
        finally:
            release_first.set()

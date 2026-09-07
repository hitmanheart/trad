"""
文件路径：tests/unit/zservices/jobs/test_scheduler_retired_data_handlers.py
文件名：test_scheduler_retired_data_handlers.py
文件职责：验证旧数据任务保留兼容入口但不会把空操作误报为完成或触发下游。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import (
    DataUpdateSchedulerHandlersMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


@pytest.mark.parametrize(
    ("method_name", "task_type", "expected_reason"),
    [
        (
            "_handle_share_capital_update",
            DataUpdateTaskType.SHARE_CAPITAL,
            "share_capital_is_managed_by_unified_daily_download",
        ),
        (
            "_handle_news_data_update",
            DataUpdateTaskType.NEWS_DATA,
            "news_policy_excluded_from_data_downloader",
        ),
        (
            "_handle_index_update",
            DataUpdateTaskType.INDEX_DATA,
            "index_data_is_managed_by_unified_daily_download",
        ),
        (
            "_handle_financial_data_update",
            DataUpdateTaskType.FINANCIAL_DATA,
            "financial_data_is_managed_by_unified_download",
        ),
        (
            "_handle_daily_basic_update",
            DataUpdateTaskType.DAILY_BASIC,
            "daily_basic_is_managed_by_daily_workflow",
        ),
    ],
)
def test_retired_data_handler_is_skipped_without_downstream(
    method_name: str,
    task_type: DataUpdateTaskType,
    expected_reason: str,
) -> None:
    host = object.__new__(DataUpdateSchedulerHandlersMixin)
    task = DataUpdateTask(task_id=f"retired-{task_type.value}", task_type=task_type)
    context = SimpleNamespace(metadata={"trace_id": "trace-retired"})

    getattr(host, method_name)(task, context)

    assert task.status == TaskStatus.SKIPPED
    assert task.metadata["scheduler_skip_reason"] == expected_reason
    assert task.metadata["skip_downstream"] is True
    assert task.error_message is None

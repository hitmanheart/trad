"""
文件路径：zui/services/data_management_operations.py
文件名：data_management_operations.py
文件职责：为 Web UI 数据管理页面提供数据、任务和交易日相关操作 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from typing import Any


def DataOperationService(*args: Any, **kwargs: Any) -> Any:
    from zservices.data.data_operation_service import DataOperationService as _DataOperationService

    return _DataOperationService(*args, **kwargs)


def execute_daily_data_update(*args: Any, **kwargs: Any) -> Any:
    from zservices.jobs.unified_data_download_job import execute_daily_data_update as _execute_daily_data_update

    return _execute_daily_data_update(*args, **kwargs)


def get_calendar_service() -> Any:
    from zservices.trading.calendar_service import get_calendar_service as _get_calendar_service

    return _get_calendar_service()


def get_task_queue_manager() -> Any:
    from zservices.jobs.task_queue_manager import get_task_queue_manager as _get_task_queue_manager

    return _get_task_queue_manager()


def get_unified_symbol_service() -> Any:
    from zservices.data.unified_symbol_service import get_unified_symbol_service as _get_unified_symbol_service

    return _get_unified_symbol_service()


def submit_task_request(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request as _submit_task_request

    return _submit_task_request(*args, **kwargs)


def try_read_task_request_receipt(*args: Any, **kwargs: Any) -> dict[str, Any] | None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        try_read_task_request_receipt as _try_read_task_request_receipt,
    )

    return _try_read_task_request_receipt(*args, **kwargs)

__all__ = [
    "DataOperationService",
    "execute_daily_data_update",
    "get_calendar_service",
    "get_task_queue_manager",
    "get_unified_symbol_service",
    "submit_task_request",
    "try_read_task_request_receipt",
]

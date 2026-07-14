"""
文件路径：zui/services/data_management_operations.py
文件名：data_management_operations.py
文件职责：为 Web UI 数据管理页面提供数据、任务和交易日相关操作 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Protocol, cast

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


class _DataOperationServiceLike(Protocol):
    def orchestrate_multi_type_data_download(self, **kwargs: object) -> JsonDict: ...


class _SymbolListResultLike(Protocol):
    symbols: list[str]


class _UnifiedSymbolServiceLike(Protocol):
    def get_index_symbols(self) -> _SymbolListResultLike: ...


class _TaskCursorLike(Protocol):
    def sort(self, *args: object, **kwargs: object) -> Iterable[Mapping[str, object]]: ...


class _TaskCollectionLike(Protocol):
    def find(self, query: object) -> _TaskCursorLike: ...


class _TaskQueueManagerLike(Protocol):
    tasks: _TaskCollectionLike

    def create_task(self, **kwargs: object) -> object: ...


class _CalendarServiceLike(Protocol):
    def is_trading_day(self, date: object) -> bool: ...


def get_data_operation_service() -> _DataOperationServiceLike:
    """返回组合根配置的唯一数据操作服务。"""
    from zservices.data.data_operation_service import (
        get_data_operation_service as _get_data_operation_service,
    )

    return cast(_DataOperationServiceLike, _get_data_operation_service())


def DataOperationService(*args: object, **kwargs: object) -> _DataOperationServiceLike:
    """旧 import surface；不再表示或创建新的服务实例。"""

    _ = args, kwargs
    return get_data_operation_service()


def execute_daily_data_update(*args: object, **kwargs: object) -> JsonDict:
    from zservices.jobs.unified_data_download_job import execute_daily_data_update as _execute_daily_data_update

    runner = cast(Callable[..., object], _execute_daily_data_update)
    return _dict_or_empty(runner(*args, **kwargs))


def get_calendar_service() -> _CalendarServiceLike:
    from zservices.trading.calendar_service import get_calendar_service as _get_calendar_service

    getter = cast(Callable[[], _CalendarServiceLike], _get_calendar_service)
    return getter()


def get_task_queue_manager() -> _TaskQueueManagerLike:
    from zservices.jobs.task_queue_manager import resolve_task_queue_manager

    return cast(_TaskQueueManagerLike, resolve_task_queue_manager())


def get_unified_symbol_service() -> _UnifiedSymbolServiceLike:
    from zservices.data.unified_symbol_service import get_unified_symbol_service as _get_unified_symbol_service

    getter = cast(Callable[[], _UnifiedSymbolServiceLike], _get_unified_symbol_service)
    return getter()


def submit_task_request(*args: object, **kwargs: object) -> JsonDict:
    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request as _submit_task_request

    submit = cast(Callable[..., object], _submit_task_request)
    return _dict_or_empty(submit(*args, **kwargs))


def try_read_task_request_receipt(*args: object, **kwargs: object) -> JsonDict | None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        try_read_task_request_receipt as _try_read_task_request_receipt,
    )

    reader = cast(Callable[..., object], _try_read_task_request_receipt)
    receipt = reader(*args, **kwargs)
    return _dict_or_empty(receipt) if isinstance(receipt, dict) else None


def get_task_request_execution_status(*args: object, **kwargs: object) -> JsonDict | None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        get_task_request_execution_status as _get_task_request_execution_status,
    )

    reader = cast(Callable[..., object], _get_task_request_execution_status)
    status = reader(*args, **kwargs)
    return _dict_or_empty(status) if isinstance(status, dict) else None

__all__ = [
    "DataOperationService",
    "execute_daily_data_update",
    "get_data_operation_service",
    "get_calendar_service",
    "get_task_queue_manager",
    "get_unified_symbol_service",
    "submit_task_request",
    "try_read_task_request_receipt",
    "get_task_request_execution_status",
]

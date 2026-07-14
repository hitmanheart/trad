"""
文件路径：zui/services/trading_plan_operations.py
文件名：trading_plan_operations.py
文件职责：为交易计划页面提供任务请求、账本、交易日和策略参数 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol, cast

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


class _CalendarServiceLike(Protocol):
    def get_trading_dates(self, *args: object, **kwargs: object) -> list[str]: ...


def AccountLedger(*args: object, **kwargs: object) -> object:
    from zservices.accounting.account_ledger import AccountLedger as _AccountLedger

    factory = cast(Callable[..., object], _AccountLedger)
    return factory(*args, **kwargs)


def derive_policy_params(*args: object, **kwargs: object) -> object:
    from zservices.trading.trading_policy_service import derive_policy_params as _derive_policy_params

    derive = cast(Callable[..., object], _derive_policy_params)
    return derive(*args, **kwargs)


def get_calendar_service() -> _CalendarServiceLike:
    from zservices.trading.calendar_service import get_calendar_service as _get_calendar_service

    getter = cast(Callable[[], _CalendarServiceLike], _get_calendar_service)
    return getter()


def resolve_history_dir() -> Path:
    from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir as _resolve_history_dir

    return Path(_resolve_history_dir())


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
    "AccountLedger",
    "derive_policy_params",
    "get_calendar_service",
    "resolve_history_dir",
    "submit_task_request",
    "try_read_task_request_receipt",
    "get_task_request_execution_status",
]

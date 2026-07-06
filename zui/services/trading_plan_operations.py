"""
文件路径：zui/services/trading_plan_operations.py
文件名：trading_plan_operations.py
文件职责：为交易计划页面提供任务请求、账本、交易日和策略参数 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def AccountLedger(*args: Any, **kwargs: Any) -> Any:
    from zservices.accounting.account_ledger import AccountLedger as _AccountLedger

    return _AccountLedger(*args, **kwargs)


def derive_policy_params(*args: Any, **kwargs: Any) -> Any:
    from zservices.trading.trading_policy_service import derive_policy_params as _derive_policy_params

    return _derive_policy_params(*args, **kwargs)


def get_calendar_service() -> Any:
    from zservices.trading.calendar_service import get_calendar_service as _get_calendar_service

    return _get_calendar_service()


def resolve_history_dir() -> Path:
    from zservices.jobs.data_update_scheduler.defaults import resolve_history_dir as _resolve_history_dir

    return _resolve_history_dir()


def submit_task_request(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from zservices.jobs.data_update_scheduler.task_request_inbox import submit_task_request as _submit_task_request

    return _submit_task_request(*args, **kwargs)


def try_read_task_request_receipt(*args: Any, **kwargs: Any) -> dict[str, Any] | None:
    from zservices.jobs.data_update_scheduler.task_request_inbox import (
        try_read_task_request_receipt as _try_read_task_request_receipt,
    )

    return _try_read_task_request_receipt(*args, **kwargs)

__all__ = [
    "AccountLedger",
    "derive_policy_params",
    "get_calendar_service",
    "resolve_history_dir",
    "submit_task_request",
    "try_read_task_request_receipt",
]

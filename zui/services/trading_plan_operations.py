"""
文件路径：zui/services/trading_plan_operations.py
文件名：trading_plan_operations.py
文件职责：为交易计划页面提供任务请求、账本、交易日和策略参数 facade，避免页面直接依赖 zservices 实现。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol, cast

JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


class _CalendarServiceLike(Protocol):
    def get_trading_dates(self, *args: object, **kwargs: object) -> list[str]: ...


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


def resolve_current_fair25d_evidence(
    *,
    as_of_date: str,
    trader_types: Sequence[str],
    evaluation_target_source: str,
    horizon: int = 25,
    primary_reason: str = "",
) -> JsonDict:
    """Read current research evidence through the canonical trading service."""
    from zservices.trading.trading_plan_generation_service import (
        resolve_current_research_fair25d_evidence,
    )

    return _dict_or_empty(
        resolve_current_research_fair25d_evidence(
            as_of_date=as_of_date,
            trader_types=list(trader_types),
            evaluation_target_source=evaluation_target_source,
            horizon=horizon,
            primary_reason=primary_reason,
        )
    )


def current_fair25d_opportunity_bundle_path(report_path: Path) -> Path:
    """Resolve the research opportunity bundle associated with a fair25d report."""
    from zservices.preflight.candidate_opportunity_boundary_service import (
        current_fair25d_opportunity_boundary_bundle_path,
    )

    return Path(current_fair25d_opportunity_boundary_bundle_path(report_path))


def validate_formal_account_snapshot(
    *,
    snapshot: Mapping[str, object],
    as_of_date: str,
) -> str | None:
    """Validate formal snapshot provenance using the accounting reducer owner."""
    from zservices.accounting.account_snapshot_service import get_account_snapshot_service

    return get_account_snapshot_service().validate_snapshot_provenance(
        snapshot=snapshot,
        as_of_date=as_of_date,
        require_provenance=True,
    )


def load_formal_account_events() -> list[JsonDict]:
    """Load the strict formal account event ledger for read-only UI projection."""
    from zservices.accounting.account_ledger import AccountLedger

    return [_dict_or_empty(event) for event in AccountLedger().load_events()]

__all__ = [
    "current_fair25d_opportunity_bundle_path",
    "derive_policy_params",
    "get_calendar_service",
    "load_formal_account_events",
    "resolve_history_dir",
    "resolve_current_fair25d_evidence",
    "submit_task_request",
    "try_read_task_request_receipt",
    "get_task_request_execution_status",
    "validate_formal_account_snapshot",
]

"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_trading_account_cash_event.py
文件名：scheduler_trading_account_cash_event.py
文件职责：由 scheduler 单写纸面账户的人工出入金事件。
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from zservices.accounting.account_ledger import AccountLedger
from zservices.accounting.account_snapshot_service import get_account_snapshot_service

from .state_store import DataUpdateTask

JsonDict = dict[str, object]


def _metadata_dict(task: DataUpdateTask) -> JsonDict:
    return {str(key): value for key, value in task.metadata.items()}


def execute_trading_account_cash_event(task: DataUpdateTask, trace_id: str) -> bool:
    """Append one request-derived manual cash event through the canonical ledger boundary."""
    _ = trace_id
    try:
        metadata = _metadata_dict(task)
        request_id = str(metadata.get("request_id") or "").strip()
        event_type = str(metadata.get("event_type") or "").strip().lower()
        event_time = str(metadata.get("event_time") or "").strip()
        timezone_name = str(metadata.get("timezone") or "").strip()
        request_source = str(metadata.get("request_source") or "").strip()
        amount_raw = metadata.get("amount")
        if not request_id:
            raise ValueError("trading_account_cash_event_request_id_missing")
        if event_type not in {"deposit", "withdraw"}:
            raise ValueError("trading_account_cash_event_type_invalid")
        if not timezone_name:
            raise ValueError("trading_account_cash_event_timezone_missing")
        try:
            event_at = datetime.fromisoformat(event_time.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("trading_account_cash_event_time_invalid") from exc
        if event_at.tzinfo is None:
            raise ValueError("trading_account_cash_event_time_timezone_missing")
        try:
            amount = float(amount_raw) if isinstance(amount_raw, str | int | float) else 0.0
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("trading_account_cash_event_amount_invalid") from exc
        if amount <= 0.0:
            raise ValueError("trading_account_cash_event_amount_must_be_positive")

        event_id = f"manual_cash:{request_id}"
        AccountLedger().append_event(
            {
                "event_id": event_id,
                "event_time": event_time,
                "type": event_type,
                "payload": {
                    "amount": amount,
                    "source_request_id": request_id,
                    "request_source": request_source,
                },
                "timezone": timezone_name,
            }
        )
        # The ledger append is durable truth, but this task is not complete
        # until the same event is materialized into the formal read model.
        business_day = event_at.astimezone(ZoneInfo(timezone_name)).date().isoformat()
        account_config = get_account_snapshot_service().try_build_account_config(
            as_of_date=business_day,
        )
        if account_config is None:
            task.metadata["trading_account_cash_event"] = {
                "status": "pending_snapshot",
                "event_id": event_id,
                "event_type": event_type,
                "event_time": event_time,
                "amount": amount,
            }
            task.error_message = "trading_account_cash_event_snapshot_materialize_failed"
            return False
        task.metadata["trading_account_cash_event"] = {
            "status": "recorded",
            "event_id": event_id,
            "event_type": event_type,
            "event_time": event_time,
            "amount": amount,
            "snapshot_as_of_date": business_day,
        }
        return True
    except (OSError, TypeError, ValueError) as exc:
        task.error_message = str(exc)
        return False


__all__ = ["execute_trading_account_cash_event"]

"""
File path: zservices/jobs/data_update_scheduler/margin_retry_timing.py
File name: margin_retry_timing.py
Responsibility: Resolve the governed margin-data publish window without I/O.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo


class MarginCalendarLike(Protocol):
    def get_trading_dates(self, start_date: str, end_date: str) -> list[str]: ...


MARGIN_RETRY_TZ = ZoneInfo("Asia/Shanghai")
MARGIN_RETRY_FIRST_ATTEMPT_TIME = time(hour=8, minute=45)
MARGIN_RETRY_SECOND_ATTEMPT_DELAY = timedelta(hours=1)
MARGIN_RETRY_MIN_DELAY = timedelta(minutes=15)
_CALENDAR_LOOKUP_EXCEPTIONS = (
    OSError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)


def resolve_margin_publish_ready_local(
    *,
    calendar: MarginCalendarLike,
    trade_date: str,
) -> datetime | None:
    """Return the first governed local margin publish window after a trade date."""

    raw_trade_date = str(trade_date or "").strip()
    if not raw_trade_date:
        return None
    try:
        parsed_trade_date = datetime.strptime(raw_trade_date, "%Y-%m-%d").date()
    except ValueError:
        return None
    try:
        trading_days = calendar.get_trading_dates(
            raw_trade_date,
            (parsed_trade_date + timedelta(days=10)).isoformat(),
        )
    except _CALENDAR_LOOKUP_EXCEPTIONS:
        trading_days = []
    next_trading_day = next(
        (
            str(day).strip()
            for day in trading_days
            if str(day).strip() > raw_trade_date
        ),
        "",
    )
    if not next_trading_day:
        return None
    else:
        try:
            next_day = datetime.strptime(next_trading_day, "%Y-%m-%d").date()
        except ValueError:
            return None
    return datetime.combine(
        next_day,
        MARGIN_RETRY_FIRST_ATTEMPT_TIME,
        tzinfo=MARGIN_RETRY_TZ,
    )


__all__ = [
    "MARGIN_RETRY_FIRST_ATTEMPT_TIME",
    "MARGIN_RETRY_MIN_DELAY",
    "MARGIN_RETRY_SECOND_ATTEMPT_DELAY",
    "MARGIN_RETRY_TZ",
    "resolve_margin_publish_ready_local",
]

"""
文件路径: zservices/calendar_service.py
文件名: calendar_service.py
主要功能: 迁移期 shim：恢复 legacy 导入面 `zservices.calendar_service`，
薄转发到 `zservices.trading.calendar_service`。
"""

from __future__ import annotations

from zservices.trading.calendar_service import (  # noqa: F401
    CalendarSource,
    TradingCalendarService,
    TradingDaysResult,
    get_calendar_service,
)

__all__ = [
    "CalendarSource",
    "TradingCalendarService",
    "TradingDaysResult",
    "get_calendar_service",
]

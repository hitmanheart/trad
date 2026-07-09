"""
文件路径：zservices/preflight/coverage_readiness/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/coverage_readiness 子域的 canonical 入口；
- 统一收口 trading calendar readiness 与 local stock daily coverage 的 import surface；
- 不改变任何数据检查、失败语义或输出结构。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready
from zservices.preflight.local_data_coverage_service import (
    ensure_local_stock_daily_covers_trading_day_window,
)


def ensure_coverage_readiness(*, kind: str, **kwargs: object) -> object:
    normalized = str(kind or "").strip().lower()
    if normalized == "trading_calendar":
        return cast(Callable[..., object], ensure_trading_calendar_ready)(**kwargs)
    if normalized == "local_stock_daily_coverage":
        return cast(Callable[..., object], ensure_local_stock_daily_covers_trading_day_window)(**kwargs)
    raise ValueError(f"unsupported_coverage_readiness_kind:{kind}")


__all__ = [
    "ensure_coverage_readiness",
    "ensure_local_stock_daily_covers_trading_day_window",
    "ensure_trading_calendar_ready",
]

"""
文件路径：share/utils/utc_time.py
文件名：utc_time.py
文件职责：提供跨层复用的 timezone-aware UTC 当前时间纯函数。
"""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    """返回 timezone-aware 的当前 UTC 时间。"""
    return datetime.now(timezone.utc)

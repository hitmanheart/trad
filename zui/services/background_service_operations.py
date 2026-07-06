"""
文件路径：zui/services/background_service_operations.py
文件名：background_service_operations.py
文件职责：为 Web UI 页面提供后台服务管理 facade，避免页面直接依赖 zservices.services 实现。
"""

from __future__ import annotations

from typing import Any


def get_service_manager() -> Any:
    from zservices.services.background_service_manager import get_service_manager as _get_service_manager

    return _get_service_manager()

__all__ = ["get_service_manager"]

"""
文件路径：zui/services/background_service_operations.py
文件名：background_service_operations.py
文件职责：为 Web UI 页面提供后台服务管理 facade，避免页面直接依赖 zservices.services 实现。
"""

from __future__ import annotations

from typing import Protocol, cast


class _BackgroundServiceManagerLike(Protocol):
    def get_all_services_status(self) -> object: ...


def get_service_manager() -> _BackgroundServiceManagerLike:
    from zservices.services.background_service_manager import resolve_background_service_manager

    return cast(_BackgroundServiceManagerLike, resolve_background_service_manager())

__all__ = ["get_service_manager"]

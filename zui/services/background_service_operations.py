"""
文件路径：zui/services/background_service_operations.py
文件名：background_service_operations.py
文件职责：为 Web UI 页面提供后台服务管理 facade，避免页面直接依赖 zservices.services 实现。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class _BackgroundServiceManagerLike(Protocol):
    def get_all_services_status(self) -> object: ...


_service_manager_provider: Callable[[], _BackgroundServiceManagerLike] | None = None


def configure_service_manager(provider: Callable[[], _BackgroundServiceManagerLike]) -> None:
    """Configure the UI read-model provider from the Web composition entrypoint."""
    global _service_manager_provider
    _service_manager_provider = provider


def get_service_manager() -> _BackgroundServiceManagerLike:
    provider = _service_manager_provider
    if provider is None:
        raise RuntimeError("Web UI 后台服务管理器尚未初始化")
    return provider()


def clear_configured_service_manager_for_tests() -> None:
    """Clear the UI provider for test isolation only."""
    global _service_manager_provider
    _service_manager_provider = None

__all__ = [
    "clear_configured_service_manager_for_tests",
    "configure_service_manager",
    "get_service_manager",
]

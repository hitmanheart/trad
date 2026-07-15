"""
文件路径：zinfra/web_performance/di_lifecycle.py
文件名：di_lifecycle.py
文件职责：集中管理 web_performance 兼容 getter 的主 DI 容器生命周期解析，避免各模块自建进程单例。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol, TypeVar, cast

from zinfra.di.container import LifecycleScope

T = TypeVar("T")


class _ContainerLike(Protocol):
    def try_resolve(self, key: str) -> object | None: ...

    def register_factory(
        self,
        key: str,
        factory: Callable[[object], object],
        *,
        scope: LifecycleScope,
        allow_override: bool = False,
    ) -> None: ...

    def resolve(self, key: str) -> object: ...


_container_provider: Callable[[], _ContainerLike] | None = None
_REGISTRY_LOCK = threading.RLock()


def configure_web_performance_container(
    provider: Callable[[], _ContainerLike],
) -> None:
    """Configure the DI container provider from the sole composition root."""
    global _container_provider
    _container_provider = provider


def clear_configured_web_performance_container_for_tests() -> None:
    """Clear the configured provider for test isolation only."""
    global _container_provider
    _container_provider = None


def _require_configured_container() -> _ContainerLike:
    provider = _container_provider
    if provider is None:
        raise RuntimeError(
            "web_performance DI 尚未由组合根配置；请先调用 "
            "bootstrap_app_services.register_di_lifecycle_services()"
        )
    return provider()


def get_or_register_container_singleton(
    key: str,
    factory: Callable[[], T],
    *,
    initializer: Callable[[T], None] | None = None,
) -> T:
    """从主 DI 容器解析 singleton scope 实例；缺失时注册工厂。"""
    container = _require_configured_container()
    resolved = container.try_resolve(key)
    if resolved is not None:
        return cast(T, resolved)

    def _factory(_container: object) -> T:
        instance = factory()
        if initializer is not None:
            initializer(instance)
        return instance

    with _REGISTRY_LOCK:
        resolved = container.try_resolve(key)
        if resolved is not None:
            return cast(T, resolved)
        container.register_factory(
            key,
            _factory,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )
        return cast(T, container.resolve(key))


def reset_container_singleton(
    key: str,
    factory: Callable[[], T],
    *,
    cleanup: Callable[[T], None] | None = None,
    initializer: Callable[[T], None] | None = None,
) -> None:
    """重置主 DI 容器中的 singleton scope 注册，用于测试和受控关闭。"""
    container = _require_configured_container()

    def _factory(_container: object) -> T:
        instance = factory()
        if initializer is not None:
            initializer(instance)
        return instance

    with _REGISTRY_LOCK:
        current = container.try_resolve(key)
        if current is not None and cleanup is not None:
            cleanup(cast(T, current))

        container.register_factory(
            key,
            _factory,
            scope=LifecycleScope.SINGLETON,
            allow_override=True,
        )

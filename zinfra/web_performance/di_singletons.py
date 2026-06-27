"""
文件路径：zinfra/web_performance/di_singletons.py
文件名：di_singletons.py
文件职责：集中管理 web_performance 兼容 getter 的 DI 容器单例解析，避免各模块自建 holder 单例。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar, cast

from zinfra.di.bootstrap import get_container
from zinfra.di.container import LifecycleScope

T = TypeVar("T")
_REGISTRY_LOCK = threading.RLock()


def get_or_register_singleton(
    key: str,
    factory: Callable[[], T],
    *,
    initializer: Callable[[T], None] | None = None,
) -> T:
    """Resolve a web_performance singleton from DI, registering a factory if needed."""
    container = get_container()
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


def reset_singleton(
    key: str,
    factory: Callable[[], T],
    *,
    cleanup: Callable[[T], None] | None = None,
    initializer: Callable[[T], None] | None = None,
) -> None:
    """Reset a web_performance DI singleton registration for tests and controlled shutdown."""
    container = get_container()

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

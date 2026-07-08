"""Compatibility aliases for retired web_performance singleton helper names."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from zinfra.web_performance.di_lifecycle import (
    get_or_register_container_singleton as _get_or_register_container_singleton,
    reset_container_singleton as _reset_container_singleton,
)

T = TypeVar("T")


def get_or_register_singleton(
    key: str,
    factory: Callable[[], T],
    *,
    initializer: Callable[[T], None] | None = None,
) -> T:
    """Compatibility wrapper; production code should use di_lifecycle."""
    return _get_or_register_container_singleton(key, factory, initializer=initializer)


def reset_singleton(
    key: str,
    factory: Callable[[], T],
    *,
    cleanup: Callable[[T], None] | None = None,
    initializer: Callable[[T], None] | None = None,
) -> None:
    """Compatibility wrapper; production code should use di_lifecycle."""
    _reset_container_singleton(key, factory, cleanup=cleanup, initializer=initializer)

"""zservices package.

Migration note:
This package exposes a minimal legacy import surface for tests / transition code.
Keep it import-light to avoid circular dependencies.
"""

from __future__ import annotations

from importlib import import_module

__all__ = [
    "cache_service",
    "data_service_coordinator",
    "data_service",
    "validation_service",
]


def __getattr__(name: str):  # pragma: no cover
    if name in {"data_service_coordinator", "data_service", "cache_service", "validation_service"}:
        return import_module(f".{name}", __name__)
    raise AttributeError(name)

"""Unified Web Performance package.

Lightweight package initializer that avoids heavy imports at module load
time. All engines are imported lazily via factory helpers to reduce
startup overhead and prevent optional dependency issues.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core_engine.web_performance_manager import WebPerformanceManager
    from .optimization_engine.unified_optimization_engine import UnifiedOptimizationEngine
    from .smart_refresh_engine.unified_refresh_manager import UnifiedRefreshManager
    from .unified_cache_engine.unified_cache_engine import UnifiedCacheEngine

__all__ = [
    "get_web_performance_manager",
    "get_unified_refresh_manager",
    "get_unified_cache_engine",
    "get_unified_optimization_engine",
]


class _PerformanceManagerHolder:
    manager: WebPerformanceManager | None = None


_PERFORMANCE_MANAGER_HOLDER = _PerformanceManagerHolder()


def get_web_performance_manager() -> WebPerformanceManager:
    """Return a singleton of WebPerformanceManager (lazy import)."""
    if _PERFORMANCE_MANAGER_HOLDER.manager is None:
        from .core_engine.web_performance_manager import WebPerformanceManager

        _PERFORMANCE_MANAGER_HOLDER.manager = WebPerformanceManager()
    return _PERFORMANCE_MANAGER_HOLDER.manager


def get_unified_refresh_manager(config: dict[str, object] | None = None) -> UnifiedRefreshManager:
    """Return UnifiedRefreshManager instance (lazy import)."""
    from .smart_refresh_engine.unified_refresh_manager import UnifiedRefreshManager

    return UnifiedRefreshManager(config=config)


def get_unified_cache_engine() -> UnifiedCacheEngine:
    """Return UnifiedCacheEngine singleton (lazy import)."""
    from .unified_cache_engine.unified_cache_engine import (
        get_unified_cache_engine as _get_unified_cache_engine,
    )

    return _get_unified_cache_engine()


def get_unified_optimization_engine() -> UnifiedOptimizationEngine:
    """Return UnifiedOptimizationEngine singleton (lazy import)."""
    from .optimization_engine.unified_optimization_engine import (
        get_unified_optimization_engine as _get_unified_optimization_engine,
    )

    return _get_unified_optimization_engine()

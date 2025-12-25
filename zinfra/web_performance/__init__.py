"""Unified Web Performance package.

Lightweight package initializer that avoids heavy imports at module load
time. All engines are imported lazily via factory helpers to reduce
startup overhead and prevent optional dependency issues.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "get_web_performance_manager",
    "get_unified_refresh_manager",
    "get_unified_cache_engine",
    "get_unified_optimization_engine",
]


# Global performance manager instance (lazy initialized)
_performance_manager = None


def get_web_performance_manager() -> Any:
    """Return a singleton of WebPerformanceManager (lazy import)."""
    global _performance_manager
    if _performance_manager is None:
        from .core_engine.web_performance_manager import WebPerformanceManager

        _performance_manager = WebPerformanceManager()
    return _performance_manager


def get_unified_refresh_manager(config: dict[str, Any] | None = None) -> Any:
    """Return UnifiedRefreshManager instance (lazy import)."""
    from .smart_refresh_engine.unified_refresh_manager import UnifiedRefreshManager

    return UnifiedRefreshManager(config=config)


def get_unified_cache_engine(config: dict[str, Any] | None = None) -> Any:
    """Return UnifiedCacheEngine instance (lazy import)."""
    from .unified_cache_engine.unified_cache_engine import UnifiedCacheEngine

    return UnifiedCacheEngine(config=config)


def get_unified_optimization_engine(config: dict[str, Any] | None = None) -> Any:
    """Return UnifiedOptimizationEngine instance (lazy import).

    Note: This may require optional dependencies (e.g., UI libraries).
    """
    from .optimization_engine.unified_optimization_engine import UnifiedOptimizationEngine

    return UnifiedOptimizationEngine(config=config)

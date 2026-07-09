"""Smart refresh engine - unified refresh management.

Provides a unified refresh management interface by integrating existing managers.
Core features:
- Intelligent refresh decisions
- Component-level refresh control
- Performance optimization
- State tracking

Design principles:
- Unified interface
- Smart decisions
- Performance first
- Configurable
"""

from collections.abc import Mapping

from .refresh_scheduler import RefreshScheduler
from .refresh_strategy import RefreshStrategy, RefreshStrategyType
from .unified_refresh_manager import UnifiedRefreshManager

__all__ = [
    "RefreshScheduler",
    "RefreshStrategy",
    "RefreshStrategyType",
    "UnifiedRefreshManager",
]


def get_unified_refresh_manager(config: Mapping[str, object] | None = None) -> UnifiedRefreshManager:
    """Get a UnifiedRefreshManager instance."""
    return UnifiedRefreshManager(config or {})

"""Web性能管理契约接口定义（惰性加载版）

为避免 IOptimizer 与实现层的循环导入，运行时按需加载。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from share.interfaces.i_cache_manager import ICacheManager

    from .i_optimizer import IOptimizer
    from .i_performance_monitor import IPerformanceMonitor
    from .i_refresh_manager import IRefreshManager
    from .i_web_performance_manager import IWebPerformanceManager

__all__ = [
    "ICacheManager",
    "IOptimizer",
    "IPerformanceMonitor",
    "IRefreshManager",
    "IWebPerformanceManager",
]


def __getattr__(
    name: str,
) -> (
    type[ICacheManager]
    | type[IOptimizer]
    | type[IPerformanceMonitor]
    | type[IRefreshManager]
    | type[IWebPerformanceManager]
):
    if name == "ICacheManager":
        from share.interfaces.i_cache_manager import ICacheManager as _t
        return _t
    if name == "IOptimizer":
        from .i_optimizer import IOptimizer as _t
        return _t
    if name == "IPerformanceMonitor":
        from .i_performance_monitor import IPerformanceMonitor as _t
        return _t
    if name == "IRefreshManager":
        from .i_refresh_manager import IRefreshManager as _t
        return _t
    if name == "IWebPerformanceManager":
        from .i_web_performance_manager import IWebPerformanceManager as _t
        return _t
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

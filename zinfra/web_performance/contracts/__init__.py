"""Web性能管理契约接口定义

定义所有性能组件的统一接口规范，确保组件间的一致性和可替换性。
"""

from .i_cache_manager import ICacheManager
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

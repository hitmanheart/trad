"""Web性能管理器接口定义
定义统一的Web性能管理器接口，作为所有性能组件的统一入口。
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping

from share.interfaces.i_cache_manager import ICacheManager

from .i_optimizer import IOptimizer
from .i_performance_monitor import IPerformanceMonitor
from .i_refresh_manager import IRefreshManager

JsonDict = dict[str, object]


class IWebPerformanceManager(ABC):
    """Web性能管理器接口"""

    @abstractmethod
    def initialize(self, config: Mapping[str, object] | None = None) -> None:
        """初始化性能管理器

        Args:
            config: 配置参数

        """

    @abstractmethod
    def get_refresh_manager(self) -> IRefreshManager:
        """获取刷新管理器"""

    @abstractmethod
    def get_cache_manager(self) -> ICacheManager:
        """获取缓存管理器"""

    @abstractmethod
    def get_optimizer(self) -> IOptimizer:
        """获取优化器"""

    @abstractmethod
    def get_performance_monitor(self) -> IPerformanceMonitor:
        """获取性能监控器"""

    @abstractmethod
    def start_monitoring(self) -> None:
        """启动性能监控"""

    @abstractmethod
    def stop_monitoring(self) -> None:
        """停止性能监控"""

    @abstractmethod
    def get_performance_report(self) -> JsonDict:
        """获取性能报告"""

    @abstractmethod
    def optimize_all(self) -> None:
        """执行全面性能优化"""

    @abstractmethod
    def clear_all_caches(self) -> None:
        """清除所有缓存"""

    @abstractmethod
    def shutdown(self) -> None:
        """关闭性能管理器"""

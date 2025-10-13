"""UI缓存管理器 - 统一架构适配器

为UI页面提供专门的缓存支持，基于统一Web性能管理架构。
此文件现在作为统一缓存架构的适配器，保持向后兼容。
"""

import threading
from collections.abc import Callable
from typing import Any

from zinfra.logging import get_logger
from zinfra.web_performance import get_web_performance_manager

logger = get_logger(__name__)


class UICacheManager:
    """UI缓存管理器 - 统一架构适配器
    
    基于统一Web性能管理架构提供UI缓存功能：
    - 服务状态缓存
    - 系统指标缓存  
    - 警报数据缓存
    - 图表数据缓存
    
    注意：此类现在是统一缓存架构的适配器
    """

    def __init__(self):
        self.logger = get_logger(f"{self.__class__.__name__}")
        self._lock = threading.RLock()

        # 获取统一Web性能管理器
        self._web_performance_manager = get_web_performance_manager()

        # 获取统一缓存管理器
        self._unified_cache_manager = self._web_performance_manager.get_cache_manager()

        if self._unified_cache_manager is None:
            raise RuntimeError("无法获取统一缓存管理器，请检查Web性能管理器初始化")

        self.logger.info("UI缓存管理器（统一架构适配器）初始化完成")

    def get_service_status(self, service_key: str = "all_services") -> dict[str, Any] | None:
        """获取服务状态缓存"""
        with self._lock:
            return self._unified_cache_manager.get(f"ui_service_status:{service_key}")

    def set_service_status(self, data: dict[str, Any], service_key: str = "all_services") -> bool:
        """设置服务状态缓存"""
        with self._lock:
            return self._unified_cache_manager.set(f"ui_service_status:{service_key}", data, ttl=30)

    def get_system_metrics(self, metrics_key: str = "current_metrics") -> dict[str, Any] | None:
        """获取系统指标缓存"""
        with self._lock:
            return self._unified_cache_manager.get(f"ui_system_metrics:{metrics_key}")

    def set_system_metrics(
        self, data: dict[str, Any], metrics_key: str = "current_metrics",
    ) -> bool:
        """设置系统指标缓存"""
        with self._lock:
            return self._unified_cache_manager.set(f"ui_system_metrics:{metrics_key}", data, ttl=15)

    def get_alert_data(self, alert_key: str = "current_alerts") -> dict[str, Any] | None:
        """获取警报数据缓存"""
        with self._lock:
            return self._unified_cache_manager.get(f"ui_alert_data:{alert_key}")

    def set_alert_data(self, data: dict[str, Any], alert_key: str = "current_alerts") -> bool:
        """设置警报数据缓存"""
        with self._lock:
            return self._unified_cache_manager.set(f"ui_alert_data:{alert_key}", data, ttl=60)

    def get_chart_data(self, chart_key: str) -> dict[str, Any] | None:
        """获取图表数据缓存"""
        with self._lock:
            return self._unified_cache_manager.get(f"ui_chart_data:{chart_key}")

    def set_chart_data(self, data: dict[str, Any], chart_key: str) -> bool:
        """设置图表数据缓存"""
        with self._lock:
            return self._unified_cache_manager.set(f"ui_chart_data:{chart_key}", data, ttl=300)

    def cached_data_loader(self, cache_key: str, data_loader: Callable[[], Any],
                          cache_type: str = "chart_data", ttl_override: int | None = None) -> Any:
        """通用缓存数据加载器
        
        Args:
            cache_key: 缓存键
            data_loader: 数据加载函数
            cache_type: 缓存类型 (service_status, system_metrics, alert_data, chart_data)
            ttl_override: TTL覆盖值（秒）
            
        Returns:
            缓存的数据或新加载的数据

        """
        with self._lock:
            # 构建完整的缓存键
            full_cache_key = f"ui_{cache_type}:{cache_key}"

            # 尝试从缓存获取
            cached_data = self._unified_cache_manager.get(full_cache_key)
            if cached_data is not None:
                self.logger.debug(f"缓存命中: {full_cache_key}")
                return cached_data

            # 缓存未命中，加载新数据
            try:
                self.logger.debug(f"缓存未命中，加载数据: {full_cache_key}")
                new_data = data_loader()

                # 确定TTL
                ttl_map = {
                    "service_status": 30,
                    "system_metrics": 15,
                    "alert_data": 60,
                    "chart_data": 300,
                }
                ttl = ttl_override or ttl_map.get(cache_type, 300)

                # 存储到缓存
                self._unified_cache_manager.set(full_cache_key, new_data, ttl=ttl)

                return new_data

            except Exception as e:
                self.logger.error(f"数据加载失败 {full_cache_key}: {e}")
                return None

    def invalidate_cache(self, cache_type: str | None = None, cache_key: str | None = None):
        """失效缓存
        
        Args:
            cache_type: 缓存类型，None表示所有类型
            cache_key: 缓存键，None表示该类型的所有键

        """
        with self._lock:
            if cache_type is None:
                # 清空所有UI缓存（使用模式匹配）
                self._unified_cache_manager.invalidate_pattern("ui_*")
                self.logger.info("已清空所有UI缓存")
            elif cache_key:
                # 删除特定缓存项
                full_cache_key = f"ui_{cache_type}:{cache_key}"
                self._unified_cache_manager.delete(full_cache_key)
                self.logger.info(f"已清空缓存: {full_cache_key}")
            else:
                # 删除特定类型的所有缓存
                pattern = f"ui_{cache_type}:*"
                self._unified_cache_manager.invalidate_pattern(pattern)
                self.logger.info(f"已清空缓存类型: {cache_type}")

    def get_cache_stats(self) -> dict[str, dict[str, Any]]:
        """获取缓存统计信息"""
        with self._lock:
            # 从统一缓存管理器获取统计信息
            cache_info = self._unified_cache_manager.get_cache_info()

            # 构建UI缓存的统计信息
            stats = {
                "service_status": {"hit_count": 0, "miss_count": 0, "hit_rate": 0.0, "size": 0},
                "system_metrics": {"hit_count": 0, "miss_count": 0, "hit_rate": 0.0, "size": 0},
                "alert_data": {"hit_count": 0, "miss_count": 0, "hit_rate": 0.0, "size": 0},
                "chart_data": {"hit_count": 0, "miss_count": 0, "hit_rate": 0.0, "size": 0},
            }

            # 如果统一缓存管理器提供了详细统计，使用它们
            if hasattr(cache_info, "get") and cache_info.get("detailed_stats"):
                detailed_stats = cache_info["detailed_stats"]
                for cache_type in stats:
                    pattern = f"ui_{cache_type}:"
                    # 聚合匹配模式的统计信息
                    for key, stat in detailed_stats.items():
                        if key.startswith(pattern):
                            stats[cache_type]["hit_count"] += stat.get("hits", 0)
                            stats[cache_type]["miss_count"] += stat.get("misses", 0)
                            stats[cache_type]["size"] += 1

                    # 计算命中率
                    total_requests = (
                        stats[cache_type]["hit_count"] +
                        stats[cache_type]["miss_count"]
                    )
                    if total_requests > 0:
                        stats[cache_type]["hit_rate"] = (
                            stats[cache_type]["hit_count"] / total_requests
                        )

            return stats


# 全局UI缓存管理器实例
_ui_cache_manager: UICacheManager | None = None
_manager_lock = threading.Lock()


def get_ui_cache_manager() -> UICacheManager:
    """获取全局UI缓存管理器实例（单例模式）"""
    global _ui_cache_manager

    if _ui_cache_manager is None:
        with _manager_lock:
            if _ui_cache_manager is None:
                _ui_cache_manager = UICacheManager()

    return _ui_cache_manager


def reset_ui_cache_manager():
    """重置全局UI缓存管理器（主要用于测试）"""
    global _ui_cache_manager
    with _manager_lock:
        _ui_cache_manager = None


# 便捷函数
def cached_service_status(data_loader: Callable[[], dict[str, Any]],
                         service_key: str = "all_services") -> dict[str, Any]:
    """缓存服务状态数据的便捷函数"""
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(service_key, data_loader, "service_status")


def cached_system_metrics(data_loader: Callable[[], dict[str, Any]],
                         metrics_key: str = "current_metrics") -> dict[str, Any]:
    """缓存系统指标数据的便捷函数"""
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(metrics_key, data_loader, "system_metrics")


def cached_alert_data(data_loader: Callable[[], dict[str, Any]],
                     alert_key: str = "current_alerts") -> dict[str, Any]:
    """缓存警报数据的便捷函数"""
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(alert_key, data_loader, "alert_data")


def cached_chart_data(chart_key: str, data_loader: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """缓存图表数据的便捷函数"""
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(chart_key, data_loader, "chart_data")

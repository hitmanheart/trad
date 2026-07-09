# 文件路径：zui/utils/ui_cache_manager.py
# 文件名：ui_cache_manager.py
# 主要功能：UI 缓存管理器（统一缓存架构适配；不引入演示/模拟数据）
from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import Protocol, TypeVar, cast

from zinfra.logging import get_logger

logger = get_logger(__name__)

T = TypeVar('T')
JsonDict = dict[str, object]
CacheStatsRow = dict[str, int | float]
CacheStats = dict[str, CacheStatsRow]
UI_CACHE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _dict_or_none(value: object) -> JsonDict | None:
    if isinstance(value, Mapping):
        return {str(key): item for key, item in value.items()}
    return None


def resolve_ui_cache_backend(
    cache_manager: _UIUnifiedCacheManager | None = None,
) -> _UIUnifiedCacheManager:
    """Resolve the UI cache backend through the web_performance DI lifecycle."""
    if cache_manager is not None:
        return cache_manager

    from zinfra.web_performance import get_unified_cache_engine

    return cast(_UIUnifiedCacheManager, get_unified_cache_engine())


class UICacheManager:
    def __init__(self, cache_manager: _UIUnifiedCacheManager | None = None) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()
        self._unified_cache_manager = resolve_ui_cache_backend(cache_manager)

        if self._unified_cache_manager is None:
            raise RuntimeError('无法获取统一缓存管理器，请检查Web性能管理器初始化')

        self.logger.info('UI缓存管理器（统一架构适配器）初始化完成')

    def get_service_status(self, service_key: str = 'all_services') -> JsonDict | None:
        with self._lock:
            value = self._unified_cache_manager.get(f'ui_service_status:{service_key}')
            return _dict_or_none(value)

    def set_service_status(self, data: Mapping[str, object], service_key: str = 'all_services') -> bool:
        with self._lock:
            return bool(self._unified_cache_manager.set(f'ui_service_status:{service_key}', data, ttl=30))

    def get_system_metrics(self, metrics_key: str = 'current_metrics') -> JsonDict | None:
        with self._lock:
            value = self._unified_cache_manager.get(f'ui_system_metrics:{metrics_key}')
            return _dict_or_none(value)

    def set_system_metrics(self, data: Mapping[str, object], metrics_key: str = 'current_metrics') -> bool:
        with self._lock:
            return bool(self._unified_cache_manager.set(f'ui_system_metrics:{metrics_key}', data, ttl=15))

    def get_alert_data(self, alert_key: str = 'current_alerts') -> JsonDict | None:
        with self._lock:
            value = self._unified_cache_manager.get(f'ui_alert_data:{alert_key}')
            return _dict_or_none(value)

    def set_alert_data(self, data: Mapping[str, object], alert_key: str = 'current_alerts') -> bool:
        with self._lock:
            return bool(self._unified_cache_manager.set(f'ui_alert_data:{alert_key}', data, ttl=60))

    def get_chart_data(self, chart_key: str) -> JsonDict | None:
        with self._lock:
            value = self._unified_cache_manager.get(f'ui_chart_data:{chart_key}')
            return _dict_or_none(value)

    def set_chart_data(self, data: Mapping[str, object], chart_key: str) -> bool:
        with self._lock:
            return bool(self._unified_cache_manager.set(f'ui_chart_data:{chart_key}', data, ttl=300))

    def cached_data_loader(
        self,
        cache_key: str,
        data_loader: Callable[[], T],
        cache_type: str = 'chart_data',
        ttl_override: int | None = None,
    ) -> T | None:
        with self._lock:
            full_cache_key = f'ui_{cache_type}:{cache_key}'

            cached_data = self._unified_cache_manager.get(full_cache_key)
            if cached_data is not None:
                self.logger.debug('缓存命中: %s', full_cache_key)
                return cast(T, cached_data)

            try:
                self.logger.debug('缓存未命中，加载数据: %s', full_cache_key)
                new_data = data_loader()

                ttl_map: dict[str, int] = {
                    'service_status': 30,
                    'system_metrics': 15,
                    'alert_data': 60,
                    'chart_data': 300,
                }
                ttl = ttl_override if ttl_override is not None else ttl_map.get(cache_type, 300)

                self._unified_cache_manager.set(full_cache_key, new_data, ttl=ttl)
                return new_data

            except UI_CACHE_RECOVERABLE_EXCEPTIONS as e:
                self.logger.error('数据加载失败 %s: %s', full_cache_key, e)
                return None

    def invalidate_cache(self, cache_type: str | None = None, cache_key: str | None = None) -> None:
        with self._lock:
            if cache_type is None:
                self._unified_cache_manager.invalidate_pattern('ui_*')
                self.logger.info('已清空所有UI缓存')
                return

            if cache_key:
                full_cache_key = f'ui_{cache_type}:{cache_key}'
                self._unified_cache_manager.delete(full_cache_key)
                self.logger.info('已清空缓存: %s', full_cache_key)
                return

            pattern = f'ui_{cache_type}:*'
            self._unified_cache_manager.invalidate_pattern(pattern)
            self.logger.info('已清空缓存类型: %s', cache_type)

    def get_cache_stats(self) -> CacheStats:
        with self._lock:
            cache_info = self._unified_cache_manager.get_cache_info()

            stats: CacheStats = {
                'service_status': {'hit_count': 0, 'miss_count': 0, 'hit_rate': 0.0, 'size': 0},
                'system_metrics': {'hit_count': 0, 'miss_count': 0, 'hit_rate': 0.0, 'size': 0},
                'alert_data': {'hit_count': 0, 'miss_count': 0, 'hit_rate': 0.0, 'size': 0},
                'chart_data': {'hit_count': 0, 'miss_count': 0, 'hit_rate': 0.0, 'size': 0},
            }

            detailed = cache_info.get('detailed_stats')
            if isinstance(detailed, dict):
                for cache_type in stats:
                    prefix = f'ui_{cache_type}:'
                    for key, stat in detailed.items():
                        if not isinstance(key, str) or not key.startswith(prefix):
                            continue
                        if not isinstance(stat, dict):
                            continue
                        hits = stat.get('hits', 0)
                        misses = stat.get('misses', 0)
                        if isinstance(hits, int):
                            stats[cache_type]['hit_count'] += hits
                        if isinstance(misses, int):
                            stats[cache_type]['miss_count'] += misses
                        stats[cache_type]['size'] += 1

                    total = int(stats[cache_type]['hit_count']) + int(stats[cache_type]['miss_count'])
                    if total > 0:
                        stats[cache_type]['hit_rate'] = float(stats[cache_type]['hit_count']) / float(total)

            return stats


class _UIUnifiedCacheManager(Protocol):
    def get(self, key: str, default: object = None) -> object: ...
    def set(self, key: str, value: object, ttl: int | None = None) -> bool: ...
    def delete(self, key: str) -> bool: ...
    def invalidate_pattern(self, pattern: str) -> int: ...
    def get_cache_info(self) -> JsonDict: ...


_UI_CACHE_MANAGER_KEY = "zui.utils.UICacheManager"


def get_ui_cache_manager() -> UICacheManager:
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(_UI_CACHE_MANAGER_KEY, UICacheManager)


def reset_ui_cache_manager() -> None:
    from zinfra.web_performance.di_lifecycle import reset_container_singleton

    reset_container_singleton(_UI_CACHE_MANAGER_KEY, UICacheManager)


def cached_service_status(
    data_loader: Callable[[], JsonDict],
    service_key: str = 'all_services',
) -> JsonDict | None:
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(service_key, data_loader, 'service_status')


def cached_system_metrics(
    data_loader: Callable[[], JsonDict],
    metrics_key: str = 'current_metrics',
) -> JsonDict | None:
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(metrics_key, data_loader, 'system_metrics')


def cached_alert_data(
    data_loader: Callable[[], JsonDict],
    alert_key: str = 'current_alerts',
) -> JsonDict | None:
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(alert_key, data_loader, 'alert_data')


def cached_chart_data(
    chart_key: str,
    data_loader: Callable[[], JsonDict],
) -> JsonDict | None:
    cache_manager = get_ui_cache_manager()
    return cache_manager.cached_data_loader(chart_key, data_loader, 'chart_data')

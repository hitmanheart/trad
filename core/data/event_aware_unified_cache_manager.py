"""事件感知的统一缓存管理器

扩展UnifiedCacheManager，集成缓存事件通知功能。
提供统一的缓存失效通知机制，解决缓存不同步问题。
"""

from typing import Any

from core.data.cache_strategy_manager import CacheStrategy, UnifiedCacheManager
from core.events.cache_event_manager import get_cache_event_manager
from core.events.events import CacheClearEvent, CacheInvalidateEvent, CacheUpdateEvent
from core.logging.log_config import get_logger


class EventAwareUnifiedCacheManager(UnifiedCacheManager):
    """事件感知的统一缓存管理器

    继承UnifiedCacheManager，添加缓存事件通知功能。
    """

    def __init__(self, strategy: CacheStrategy, enable_events: bool = True):
        super().__init__(strategy)
        self.logger = get_logger(f"EventAwareUnifiedCacheManager_{strategy.name}")
        self._events_enabled = enable_events
        self._dependencies: set[str] = set()

        if self._events_enabled:
            self._event_manager = get_cache_event_manager()
            # 注册为缓存事件订阅者，订阅所有缓存事件类型
            from core.events.event_types import EventType
            cache_event_types = [EventType.CACHE_INVALIDATE, EventType.CACHE_UPDATE, EventType.CACHE_CLEAR]
            self._event_manager.subscribe(self._handle_cache_event, cache_event_types)
            self.logger.info(f"缓存管理器 {strategy.name} 已启用事件通知")

    def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """设置缓存数据并发布更新事件"""
        result = super().set(key, value, ttl)

        if result and self._events_enabled:
            # 发布缓存更新事件
            self._event_manager.publish_cache_update(
                cache_key=key,
                cache_type=self.strategy.name,
                new_value=value,
                ttl=ttl or self.strategy.ttl_seconds,
                metadata={"operation": "set"}
            )

        return result

    def delete(self, key: str) -> bool:
        """删除缓存数据并发布失效事件"""
        result = super().delete(key)

        if result and self._events_enabled:
            # 发布缓存失效事件
            self._event_manager.publish_cache_invalidate(
                cache_key=key,
                cache_type=self.strategy.name,
                invalidation_reason="manual_delete"
            )

        return result

    def delete_many(self, keys: list[str]) -> int:
        """批量删除缓存数据并发布失效事件"""
        deleted_count = 0

        for key in keys:
            if self.delete(key):
                deleted_count += 1

        return deleted_count

    def clear(self) -> bool:
        """清空缓存并发布清空事件"""
        result = super().clear()

        if result and self._events_enabled:
            # 发布缓存清空事件
            self._event_manager.publish_cache_clear(
                clear_scope="all",
                cache_type=self.strategy.name,
                metadata={"reason": "manual_clear"}
            )

        return result

    def clear_pattern(self, pattern: str) -> int:
        """按模式清空缓存并发布失效事件"""
        cleared_count = super().clear_pattern(pattern)

        if cleared_count > 0 and self._events_enabled:
            # 发布缓存失效事件
            self._event_manager.publish_cache_invalidate(
                cache_key=pattern,
                cache_type=self.strategy.name,
                invalidation_reason="pattern_clear",
                metadata={"cleared_count": cleared_count}
            )

        return cleared_count

    def enable_cache_events(self) -> bool:
        """启用缓存事件通知"""
        if not self._events_enabled:
            self._events_enabled = True
            self._event_manager = get_cache_event_manager()
            # 订阅所有缓存事件类型
            from core.events.event_types import EventType
            cache_event_types = [EventType.CACHE_INVALIDATE, EventType.CACHE_UPDATE, EventType.CACHE_CLEAR]
            self._event_manager.subscribe(self._handle_cache_event, cache_event_types)
            self.logger.info(f"缓存管理器 {self.strategy.name} 已启用事件通知")
        return True

    def disable_cache_events(self) -> bool:
        """禁用缓存事件通知"""
        if self._events_enabled:
            self._events_enabled = False
            if hasattr(self, '_event_manager'):
                self._event_manager.unsubscribe(self._handle_cache_event)
            self.logger.info(f"缓存管理器 {self.strategy.name} 已禁用事件通知")
        return True

    def is_cache_events_enabled(self) -> bool:
        """检查缓存事件通知是否启用"""
        return self._events_enabled

    def register_cache_dependency(self, dependency_key: str) -> bool:
        """注册缓存依赖关系"""
        self._dependencies.add(dependency_key)
        self.logger.debug(f"注册缓存依赖: {dependency_key}")
        return True

    def _handle_cache_event(self, event):
        """处理缓存事件"""
        try:
            if isinstance(event, CacheInvalidateEvent):
                # 检查是否需要级联失效
                if event.cache_key in self._dependencies:
                    self.logger.info(f"级联失效缓存依赖: {event.cache_key}")
                    # 临时禁用事件发布，避免无限循环
                    original_events_enabled = self._events_enabled
                    self._events_enabled = False
                    try:
                        self.delete(event.cache_key)
                    finally:
                        self._events_enabled = original_events_enabled

            elif isinstance(event, CacheClearEvent):
                # 如果是相关缓存类型的清空事件，可能需要处理依赖
                if event.cache_type != self.strategy.name:
                    self.logger.debug(f"收到其他缓存类型清空事件: {event.cache_type}")

        except Exception as e:
            self.logger.error(f"处理缓存事件失败: {e}")

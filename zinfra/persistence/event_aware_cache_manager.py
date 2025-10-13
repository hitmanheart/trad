"""事件感知缓存管理器"""

import builtins
from enum import Enum
from typing import Any


class EventType(Enum):
    """事件类型枚举"""

    CACHE_INVALIDATE = "cache_invalidate"
    CACHE_UPDATE = "cache_update"
    CACHE_CLEAR = "cache_clear"
    CACHE_DELETE = "cache_delete"

class CacheEvent:
    """缓存事件类"""

    def __init__(self, event_type: EventType, cache_key: str, old_value: Any = None,
                 new_value: Any = None, dependent_keys: set[str] | None = None):
        self.event_type = event_type
        self.cache_key = cache_key
        self.old_value = old_value
        self.new_value = new_value
        self.dependent_keys = dependent_keys or set()

class EventAwareCacheManager:
    """事件感知缓存管理器"""

    def __init__(self, event_manager=None):
        self._event_manager = event_manager
        self._events_enabled = True
        self._subscriber_id = None
        self._cache = {}

        # 注册事件监听器
        self._register_event_listener()

    def _register_event_listener(self):
        """注册事件监听器"""
        if not self._event_manager:
            return

        event_types = {EventType.CACHE_INVALIDATE, EventType.CACHE_UPDATE, EventType.CACHE_CLEAR}
        self._subscriber_id = self._event_manager.subscribe(
            callback=self._handle_cache_event, event_types=event_types,
        )

    def _handle_cache_event(self, event: CacheEvent):
        """处理缓存事件"""
        if event.event_type == EventType.CACHE_INVALIDATE:
            # 删除主缓存键
            if self.exists(event.cache_key):
                self.delete(event.cache_key)

            # 处理依赖缓存
            if event.dependent_keys:
                for dep_key in event.dependent_keys:
                    if self.exists(dep_key):
                        self.delete(dep_key)

        elif event.event_type == EventType.CACHE_CLEAR:
            # 根据事件范围清空缓存
            self.clear()

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        return self._cache.get(key)

    def set(self, key: str, value: Any):
        """设置缓存值"""
        old_value = self._cache.get(key) if key in self._cache else None
        self._cache[key] = value

        # 发布缓存更新事件
        if self._events_enabled and self._event_manager:
            self._publish_cache_event(EventType.CACHE_UPDATE, key, old_value, value)

    def delete(self, key: str) -> bool:
        """删除缓存值"""
        # 获取删除前的值
        old_value = self.get(key) if self.exists(key) else None

        # 删除缓存项
        if key in self._cache:
            del self._cache[key]
            result = True
        else:
            result = False

        # 发布事件
        if result and self._events_enabled and self._event_manager:
            self._publish_cache_event(EventType.CACHE_DELETE, key, old_value)

        return result

    def clear(self) -> bool:
        """清空缓存"""
        try:
            if not self._event_manager:
                return False

            # 发布清空事件
            if self._events_enabled:
                event_data = {
                    "cache_key": "*",
                    "dependent_keys": set(self._cache.keys()),
                }
                self._event_manager.publish(EventType.CACHE_CLEAR, event_data)

            # 清空缓存
            self._cache.clear()
            return True
        except Exception:
            return False

    def exists(self, key: str) -> bool:
        """检查键是否存在"""
        return key in self._cache

    def _publish_cache_event(self, event_type: EventType, key: str, old_value: Any = None,
                           new_value: Any = None, dependent_keys: builtins.set[str] | None = None):
        """发布缓存事件"""
        if self._event_manager:
            event = CacheEvent(event_type, key, old_value, new_value, dependent_keys)
            self._event_manager.publish(event)

    def __enter__(self):
        """上下文管理器入口"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()

    def close(self):
        """关闭缓存管理器"""
        if self._subscriber_id and self._event_manager:
            self._event_manager.unsubscribe(self._subscriber_id)
            self._subscriber_id = None

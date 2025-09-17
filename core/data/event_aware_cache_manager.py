"""事件感知缓存管理器

扩展UnifiedCacheManager，集成缓存事件通知机制。
提供统一的缓存失效通知，解决数据更新后缓存不同步问题。
"""

import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Union

from core.data.cache_strategy_manager import UnifiedCacheManager, CacheStrategy
from core.events.cache_event_manager import get_cache_event_manager
from core.events.event_types import EventType
from core.interfaces.i_cache_manager import ICacheManager
from core.logging.log_config import get_logger


class EventAwareCacheManager(UnifiedCacheManager):
    """事件感知缓存管理器

    扩展UnifiedCacheManager，增加缓存事件通知功能：
    1. 自动发布缓存失效事件
    2. 监听其他缓存管理器的事件
    3. 支持级联失效
    4. 提供缓存依赖关系管理
    """

    def __init__(self, strategy: CacheStrategy, enable_events: bool = True):
        super().__init__(strategy)

        self.logger = get_logger(f"EventAwareCacheManager_{strategy.name}")
        self._events_enabled = enable_events
        self._event_manager = get_cache_event_manager() if enable_events else None
        self._subscriber_id: Optional[str] = None

        # 注册事件监听器
        if self._events_enabled and self._event_manager:
            self._register_event_listeners()

        self.logger.info(f"事件感知缓存管理器初始化完成，事件通知: {'启用' if enable_events else '禁用'}")

    def _register_event_listeners(self):
        """注册缓存事件监听器"""
        if not self._event_manager:
            return

        event_types = {
            EventType.CACHE_INVALIDATE,
            EventType.CACHE_UPDATE,
            EventType.CACHE_CLEAR
        }

        self._subscriber_id = self._event_manager.subscribe(
            callback=self._handle_cache_event,
            event_types=event_types
        )

        self.logger.debug(f"注册缓存事件监听器: {self._subscriber_id}")

    def _handle_cache_event(self, event):
        """处理缓存事件"""
        try:
            if event.type == EventType.CACHE_INVALIDATE:
                self._handle_invalidate_event(event)
            elif event.type == EventType.CACHE_UPDATE:
                self._handle_update_event(event)
            elif event.type == EventType.CACHE_CLEAR:
                self._handle_clear_event(event)
        except Exception as e:
            self.logger.error(f"处理缓存事件失败: {e}")

    def _handle_invalidate_event(self, event):
        """处理缓存失效事件"""
        # 删除主缓存键
        if self.exists(event.cache_key):
            super().delete(event.cache_key)
            self.logger.debug(f"响应失效事件删除缓存: {event.cache_key}")

        # 处理级联失效
        if event.cascade and event.affected_keys:
            for key in event.affected_keys:
                if self.exists(key):
                    super().delete(key)
                    self.logger.debug(f"级联删除缓存: {key}")

    def _handle_update_event(self, event):
        """处理缓存更新事件"""
        if event.new_value is not None:
            ttl = timedelta(seconds=event.ttl) if event.ttl else None
            super().set(event.cache_key, event.new_value, ttl)
            self.logger.debug(f"响应更新事件设置缓存: {event.cache_key}")

    def _handle_clear_event(self, event):
        """处理缓存清理事件"""
        if event.clear_scope == "all":
            super().clear()
        elif event.clear_scope == "pattern" and event.pattern:
            super().clear_pattern(event.pattern)
        elif event.clear_scope == "type" and event.cache_type:
            # 根据缓存类型清理（需要在键中包含类型信息）
            pattern = f"{event.cache_type}:*"
            super().clear_pattern(pattern)

        self.logger.debug(f"响应清理事件: 范围={event.clear_scope}")

    # 重写缓存操作方法，添加事件发布

    def set(self, key: str, value: Any, ttl: int | timedelta | None = None) -> bool:
        """设置缓存值并发布更新事件"""
        result = super().set(key, value, ttl)

        if result and self._events_enabled and self._event_manager:
            ttl_seconds = None
            if isinstance(ttl, timedelta):
                ttl_seconds = int(ttl.total_seconds())
            elif isinstance(ttl, int):
                ttl_seconds = ttl

            self._event_manager.publish_cache_update(
                cache_key=key,
                cache_type=self.strategy.name,
                new_value=value,
                ttl=ttl_seconds,
                metadata={"strategy": self.strategy.name}
            )

        return result

    def delete(self, key: str) -> bool:
        """删除缓存并发布失效事件"""
        result = super().delete(key)

        if result and self._events_enabled and self._event_manager:
            self._event_manager.publish_cache_invalidate(
                cache_key=key,
                cache_type=self.strategy.name,
                invalidation_reason="manual_delete",
                cascade=False,
                metadata={"strategy": self.strategy.name}
            )

        return result

    def delete_many(self, keys: List[str]) -> int:
        """批量删除缓存并发布失效事件"""
        deleted_count = super().delete_many(keys)

        if deleted_count > 0 and self._events_enabled and self._event_manager:
            for key in keys:
                self._event_manager.publish_cache_invalidate(
                    cache_key=key,
                    cache_type=self.strategy.name,
                    invalidation_reason="batch_delete",
                    cascade=False,
                    metadata={"strategy": self.strategy.name, "batch_size": len(keys)}
                )

        return deleted_count

    def clear(self, pattern: str | None = None) -> int:
        """清除缓存并发布清理事件"""
        cleared_count = super().clear(pattern)

        if cleared_count > 0 and self._events_enabled and self._event_manager:
            scope = "pattern" if pattern else "all"
            self._event_manager.publish_cache_clear(
                clear_scope=scope,
                pattern=pattern,
                cache_type=self.strategy.name,
                metadata={"strategy": self.strategy.name, "cleared_count": cleared_count}
            )

        return cleared_count

    def clear_pattern(self, pattern: str) -> int:
        """根据模式清除缓存并发布清理事件"""
        cleared_count = super().clear_pattern(pattern)

        if cleared_count > 0 and self._events_enabled and self._event_manager:
            self._event_manager.publish_cache_clear(
                clear_scope="pattern",
                pattern=pattern,
                cache_type=self.strategy.name,
                metadata={"strategy": self.strategy.name, "cleared_count": cleared_count}
            )

        return cleared_count

    # 实现ICacheManager的事件相关方法

    def enable_cache_events(self) -> bool:
        """启用缓存事件通知"""
        if not self._events_enabled:
            self._events_enabled = True
            self._event_manager = get_cache_event_manager()
            self._register_event_listeners()
            self.logger.info("缓存事件通知已启用")
        return True

    def disable_cache_events(self) -> bool:
        """禁用缓存事件通知"""
        if self._events_enabled:
            self._events_enabled = False
            if self._event_manager and self._subscriber_id:
                self._event_manager.unsubscribe(self._subscriber_id)
                self._subscriber_id = None
            self._event_manager = None
            self.logger.info("缓存事件通知已禁用")
        return True

    def is_cache_events_enabled(self) -> bool:
        """检查缓存事件通知是否启用"""
        return self._events_enabled

    def register_cache_dependency(self, parent_key: str, dependent_key: str) -> bool:
        """注册缓存依赖关系"""
        if self._event_manager:
            self._event_manager.register_cache_dependency(parent_key, dependent_key)
            self.logger.debug(f"注册缓存依赖: {parent_key} -> {dependent_key}")
            return True
        return False

    def invalidate_with_dependencies(self,
                                   cache_key: str,
                                   invalidation_reason: str = "data_update") -> bool:
        """使缓存失效并通知依赖项

        Args:
            cache_key: 缓存键
            invalidation_reason: 失效原因

        Returns:
            是否成功发布失效事件
        """
        if self._events_enabled and self._event_manager:
            return self._event_manager.publish_cache_invalidate(
                cache_key=cache_key,
                cache_type=self.strategy.name,
                invalidation_reason=invalidation_reason,
                cascade=True,
                metadata={"strategy": self.strategy.name}
            )
        else:
            # 如果事件未启用，直接删除缓存
            return self.delete(cache_key)

    def get_event_stats(self) -> Dict[str, Any]:
        """获取事件统计信息"""
        if self._event_manager:
            return self._event_manager.get_stats()
        return {"events_enabled": False}

    def __del__(self):
        """析构函数，清理事件订阅"""
        if self._events_enabled and self._event_manager and self._subscriber_id:
            try:
                self._event_manager.unsubscribe(self._subscriber_id)
            except Exception:
                pass  # 忽略析构时的异常

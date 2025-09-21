"""事件感知缓存管理器"""

from datetime import datetime
from typing import Any

from core.events.cache_event_manager import get_cache_event_manager
from core.events.event_types import EventType
from core.logging.log_config import get_logger
from infra.persistence.cache_strategy_manager import CacheStrategy, UnifiedCacheManager


class EventAwareCacheManager(UnifiedCacheManager):
    """事件感知缓存管理器

    扩展UnifiedCacheManager, 增加缓存事件通知功能:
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
        self._subscriber_id: str | None = None

        # 注册事件监听
        if self._events_enabled and self._event_manager:
            self._register_event_listeners()

        event_status = "启用" if enable_events else "禁用"
        self.logger.info(f"事件感知缓存管理器初始化完成, 事件通知: {event_status}")

    def _register_event_listeners(self):
        """注册缓存事件监听"""
        if not self._event_manager:
            return

        event_types = {EventType.CACHE_INVALIDATE, EventType.CACHE_UPDATE, EventType.CACHE_CLEAR}

        self._subscriber_id = self._event_manager.subscribe(
            callback=self._handle_cache_event, event_types=event_types
        )

        self.logger.debug(f"注册缓存事件监听完成, 订阅ID: {self._subscriber_id}")

    def _handle_cache_event(self, event):
        """处理缓存事件"""
        try:
            if event.event_type == EventType.CACHE_INVALIDATE:
                self._handle_invalidate_event(event)
            elif event.event_type == EventType.CACHE_UPDATE:
                self._handle_update_event(event)
            elif event.event_type == EventType.CACHE_CLEAR:
                self._handle_clear_event(event)
        except Exception as e:
            self.logger.error(f"处理缓存事件失败: {e}")

    def _handle_invalidate_event(self, event):
        """处理缓存失效事件"""
        # 删除主缓存键
        if self.exists(event.cache_key):
            self.delete(event.cache_key)
            self.logger.debug(f"响应失效事件删除缓存: {event.cache_key}")

        # 处理依赖缓存键
        if hasattr(event, "dependent_keys") and event.dependent_keys:
            for dep_key in event.dependent_keys:
                if self.exists(dep_key):
                    self.delete(dep_key)
                    self.logger.debug(f"删除依赖缓存: {dep_key}")

    def _handle_update_event(self, event):
        """处理缓存更新事件"""
        # 如果缓存存在,标记为需要刷新
        if self.exists(event.cache_key):
            # 可以选择立即删除或标记为过期
            self.delete(event.cache_key)
            self.logger.debug(f"响应更新事件删除缓存: {event.cache_key}")

    def _handle_clear_event(self, event):
        """处理缓存清空事件"""
        # 根据事件范围清空缓存
        if hasattr(event, "pattern") and event.pattern:
            # 按模式清空
            self.clear_by_pattern(event.pattern)
            self.logger.debug(f"按模式清空缓存: {event.pattern}")
        else:
            # 全部清空
            self.clear()
            self.logger.debug("清空所有缓存")

    def set(self, key: str, value: Any, ttl: int | None = None, **kwargs) -> bool:
        """设置缓存并发布事件"""
        # 检查是否已存在
        exists_before = self.exists(key)

        # 调用父类方法
        result = super().set(key, value, ttl, **kwargs)

        # 发布事件
        if result and self._events_enabled and self._event_manager:
            event_type = EventType.CACHE_UPDATE if exists_before else EventType.CACHE_SET
            self._publish_cache_event(event_type, key, value)

        return result

    def delete(self, key: str) -> bool:
        """删除缓存并发布事件"""
        # 获取删除前的值
        old_value = self.get(key) if self.exists(key) else None

        # 调用父类方法
        result = super().delete(key)

        # 发布事件
        if result and self._events_enabled and self._event_manager:
            self._publish_cache_event(EventType.CACHE_DELETE, key, old_value)

        return result

    def clear(self) -> bool:
        """清空缓存并发布事件"""
        # 调用父类方法
        result = super().clear()

        # 发布事件
        if result and self._events_enabled and self._event_manager:
            self._publish_cache_event(EventType.CACHE_CLEAR, "*", None)

        return result

    def clear_by_pattern(self, pattern: str) -> int:
        """按模式清空缓存并发布事件"""
        # 调用父类方法
        count = super().clear_by_pattern(pattern)

        # 发布事件
        if count > 0 and self._events_enabled and self._event_manager:
            self._publish_cache_event(EventType.CACHE_CLEAR, pattern, None)

        return count

    def _publish_cache_event(self, event_type: EventType, key: str, value: Any):
        """发布缓存事件"""
        try:
            if not self._event_manager:
                return

            event_data = {
                "cache_key": key,
                "value": value,
                "timestamp": datetime.now(),
                "source": f"EventAwareCacheManager_{self.strategy.name}",
            }

            self._event_manager.publish(event_type, event_data)
            self.logger.debug(f"发布缓存事件: {event_type.value}, key: {key}")

        except Exception as e:
            self.logger.error(f"发布缓存事件失败: {e}")

    def invalidate_dependencies(self, key: str, dependent_keys: list[str]):
        """失效依赖缓存"""
        if not self._events_enabled or not self._event_manager:
            # 如果事件未启用,直接删除
            for dep_key in dependent_keys:
                self.delete(dep_key)
            return

        try:
            event_data = {
                "cache_key": key,
                "dependent_keys": dependent_keys,
                "timestamp": datetime.now(),
                "source": f"EventAwareCacheManager_{self.strategy.name}",
            }

            self._event_manager.publish(EventType.CACHE_INVALIDATE, event_data)
            self.logger.debug(f"发布依赖失效事件: {key} -> {dependent_keys}")

        except Exception as e:
            self.logger.error(f"发布依赖失效事件失败: {e}")

    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        stats = super().get_stats()

        # 添加事件相关统计
        stats.update(
            {
                "events_enabled": self._events_enabled,
                "subscriber_id": self._subscriber_id,
                "event_manager_active": self._event_manager is not None,
            }
        )

        return stats

    def close(self):
        """关闭缓存管理器"""
        # 取消事件订阅
        if self._subscriber_id and self._event_manager:
            try:
                self._event_manager.unsubscribe(self._subscriber_id)
                self.logger.debug(f"取消事件订阅: {self._subscriber_id}")
            except Exception as e:
                self.logger.error(f"取消事件订阅失败: {e}")

        # 调用父类关闭方法
        super().close()

        self.logger.info("事件感知缓存管理器已关闭")

    def __enter__(self):
        """上下文管理器入口"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()

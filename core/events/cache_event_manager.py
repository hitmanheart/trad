"""统一缓存事件通知管理器

提供统一的缓存失效通知机制，解决数据更新后缓存不同步问题。
基于现有事件系统扩展，实现缓存事件的发布和订阅。
"""

import threading
from collections.abc import Callable
from typing import Any

from core.events.event_queue import EventQueue
from core.events.event_types import EventType
from core.events.events import CacheClearEvent, CacheInvalidateEvent, CacheUpdateEvent
from core.logging.log_config import get_logger


class CacheEventSubscriber:
    """缓存事件订阅者接口"""

    def __init__(self, callback: Callable[[Any], None], event_types: set[EventType]):
        self.callback = callback
        self.event_types = event_types
        self.subscriber_id = id(self)


class CacheEventManager:
    """统一缓存事件通知管理器

    功能：
    1. 缓存事件发布和订阅
    2. 级联失效通知
    3. 事件过滤和路由
    4. 异步事件处理
    """

    def __init__(self, event_queue: EventQueue | None = None):
        self.logger = get_logger(__name__)
        self._lock = threading.RLock()

        # 事件队列
        self._event_queue = event_queue or EventQueue()

        # 订阅者管理
        self._subscribers: dict[EventType, list[CacheEventSubscriber]] = {
            EventType.CACHE_INVALIDATE: [],
            EventType.CACHE_UPDATE: [],
            EventType.CACHE_CLEAR: [],
        }

        # 缓存键依赖关系映射
        self._cache_dependencies: dict[str, set[str]] = {}

        # 事件处理统计
        self._event_stats = {"published": 0, "processed": 0, "failed": 0}

        self.logger.info("缓存事件管理器初始化完成")

    def subscribe(self, callback: Callable[[Any], None], event_types: set[EventType]) -> str:
        """订阅缓存事件

        Args:
            callback: 事件处理回调函数
            event_types: 订阅的事件类型集合

        Returns:
            订阅者ID
        """
        with self._lock:
            subscriber = CacheEventSubscriber(callback, event_types)

            for event_type in event_types:
                if event_type in self._subscribers:
                    self._subscribers[event_type].append(subscriber)

            self.logger.debug(
                f"新增缓存事件订阅者: {subscriber.subscriber_id}, 事件类型: {event_types}"
            )
            return str(subscriber.subscriber_id)

    def unsubscribe(self, subscriber_id: str) -> bool:
        """取消订阅

        Args:
            subscriber_id: 订阅者ID

        Returns:
            是否成功取消订阅
        """
        with self._lock:
            removed = False
            for event_type, subscribers in self._subscribers.items():
                self._subscribers[event_type] = [
                    sub for sub in subscribers if str(sub.subscriber_id) != subscriber_id
                ]
                if len(subscribers) != len(self._subscribers[event_type]):
                    removed = True

            if removed:
                self.logger.debug(f"取消缓存事件订阅: {subscriber_id}")
            return removed

    def publish_cache_invalidate(
        self,
        cache_key: str,
        cache_type: str,
        invalidation_reason: str = "data_update",
        cascade: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """发布缓存失效事件

        Args:
            cache_key: 缓存键
            cache_type: 缓存类型
            invalidation_reason: 失效原因
            cascade: 是否级联失效
            metadata: 附加元数据

        Returns:
            是否成功发布
        """
        try:
            # 计算受影响的缓存键
            affected_keys = []
            if cascade:
                affected_keys = self._get_dependent_keys(cache_key)

            event = CacheInvalidateEvent(
                cache_key=cache_key,
                cache_type=cache_type,
                affected_keys=affected_keys,
                invalidation_reason=invalidation_reason,
                cascade=cascade,
                metadata=metadata or {},
            )

            self._event_queue.put(event)
            self._event_stats["published"] += 1

            self.logger.debug(f"发布缓存失效事件: {cache_key}, 类型: {cache_type}, 级联: {cascade}")

            # 异步处理事件
            self._process_event_async(event)

            return True

        except Exception as e:
            self.logger.error(f"发布缓存失效事件失败: {e}")
            self._event_stats["failed"] += 1
            return False

    def publish_cache_update(
        self,
        cache_key: str,
        cache_type: str,
        new_value: Any = None,
        ttl: int | None = None,
        priority: str = "normal",
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """发布缓存更新事件

        Args:
            cache_key: 缓存键
            cache_type: 缓存类型
            new_value: 新的缓存值
            ttl: 生存时间
            priority: 更新优先级
            metadata: 附加元数据

        Returns:
            是否成功发布
        """
        try:
            event = CacheUpdateEvent(
                cache_key=cache_key,
                cache_type=cache_type,
                new_value=new_value,
                ttl=ttl,
                priority=priority,
                metadata=metadata or {},
            )

            self._event_queue.put(event)
            self._event_stats["published"] += 1

            self.logger.debug(f"发布缓存更新事件: {cache_key}, 类型: {cache_type}")

            # 异步处理事件
            self._process_event_async(event)

            return True

        except Exception as e:
            self.logger.error(f"发布缓存更新事件失败: {e}")
            self._event_stats["failed"] += 1
            return False

    def publish_cache_clear(
        self,
        clear_scope: str,
        pattern: str | None = None,
        cache_type: str | None = None,
        force: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """发布缓存清理事件

        Args:
            clear_scope: 清理范围
            pattern: 清理模式
            cache_type: 缓存类型
            force: 是否强制清理
            metadata: 附加元数据

        Returns:
            是否成功发布
        """
        try:
            event = CacheClearEvent(
                clear_scope=clear_scope,
                pattern=pattern,
                cache_type=cache_type,
                force=force,
                metadata=metadata or {},
            )

            self._event_queue.put(event)
            self._event_stats["published"] += 1

            self.logger.debug(f"发布缓存清理事件: 范围={clear_scope}, 模式={pattern}")

            # 异步处理事件
            self._process_event_async(event)

            return True

        except Exception as e:
            self.logger.error(f"发布缓存清理事件失败: {e}")
            self._event_stats["failed"] += 1
            return False

    def register_cache_dependency(self, parent_key: str, dependent_key: str):
        """注册缓存依赖关系

        Args:
            parent_key: 父缓存键
            dependent_key: 依赖的缓存键
        """
        with self._lock:
            if parent_key not in self._cache_dependencies:
                self._cache_dependencies[parent_key] = set()
            self._cache_dependencies[parent_key].add(dependent_key)

            self.logger.debug(f"注册缓存依赖: {parent_key} -> {dependent_key}")

    def _get_dependent_keys(self, cache_key: str) -> list[str]:
        """获取依赖的缓存键列表"""
        with self._lock:
            return list(self._cache_dependencies.get(cache_key, set()))

    def _process_event_async(self, event):
        """异步处理事件"""

        def process():
            try:
                subscribers = self._subscribers.get(event.type, [])
                for subscriber in subscribers:
                    if event.type in subscriber.event_types:
                        try:
                            subscriber.callback(event)
                            self._event_stats["processed"] += 1
                        except Exception as e:
                            self.logger.error(f"事件处理回调失败: {e}")
                            self._event_stats["failed"] += 1
            except Exception as e:
                self.logger.error(f"异步事件处理失败: {e}")
                self._event_stats["failed"] += 1

        # 在新线程中处理事件
        threading.Thread(target=process, daemon=True).start()

    def get_stats(self) -> dict[str, Any]:
        """获取事件处理统计信息"""
        with self._lock:
            return {
                "event_stats": self._event_stats.copy(),
                "subscriber_count": {
                    event_type.value: len(subscribers)
                    for event_type, subscribers in self._subscribers.items()
                },
                "dependency_count": len(self._cache_dependencies),
                "queue_size": self._event_queue.qsize(),
            }


# 全局缓存事件管理器实例
_cache_event_manager: CacheEventManager | None = None
_manager_lock = threading.Lock()


def get_cache_event_manager() -> CacheEventManager:
    """获取全局缓存事件管理器实例（单例模式）"""
    global _cache_event_manager

    if _cache_event_manager is None:
        with _manager_lock:
            if _cache_event_manager is None:
                _cache_event_manager = CacheEventManager()

    return _cache_event_manager

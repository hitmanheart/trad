"""优化状态服务

设计原则：
1. 统一状态查询接口
2. 智能缓存策略
3. 异步状态更新
4. 性能监控与优化
"""

import asyncio
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from zinfra.logging import get_logger

logger = get_logger(__name__)
JsonDict = dict[str, object]


class StatusType(Enum):
    """状态类型枚举"""

    TASK = "task"
    SERVICE = "service"
    DOWNLOAD = "download"
    PROCESSING = "processing"
    SYSTEM = "system"


class StatusLevel(Enum):
    """状态级别枚举"""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    SUCCESS = "success"


@dataclass
class StatusInfo:
    """状态信息"""

    id: str
    type: StatusType
    level: StatusLevel
    title: str
    message: str
    progress: float | None = None
    details: JsonDict | None = None
    timestamp: float | None = None
    tags: set[str] | None = None

    def __post_init__(self) -> None:
        if self.timestamp is None:
            self.timestamp = time.time()
        if self.tags is None:
            self.tags = set()


class OptimizedStatusService:
    """优化状态服务"""

    def __init__(
        self,
        cache_ttl: int = 30,  # 30秒缓存
        max_status_history: int = 1000,
        enable_async_updates: bool = True,
    ) -> None:
        """初始化优化状态服务

        Args:
            cache_ttl: 缓存TTL（秒）
            max_status_history: 最大状态历史记录数
            enable_async_updates: 是否启用异步更新

        """
        self.logger = logger
        self.cache_ttl = cache_ttl
        self.max_status_history = max_status_history
        self.enable_async_updates = enable_async_updates

        # 状态存储
        self._status_store: dict[str, StatusInfo] = {}
        self._status_history: list[StatusInfo] = []
        self._status_cache: dict[str, object] = {}
        self._cache_timestamps: dict[str, float] = {}

        # 订阅者管理
        self._subscribers: dict[str, list[Callable[[StatusInfo], None]]] = {}
        self._type_subscribers: dict[StatusType, list[Callable[[StatusInfo], None]]] = {}

        # 异步任务管理
        self._update_queue: asyncio.Queue = asyncio.Queue()
        self._background_task: asyncio.Task | None = None

        if self.enable_async_updates:
            self._start_background_worker()

        # 统计信息
        self._stats = {
            "total_updates": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "notifications_sent": 0,
        }

    def update_status(
        self,
        status_id: str,
        status_type: StatusType,
        level: StatusLevel,
        title: str,
        message: str,
        progress: float | None = None,
        details: JsonDict | None = None,
        tags: set[str] | None = None,
        notify_subscribers: bool = True,
    ) -> None:
        """更新状态

        Args:
            status_id: 状态ID
            status_type: 状态类型
            level: 状态级别
            title: 状态标题
            message: 状态消息
            progress: 进度（0-100）
            details: 详细信息
            tags: 标签集合
            notify_subscribers: 是否通知订阅者

        """
        status_info = StatusInfo(
            id=status_id,
            type=status_type,
            level=level,
            title=title,
            message=message,
            progress=progress,
            details=details or {},
            tags=tags or set(),
        )

        # 更新状态存储
        self._status_store[status_id] = status_info

        # 添加到历史记录
        self._add_to_history(status_info)

        # 清理相关缓存
        self._invalidate_cache_by_status_id(status_id)

        # 更新统计
        self._stats["total_updates"] += 1

        # 通知订阅者
        if notify_subscribers:
            if self.enable_async_updates:
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    self._notify_subscribers(status_info)
                else:
                    if self._background_task is None:
                        self._start_background_worker()
                    if self._background_task is None:
                        self._notify_subscribers(status_info)
                    else:
                        loop.create_task(self._async_notify_subscribers(status_info))
            else:
                self._notify_subscribers(status_info)

        self.logger.debug(
            "状态已更新: %s - %s",
            status_id,
            title,
            extra={
                "status_id": status_id,
                "type": status_type.value,
                "level": level.value,
            },
        )

    def get_status(self, status_id: str) -> StatusInfo | None:
        """获取状态信息

        Args:
            status_id: 状态ID

        Returns:
            状态信息或None

        """
        return self._status_store.get(status_id)

    def get_statuses_by_type(
        self,
        status_type: StatusType,
        use_cache: bool = True,
    ) -> list[StatusInfo]:
        """根据类型获取状态列表

        Args:
            status_type: 状态类型
            use_cache: 是否使用缓存

        Returns:
            状态信息列表

        """
        cache_key = f"type_{status_type.value}"

        # 检查缓存
        if use_cache and self._is_cache_valid(cache_key):
            self._stats["cache_hits"] += 1
            cached = self._cached_status_list(cache_key)
            if cached is not None:
                return cached

        # 从存储中获取
        statuses = [status for status in self._status_store.values() if status.type == status_type]

        # 按时间戳排序（最新的在前）
        statuses.sort(key=lambda s: s.timestamp or 0, reverse=True)

        # 更新缓存
        if use_cache:
            self._set_cache(cache_key, statuses)
            self._stats["cache_misses"] += 1

        return statuses

    def get_statuses_by_level(
        self,
        level: StatusLevel,
        use_cache: bool = True,
    ) -> list[StatusInfo]:
        """根据级别获取状态列表

        Args:
            level: 状态级别
            use_cache: 是否使用缓存

        Returns:
            状态信息列表

        """
        cache_key = f"level_{level.value}"

        # 检查缓存
        if use_cache and self._is_cache_valid(cache_key):
            self._stats["cache_hits"] += 1
            cached = self._cached_status_list(cache_key)
            if cached is not None:
                return cached

        # 从存储中获取
        statuses = [status for status in self._status_store.values() if status.level == level]

        # 按时间戳排序
        statuses.sort(key=lambda s: s.timestamp or 0, reverse=True)

        # 更新缓存
        if use_cache:
            self._set_cache(cache_key, statuses)
            self._stats["cache_misses"] += 1

        return statuses

    def get_statuses_by_tags(
        self,
        tags: str | set[str],
        use_cache: bool = True,
    ) -> list[StatusInfo]:
        """根据标签获取状态列表

        Args:
            tags: 标签或标签集合
            use_cache: 是否使用缓存

        Returns:
            状态信息列表

        """
        if isinstance(tags, str):
            tags = {tags}

        cache_key = f"tags_{'_'.join(sorted(tags))}"

        # 检查缓存
        if use_cache and self._is_cache_valid(cache_key):
            self._stats["cache_hits"] += 1
            cached = self._cached_status_list(cache_key)
            if cached is not None:
                return cached

        # 从存储中获取
        statuses = [
            status
            for status in self._status_store.values()
            if status.tags and tags.intersection(status.tags)
        ]

        # 按时间戳排序
        statuses.sort(key=lambda s: s.timestamp or 0, reverse=True)

        # 更新缓存
        if use_cache:
            self._set_cache(cache_key, statuses)
            self._stats["cache_misses"] += 1

        return statuses

    def get_all_statuses(self, use_cache: bool = True) -> list[StatusInfo]:
        """获取所有状态

        Args:
            use_cache: 是否使用缓存

        Returns:
            所有状态信息列表

        """
        cache_key = "all_statuses"

        # 检查缓存
        if use_cache and self._is_cache_valid(cache_key):
            self._stats["cache_hits"] += 1
            cached = self._cached_status_list(cache_key)
            if cached is not None:
                return cached

        # 从存储中获取
        statuses = list(self._status_store.values())

        # 按时间戳排序
        statuses.sort(key=lambda s: s.timestamp or 0, reverse=True)

        # 更新缓存
        if use_cache:
            self._set_cache(cache_key, statuses)
            self._stats["cache_misses"] += 1

        return statuses

    def remove_status(self, status_id: str) -> bool:
        """移除状态

        Args:
            status_id: 状态ID

        Returns:
            是否成功移除

        """
        if status_id in self._status_store:
            del self._status_store[status_id]
            self._invalidate_cache_by_status_id(status_id)
            return True
        return False

    def clear_statuses_by_type(self, status_type: StatusType) -> int:
        """清理指定类型的状态

        Args:
            status_type: 状态类型

        Returns:
            清理的状态数量

        """
        removed_count = 0
        status_ids_to_remove = [
            status_id
            for status_id, status in self._status_store.items()
            if status.type == status_type
        ]

        for status_id in status_ids_to_remove:
            if self.remove_status(status_id):
                removed_count += 1

        return removed_count

    def subscribe(
        self,
        callback: Callable[[StatusInfo], None],
        status_id: str | None = None,
        status_type: StatusType | None = None,
    ) -> str:
        """订阅状态更新

        Args:
            callback: 回调函数
            status_id: 特定状态ID（可选）
            status_type: 特定状态类型（可选）

        Returns:
            订阅ID

        """
        subscription_id = str(uuid.uuid4())

        if status_id:
            if status_id not in self._subscribers:
                self._subscribers[status_id] = []
            self._subscribers[status_id].append(callback)
        elif status_type:
            if status_type not in self._type_subscribers:
                self._type_subscribers[status_type] = []
            self._type_subscribers[status_type].append(callback)

        return subscription_id

    def unsubscribe(self, subscription_id: str) -> bool:
        """取消订阅

        Args:
            subscription_id: 订阅ID

        Returns:
            是否成功取消

        """
        # 这里简化实现，实际应该维护订阅ID到回调的映射
        return True

    def get_status_history(
        self,
        limit: int | None = None,
        status_type: StatusType | None = None,
    ) -> list[StatusInfo]:
        """获取状态历史

        Args:
            limit: 限制数量
            status_type: 状态类型过滤

        Returns:
            状态历史列表

        """
        history = self._status_history

        if status_type:
            history = [s for s in history if s.type == status_type]

        if limit:
            history = history[:limit]

        return history

    def get_stats(self) -> JsonDict:
        """获取服务统计信息"""
        return {
            **self._stats,
            "active_statuses": len(self._status_store),
            "history_size": len(self._status_history),
            "cache_size": len(self._status_cache),
            "subscribers": sum(len(subs) for subs in self._subscribers.values()),
            "type_subscribers": sum(len(subs) for subs in self._type_subscribers.values()),
        }

    def _add_to_history(self, status_info: StatusInfo) -> None:
        """添加到历史记录"""
        self._status_history.insert(0, status_info)

        # 限制历史记录大小
        if len(self._status_history) > self.max_status_history:
            self._status_history = self._status_history[: self.max_status_history]

    def _is_cache_valid(self, cache_key: str) -> bool:
        """检查缓存是否有效"""
        if cache_key not in self._status_cache:
            return False

        timestamp = self._cache_timestamps.get(cache_key, 0)
        return time.time() - timestamp < self.cache_ttl

    def _cached_status_list(self, cache_key: str) -> list[StatusInfo] | None:
        cached = self._status_cache.get(cache_key)
        if not isinstance(cached, list):
            return None
        if not all(isinstance(item, StatusInfo) for item in cached):
            return None
        return cached

    def _set_cache(self, cache_key: str, data: object) -> None:
        """设置缓存"""
        self._status_cache[cache_key] = data
        self._cache_timestamps[cache_key] = time.time()

    def _invalidate_cache_by_status_id(self, status_id: str) -> None:
        """根据状态ID失效相关缓存"""
        # 简化实现：清空所有缓存
        self._status_cache.clear()
        self._cache_timestamps.clear()

    def _notify_subscribers(self, status_info: StatusInfo) -> None:
        """通知订阅者"""
        # 通知特定状态ID的订阅者
        if status_info.id in self._subscribers:
            for callback in self._subscribers[status_info.id]:
                try:
                    callback(status_info)
                    self._stats["notifications_sent"] += 1
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                    self.logger.error("通知订阅者失败: %s", e)

        # 通知特定类型的订阅者
        if status_info.type in self._type_subscribers:
            for callback in self._type_subscribers[status_info.type]:
                try:
                    callback(status_info)
                    self._stats["notifications_sent"] += 1
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                    self.logger.error("通知类型订阅者失败: %s", e)

    async def _async_notify_subscribers(self, status_info: StatusInfo) -> None:
        """异步通知订阅者"""
        await self._update_queue.put(("notify", status_info))

    def _start_background_worker(self) -> None:
        """启动后台工作线程"""

        async def worker():
            while True:
                try:
                    operation, data = await self._update_queue.get()
                    if operation == "notify":
                        self._notify_subscribers(data)
                    self._update_queue.task_done()
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                    self.logger.error("后台工作线程错误: %s", e)

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.logger.warning("未检测到运行中的 event loop，跳过异步状态后台 worker 启动")
            return
        self._background_task = loop.create_task(worker())

    def shutdown(self) -> None:
        """关闭服务"""
        if self._background_task:
            self._background_task.cancel()

        self.logger.info("优化状态服务已关闭")


# 全局优化状态服务实例
optimized_status_service = OptimizedStatusService()


# 便捷函数
def update_status(
    status_id: str,
    status_type: StatusType,
    level: StatusLevel,
    title: str,
    message: str,
    progress: float | None = None,
    details: JsonDict | None = None,
    tags: set[str] | None = None,
) -> None:
    """便捷的状态更新函数"""
    return optimized_status_service.update_status(
        status_id,
        status_type,
        level,
        title,
        message,
        progress,
        details,
        tags,
    )


def get_status(status_id: str) -> StatusInfo | None:
    """便捷的获取状态函数"""
    return optimized_status_service.get_status(status_id)


def get_statuses_by_type(status_type: StatusType) -> list[StatusInfo]:
    """便捷的按类型获取状态函数"""
    return optimized_status_service.get_statuses_by_type(status_type)


__all__ = [
    "OptimizedStatusService",
    "StatusInfo",
    "StatusLevel",
    "StatusType",
    "get_status",
    "get_statuses_by_type",
    "optimized_status_service",
    "update_status",
]

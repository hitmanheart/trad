"""增强状态缓存管理器

设计原则：
1. 多级缓存策略（内存 + 磁盘）
2. 智能缓存失效机制
3. 异步缓存更新
4. 缓存性能监控
"""

import asyncio
import builtins
import pickle
import time
from pathlib import Path
from typing import Any

from zinfra.logging import get_logger

logger = get_logger(__name__)


class CacheEntry:
    """缓存条目"""

    def __init__(
        self,
        key: str,
        value: object,
        ttl: int = 300,
        priority: int = 1,
        tags: set[str] | None = None,
    ) -> None:
        """初始化缓存条目

        Args:
            key: 缓存键
            value: 缓存值
            ttl: 生存时间（秒）
            priority: 优先级（1-10，数字越大优先级越高）
            tags: 标签集合，用于批量失效

        """
        self.key = key
        self.value = value
        self.ttl = ttl
        self.priority = priority
        self.tags = tags or set()
        self.created_at = time.time()
        self.accessed_at = time.time()
        self.access_count = 0
        self.size = self._calculate_size(value)

    def _calculate_size(self, value: object) -> int:
        """计算值的大小（字节）"""
        try:
            return len(pickle.dumps(value))
        except (pickle.PickleError, TypeError, AttributeError, RecursionError):
            return len(str(value))

    def is_expired(self) -> bool:
        """检查是否过期"""
        return time.time() - self.created_at > self.ttl

    def touch(self) -> None:
        """更新访问时间和计数"""
        self.accessed_at = time.time()
        self.access_count += 1

    def get_age(self) -> float:
        """获取缓存年龄（秒）"""
        return time.time() - self.created_at

    def get_idle_time(self) -> float:
        """获取空闲时间（秒）"""
        return time.time() - self.accessed_at


class EnhancedStatusCacheManager:
    """增强状态缓存管理器"""

    def __init__(
        self,
        max_memory_size: int = 100 * 1024 * 1024,  # 100MB
        max_entries: int = 10000,
        default_ttl: int = 300,  # 5分钟
        disk_cache_dir: str | None = None,
        enable_disk_cache: bool = True,
        enable_async_update: bool = True,
    ) -> None:
        """初始化缓存管理器

        Args:
            max_memory_size: 最大内存使用量（字节）
            max_entries: 最大缓存条目数
            default_ttl: 默认TTL（秒）
            disk_cache_dir: 磁盘缓存目录
            enable_disk_cache: 是否启用磁盘缓存
            enable_async_update: 是否启用异步更新

        """
        self.logger = logger
        self.max_memory_size = max_memory_size
        self.max_entries = max_entries
        self.default_ttl = default_ttl
        self.enable_disk_cache = enable_disk_cache
        self.enable_async_update = enable_async_update

        # 内存缓存
        self._memory_cache: dict[str, CacheEntry] = {}
        self._tag_index: dict[str, set[str]] = {}  # 标签到键的映射

        # 磁盘缓存
        if disk_cache_dir:
            self.disk_cache_dir = Path(disk_cache_dir)
        else:
            self.disk_cache_dir = Path.cwd() / ".cache" / "status"

        if self.enable_disk_cache:
            self.disk_cache_dir.mkdir(parents=True, exist_ok=True)

        # 统计信息
        self._stats = {
            "hits": 0,
            "misses": 0,
            "evictions": 0,
            "disk_reads": 0,
            "disk_writes": 0,
            "async_updates": 0,
        }

        # 异步任务队列
        self._update_queue: asyncio.Queue = asyncio.Queue()
        self._background_task: asyncio.Task | None = None

        if self.enable_async_update:
            self._start_background_worker()

    def get(self, key: str, default: object = None) -> object:
        """获取缓存值

        Args:
            key: 缓存键
            default: 默认值

        Returns:
            缓存值或默认值

        """
        # 检查内存缓存
        if key in self._memory_cache:
            entry = self._memory_cache[key]
            if not entry.is_expired():
                entry.touch()
                self._stats["hits"] += 1
                return entry.value
            # 过期，从内存中移除
            self._remove_from_memory(key)

        # 检查磁盘缓存
        if self.enable_disk_cache:
            disk_value = self._get_from_disk(key)
            if disk_value is not None:
                # 从磁盘加载到内存
                self.set(key, disk_value, ttl=self.default_ttl)
                self._stats["hits"] += 1
                return disk_value

        self._stats["misses"] += 1
        return default

    def set(
        self,
        key: str,
        value: object,
        ttl: int | None = None,
        priority: int = 1,
        tags: set[str] | None = None,
        persist_to_disk: bool = True,
    ) -> None:
        """设置缓存值

        Args:
            key: 缓存键
            value: 缓存值
            ttl: 生存时间（秒）
            priority: 优先级
            tags: 标签集合
            persist_to_disk: 是否持久化到磁盘

        """
        if ttl is None:
            ttl = self.default_ttl

        # 创建缓存条目
        entry = CacheEntry(key, value, ttl, priority, tags)

        # 检查是否需要清理内存
        self._ensure_memory_capacity()

        # 添加到内存缓存
        self._memory_cache[key] = entry

        # 更新标签索引
        if tags:
            for tag in tags:
                if tag not in self._tag_index:
                    self._tag_index[tag] = set()
                self._tag_index[tag].add(key)

        # 异步持久化到磁盘
        if self.enable_disk_cache and persist_to_disk:
            if self.enable_async_update:
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    self._persist_to_disk(key, value)
                else:
                    if self._background_task is None:
                        self._start_background_worker()
                    if self._background_task is None:
                        self._persist_to_disk(key, value)
                    else:
                        loop.create_task(self._async_persist_to_disk(key, value))
            else:
                self._persist_to_disk(key, value)

    def delete(self, key: str) -> bool:
        """删除缓存条目

        Args:
            key: 缓存键

        Returns:
            是否成功删除

        """
        deleted = False

        # 从内存中删除
        if key in self._memory_cache:
            _ = self._memory_cache[key]
            self._remove_from_memory(key)
            deleted = True

        # 从磁盘中删除
        if self.enable_disk_cache:
            disk_path = self._get_disk_path(key)
            if disk_path.exists():
                disk_path.unlink()
                deleted = True

        return deleted

    def invalidate_by_tags(self, tags: str | builtins.set[str]) -> int:
        """根据标签批量失效缓存

        Args:
            tags: 标签或标签集合

        Returns:
            失效的缓存条目数量

        """
        if isinstance(tags, str):
            tags = {tags}

        invalidated_count = 0
        keys_to_remove = set()

        for tag in tags:
            if tag in self._tag_index:
                keys_to_remove.update(self._tag_index[tag])

        for key in keys_to_remove:
            if self.delete(key):
                invalidated_count += 1

        return invalidated_count

    def clear(self) -> None:
        """清空所有缓存"""
        # 清空内存缓存
        self._memory_cache.clear()
        self._tag_index.clear()

        # 清空磁盘缓存
        if self.enable_disk_cache and self.disk_cache_dir.exists():
            for cache_file in self.disk_cache_dir.glob("*.cache"):
                cache_file.unlink()

        self.logger.info("所有缓存已清空")

    def cleanup_expired(self) -> int:
        """清理过期缓存

        Returns:
            清理的缓存条目数量

        """
        expired_keys = []
        for key, entry in self._memory_cache.items():
            if entry.is_expired():
                expired_keys.append(key)

        for key in expired_keys:
            self._remove_from_memory(key)

        self.logger.info("清理了 %s 个过期缓存条目", len(expired_keys))
        return len(expired_keys)

    def get_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        memory_usage = sum(entry.size for entry in self._memory_cache.values())

        return {
            **self._stats,
            "memory_entries": len(self._memory_cache),
            "memory_usage": memory_usage,
            "memory_usage_mb": memory_usage / (1024 * 1024),
            "hit_rate": (
                self._stats["hits"] / (self._stats["hits"] + self._stats["misses"])
                if (self._stats["hits"] + self._stats["misses"]) > 0
                else 0
            ),
            "tag_count": len(self._tag_index),
        }

    def _ensure_memory_capacity(self) -> None:
        """确保内存容量足够"""
        current_size = sum(entry.size for entry in self._memory_cache.values())

        # 如果超过内存限制或条目数限制，进行清理
        while current_size > self.max_memory_size or len(self._memory_cache) >= self.max_entries:
            # 选择要清理的条目（LRU + 优先级）
            victim_key = self._select_eviction_victim()
            if victim_key:
                self._remove_from_memory(victim_key)
                self._stats["evictions"] += 1
                current_size = sum(entry.size for entry in self._memory_cache.values())
            else:
                break

    def _select_eviction_victim(self) -> str | None:
        """选择要清理的缓存条目"""
        if not self._memory_cache:
            return None

        # 优先清理过期的条目
        for key, entry in self._memory_cache.items():
            if entry.is_expired():
                return key

        # 按优先级和访问时间选择
        victim_key = min(
            self._memory_cache.keys(),
            key=lambda k: (
                self._memory_cache[k].priority,
                -self._memory_cache[k].get_idle_time(),
            ),
        )
        return victim_key

    def _remove_from_memory(self, key: str) -> None:
        """从内存中移除缓存条目"""
        if key in self._memory_cache:
            entry = self._memory_cache.pop(key)

            # 更新标签索引
            for tag in entry.tags:
                if tag in self._tag_index:
                    self._tag_index[tag].discard(key)
                    if not self._tag_index[tag]:
                        del self._tag_index[tag]

    def _get_disk_path(self, key: str) -> Path:
        """获取磁盘缓存文件路径"""
        # 使用键的哈希值作为文件名，避免特殊字符问题
        import hashlib

        key_hash = hashlib.md5(key.encode()).hexdigest()
        return self.disk_cache_dir / f"{key_hash}.cache"

    def _get_from_disk(self, key: str) -> object:
        """从磁盘获取缓存值"""
        try:
            disk_path = self._get_disk_path(key)
            if disk_path.exists():
                with open(disk_path, "rb") as f:
                    data = pickle.load(f)
                    self._stats["disk_reads"] += 1
                    return data
        except (OSError, EOFError, pickle.PickleError, AttributeError, ValueError) as e:
            self.logger.warning("从磁盘读取缓存失败 %s: %s", key, e)

        return None

    def _persist_to_disk(self, key: str, value: object) -> None:
        """持久化到磁盘"""
        try:
            disk_path = self._get_disk_path(key)
            with open(disk_path, "wb") as f:
                pickle.dump(value, f)
                self._stats["disk_writes"] += 1
        except (OSError, pickle.PickleError, TypeError, AttributeError, RecursionError) as e:
            self.logger.warning("持久化到磁盘失败 %s: %s", key, e)

    async def _async_persist_to_disk(self, key: str, value: object) -> None:
        """异步持久化到磁盘"""
        await self._update_queue.put(("persist", key, value))
        self._stats["async_updates"] += 1

    def _start_background_worker(self) -> None:
        """启动后台工作线程"""

        async def worker():
            while True:
                try:
                    operation, key, value = await self._update_queue.get()
                    if operation == "persist":
                        self._persist_to_disk(key, value)
                    self._update_queue.task_done()
                except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
                    self.logger.error("后台工作线程错误: %s", e)

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.logger.warning("未检测到运行中的 event loop，跳过异步缓存后台 worker 启动")
            return
        self._background_task = loop.create_task(worker())

    def shutdown(self) -> None:
        """关闭缓存管理器"""
        if self._background_task:
            self._background_task.cancel()

        self.logger.info("缓存管理器已关闭")


# 全局缓存管理器实例
enhanced_cache_manager = EnhancedStatusCacheManager()


# 便捷函数
def get_cache(key: str, default: object = None) -> object:
    """便捷的获取缓存函数"""
    return enhanced_cache_manager.get(key, default)


def set_cache(
    key: str,
    value: object,
    ttl: int | None = None,
    tags: set[str] | None = None,
) -> None:
    """便捷的设置缓存函数"""
    return enhanced_cache_manager.set(key, value, ttl=ttl, tags=tags)


def clear_cache_by_tags(tags: str | set[str]) -> int:
    """便捷的按标签清理缓存函数"""
    return enhanced_cache_manager.invalidate_by_tags(tags)


__all__ = [
    "CacheEntry",
    "EnhancedStatusCacheManager",
    "clear_cache_by_tags",
    "enhanced_cache_manager",
    "get_cache",
    "set_cache",
]

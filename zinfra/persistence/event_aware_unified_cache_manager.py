#!/usr/bin/env python3
"""事件感知统一缓存管理器"""

from typing import Any


class EventAwareUnifiedCacheManager:
    """事件感知统一缓存管理器类"""

    def __init__(self):
        """初始化缓存管理器"""
        self._cache = {}

    def get_cache(self, key: str) -> Any | None:
        """获取缓存值"""
        return self._cache.get(key)

    def set_cache(self, key: str, value: Any):
        """设置缓存值"""
        self._cache[key] = value

    def delete_cache(self, key: str) -> bool:
        """删除缓存值"""
        if key in self._cache:
            del self._cache[key]
            return True
        return False

    def clear_cache(self) -> None:
        """清空缓存"""
        self._cache.clear()

    def has_cache(self, key: str) -> bool:
        """检查缓存是否存在"""
        return key in self._cache

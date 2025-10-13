"""缓存兼容性适配�?
为现有代码提供dict-like接口，内部使用统一缓存管理
"""

from collections.abc import Iterator
from typing import Any


class CacheCompatibilityAdapter:
    """缓存兼容性适配�?
    提供dict-like接口，内部使用统一缓存管理
    保持向后兼容，同时享受统一缓存的优�?    """

    def __init__(self, cache_manager, fallback_dict=None):
        """初始化适配�?
        Args:
            cache_manager: 统一缓存管理器实�?            fallback_dict: 备用字典（向后兼容）
        """
        self._cache_manager = cache_manager
        self._fallback_dict = fallback_dict or {}

    def __getitem__(self, key: str) -> Any:
        """获取缓存�?- 优化版本"""
        # 先检查键是否存在
        if not self._cache_manager.exists(key):
            raise KeyError(key)
        # 键存在，获取值（可能为None�?        return self._cache_manager.get(key)

    def __setitem__(self, key: str, value: Any) -> None:
        """设置缓存�?- 优化版本"""
        self._cache_manager.set(key, value)

    def __delitem__(self, key: str) -> None:
        """删除缓存�?- 优化版本"""
        # 先检查键是否存在
        if not self._cache_manager.exists(key):
            raise KeyError(key)
        # 键存在，执行删除
        self._cache_manager.delete(key)

    def __contains__(self, key: str) -> bool:
        """检查键是否存在"""
        return self._cache_manager.exists(key)

    def __len__(self) -> int:
        """获取缓存大小"""
        if hasattr(self._cache_manager, "size"):
            return self._cache_manager.size()
        return 0

    def __iter__(self) -> Iterator[str]:
        """迭代所有键"""
        return iter(self._cache_manager.keys())

    def get(self, key: str, default: Any = None) -> Any:
        """获取值，支持默认�?""
        value = self._cache_manager.get(key)
        return value if value is not None else default

    def pop(self, key: str, default: Any = None) -> Any:
        """弹出�?""
        value = self._cache_manager.get(key)
        if value is not None:
            self._cache_manager.delete(key)
            return value
        if default is not None:
            return default
        raise KeyError(key)

    def clear(self) -> None:
        """清空缓存"""
        self._cache_manager.clear()

    def keys(self) -> Iterator[str]:
        """获取所有键"""
        return iter(self._cache_manager.keys())

    def values(self) -> Iterator[Any]:
        """获取所有�?""
        for key in self._cache_manager.keys():
            yield self._cache_manager.get(key)

    def items(self) -> Iterator[tuple[str, Any]]:
        """获取所有键值对"""
        for key in self._cache_manager.keys():
            yield key, self._cache_manager.get(key)

    def update(self, other: dict[str, Any]) -> None:
        """更新缓存"""
        for key, value in other.items():
            self._cache_manager.set(key, value)

    def setdefault(self, key: str, default: Any = None) -> Any:
        """设置默认�?""
        if not self._cache_manager.exists(key):
            self._cache_manager.set(key, default)
            return default
        return self._cache_manager.get(key)

    def popitem(self) -> tuple[str, Any]:
        """弹出并返回一个键值对"""
        keys = list(self._cache_manager.keys())
        if not keys:
            raise KeyError("popitem(): dictionary is empty")
        
        # 选择第一个键
        key = keys[0]
        value = self._cache_manager.get(key)
        self._cache_manager.delete(key)
        return key, value

    # 向后兼容方法
    def set(self, key: str, value: Any) -> None:
        """设置值（向后兼容�?""
        self._cache_manager.set(key, value)

    def exists(self, key: str) -> bool:
        """检查是否存在（向后兼容�?""
        return self._cache_manager.exists(key)

    def delete(self, key: str) -> bool:
        """删除键（向后兼容�?""
        return self._cache_manager.delete(key)

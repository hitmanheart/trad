"""缓存兼容性适配器模块

提供缓存兼容性适配功能，支持不同缓存实现的兼容性转换。
"""

import logging
import threading
from typing import Any

from .exceptions import CacheError
from .persistence.cache_strategy_manager import (
    CacheLevel,
    CachePriority,
    CacheStrategy,
    UnifiedCacheManager,
)
from .web_performance.unified_cache_engine import UnifiedCacheEngine

logger = logging.getLogger(__name__)


class CacheCompatibilityAdapter:
    """缓存兼容性适配器类

    提供缓存兼容性适配功能，支持不同缓存实现的兼容性转换。
    """

    def __init__(
        self,
        cache_type_or_manager: str | Any = "memory",
        cache_config: dict[str, Any] | None = None,
    ):
        """初始化缓存兼容性适配器

        Args:
            cache_type_or_manager: 缓存类型字符串或缓存管理器实例
            cache_config: 缓存配置，默认为None
        """
        self._cache_config = cache_config or {}

        # 如果传入的是字符串，创建缓存管理器；否则直接使用传入的管理器
        if isinstance(cache_type_or_manager, str):
            self._cache_type = cache_type_or_manager
            self._cache_manager = self._create_cache_manager()
        else:
            # 直接使用传入的缓存管理器实例
            self._cache_manager = cache_type_or_manager
            self._cache_type = "unified"

        # 兼容性映射
        self._compatibility_map = {
            "get": "get",
            "set": "set",
            "delete": "delete",
            "exists": "exists",
            "clear": "clear",
            "size": "get_size",
            "keys": "get_keys",
            "ttl": "get_ttl",
            "expire": "set_ttl",
        }

        # 线程安全
        self._lock = threading.RLock()
        # 兼容分支使用统计（治理用，不影响业务语义）
        self._compat_stats: dict[str, int] = {"legacy_set_signature_fallback": 0}

    def _create_cache_manager(self) -> UnifiedCacheManager | UnifiedCacheEngine:
        """创建缓存管理器

        Returns:
            Union[UnifiedCacheManager, UnifiedCacheEngine]: 缓存管理器实例
        """
        if self._cache_type == "memory":
            # 使用统一缓存管理器的内存策略
            strategy = CacheStrategy(
                name="memory_cache",
                ttl_seconds=self._cache_config.get("default_ttl", 300),
                level=CacheLevel.MEMORY_ONLY,
                priority=CachePriority.HIGH,
                max_size=self._cache_config.get("max_size", 1000),
            )
            return UnifiedCacheManager(strategy)
        elif self._cache_type == "redis":
            # 使用统一缓存管理器的分布式策略
            strategy = CacheStrategy(
                name="redis_cache",
                ttl_seconds=self._cache_config.get("default_ttl", 300),
                level=CacheLevel.DISTRIBUTED,
                priority=CachePriority.HIGH,
                max_size=self._cache_config.get("max_size", 10000),
            )
            return UnifiedCacheManager(strategy)
        elif self._cache_type == "unified":
            # 使用统一缓存引擎
            return UnifiedCacheEngine()
        else:
            raise ValueError(f"不支持的缓存类型: {self._cache_type}")

    def get(self, key: str, default: Any = None) -> Any:
        """获取缓存值

        Args:
            key: 缓存键
            default: 默认值

        Returns:
            Any: 缓存值，如果不存在则返回默认值
        """
        try:
            with self._lock:
                value = self._cache_manager.get(key)
                return value if value is not None else default

        except Exception as e:
            raise CacheError(f"获取缓存失败: {e}") from e

    def set(self, key: str, value: Any, ttl: int | None = None) -> bool:
        """设置缓存值

        Args:
            key: 缓存键
            value: 缓存值
            ttl: TTL（秒），如果为None则使用默认TTL

        Returns:
            bool: 设置是否成功
        """
        try:
            with self._lock:
                # Prefer legacy cache manager signature: set(key, value)
                if ttl is None:
                    try:
                        return self._cache_manager.set(key, value)
                    except TypeError:
                        self._compat_stats["legacy_set_signature_fallback"] += 1
                        logger.debug(
                            "CacheCompatibilityAdapter.set: fallback to unified signature; "
                            "key=%s count=%s",
                            key,
                            self._compat_stats["legacy_set_signature_fallback"],
                        )
                        # Fall back to unified signature: set(key, value, ttl)
                        return self._cache_manager.set(key, value, ttl)

                return self._cache_manager.set(key, value, ttl)

        except Exception as e:
            raise CacheError(f"设置缓存失败: {e}") from e

    def delete(self, key: str) -> bool:
        """删除缓存项

        Args:
            key: 缓存键

        Returns:
            bool: 删除是否成功
        """
        try:
            with self._lock:
                return self._cache_manager.delete(key)

        except Exception as e:
            raise CacheError(f"删除缓存失败: {e}") from e

    def exists(self, key: str) -> bool:
        """检查缓存项是否存在

        Args:
            key: 缓存键

        Returns:
            bool: 是否存在
        """
        try:
            with self._lock:
                return self._cache_manager.exists(key)

        except Exception as e:
            raise CacheError(f"检查缓存存在失败: {e}") from e

    def clear(self) -> None:
        """清空所有缓存项

        Raises:
            CacheError: 如果清空失败
        """
        try:
            with self._lock:
                self._cache_manager.clear()

        except Exception as e:
            raise CacheError(f"清空缓存失败: {e}") from e

    def size(self) -> int:
        """获取当前缓存项数

        Returns:
            int: 缓存项数
        """
        try:
            with self._lock:
                # Prefer legacy cache manager interface used by unit tests.
                if hasattr(self._cache_manager, "size") and callable(self._cache_manager.size):
                    return self._cache_manager.size()
                if hasattr(self._cache_manager, "get_size") and callable(
                    self._cache_manager.get_size
                ):
                    return self._cache_manager.get_size()
                return 0

        except Exception as e:
            raise CacheError(f"获取缓存大小失败: {e}") from e

    def keys(self) -> list:
        """获取所有缓存键

        Returns:
            list: 缓存键列表
        """
        try:
            with self._lock:
                # Prefer legacy cache manager interface used by unit tests.
                if hasattr(self._cache_manager, "keys") and callable(self._cache_manager.keys):
                    return self._cache_manager.keys()
                if hasattr(self._cache_manager, "get_keys") and callable(
                    self._cache_manager.get_keys
                ):
                    return self._cache_manager.get_keys()
                return []

        except Exception as e:
            raise CacheError(f"获取缓存键失败: {e}") from e

    def ttl(self, key: str) -> int | None:
        """获取缓存项的剩余TTL

        Args:
            key: 缓存键

        Returns:
            Optional[int]: 剩余TTL（秒），如果不存在则返回None
        """
        try:
            with self._lock:
                if hasattr(self._cache_manager, "get_ttl"):
                    return self._cache_manager.get_ttl(key)
                else:
                    # 对于不支持TTL查询的缓存，返回None
                    return None

        except Exception as e:
            raise CacheError(f"获取缓存TTL失败: {e}") from e

    def expire(self, key: str, ttl: int) -> bool:
        """设置缓存项的TTL

        Args:
            key: 缓存键
            ttl: TTL（秒）

        Returns:
            bool: 设置是否成功
        """
        try:
            with self._lock:
                if hasattr(self._cache_manager, "set_ttl"):
                    return self._cache_manager.set_ttl(key, ttl)
                else:
                    # 对于不支持设置TTL的缓存，尝试重新设置值
                    value = self.get(key)
                    if value is not None:
                        return self.set(key, value, ttl)
                    return False

        except Exception as e:
            raise CacheError(f"设置缓存TTL失败: {e}") from e

    def get_stats(self) -> dict[str, Any]:
        """获取统计信息

        Returns:
            Dict[str, Any]: 统计信息字典
        """
        try:
            with self._lock:
                if hasattr(self._cache_manager, "get_stats"):
                    return self._cache_manager.get_stats()
                else:
                    return {}

        except Exception as e:
            raise CacheError(f"获取缓存统计失败: {e}") from e

    def reset_stats(self) -> None:
        """重置统计信息"""
        try:
            with self._lock:
                if hasattr(self._cache_manager, "reset_stats"):
                    self._cache_manager.reset_stats()

        except Exception as e:
            raise CacheError(f"重置缓存统计失败: {e}") from e

    def ping(self) -> bool:
        """检查缓存连接是否正常

        Returns:
            bool: 连接是否正常
        """
        try:
            with self._lock:
                if hasattr(self._cache_manager, "ping"):
                    return self._cache_manager.ping()
                else:
                    # 对于不支持ping的缓存，尝试简单的get操作
                    test_key = "__ping_test__"
                    self.set(test_key, "test", 1)
                    value = self.get(test_key)
                    self.delete(test_key)
                    return value == "test"

        except Exception as e:
            raise CacheError(f"缓存连接检查失败: {e}") from e

    def get_cache_info(self) -> dict[str, Any]:
        """获取缓存信息

        Returns:
            Dict[str, Any]: 缓存信息字典
        """
        try:
            with self._lock:
                info = {
                    "cache_type": self._cache_type,
                    "cache_config": self._cache_config.copy(),
                    "size": self.size(),
                    "stats": self.get_stats(),
                }

                # 添加特定缓存类型的信息
                if self._cache_type == "memory":
                    info.update(
                        {
                            "max_size": getattr(self._cache_manager, "_max_size", 0),
                            "hit_rate": getattr(self._cache_manager, "get_hit_rate", lambda: 0)(),
                        }
                    )
                elif self._cache_type == "redis":
                    if hasattr(self._cache_manager, "get_info"):
                        redis_info = self._cache_manager.get_info()
                        info.update(
                            {
                                "redis_version": redis_info.get("version", "unknown"),
                                "used_memory": redis_info.get("used_memory", 0),
                                "connected_clients": redis_info.get("connected_clients", 0),
                            }
                        )

                return info

        except Exception as e:
            raise CacheError(f"获取缓存信息失败: {e}") from e

    def reconfigure(
        self, cache_type: str | None = None, cache_config: dict[str, Any] | None = None
    ) -> None:
        """重新配置缓存适配器

        Args:
            cache_type: 新的缓存类型
            cache_config: 新的缓存配置
        """
        try:
            with self._lock:
                if cache_type is not None:
                    self._cache_type = cache_type

                if cache_config is not None:
                    self._cache_config.update(cache_config)

                # 重新创建缓存管理器
                self._cache_manager = self._create_cache_manager()

        except Exception as e:
            raise CacheError(f"重新配置缓存失败: {e}") from e

    def add_compatibility_mapping(self, legacy_method: str, new_method: str) -> None:
        """添加兼容性映射

        Args:
            legacy_method: 遗留方法名
            new_method: 新方法名
        """
        with self._lock:
            self._compatibility_map[legacy_method] = new_method

    def get_compatibility_mapping(self) -> dict[str, str]:
        """获取兼容性映射

        Returns:
            Dict[str, str]: 兼容性映射字典
        """
        return self._compatibility_map.copy()

    def __getattr__(self, name: str) -> Any:
        """动态处理兼容性方法调用

        Args:
            name: 方法名

        Returns:
            Any: 方法调用结果
        """
        if name in self._compatibility_map:
            new_method = self._compatibility_map[name]
            if hasattr(self, new_method):
                return getattr(self, new_method)

        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 适配器的字符串表示
        """
        info = self.get_cache_info()
        return f"CacheCompatibilityAdapter(type={self._cache_type}, size={info['size']})"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 适配器的表示形式
        """
        try:
            # 获取缓存数据用于显示
            cache_data = dict(self.items())
            return f"CacheCompatibilityAdapter({cache_data})"
        except Exception:
            # 如果获取数据失败，返回基本信息
            return (
                f"<CacheCompatibilityAdapter type={self._cache_type} config={self._cache_config}>"
            )

    # Dict接口支持
    def __getitem__(self, key: str) -> Any:
        """支持dict风格的获取操作"""
        if not self.exists(key):
            raise KeyError(key)
        if hasattr(self._cache_manager, "get") and callable(self._cache_manager.get):
            return self._cache_manager.get(key)
        return self.get(key)

    def __setitem__(self, key: str, value: Any) -> None:
        """支持dict风格的设置操作"""
        self.set(key, value)

    def __delitem__(self, key: str) -> None:
        """支持dict风格的删除操作"""
        if not self.exists(key):
            raise KeyError(key)
        self.delete(key)

    def __contains__(self, key: str) -> bool:
        """支持in操作符"""
        return self.exists(key)

    def __len__(self) -> int:
        """支持len()函数"""
        return self.size()

    def __iter__(self):
        """支持迭代"""
        return iter(self.keys())

    def items(self) -> list[tuple[str, Any]]:
        """返回键值对（优先使用底层 cache manager 的 items 接口）。"""
        if hasattr(self._cache_manager, "items") and callable(self._cache_manager.items):
            return list(self._cache_manager.items())
        return [(key, self.get(key)) for key in self.keys()]

    def values(self) -> list[Any]:
        """返回所有值（优先使用底层 cache manager 的 values 接口）。"""
        if hasattr(self._cache_manager, "values") and callable(self._cache_manager.values):
            return list(self._cache_manager.values())
        return [self.get(key) for key in self.keys()]

    def setdefault(self, key: str, default: Any = None) -> Any:
        """如果键不存在则设置默认值并返回"""
        if self.exists(key):
            return self.get(key)
        else:
            self.set(key, default)
            return default

    def pop(self, key: str, default: Any = None) -> Any:
        """删除并返回键对应的值"""
        key_exists = False
        try:
            key_exists = self.exists(key)
        except Exception:
            key_exists = False

        if not key_exists:
            if default is None:
                raise KeyError(key)
            return default

        if hasattr(self._cache_manager, "get") and callable(self._cache_manager.get):
            value = self._cache_manager.get(key)
        else:
            value = self.get(key, default)

        self.delete(key)
        return default if value is None else value

    def popitem(self) -> tuple[str, Any]:
        """删除并返回任意一个键值对"""
        keys_list = list(self.keys())
        if not keys_list:
            raise KeyError("popitem(): dictionary is empty")
        key = keys_list[0]
        value = self.get(key)
        self.delete(key)
        return key, value

    def copy(self) -> dict[str, Any]:
        """返回缓存的浅拷贝"""
        return dict(self.items())

    def update(self, other: dict[str, Any] | Any) -> None:
        """更新缓存内容"""
        if hasattr(other, "items"):
            for key, value in other.items():
                self.set(key, value)
        else:
            for key, value in other:
                self.set(key, value)


# 全局缓存适配器实例
_cache_adapter_instance: CacheCompatibilityAdapter | None = None


def get_cache_adapter(
    cache_type: str = "memory", cache_config: dict[str, Any] | None = None
) -> CacheCompatibilityAdapter:
    """获取全局缓存适配器实例

    Args:
        cache_type: 缓存类型
        cache_config: 缓存配置

    Returns:
        CacheCompatibilityAdapter: 缓存适配器实例
    """
    global _cache_adapter_instance

    if _cache_adapter_instance is None:
        _cache_adapter_instance = CacheCompatibilityAdapter(cache_type, cache_config)

    return _cache_adapter_instance


def set_cache_adapter(adapter: CacheCompatibilityAdapter) -> None:
    """设置全局缓存适配器实例

    Args:
        adapter: 缓存适配器实例
    """
    global _cache_adapter_instance
    _cache_adapter_instance = adapter


def reconfigure_cache_adapter(
    cache_type: str | None = None, cache_config: dict[str, Any] | None = None
) -> None:
    """重新配置全局缓存适配器

    Args:
        cache_type: 新的缓存类型
        cache_config: 新的缓存配置
    """
    global _cache_adapter_instance

    if _cache_adapter_instance is not None:
        _cache_adapter_instance.reconfigure(cache_type, cache_config)

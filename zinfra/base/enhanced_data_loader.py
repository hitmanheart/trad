"""增强数据加载器模块

提供增强的数据加载功能，支持缓存、重试、数据验证等高级特性。
"""

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sized
from pathlib import Path

from share.exceptions.core_exceptions import DataLoaderError

from ..persistence.cache_strategy_manager import (
    CacheLevel,
    CachePriority,
    CacheStrategy,
    UnifiedCacheManager,
)

JsonDict = dict[str, object]


class EnhancedDataLoader(ABC):
    """增强数据加载器类

    提供增强的数据加载功能，包括缓存、重试、数据验证等。
    """

    def __init__(
        self,
        name: str = "enhanced_data_loader",
        config: Mapping[str, object] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """初始化增强数据加载器

        Args:
            name: 加载器名称
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        self._name = name
        self._config: JsonDict = dict(config) if config is not None else {}
        self._logger = logger or logging.getLogger(name)
        self._data: object = None
        self._loaded = False
        self._source: str | None = None

        # 缓存管理器
        cache_ttl = self._config_int("cache_ttl", default=3600, minimum=0)
        cache_max_size = self._config_int("cache_max_size", default=1000, minimum=1)
        cache_strategy = CacheStrategy(
            name=f"{name}_cache",
            ttl_seconds=cache_ttl,
            level=CacheLevel.MEMORY_ONLY,
            priority=CachePriority.MEDIUM,
            max_size=cache_max_size,
        )
        self._cache_manager = UnifiedCacheManager(cache_strategy)

        # 重试配置
        self._retry_attempts = self._config_int("retry_attempts", default=3, minimum=1)
        self._retry_delay = self._config_float("retry_delay", default=1.0, minimum=0.0)

        # 统计信息
        self._stats = {
            "load_count": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "retry_count": 0,
            "error_count": 0,
        }

    @property
    def name(self) -> str:
        """获取加载器名称

        Returns:
            str: 加载器名称
        """
        return self._name

    @property
    def config(self) -> JsonDict:
        """获取配置

        Returns:
            dict[str, object]: 配置字典
        """
        return self._config.copy()

    @property
    def data(self) -> object:
        """获取加载的数据

        Returns:
            object: 加载的数据

        Raises:
            DataLoaderError: 如果数据未加载
        """
        if not self._loaded:
            raise DataLoaderError(f"数据加载器 {self._name} 尚未加载数据")
        return self._data

    @property
    def is_loaded(self) -> bool:
        """检查数据是否已加载

        Returns:
            bool: 是否已加载
        """
        return self._loaded

    @property
    def source(self) -> str | None:
        """获取数据源

        Returns:
            Optional[str]: 数据源路径或标识符
        """
        return self._source

    @property
    def stats(self) -> dict[str, int]:
        """获取统计信息

        Returns:
            Dict[str, int]: 统计信息字典
        """
        return self._stats.copy()

    def load(self, source: str | Path, **kwargs: object) -> object:
        """加载数据（带缓存和重试）

        Args:
            source: 数据源路径或标识符
            **kwargs: 额外的加载参数

        Returns:
            object: 加载的数据

        Raises:
            DataLoaderError: 如果加载失败
        """
        try:
            self._stats["load_count"] += 1

            # 生成缓存键
            cache_key = self._generate_cache_key(source, kwargs)

            # 尝试从缓存获取
            cached_data = self._cache_manager.get(cache_key)
            if cached_data is not None:
                self._stats["cache_hits"] += 1
                self._logger.debug("从缓存加载数据: %s", source)
                self._data = cached_data
                self._loaded = True
                self._source = str(source)
                return self._data

            self._stats["cache_misses"] += 1

            # 带重试的数据加载
            data = self._load_with_retry(source, **kwargs)

            # 数据验证
            self._validate_data(data)

            # 缓存数据
            self._cache_manager.set(cache_key, data)

            self._data = data
            self._loaded = True
            self._source = str(source)

            self._logger.info("数据加载完成，数据大小: %s", self._get_data_size())
            return self._data

        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self._stats["error_count"] += 1
            self._logger.error("数据加载失败: %s", e)
            raise DataLoaderError(f"数据加载失败: {e}") from e

    def reload(self, **kwargs: object) -> object:
        """重新加载数据

        Args:
            **kwargs: 额外的加载参数

        Returns:
            object: 重新加载的数据

        Raises:
            DataLoaderError: 如果重新加载失败
        """
        if not self._source:
            raise DataLoaderError("无法重新加载，未设置数据源")

        # 清除缓存
        cache_key = self._generate_cache_key(self._source, kwargs)
        self._cache_manager.delete(cache_key)

        self._loaded = False
        self._data = None

        return self.load(self._source, **kwargs)

    def unload(self) -> None:
        """卸载数据

        释放内存中的数据和相关资源。
        """
        self._data = None
        self._loaded = False
        self._source = None
        self._logger.info("数据已卸载")

    def clear_cache(self) -> None:
        """清除缓存

        清除所有缓存的数据。
        """
        self._cache_manager.clear()
        self._logger.info("缓存已清除")

    def get_info(self) -> JsonDict:
        """获取加载器信息

        Returns:
            dict[str, object]: 加载器信息字典
        """
        return {
            "name": self._name,
            "source": self._source,
            "loaded": self._loaded,
            "data_size": self._get_data_size() if self._loaded else 0,
            "config": self._config.copy(),
            "stats": self._stats.copy(),
            "cache_info": {
                "strategy": self._cache_manager.strategy.name,
                "size": self._cache_manager.get_size(),
                "stats": self._cache_manager.get_stats(),
            },
        }

    def update_config(self, config: Mapping[str, object]) -> None:
        """更新配置

        Args:
            config: 新的配置字典
        """
        config_updates = dict(config)
        self._config.update(config_updates)

        # 更新缓存配置
        if "cache_max_size" in config:
            max_size = config["cache_max_size"]
            if isinstance(max_size, int) and max_size > 0:
                self._cache_manager.strategy.max_size = max_size
        if "cache_ttl" in config:
            # 注意：UnifiedCacheManager使用CacheStrategy配置TTL
            pass  # TTL在创建CacheStrategy时设置

        # 更新重试配置
        if "retry_attempts" in config:
            retry_attempts = config["retry_attempts"]
            if isinstance(retry_attempts, int):
                self._retry_attempts = retry_attempts
        if "retry_delay" in config:
            retry_delay = config["retry_delay"]
            if isinstance(retry_delay, int | float):
                self._retry_delay = float(retry_delay)

        self._logger.info("更新数据加载器 %s 的配置", self._name)

    @abstractmethod
    def _load_data(self, source: str | Path, **kwargs: object) -> object:
        """加载数据的抽象方法

        子类应该重写此方法来实现具体的数据加载逻辑。

        Args:
            source: 数据源路径或标识符
            **kwargs: 额外的加载参数

        Returns:
            object: 加载的数据
        """
        pass

    def _load_with_retry(self, source: str | Path, **kwargs: object) -> object:
        """带重试的数据加载

        Args:
            source: 数据源路径或标识符
            **kwargs: 额外的加载参数

        Returns:
            object: 加载的数据

        Raises:
            DataLoaderError: 如果所有重试都失败
        """
        last_exception = None

        for attempt in range(self._retry_attempts):
            try:
                if attempt > 0:
                    self._stats["retry_count"] += 1
                    self._logger.warning("第 %s 次重试加载数据: %s", attempt, source)
                    time.sleep(self._retry_delay)

                return self._load_data(source, **kwargs)

            except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
                last_exception = e
                self._logger.warning("第 %s 次加载失败: %s", attempt + 1, e)

        # 所有重试都失败
        raise DataLoaderError(
            f"数据加载失败，经过 {self._retry_attempts} 次重试: {last_exception}"
        ) from last_exception

    def _validate_data(self, data: object) -> None:
        """验证数据

        Args:
            data: 要验证的数据

        Raises:
            DataLoaderError: 如果数据无效
        """
        if data is None:
            raise DataLoaderError("加载的数据为空")

        # 检查数据是否为空（如果支持长度检查）
        if hasattr(data, "__len__") and len(data) == 0:
            raise DataLoaderError("加载的数据为空")

        # 子类可以重写此方法来实现更复杂的验证逻辑
        self._custom_validate_data(data)

    @abstractmethod
    def _custom_validate_data(self, data: object) -> None:
        """自定义数据验证

        子类可以重写此方法来实现特定的数据验证逻辑。

        Args:
            data: 要验证的数据
        """
        pass

    def _generate_cache_key(self, source: str | Path, kwargs: Mapping[str, object]) -> str:
        """生成缓存键

        Args:
            source: 数据源路径或标识符
            kwargs: 加载参数

        Returns:
            str: 缓存键
        """
        # 基于数据源和参数生成唯一的缓存键
        key_parts = [str(source)]

        # 添加参数信息（按字母顺序排序以确保一致性）
        for key in sorted(kwargs.keys()):
            key_parts.append(f"{key}={kwargs[key]}")

        return "::".join(key_parts)

    def _config_int(self, key: str, *, default: int, minimum: int | None = None) -> int:
        value = self._config.get(key, default)
        if not isinstance(value, (int, float, str)):
            return default
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        if minimum is not None:
            return max(minimum, parsed)
        return parsed

    def _config_float(
        self, key: str, *, default: float, minimum: float | None = None
    ) -> float:
        value = self._config.get(key, default)
        if not isinstance(value, (int, float, str)):
            return default
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return default
        if minimum is not None:
            return max(minimum, parsed)
        return parsed

    def _get_data_size(self) -> int:
        """获取数据大小

        Returns:
            int: 数据大小（字节数或元素数量）
        """
        if self._data is None:
            return 0

        try:
            # 尝试获取数据长度
            if isinstance(self._data, Sized):
                return len(self._data)

            # 尝试获取数据大小
            if hasattr(self._data, "size"):
                size = self._data.size
                return size if isinstance(size, int) else 1

            # 默认返回1
            return 1

        except (TypeError, ValueError, AttributeError):
            return 1

    def __str__(self) -> str:
        """字符串表示

        Returns:
            str: 加载器的字符串表示
        """
        status = "已加载" if self._loaded else "未加载"
        source_info = f" from {self._source}" if self._source else ""
        cache_info = f", 缓存命中率: {self._get_cache_hit_rate():.1%}"
        return f"{self._name} ({status}{source_info}{cache_info})"

    def __repr__(self) -> str:
        """表示形式

        Returns:
            str: 加载器的表示形式
        """
        return (
            f"<{self.__class__.__name__} name={self._name} "
            f"loaded={self._loaded} source={self._source}>"
        )

    def _get_cache_hit_rate(self) -> float:
        """获取缓存命中率

        Returns:
            float: 缓存命中率
        """
        total = self._stats["cache_hits"] + self._stats["cache_misses"]
        if total == 0:
            return 0.0
        return self._stats["cache_hits"] / total


# 为了向后兼容，提供 BaseDataLoader 别名
BaseDataLoader = EnhancedDataLoader

"""统一缓存引擎

整合所有缓存管理功能，提供统一的缓存接口和智能管理
"""

import gzip
import json
import pickle
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Mapping
from pathlib import Path

from zinfra.logging import get_logger

from .cache_monitor import CacheMonitor, get_cache_monitor
from .cache_optimizer import CacheOptimizer, OptimizationResult, get_cache_optimizer
from .cache_strategy_manager import (
    CacheConfig,
    CacheEntry,
    CacheLevel,
    CachePriority,
    CacheStrategy,
    CacheStrategyManager,
    get_cache_strategy_manager,
)

JsonDict = dict[str, object]


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _bool_value(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    return default


def _metadata_expired(metadata: Mapping[str, object]) -> bool:
    ttl = metadata.get("ttl")
    if ttl is None:
        return False
    timestamp = _float_value(metadata.get("timestamp"))
    ttl_seconds = _float_value(ttl)
    return timestamp > 0 and ttl_seconds > 0 and time.time() - timestamp > ttl_seconds


class CacheBackend:
    """缓存后端基类"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.logger = get_logger(f"CacheBackend_{name}")

    def get(self, key: str) -> object:
        raise NotImplementedError

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError

    def exists(self, key: str) -> bool:
        raise NotImplementedError

    def clear(self) -> None:
        raise NotImplementedError

    def get_size(self) -> int:
        raise NotImplementedError

    def get_entries(self) -> dict[str, CacheEntry]:
        """获取所有缓存条目（用于策略管理）"""
        raise NotImplementedError

    def remove_entries(self, keys: list[str]) -> int:
        """移除指定的缓存条目"""
        raise NotImplementedError


class PersistentCacheBackend(CacheBackend):
    """持久化缓存后端"""

    def __init__(self, name: str, cache_dir: str | None = None) -> None:
        super().__init__(name)
        self.cache_dir = Path(cache_dir or "cache") / name
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

        # 内存索引
        self._index: dict[str, JsonDict] = {}
        self._load_index()

    def get(self, key: str) -> object:
        raise NotImplementedError

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError

    def exists(self, key: str) -> bool:
        raise NotImplementedError

    def clear(self) -> None:
        raise NotImplementedError

    def get_size(self) -> int:
        raise NotImplementedError

    def _load_index(self) -> None:
        """加载索引文件"""
        index_file = self.cache_dir / "index.json"
        if index_file.exists():
            try:
                with open(index_file, encoding="utf-8") as f:
                    index_data: object = json.load(f)
                if isinstance(index_data, Mapping):
                    self._index = {
                        str(key): dict(value)
                        for key, value in index_data.items()
                        if isinstance(value, Mapping)
                    }
                else:
                    self._index = {}
            except (OSError, json.JSONDecodeError) as e:
                self.logger.warning("加载索引文件失败: %s", e)
                self._index = {}

    def _save_index(self) -> None:
        """保存索引文件"""
        try:
            index_file = self.cache_dir / "index.json"
            with open(index_file, "w", encoding="utf-8") as f:
                json.dump(self._index, f, ensure_ascii=False, indent=2)
        except OSError as e:
            self.logger.warning("保存索引文件失败: %s", e)

    def _remove_from_index(self, key: str) -> None:
        """从索引中移除条目"""
        if key in self._index:
            del self._index[key]
            self._save_index()


class MemoryCacheBackend(CacheBackend):
    """内存缓存后端"""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self._cache: dict[str, CacheEntry] = {}
        self._lock = threading.RLock()

    def get(self, key: str) -> object:
        with self._lock:
            entry = self._cache.get(key)
            if entry and not entry.is_expired():
                entry.touch()
                return entry.value
            if entry:
                # 清理过期条目
                del self._cache[key]
            return None

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        with self._lock:
            try:
                entry = CacheEntry(
                    key=key,
                    value=value,
                    timestamp=time.time(),
                    ttl=ttl,
                    size=self._estimate_size(value),
                )
                self._cache[key] = entry
                return True
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning("设置缓存失败 %s: %s", key, e)
                return False

    def delete(self, key: str) -> bool:
        with self._lock:
            return self._cache.pop(key, None) is not None

    def exists(self, key: str) -> bool:
        with self._lock:
            entry = self._cache.get(key)
            return entry is not None and not entry.is_expired()

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def get_size(self) -> int:
        with self._lock:
            return len(self._cache)

    def get_entries(self) -> dict[str, CacheEntry]:
        """获取所有缓存条目（用于策略管理）"""
        with self._lock:
            return self._cache.copy()

    def remove_entries(self, keys: list[str]) -> int:
        """移除指定的缓存条目"""
        with self._lock:
            removed = 0
            for key in keys:
                if key in self._cache:
                    del self._cache[key]
                    removed += 1
            return removed

    def _estimate_size(self, value: object) -> int:
        """估算值的大小"""
        try:
            return len(pickle.dumps(value))
        except (pickle.PickleError, TypeError, ValueError):
            return 1024  # 默认1KB


class UnifiedCacheEngine:
    """统一缓存引擎 - 整合所有缓存功能的核心组件"""

    def __init__(
        self,
        strategy_manager: CacheStrategyManager | None = None,
        monitor: CacheMonitor | None = None,
        optimizer: CacheOptimizer | None = None,
    ) -> None:
        self.logger = get_logger(__name__)
        self.strategy_manager = strategy_manager or get_cache_strategy_manager()
        self.monitor = monitor or get_cache_monitor()
        self.optimizer = optimizer or get_cache_optimizer()

        # 缓存后端存储
        self._backends: dict[str, dict[CacheLevel, CacheBackend]] = defaultdict(dict)
        self._lock = threading.RLock()

        # 缓存配置（必须在初始化默认后端前就绪）
        self._cache_configs: dict[str, CacheConfig] = {}

        # 初始化默认后端和UI缓存策略
        self._init_default_backends()
        self._init_ui_cache_strategies()

        # 后台任务控制
        self._background_tasks_enabled = False
        self._last_cleanup_time = time.time()
        self._last_optimization_time = time.time()

    def _init_ui_cache_strategies(self) -> None:
        """初始化UI专用缓存策略"""
        ui_configs = {
            "ui_service_status": CacheConfig(
                name="ui_service_status",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=10,  # 10秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.HIGH,
                max_size=100,
                tags={"ui", "service", "status"},
                description="UI服务状态缓存",
            ),
            "ui_system_metrics": CacheConfig(
                name="ui_system_metrics",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=15,  # 15秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.HIGH,
                max_size=50,
                tags={"ui", "system", "metrics"},
                description="UI系统指标缓存",
            ),
            "ui_alert_data": CacheConfig(
                name="ui_alert_data",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=30,  # 30秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.MEDIUM,
                max_size=200,
                tags={"ui", "alert", "data"},
                description="UI警报数据缓存",
            ),
            "ui_chart_data": CacheConfig(
                name="ui_chart_data",
                strategy=CacheStrategy.LRU,  # 添加strategy参数
                ttl_seconds=60,  # 1分钟
                level=CacheLevel.MEMORY,
                priority=CachePriority.MEDIUM,
                max_size=500,
                tags={"ui", "chart", "data"},
                description="UI图表数据缓存",
            ),
            # 状态缓存管理器功能整合
            "status_task": CacheConfig(
                name="status_task",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=2,  # 2秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.HIGH,
                max_size=100,
                tags={"status", "task"},
                description="任务状态缓存",
            ),
            "status_download": CacheConfig(
                name="status_download",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=1,  # 1秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.CRITICAL,
                max_size=50,
                tags={"status", "download"},
                description="下载状态缓存",
            ),
            "status_data": CacheConfig(
                name="status_data",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=5,  # 5秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.HIGH,
                max_size=200,
                tags={"status", "data"},
                description="数据状态缓存",
            ),
            "status_service": CacheConfig(
                name="status_service",
                strategy=CacheStrategy.TTL,  # 添加strategy参数
                ttl_seconds=3,  # 3秒
                level=CacheLevel.MEMORY,
                priority=CachePriority.HIGH,
                max_size=100,
                tags={"status", "service"},
                description="服务状态缓存",
            ),
        }

        # 注册所有UI和状态缓存配置
        for config in ui_configs.values():
            self.register_cache_config(config)

    def _init_default_backends(self) -> None:
        """初始化默认后端"""
        # 为默认配置创建后端
        for config in self.strategy_manager.list_configs():
            self._ensure_backend(config.name, config.level)
            self._cache_configs[config.name] = config
            self.monitor.register_cache(config.name)

    def _get_backend(self, cache_name: str, level: CacheLevel) -> CacheBackend | None:
        """获取缓存后端"""
        return self._backends.get(cache_name, {}).get(level)

    def _ensure_backend(self, cache_name: str, level: CacheLevel) -> CacheBackend:
        """确保后端存在"""
        if cache_name not in self._backends:
            self._backends[cache_name] = {}

        if level not in self._backends[cache_name]:
            backend: CacheBackend
            if level == CacheLevel.MEMORY:
                backend = MemoryCacheBackend(f"{cache_name}_memory")
            elif level in [CacheLevel.PERSISTENT, CacheLevel.SESSION]:
                backend = PersistentCacheBackendImpl(f"{cache_name}_{level.value}")
            else:
                # 分布式缓存暂时使用持久化后端
                backend = PersistentCacheBackendImpl(f"{cache_name}_distributed")

            self._backends[cache_name][level] = backend

        return self._backends[cache_name][level]

    def _extract_cache_name(self, key: str) -> str:
        """从键中提取缓存名称"""
        # 简单实现：使用键的前缀作为缓存名称
        parts = key.split(":", 1)
        return parts[0] if len(parts) > 1 else "default"

    def _get_or_create_config(self, cache_name: str, level: CacheLevel) -> CacheConfig:
        """获取或创建缓存配置"""
        if cache_name in self._cache_configs:
            return self._cache_configs[cache_name]

        # 创建默认配置
        from .cache_strategy_manager import CacheConfig, CachePriority, CacheStrategy

        config = CacheConfig(
            name=cache_name,
            level=level,
            strategy=CacheStrategy.LRU,
            priority=CachePriority.MEDIUM,
            ttl_seconds=300,
            max_size=100,
            description=f"自动创建的缓存配置 {cache_name}",
        )

        self.register_cache_config(config)
        return config

    def _get_cache_levels_for_get(self, requested_level: CacheLevel) -> list[CacheLevel]:
        """获取查找缓存的级别顺序"""
        # 按优先级顺序查找
        if requested_level == CacheLevel.MEMORY:
            return [CacheLevel.MEMORY]
        if requested_level == CacheLevel.SESSION:
            return [CacheLevel.MEMORY, CacheLevel.SESSION]
        if requested_level == CacheLevel.PERSISTENT:
            return [CacheLevel.MEMORY, CacheLevel.SESSION, CacheLevel.PERSISTENT]
        # DISTRIBUTED
        return [
            CacheLevel.MEMORY,
            CacheLevel.SESSION,
            CacheLevel.PERSISTENT,
            CacheLevel.DISTRIBUTED,
        ]

    def _promote_to_higher_level(self, key: str, value: object, cache_name: str) -> None:
        """将缓存提升到更高级别"""
        try:
            # 提升到内存缓存
            memory_backend = self._get_backend(cache_name, CacheLevel.MEMORY)
            if memory_backend:
                memory_backend.set(key, value)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("缓存提升失败 %s: %s", key, e)

    def _apply_eviction_strategy(
        self,
        cache_name: str,
        config: CacheConfig,
        backend: CacheBackend,
    ) -> None:
        """应用驱逐策略"""
        # 检查后端是否是MemoryCacheBackend类型
        if not isinstance(backend, MemoryCacheBackend):
            return

        strategy = self.strategy_manager.get_strategy(cache_name)
        if not strategy:
            return

        entries = backend.get_entries()
        keys_to_evict = strategy.should_evict(entries)

        if keys_to_evict:
            removed = backend.remove_entries(keys_to_evict)
            self.monitor.record_eviction(cache_name, removed)

    def _apply_optimization(self, cache_name: str, optimization: OptimizationResult) -> bool:
        """应用优化结果"""
        try:
            # 这里应该更新配置并重新创建后端
            # 简化实现，只记录日志
            self.logger.info("应用优化: %s - %s", cache_name, optimization.reason)
            return True
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("应用优化失败 %s: %s", cache_name, e)
            return False

    def _cleanup_expired_caches(self) -> None:
        """清理过期缓存"""
        try:
            for cache_name in self._backends:
                for level, backend in self._backends[cache_name].items():
                    # 只对MemoryCacheBackend清理过期缓存
                    if isinstance(backend, MemoryCacheBackend):
                        entries = backend.get_entries()
                        expired_keys = [key for key, entry in entries.items() if entry.is_expired()]

                        if expired_keys:
                            removed = backend.remove_entries(expired_keys)
                            self.logger.debug(
                                "清理过期缓存: %s(%s) - %s项",
                                cache_name,
                                level.value,
                                removed,
                            )
        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.warning("清理过期缓存失败: %s", e)

    def _estimate_size(self, value: object) -> int:
        """估算值的大小"""
        try:
            import pickle

            return len(pickle.dumps(value))
        except (pickle.PickleError, TypeError, ValueError):
            return 1024  # 默认1KB

    # 缓存管理方法
    def set(
        self, key: str, value: object, ttl: int | None = None, level: CacheLevel = CacheLevel.MEMORY
    ) -> bool:
        """设置缓存"""
        try:
            cache_name = self._extract_cache_name(key)
            config = self._get_or_create_config(cache_name, level)
            backend = self._ensure_backend(cache_name, level)

            # 设置缓存
            success = backend.set(key, value, ttl or config.ttl_seconds)
            if success:
                self.monitor.record_set(cache_name, size=1)

            return success
        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.warning("设置缓存失败 %s: %s", key, e)
            return False

    def get(self, key: str, default: object = None, level: CacheLevel | None = None) -> object:
        """获取缓存"""
        cache_name = self._extract_cache_name(key)  # 将变量定义移到try外面
        try:
            # 确定查找级别
            levels = [level] if level else self._get_cache_levels_for_get(CacheLevel.MEMORY)

            for search_level in levels:
                backend = self._get_backend(cache_name, search_level)
                if backend:
                    value = backend.get(key)
                    if value is not None:
                        self.monitor.record_hit(cache_name)
                        # 将低级别缓存提升到高级别
                        if search_level != CacheLevel.MEMORY:
                            self._promote_to_higher_level(key, value, cache_name)
                        return value

            self.monitor.record_miss(cache_name)
            return default
        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.warning("获取缓存失败 %s: %s", key, e)
            self.monitor.record_miss(cache_name)
            return default

    def delete(self, key: str, level: CacheLevel | None = None) -> bool:
        """删除缓存"""
        try:
            cache_name = self._extract_cache_name(key)
            deleted = False

            if level:
                # 删除指定级别的缓存
                backend = self._get_backend(cache_name, level)
                if backend:
                    deleted = backend.delete(key)
            else:
                # 删除所有级别的缓存
                for backend_dict in self._backends.get(cache_name, {}).values():
                    if backend_dict.delete(key):
                        deleted = True

            return deleted
        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.warning("删除缓存失败 %s: %s", key, e)
            return False

    def exists(self, key: str, level: CacheLevel | None = None) -> bool:
        """检查缓存是否存在"""
        try:
            cache_name = self._extract_cache_name(key)

            if level:
                # 检查指定级别的缓存
                backend = self._get_backend(cache_name, level)
                return backend.exists(key) if backend else False
            # 检查所有级别的缓存
            for backend_dict in self._backends.get(cache_name, {}).values():
                if backend_dict.exists(key):
                    return True
            return False
        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.warning("检查缓存存在性失败 %s: %s", key, e)
            return False

    def clear(self, pattern: str | None = None, level: CacheLevel | None = None) -> int:
        """清除缓存"""
        try:
            cleared_count = 0

            if pattern:
                # 根据模式清除缓存（简化实现）
                for _cache_name, backends in self._backends.items():
                    for cache_level, backend in backends.items():
                        if (not level or cache_level == level) and hasattr(backend, "clear"):
                            backend.clear()
                            cleared_count += 1
            else:
                # 清除所有缓存
                for _cache_name, backends in self._backends.items():
                    for cache_level, backend in backends.items():
                        if not level or cache_level == level:
                            if hasattr(backend, "clear"):
                                backend.clear()
                                cleared_count += 1

            return cleared_count
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("清除缓存失败: %s", e)
            return 0

    def get_or_set(
        self,
        key: str,
        factory: Callable[[], object],
        ttl: int | None = None,
        level: CacheLevel = CacheLevel.MEMORY,
    ) -> object:
        """获取缓存，不存在则通过工厂函数创建"""
        value = self.get(key, level=level)
        if value is None:
            value = factory()
            self.set(key, value, ttl, level)
        return value

    def get_cache_info(self, level: CacheLevel | None = None) -> JsonDict:
        """获取缓存信息"""
        info: JsonDict = {}
        try:
            for cache_name, backends in self._backends.items():
                cache_info: JsonDict = {}
                for cache_level, backend in backends.items():
                    if not level or cache_level == level:
                        cache_info[cache_level.value] = {
                            "size": backend.get_size(),
                            "config": self._cache_configs.get(
                                cache_name,
                                CacheConfig("", CacheLevel.MEMORY, CacheStrategy.LRU),
                            ).description,
                        }
                if cache_info:
                    info[cache_name] = cache_info
        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.warning("获取缓存信息失败: %s", e)

        return info

    def get_hit_rate(self, level: CacheLevel | None = None) -> float:
        """获取缓存命中率"""
        try:
            stats = self.monitor.get_cache_stats()
            total_hits = sum(s.hit_count for s in stats.values())
            total_requests = sum(s.total_requests for s in stats.values())

            return total_hits / total_requests if total_requests > 0 else 0.0
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("获取缓存命中率失败: %s", e)
            return 0.0

    def preload_cache(self, keys: list[str], factory: Callable[[str], object]) -> dict[str, bool]:
        """预加载缓存"""
        results = {}
        try:
            for key in keys:
                try:
                    value = factory(key)
                    success = self.set(key, value)
                    results[key] = success
                except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                    self.logger.warning("预加载缓存失败 %s: %s", key, e)
                    results[key] = False
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("预加载缓存过程失败: %s", e)

        return results

    def invalidate_pattern(self, pattern: str, level: CacheLevel | None = None) -> int:
        """根据模式失效缓存"""
        # 简化实现，直接清除所有缓存
        return self.clear(pattern, level)

    def get_cache_size(self, level: CacheLevel | None = None) -> int:
        """获取缓存大小"""
        try:
            total_size = 0
            for _cache_name, backends in self._backends.items():
                for cache_level, backend in backends.items():
                    if not level or cache_level == level:
                        total_size += backend.get_size()
            return total_size
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("获取缓存大小失败: %s", e)
            return 0

    def optimize_cache(self) -> JsonDict:
        """优化缓存"""
        try:
            optimizations = self.optimizer.optimize_all_caches(self._cache_configs)
            return {
                "optimizations": len(optimizations),
                "details": optimizations,
            }
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning("优化缓存失败: %s", e)
            return {"optimizations": 0, "error": str(e)}

    def register_cache_config(self, config: CacheConfig) -> None:
        """注册缓存配置"""
        with self._lock:
            self._cache_configs[config.name] = config
            self.strategy_manager.register_config(config)
            self.monitor.register_cache(config.name)
            # 确保后端存在
            self._ensure_backend(config.name, config.level)

    def get_cache_config(self, name: str) -> CacheConfig | None:
        """获取缓存配置"""
        with self._lock:
            return self._cache_configs.get(name)

    def list_cache_configs(self) -> list[CacheConfig]:
        """列出所有缓存配置"""
        with self._lock:
            return list(self._cache_configs.values())


_UNIFIED_CACHE_ENGINE_KEY = "zinfra.web_performance.UnifiedCacheEngine"


def get_unified_cache_engine() -> UnifiedCacheEngine:
    """获取统一缓存引擎的全局实例"""
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        _UNIFIED_CACHE_ENGINE_KEY,
        UnifiedCacheEngine,
    )


def reset_unified_cache_engine() -> None:
    """重置统一缓存引擎实例（主要用于测试）"""
    from zinfra.web_performance.di_lifecycle import reset_container_singleton

    def cleanup_engine(engine: UnifiedCacheEngine) -> None:
        engine.clear()

    reset_container_singleton(
        _UNIFIED_CACHE_ENGINE_KEY,
        UnifiedCacheEngine,
        cleanup=cleanup_engine,
    )


class PersistentCacheBackendImpl(PersistentCacheBackend):
    """持久化缓存后端实现"""

    def get(self, key: str) -> object:
        with self._lock:
            if key not in self._index:
                return None

            metadata = self._index[key]

            # 检查过期
            if _metadata_expired(metadata):
                self._remove_from_index(key)
                return None

            # 从文件读取
            try:
                file_path = self.cache_dir / f"{key}.cache"
                if file_path.exists():
                    with open(file_path, "rb") as f:
                        if _bool_value(metadata.get("compressed")):
                            data = gzip.decompress(f.read())
                        else:
                            data = f.read()
                        return pickle.loads(data)
            except (
                EOFError,
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
                AttributeError,
                gzip.BadGzipFile,
                pickle.PickleError,
            ) as e:
                self.logger.warning("读取缓存文件失败 %s: %s", key, e)
                self._remove_from_index(key)

            return None

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        with self._lock:
            try:
                # 序列化数据
                data = pickle.dumps(value)

                # 判断是否需要压缩
                compressed = len(data) > 1024  # 大于1KB时压缩
                if compressed:
                    data = gzip.compress(data)

                # 写入文件
                file_path = self.cache_dir / f"{key}.cache"
                with open(file_path, "wb") as f:
                    f.write(data)

                # 更新索引
                self._index[key] = {
                    "timestamp": time.time(),
                    "ttl": ttl,
                    "size": len(data),
                    "compressed": compressed,
                }

                self._save_index()
                return True

            except (
                OSError,
                RuntimeError,
                TypeError,
                ValueError,
                AttributeError,
                pickle.PickleError,
            ) as e:
                self.logger.warning("设置持久化缓存失败 %s: %s", key, e)
                return False

    def delete(self, key: str) -> bool:
        with self._lock:
            if key in self._index:
                self._remove_from_index(key)

                # 删除文件
                file_path = self.cache_dir / f"{key}.cache"
                try:
                    if file_path.exists():
                        file_path.unlink()
                except OSError as e:
                    self.logger.warning("删除缓存文件失败 %s: %s", key, e)

                return True
            return False

    def exists(self, key: str) -> bool:
        with self._lock:
            if key not in self._index:
                return False

            metadata = self._index[key]
            if _metadata_expired(metadata):
                self._remove_from_index(key)
                return False

            return True

    def clear(self) -> None:
        with self._lock:
            # 清理所有文件
            for file_path in self.cache_dir.glob("*.cache"):
                try:
                    file_path.unlink()
                except OSError as e:
                    self.logger.warning("删除缓存文件失败 %s: %s", file_path, e)

            self._index.clear()
            self._save_index()

    def get_size(self) -> int:
        with self._lock:
            return len(self._index)

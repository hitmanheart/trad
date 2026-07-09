"""验证缓存管理器"""

import hashlib
import threading
from collections.abc import Sequence
from typing import Protocol, cast

JsonDict = dict[str, object]


class _CacheBackend(Protocol):
    def get(self, key: str) -> object | None: ...

    def set(self, key: str, value: object, ttl: int) -> bool: ...


class _PerformanceMonitor(Protocol):
    def update_cache_metrics(self, cache_hits: int, cache_misses: int) -> None: ...

    def get_performance_report(self) -> dict[str, object]: ...

    def is_healthy(self) -> bool: ...


class _SerializableResult(Protocol):
    def to_dict(self) -> object: ...


class ValidationCacheManager:
    def __init__(
        self,
        cache_manager: object | None = None,
        performance_monitor: object | None = None,
        default_ttl: int = 3600,
    ) -> None:
        if cache_manager is None:
            from zinfra.persistence.cache_strategy_manager import resolve_cache_strategy_manager

            cache_strategy_manager = resolve_cache_strategy_manager(owner=self)
            self.cache_manager: _CacheBackend = cast(
                _CacheBackend,
                cache_strategy_manager.get_cache_manager("default"),
            )
        else:
            self.cache_manager = cast(_CacheBackend, cache_manager)
        self.performance_monitor = cast(_PerformanceMonitor | None, performance_monitor)
        self.default_ttl = default_ttl
        self._lock = threading.RLock()
        # 缓存统计
        self._cache_hits = 0
        self._cache_misses = 0
        # 性能控制
        self._validation_hits = 0
        self._validation_misses = 0
        self._cache_saves = 0
        self._cache_errors = 0
        # 缓存前缀
        self.cache_prefix = "validation_"

    def _generate_cache_key(self, data_type: str, file_identifier: str, rules_hash: str) -> str:
        """生成缓存键"""
        key_data = f"{data_type}_{file_identifier}_{rules_hash}"
        key_hash = hashlib.md5(key_data.encode()).hexdigest()
        return f"{self.cache_prefix}{key_hash}"

    def _generate_rules_hash(self, rules: Sequence[object]) -> str:
        """生成规则哈希"""
        rules_str = str(sorted([str(rule) for rule in rules]))
        return hashlib.md5(rules_str.encode()).hexdigest()

    def _generate_file_identifier(self, file_path: str, pattern: str | None = None) -> str:
        """生成文件标识符"""
        import os

        if os.path.exists(file_path):
            mtime = os.path.getmtime(file_path)
            size = os.path.getsize(file_path)
            return f"{file_path}_{mtime}_{size}"
        return file_path

    def get_cached_validation_result(
        self,
        file_path: str,
        data_type: str,
        rules: Sequence[object],
    ) -> object | None:
        """获取缓存的验证结果

        Args:
            file_path: 文件路径
            data_type: 数据类型
            rules: 验证规则列表
        Returns:
            缓存验证结果,如果不存在则返回None

        """
        # 调用具体的文件验证方法
        return self.get_cached_file_validation_result(file_path, data_type, rules)

    def get_cached_file_validation_result(
        self,
        file_path: str,
        data_type: str,
        rules: Sequence[object],
    ) -> object | None:
        """获取缓存的文件验证结果
        Args:
            file_path: 文件路径
            data_type: 数据类型
            rules: 验证规则列表
        Returns:
            缓存验证结果,如果不存在则返回None
        """
        try:
            with self._lock:
                # 使用文件路径及修改时间作为标识符
                file_identifier = self._generate_file_identifier(file_path)
                rules_hash = self._generate_rules_hash(rules)
                cache_key = self._generate_cache_key(data_type, file_identifier, rules_hash)

                cached_data = self.cache_manager.get(cache_key)
                if cached_data:
                    self._cache_hits += 1
                    if self.performance_monitor:
                        self.performance_monitor.update_cache_metrics(
                            self._cache_hits,
                            self._cache_misses,
                        )
                    # 假设有ValidationResult类
                    return cached_data  # ValidationResult.from_dict(cached_data)
                self._cache_misses += 1
                if self.performance_monitor:
                    self.performance_monitor.update_cache_metrics(
                        self._cache_hits,
                        self._cache_misses,
                    )
                return None
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            self._cache_errors += 1
            return None

    def cache_file_validation_result(
        self,
        file_path: str,
        data_type: str,
        rules: Sequence[object],
        result: object,
        ttl: int | None = None,
    ) -> bool:
        """缓存文件验证结果"""
        try:
            file_identifier = self._generate_file_identifier(file_path)
            rules_hash = self._generate_rules_hash(rules)
            cache_key = self._generate_cache_key(data_type, file_identifier, rules_hash)

            # 缓存结果
            cache_data = cast(_SerializableResult, result).to_dict() if hasattr(result, "to_dict") else result
            success = self.cache_manager.set(cache_key, cache_data, ttl or self.default_ttl)

            if success:
                self._cache_saves += 1

            return success
        except (OSError, RuntimeError, TypeError, ValueError, AttributeError):
            self._cache_errors += 1
            return False

    def get_cache_stats(self) -> JsonDict:
        """获取缓存统计信息"""
        stats: dict[str, object] = {
            "cache_hits": self._cache_hits,
            "cache_misses": self._cache_misses,
            "cache_saves": self._cache_saves,
            "cache_errors": self._cache_errors,
            "hit_rate": (
                self._cache_hits / (self._cache_hits + self._cache_misses)
                if (self._cache_hits + self._cache_misses) > 0
                else 0
            ),
        }

        # 如果有性能监控器，获取详细统计
        if self.performance_monitor:
            performance_stats = self.performance_monitor.get_performance_report()
            stats.update(performance_stats)

        return stats

    def is_healthy(self) -> bool:
        """检查缓存管理器健康状态"""
        try:
            with self._lock:
                # 检查底层缓存管理器
                if not hasattr(self.cache_manager, "set"):
                    return False
                # 检查性能监控器(如果存在)
                if self.performance_monitor and not self.performance_monitor.is_healthy():
                    return False
                # 检查缓存命中率(如果有足够请求)
                total_requests = self._cache_hits + self._cache_misses
                if total_requests > 100:
                    hit_rate = self._cache_hits / total_requests * 100
                    if hit_rate < 10:  # 命中率过低可能表示配置问题
                        return False
                return True
        except (RuntimeError, TypeError, ValueError, AttributeError):
            return False

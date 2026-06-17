import logging
import os
import time
from collections import defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager
from threading import Lock
from typing import TYPE_CHECKING, Any, ClassVar

import psutil

cache_operation_monitor: Any
cache_exception_handler: Any
cache_operation_context: Any

if TYPE_CHECKING:
    from trad_data.cache_decorators import (
        cache_exception_handler,
        cache_operation_context,
        cache_operation_monitor,
    )
else:
    # 导入缓存装饰器；无则提供类型兼容的降级实现。
    try:
        from trad_data.cache_decorators import (
            cache_exception_handler,
            cache_operation_context,
            cache_operation_monitor,
        )
    except ImportError:
        def cache_operation_monitor(operation_type: str = "unknown") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
                return func

            return decorator

        def cache_exception_handler(
            fallback_value: object | None = None, log_errors: bool = True
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
                return func

            return decorator

        def cache_operation_context(operation_name: str, key: str | None = None) -> AbstractContextManager[Any]:
            from contextlib import nullcontext

            return nullcontext()

logger = logging.getLogger(__name__)


class DataCache:
    """trad_data 历史缓存门面。

    旧版三层缓存后端（cacheout/redis_cache/mongo_cache）未纳入项目声明依赖，
    已退役为进程内 dict 兼容实现。正式 Redis 使用应走独立、可观测、短 TTL 的统一入口。
    """

    _instances: ClassVar[dict[Any, "DataCache"]] = {}

    @classmethod
    def get_instance(cls, config: dict[str, Any] | None = None) -> "DataCache":
        if cls not in cls._instances:
            cls._instances[cls] = cls(config=config)
        return cls._instances[cls]

    @classmethod
    def reset_instance(cls) -> None:
        if cls in cls._instances:
            del cls._instances[cls]

    def __init__(
        self,
        cache_dir: str = "./cache",
        mongodb_uri: str | None = None,
        db_name: str = "stock_data",
        config: dict[str, Any] | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        os.makedirs(self.cache_dir, exist_ok=True)
        self.mongodb_uri = mongodb_uri
        self.db_name = db_name
        self.config = config or {}

        # 历史兼容属性：旧三层后端已退役，避免隐式激活未声明依赖。
        self.memory_cache = None
        self.redis_cache = None
        self.mongo_cache = None

        # 缓存统计信息
        self.cache_stats: defaultdict[str, int] = defaultdict(int)
        self._kv_dict: dict[str, Any] = {}
        self._mongo_lock = Lock()

        # 监控统计
        self._stats_lock = Lock()
        self._hit_count = 0
        self._miss_count = 0
        self._error_count = 0
        self._last_stats_time = time.time()
        self._performance_history: list[dict[str, Any]] = []

        # 报警阈值配置
        self._alert_config = {
            "hit_rate_threshold": 0.5,  # 命中率低于50%报警
            "memory_threshold": 80,  # 内存使用率超过80%报警
            "error_rate_threshold": 0.1,  # 错误率超过10%报警
            "stats_interval": 300,  # 统计间隔5分钟
        }

    # 历史兼容：旧 kv_cache/Redis 层已退役。
    @property
    def kv_cache(self) -> None:
        return None

    # 业务接口：保存数据质量报告（尽力而为，不抛异常）
    def save_quality_report(self, report: object) -> None:
        try:
            data = report.to_dict()
        except (AttributeError, TypeError, ValueError):
            data = {"report": str(report)}

        key = f"quality_report:{data.get('data_type', 'unknown')}:{data.get('created_at', '')}"
        self._kv_dict[key] = data

    # 通用KV（最小实现），便于上层偶发性使用
    @cache_operation_monitor(operation_type="get")
    @cache_exception_handler(fallback_value=None)
    def get(self, key: str, default: object | None = None) -> object | None:
        start_time = time.time()

        try:
            if key in self._kv_dict:
                self._record_hit()
                return self._kv_dict[key]

            self._record_miss()
            return default

        except TypeError as e:
            logger.error("Cache get operation failed for key %s: %s", key, e)
            self._record_error()
            return default
        finally:
            # 记录性能数据
            elapsed = time.time() - start_time
            self._record_performance("get", elapsed)

    @cache_operation_monitor(operation_type="set")
    @cache_exception_handler(fallback_value=None)
    def set(self, key: str, value: object, ttl: int | None = None) -> None:
        start_time = time.time()

        try:
            self._kv_dict[key] = value

        except TypeError as e:
            logger.error("Cache set operation failed for key %s: %s", key, e)
            self._record_error()
        finally:
            # 记录性能数据
            elapsed = time.time() - start_time
            self._record_performance("set", elapsed)

    @cache_operation_monitor(operation_type="delete")
    @cache_exception_handler(fallback_value=False)
    def delete(self, key: str) -> bool:
        """删除缓存项

        Args:
            key: 缓存键

        Returns:
            bool: 删除是否成功

        """
        start_time = time.time()

        try:
            existed = key in self._kv_dict
            self._kv_dict.pop(key, None)
            return existed

        except TypeError as e:
            logger.error("Cache delete operation failed for key %s: %s", key, e)
            self._record_error()
            return False
        finally:
            elapsed_time = time.time() - start_time
            self._record_performance("delete", elapsed_time)

    @cache_operation_monitor(operation_type="clear")
    @cache_exception_handler(fallback_value=False)
    def clear(self) -> bool:
        """清空所有缓存

        Returns:
            bool: 清空是否成功

        """
        start_time = time.time()
        success = True

        try:
            self._kv_dict.clear()

        except (AttributeError, RuntimeError) as e:
            logger.error("Cache clear error: %s", e)
            self._record_error()
            success = False
        finally:
            elapsed_time = time.time() - start_time
            self._record_performance("clear", elapsed_time)

        return success

    # 兼容方法已移除 - 请使用标准接口 get/set/exists/delete/clear

    # 监控统计方法
    def _record_hit(self) -> None:
        """记录缓存命中"""
        with self._stats_lock:
            self._hit_count += 1
            self._check_and_report_stats()

    def _record_miss(self) -> None:
        """记录缓存未命中"""
        with self._stats_lock:
            self._miss_count += 1
            self._check_and_report_stats()

    def _record_error(self, backend: str | None = None, message: str | None = None) -> None:
        """记录缓存错误并可选附带来源信息"""
        with self._stats_lock:
            self._error_count += 1
            if backend:
                self.cache_stats[f"{backend}_errors"] += 1
            if message:
                self.cache_stats.setdefault("last_error", 0)
            self._check_and_report_stats()

    def _record_performance(self, operation: str, elapsed_time: float) -> None:
        """记录性能数据"""
        if elapsed_time > 0.1:  # 只记录超过100ms的操作
            with self._stats_lock:
                self._performance_history.append(
                    {"operation": operation, "elapsed_time": elapsed_time, "timestamp": time.time()}
                )
                # 保持历史记录在合理范围内
                if len(self._performance_history) > 1000:
                    self._performance_history = self._performance_history[-500:]

    def _check_and_report_stats(self) -> None:
        """检查统计数据并触发报警"""
        current_time = time.time()
        if current_time - self._last_stats_time >= self._alert_config["stats_interval"]:
            self._generate_stats_report()
            self._last_stats_time = current_time

    def _generate_stats_report(self) -> None:
        """生成统计报告并检查报警条件"""
        total_requests = self._hit_count + self._miss_count
        if total_requests == 0:
            return

        hit_rate = self._hit_count / total_requests
        error_rate = self._error_count / total_requests if total_requests > 0 else 0

        # 获取系统资源使用情况
        try:
            memory_percent = psutil.virtual_memory().percent
            cpu_percent = psutil.cpu_percent()
        except (RuntimeError, OSError, AttributeError):
            memory_percent = 0
            cpu_percent = 0

        stats = {
            "timestamp": time.time(),
            "hit_rate": hit_rate,
            "error_rate": error_rate,
            "total_requests": total_requests,
            "hit_count": self._hit_count,
            "miss_count": self._miss_count,
            "error_count": self._error_count,
            "memory_percent": memory_percent,
            "cpu_percent": cpu_percent,
        }

        # 检查报警条件
        alerts = []
        if hit_rate < self._alert_config["hit_rate_threshold"]:
            alerts.append(f"缓存命中率过低: {hit_rate:.2%}")

        if memory_percent > self._alert_config["memory_threshold"]:
            alerts.append(f"内存使用率过高: {memory_percent:.1f}%")

        if error_rate > self._alert_config["error_rate_threshold"]:
            alerts.append(f"缓存错误率过高: {error_rate:.2%}")

        if alerts:
            logger.warning("DataCache 报警: %s", "; ".join(alerts))
            logger.warning("统计详情: %s", stats)
        else:
            logger.info("DataCache 统计: 命中率 %.2f%%, 总请求 %s", hit_rate * 100.0, total_requests)

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        with self._stats_lock:
            total_requests = self._hit_count + self._miss_count
            hit_rate = self._hit_count / total_requests if total_requests > 0 else 0
            error_rate = self._error_count / total_requests if total_requests > 0 else 0

            try:
                memory_percent = psutil.virtual_memory().percent
                cpu_percent = psutil.cpu_percent()
            except (RuntimeError, OSError, AttributeError):
                memory_percent = 0
                cpu_percent = 0

            return {
                "hit_rate": hit_rate,
                "error_rate": error_rate,
                "total_requests": total_requests,
                "hit_count": self._hit_count,
                "miss_count": self._miss_count,
                "error_count": self._error_count,
                "memory_percent": memory_percent,
                "cpu_percent": cpu_percent,
                "performance_history_count": len(self._performance_history),
            }

    def reset_stats(self) -> None:
        """重置统计数据"""
        with self._stats_lock:
            self._hit_count = 0
            self._miss_count = 0
            self._error_count = 0
            self._performance_history.clear()
            self._last_stats_time = time.time()

    def configure_alerts(self, **kwargs) -> None:
        """配置报警阈值"""
        for key, value in kwargs.items():
            if key in self._alert_config:
                self._alert_config[key] = value

    # 批量操作接口
    @cache_operation_monitor(operation_type="get_many")
    @cache_exception_handler(fallback_value={})
    def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量获取缓存数据

        Args:
            keys: 缓存键列表

        Returns:
            Dict[str, Any]: 键值对字典，不存在的键不会包含在结果中

        """
        start_time = time.time()
        result = {}

        try:
            for key in keys:
                if key in self._kv_dict:
                    result[key] = self._kv_dict[key]
                    self._record_hit()
                else:
                    self._record_miss()

        except TypeError as e:
            logger.error("Batch get error: %s", e)
            self._record_error()
        finally:
            elapsed_time = time.time() - start_time
            self._record_performance("get_many", elapsed_time)

        return result

    @cache_operation_monitor(operation_type="set_many")
    @cache_exception_handler(fallback_value=False)
    def set_many(self, mapping: dict[str, Any], ttl: int | None = None) -> bool:
        """批量设置缓存数据

        Args:
            mapping: 键值对字典
            ttl: 过期时间（秒），None表示不过期

        Returns:
            bool: 设置是否成功

        """
        start_time = time.time()
        success = True

        try:
            self._kv_dict.update(mapping)

        except (TypeError, ValueError) as e:
            logger.error("Batch set error: %s", e)
            self._record_error()
            success = False
        finally:
            elapsed_time = time.time() - start_time
            self._record_performance("set_many", elapsed_time)

        return success

    @cache_operation_monitor(operation_type="delete_many")
    @cache_exception_handler(fallback_value=False)
    def delete_many(self, keys: list[str]) -> bool:
        """批量删除缓存数据

        Args:
            keys: 要删除的缓存键列表

        Returns:
            bool: 删除是否成功

        """
        start_time = time.time()
        success = True

        try:
            for key in keys:
                self._kv_dict.pop(key, None)

        except TypeError as e:
            logger.error("Batch delete error: %s", e)
            self._record_error()
            success = False
        finally:
            elapsed_time = time.time() - start_time
            self._record_performance("delete_many", elapsed_time)

        return success

    @cache_operation_monitor(operation_type="exists")
    @cache_exception_handler(fallback_value=False)
    def exists(self, key: str) -> bool:
        """检查缓存键是否存在

        Args:
            key: 缓存键

        Returns:
            bool: 键是否存在

        """
        return key in self._kv_dict

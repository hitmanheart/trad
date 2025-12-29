import logging
import os
import time
from collections import defaultdict
from collections.abc import Callable
from threading import Lock
from typing import TYPE_CHECKING, Any, ClassVar, ContextManager

import psutil

from zinfra.config.mongo_settings import (
    DEFAULT_MONGO_URI_SLASH,
    mongo_db_name_from_env,
    resolve_mongo_uri,
)

cache_operation_monitor: Any
cache_exception_handler: Any
cache_operation_context: Any

if TYPE_CHECKING:
    from trad_data.cache_decorators import (
        cache_exception_handler,
        cache_operation_context,
        cache_operation_monitor,
    )
    from trad_data.cache_writeback_manager import CacheWritebackManager
else:
    # 导入缓存装饰器和回写管理器（无则提供类型兼容的降级实现）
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
            fallback_value: Any = None, log_errors: bool = True
        ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
            def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
                return func

            return decorator

        def cache_operation_context(operation_name: str, key: str | None = None) -> ContextManager[Any]:
            from contextlib import nullcontext

            return nullcontext()

    try:
        from trad_data.cache_writeback_manager import CacheWritebackManager
    except ImportError:
        class CacheWritebackManager:
            def __init__(self, **kwargs: Any) -> None:
                pass

            def get_with_writeback(self, key: str) -> tuple[Any | None, str | None]:
                return None, None

            def set_with_cascade(self, key: str, value: Any, ttl: int | None = None) -> bool:
                return False

            def delete_from_all_levels(self, key: str) -> int:
                return 0

# 尝试导入可选缓存后端，失败则安全降级
try:
    from cacheout import Cache as MemoryCache
except ImportError:
    MemoryCache = None

try:
    from redis_cache import RedisCache
except ImportError:
    RedisCache = None

try:
    from mongo_cache import MongoCache
except ImportError:
    MongoCache = None

logger = logging.getLogger(__name__)


class DataCache:
    """三层缓存（Memory/Redis/Mongo）的最小门面实现。
    目标：保证导入与测试收集不报错，保留既有接口；当后端不可用时安全降级。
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
        if mongodb_uri is None:
            mongodb_uri = resolve_mongo_uri(default=DEFAULT_MONGO_URI_SLASH)

        env_db_name = mongo_db_name_from_env()
        if env_db_name and db_name == "stock_data":
            db_name = env_db_name

        self.cache_dir = cache_dir
        os.makedirs(self.cache_dir, exist_ok=True)
        self.mongodb_uri = mongodb_uri
        self.db_name = db_name
        self.config = config or {}

        # 可选组件，均可能为 None
        self.memory_cache = None
        try:
            if MemoryCache is not None:
                capacity = int(self.config.get("cache", {}).get("memory_capacity", 1000))
                self.memory_cache = MemoryCache(capacity=capacity)
        except Exception as e:
            logger.warning(f"MemoryCache 初始化失败，将禁用: {e}")
            self.memory_cache = None

        self.redis_cache = None
        try:
            if RedisCache is not None:
                rcfg = self.config.get("redis", {})
                self.redis_cache = RedisCache(
                    host=rcfg.get("host", "redis"),
                    port=rcfg.get("port", 6379),
                    db=rcfg.get("db", 0),
                    password=rcfg.get("password"),
                )
        except Exception as e:
            logger.info(f"RedisCache 初始化失败，已禁用: {e}")
            self.redis_cache = None

        self.mongo_cache = None
        try:
            if MongoCache is not None and mongodb_uri:
                self.mongo_cache = MongoCache(mongo_uri=mongodb_uri, db_name=db_name)
        except Exception as e:
            logger.info(f"MongoCache 初始化失败，已禁用: {e}")
            self.mongo_cache = None

        # 缓存统计信息
        self.cache_stats: defaultdict[str, int] = defaultdict(int)
        self._kv_dict: dict[str, Any] = {}
        self._mongo_lock = Lock()

        # 初始化回写管理器
        self._writeback_manager = CacheWritebackManager(
            memory_cache=self.memory_cache,
            redis_cache=self.redis_cache,
            mongo_cache=self.mongo_cache,
        )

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

    # 历史兼容：kv_cache 指向 Redis 层
    @property
    def kv_cache(self):
        return self.redis_cache

    # 业务接口：保存数据质量报告（尽力而为，不抛异常）
    def save_quality_report(self, report: Any) -> None:
        try:
            data = report.to_dict()
        except Exception:
            data = {"report": str(report)}

        key = f"quality_report:{data.get('data_type', 'unknown')}:{data.get('created_at', '')}"
        if self.mongo_cache is not None:
            try:
                self.mongo_cache.set(key, data, ttl=24 * 3600 * 30)
                return
            except Exception:
                logger.warning("保存质量报告到 Mongo 失败，已忽略。", exc_info=False)
        self._kv_dict[key] = data

    # 通用KV（最小实现），便于上层偶发性使用
    @cache_operation_monitor(operation_type="get")
    @cache_exception_handler(fallback_value=None)
    def get(self, key: str, default: Any = None) -> Any:
        start_time = time.time()

        try:
            # 使用回写管理器统一处理三层缓存获取和回写
            value, hit_level = self._writeback_manager.get_with_writeback(key)

            if value is not None:
                self._record_hit()
                return value

            # 检查本地字典缓存（作为最后备份）
            if key in self._kv_dict:
                value = self._kv_dict[key]
                # 使用回写管理器回写到上层缓存
                try:
                    self._writeback_manager.set_with_cascade(key, value)
                except Exception as e:
                    logger.debug(f"Cache writeback failed for key {key}: {e}")

                self._record_hit()
                return value

            # 未找到，记录miss
            self._record_miss()
            return default

        except Exception as e:
            logger.error(f"Cache get operation failed for key {key}: {e}")
            self._record_error()
            return default
        finally:
            # 记录性能数据
            elapsed = time.time() - start_time
            self._record_performance("get", elapsed)

    @cache_operation_monitor(operation_type="set")
    @cache_exception_handler(fallback_value=None)
    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        start_time = time.time()

        try:
            # 使用回写管理器统一处理三层缓存写入
            success = self._writeback_manager.set_with_cascade(key, value, ttl=ttl)

            # 总是写入内存字典作为最后保障
            self._kv_dict[key] = value

            if not success:
                logger.warning(f"Some cache layers failed to set key {key}")
                self._record_error()

        except Exception as e:
            logger.error(f"Cache set operation failed for key {key}: {e}")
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
            # 使用回写管理器统一处理三层缓存删除
            success_count = self._writeback_manager.delete_from_all_levels(key)

            # 从本地字典删除
            local_deleted = False
            if key in self._kv_dict:
                self._kv_dict.pop(key, None)
                local_deleted = True

            return success_count > 0 or local_deleted

        except Exception as e:
            logger.error(f"Cache delete operation failed for key {key}: {e}")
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
            # 清空各层缓存
            if self.memory_cache:
                try:
                    self.memory_cache.clear()
                except Exception as e:
                    logger.warning(f"Memory cache clear failed: {e}")
                    self._record_error("memory", str(e))
                    success = False

            if self.redis_cache:
                try:
                    self.redis_cache.clear()
                except Exception as e:
                    logger.warning(f"Redis cache clear failed: {e}")
                    self._record_error("redis", str(e))
                    success = False

            if self.mongo_cache:
                try:
                    self.mongo_cache.clear()
                except Exception as e:
                    logger.warning(f"Mongo cache clear failed: {e}")
                    self._record_error("mongo", str(e))
                    success = False

            # 清空本地字典
            self._kv_dict.clear()

        except Exception as e:
            logger.error(f"Cache clear error: {e}")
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
        except Exception:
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
            logger.warning(f"DataCache 报警: {'; '.join(alerts)}")
            logger.warning(f"统计详情: {stats}")
        else:
            logger.info(f"DataCache 统计: 命中率 {hit_rate:.2%}, 总请求 {total_requests}")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        with self._stats_lock:
            total_requests = self._hit_count + self._miss_count
            hit_rate = self._hit_count / total_requests if total_requests > 0 else 0
            error_rate = self._error_count / total_requests if total_requests > 0 else 0

            try:
                memory_percent = psutil.virtual_memory().percent
                cpu_percent = psutil.cpu_percent()
            except Exception:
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
        missing_keys = []

        try:
            # 首先从内存缓存批量获取
            if self.memory_cache:
                try:
                    for key in keys:
                        value = self.memory_cache.get(key)
                        if value is not None:
                            result[key] = value
                            self._record_hit()
                        else:
                            missing_keys.append(key)
                except Exception as e:
                    logger.warning(f"Memory cache batch get failed: {e}")
                    self._record_error()
                    missing_keys = keys.copy()
            else:
                missing_keys = keys.copy()

            # 从Redis批量获取缺失的键
            if missing_keys and self.redis_cache:
                try:
                    redis_results = {}
                    for key in missing_keys:
                        value = self.redis_cache.get(key)
                        if value is not None:
                            redis_results[key] = value

                    # 回写到内存缓存
                    if redis_results and self.memory_cache:
                        for key, value in redis_results.items():
                            try:
                                self.memory_cache.set(key, value)
                            except Exception as e:
                                logger.debug(f"Memory cache set failed for key {key}: {e}")

                    result.update(redis_results)
                    # 更新缺失键列表
                    missing_keys = [k for k in missing_keys if k not in redis_results]

                    # 记录命中和缺失
                    for key in keys:
                        if key in redis_results:
                            self._record_hit()
                        elif key not in result:
                            self._record_miss()

                except Exception as e:
                    logger.warning(f"Redis batch get failed: {e}")
                    self._record_error()

            # 从本地字典获取剩余缺失的键
            for key in missing_keys:
                if key in self._kv_dict:
                    result[key] = self._kv_dict[key]
                    self._record_hit()
                else:
                    self._record_miss()

        except Exception as e:
            logger.error(f"Batch get error: {e}")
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
            # 批量写入内存缓存
            if self.memory_cache:
                try:
                    for key, value in mapping.items():
                        self.memory_cache.set(key, value, ttl)
                except Exception as e:
                    logger.warning(f"Memory cache batch set failed: {e}")
                    self._record_error()
                    success = False

            # 批量写入Redis缓存
            if self.redis_cache:
                try:
                    for key, value in mapping.items():
                        self.redis_cache.set(key, value, ttl)
                except Exception as e:
                    logger.warning(f"Redis batch set failed: {e}")
                    self._record_error()
                    success = False

            # 批量写入本地字典（确保数据不丢失）
            self._kv_dict.update(mapping)

        except Exception as e:
            logger.error(f"Batch set error: {e}")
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
            # 批量从内存缓存删除
            if self.memory_cache:
                try:
                    for key in keys:
                        self.memory_cache.delete(key)
                except Exception as e:
                    logger.warning(f"Memory cache batch delete failed: {e}")
                    self._record_error()
                    success = False

            # 批量从Redis删除
            if self.redis_cache:
                try:
                    for key in keys:
                        self.redis_cache.delete(key)
                except Exception as e:
                    logger.warning(f"Redis batch delete failed: {e}")
                    self._record_error()
                    success = False

            # 批量从Mongo删除
            if self.mongo_cache:
                try:
                    for key in keys:
                        self.mongo_cache.delete(key)
                except Exception as e:
                    logger.warning(f"Mongo batch delete failed: {e}")
                    self._record_error()
                    success = False

            # 批量从本地字典删除
            for key in keys:
                self._kv_dict.pop(key, None)

        except Exception as e:
            logger.error(f"Batch delete error: {e}")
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
        # 优先检查内存缓存
        if self.memory_cache:
            try:
                if self.memory_cache.get(key) is not None:
                    return True
            except Exception as e:
                logger.debug(f"Memory cache exists check failed for key {key}: {e}")

        # 检查Redis缓存
        if self.redis_cache:
            try:
                if self.redis_cache.get(key) is not None:
                    return True
            except Exception as e:
                logger.debug(f"Redis cache exists check failed for key {key}: {e}")

        # 检查本地字典
        return key in self._kv_dict

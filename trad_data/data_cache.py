import logging
import os

from collections import defaultdict
from threading import Lock
from typing import Any, ClassVar, Dict, Optional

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
    """
    三层缓存（Memory/Redis/Mongo）的最小门面实现。
    目标：保证导入与测试收集不报错，保留既有接口；当后端不可用时安全降级。
    """

    _instances: ClassVar[Dict[Any, "DataCache"]] = {}

    @classmethod
    def get_instance(cls, config: Optional[Dict[str, Any]] = None) -> "DataCache":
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
        mongodb_uri: Optional[str] = "mongodb://mongo:27017/",
        db_name: str = "stock_data",
        config: Optional[Dict[str, Any]] = None,
    ) -> None:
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

        self.cache_stats = defaultdict(int)
        self._kv_dict: Dict[str, Any] = {}
        self._mongo_lock = Lock()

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
    def get(self, key: str, default: Any = None) -> Any:
        if self.redis_cache is not None:
            try:
                val = self.redis_cache.get(key)
                if val is not None:
                    return val
            except Exception as e:
                logger.debug(f"Redis cache get failed for key {key}: {e}")
        if self.mongo_cache is not None:
            try:
                val = self.mongo_cache.get(key)
                if val is not None:
                    return val
            except Exception as e:
                logger.debug(f"Mongo cache get failed for key {key}: {e}")
        return self._kv_dict.get(key, default)

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        if self.redis_cache is not None:
            try:
                self.redis_cache.set(key, value, ttl or 0)
            except Exception as e:
                logger.debug(f"Redis cache set failed for key {key}: {e}")
        if self.mongo_cache is not None:
            try:
                self.mongo_cache.set(key, value, ttl=None)
            except Exception as e:
                logger.debug(f"Mongo cache set failed for key {key}: {e}")
        self._kv_dict[key] = value

    def delete(self, key: str) -> None:
        if self.redis_cache is not None:
            try:
                self.redis_cache.delete(key)
            except Exception as e:
                logger.debug(f"Redis cache delete failed for key {key}: {e}")
        if self.mongo_cache is not None:
            try:
                self.mongo_cache.delete(key)
            except Exception as e:
                logger.debug(f"Mongo cache delete failed for key {key}: {e}")
        self._kv_dict.pop(key, None)

    def clear(self) -> None:
        if self.redis_cache is not None:
            try:
                self.redis_cache.clear()
            except Exception as e:
                logger.warning(f"Redis cache clear failed: {e}")
        if self.mongo_cache is not None:
            try:
                self.mongo_cache.clear()
            except Exception as e:
                logger.warning(f"Mongo cache clear failed: {e}")
        self._kv_dict.clear()

    def save_data(self, key: str, data: Any, ttl: Optional[int] = None) -> None:
        """保存数据到缓存（兼容方法）

        Args:
            key: 缓存键
            data: 要保存的数据
            ttl: 过期时间（秒），可选
        """
        self.set(key, data, ttl)

    def load_data(self, key: str, default: Any = None) -> Any:
        """从缓存加载数据（兼容方法）

        Args:
            key: 缓存键
            default: 默认值

        Returns:
            缓存的数据或默认值
        """
        return self.get(key, default)

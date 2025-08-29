import hashlib
import logging
import os
import time

from collections import defaultdict
from threading import Lock
from typing import Any, ClassVar, Dict, Optional

# 尝试导入数据质量报告模块
try:
    from data.quality_report import DataQualityReport
except Exception:
    DataQualityReport = None

# 尝试导入缓存模块（支持多种导入路径）
try:
    from .cache import MemoryCache, MongoCache, RedisCache
except Exception:
    # 备用导入路径
    try:
        from .cache import MemoryCache, MongoCache, RedisCache
    except Exception:
        MemoryCache = None
        RedisCache = None
        MongoCache = None

# 尝试导入MongoDB相关模块
try:
    from pymongo import MongoClient
    from pymongo.errors import ConnectionFailure, PyMongoError

    PYMONGO_AVAILABLE = True
except ImportError:
    PYMONGO_AVAILABLE = False

    # Mock类以确保代码可以运行
    class MongoClient:
        def __init__(self, *args, **kwargs):
            pass

    class ConnectionError(Exception):
        pass

    class PyMongoError(Exception):
        pass


# 数据类型优先级（用于缓存层级）
DATA_TYPE_PRIORITY = {"stock": 1, "index": 2, "financial": 3, "news": 4}

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("DataCache")


class DataCache:
    """
    三层缓存架构：内存缓存（MemoryCache） -> Redis缓存 -> MongoDB持久存储
    - 现在内存层使用支持TTL的MemoryCache替代LRUCache
    - 支持业务适配层：为缓存消费方提供抽象层，同时兼容legacy接口
    """

    _instances: ClassVar[Dict[Any, "DataCache"]] = {}

    @classmethod
    def get_instance(cls, config=None) -> "DataCache":
        """获取DataCache的单例实例。"""
        # 使用调用者的类作为键，支持子类化
        if cls not in cls._instances:
            cls._instances[cls] = cls(config=config)
        return cls._instances[cls]

    @classmethod
    def reset_instance(cls):
        """重置单例实例，仅用于测试。"""
        if cls in cls._instances:
            del cls._instances[cls]

    def __init__(
        self,
        cache_dir: str = "./data/cache",
        mongodb_uri: Optional[str] = "mongodb://mongo:27017/",
        db_name: str = "stock_data",
        config: Optional[Dict[str, Any]] = None,
    ):
        # 使用配置参数初始化缓存组件
        config = config or {}
        self.cache_dir = cache_dir
        self.expire_days: Optional[Dict[str, int]] = None  # For testing overrides

        # 确保Mongo连接参数作为实例属性存在，避免在其他方法中访问时报未定义
        self.mongodb_uri = mongodb_uri
        self.db_name = db_name

        # 创建缓存目录
        os.makedirs(self.cache_dir, exist_ok=True)

        # 缓存大小限制（默认100MB）
        self.max_cache_size_mb = 100

        # 存储配置
        redis_config = config.get("redis", {})
        mongo_config = config.get("mongo", {})

        # 新增：禁用开关处理
        disable_redis = config.get("disable_redis", False)
        disable_mongo = config.get("disable_mongo", False)
        disable_kv = config.get("disable_kv", False)  # 用于测试 alias: disable_redis

        # 内存缓存（替换为支持TTL的MemoryCache）
        memory_capacity = config.get("memory_capacity", 1000)
        if MemoryCache is not None:
            self.memory_cache = MemoryCache(capacity=memory_capacity)
        else:
            logger.warning("MemoryCache不可用，缓存功能将受限")
            self.memory_cache = None

        # Redis缓存配置
        if disable_redis or disable_kv or RedisCache is None:
            self.redis_cache = None
            logger.info("Redis缓存已禁用或不可用")
        else:
            redis_host = redis_config.get("host", "localhost")
            redis_port = redis_config.get("port", 6379)
            redis_db = redis_config.get("db", 0)
            redis_password = redis_config.get("password", None)
            self.redis_cache = RedisCache(host=redis_host, port=redis_port, db=redis_db, password=redis_password)

        # MongoDB缓存配置
        if disable_mongo or MongoCache is None:
            self.mongo_cache = None
            logger.info("MongoDB缓存已禁用或不可用")
        else:
            # 优先从 [data] section 获取 URI
            data_config = config.get("data", {})
            final_mongo_uri = data_config.get("mongodb_uri")
            final_db_name = data_config.get("mongodb_database", db_name)

            # 向后兼容：如果 data section 中没有，则检查顶层
            if not final_mongo_uri:
                final_mongo_uri = config.get("mongodb_uri")

            if not final_mongo_uri:
                logger.warning("配置中未找到 'mongodb_uri'，尝试从 'mongo' 节点构建")
                # 优先从 data.mongo 构建
                mongo_config = data_config.get("mongo", config.get("mongo", {}))
                mongo_host = mongo_config.get("host", "localhost")
                mongo_port = mongo_config.get("port", 27017)
                final_db_name = mongo_config.get("db", final_db_name)
                mongo_username = mongo_config.get("username", None)
                mongo_password = mongo_config.get("password", None)
                final_mongo_uri = f"mongodb://{mongo_host}:{mongo_port}/"
                if mongo_username and mongo_password:
                    final_mongo_uri = f"mongodb://{mongo_username}:{mongo_password}@{mongo_host}:{mongo_port}/"

            self.mongo_cache = MongoCache(mongo_uri=final_mongo_uri, db_name=final_db_name)
            # 同步更新到实例属性，供 _connect_mongodb 等方法使用
            self.mongodb_uri = final_mongo_uri
            self.db_name = final_db_name

        # 业务缓存适配层配置（兼容新测试框架）
        self.enable_biz_cache = config.get("enable_biz_cache", True)
        self.biz_cache_key_version = config.get("biz_cache_key_version", "v1")
        self.biz_cache_prefer = config.get("biz_cache_prefer", "kv")  # 修正默认值

        # 双写策略：兼容新的key命名
        self.biz_cache_dual_write = config.get("biz_cache_dual_write", "kv_then_legacy")  # 修正默认值

        # 缓存统计
        self.cache_stats = defaultdict(int)
        self._load_cache_stats()
        # 预初始化业务统计项，确保键存在（便于测试直接断言键存在）
        for _k in [
            "biz_total_requests",
            "biz_kv_hits",
            "biz_legacy_hits",
            "biz_misses",
            "biz_backfills",
            "biz_kv_writes",
            "biz_legacy_writes",
            "biz_write_success",
            "biz_write_failures",
            "biz_errors",
        ]:
            _ = self.cache_stats[_k]  # defaultdict(int) 触发默认0

        # 数据类型TTL映射（天数），允许通过配置覆盖默认值
        default_ttl_days = {
            "stock": 7,  # 股票数据默认7天
            "index": 3,  # 指数数据默认3天
            "financial": 30,  # 财务数据默认30天
            "news": 1,  # 新闻数据默认1天
            "meta": 7,  # 元数据默认7天
        }
        cfg_ttl = (config or {}).get("data_type_ttl_days")
        if isinstance(cfg_ttl, dict):
            # 使用配置覆盖默认TTL天数
            default_ttl_days.update(cfg_ttl)
        self.data_type_ttl_days = default_ttl_days

        # 连接锁
        self._mongo_lock = Lock()

    @property
    def kv_cache(self):
        """提供对KV缓存层的访问，主要是Redis。"""
        return self.redis_cache

    def _connect_mongodb(self):
        """连接MongoDB数据库"""
        try:
            if not PYMONGO_AVAILABLE:
                logger.warning("PyMongo not available, skipping MongoDB connection")
                return None

            client = MongoClient(self.mongodb_uri, serverSelectionTimeoutMS=5000)
            # 测试连接
            client.admin.command("ping")
            db = client[self.db_name]
            return db
        except ConnectionFailure:
            logger.error("Failed to connect to MongoDB")
            return None
        except Exception as e:
            logger.error(f"MongoDB connection error: {e}")
            return None

    def _generate_cache_key(self, stock_code, start_date, end_date, adjust, source="akshare"):
        """生成缓存键名"""
        key_string = f"{source}:{stock_code}:{start_date}:{end_date}:{adjust}"
        return hashlib.sha256(key_string.encode()).hexdigest()

    def save_quality_report(self, report: "DataQualityReport"):
        """
        将数据质量报告的摘要保存到MongoDB。

        Args:
            report (DataQualityReport): 数据质量报告对象。
        """
        if not self.mongo_cache:
            logger.warning("MongoDB缓存未启用，无法保存数据质量报告。")
            return

        try:
            # 使用数据类型和时间戳作为键
            key = f"quality_report:{report.data_type}:{int(time.time())}"
            self.mongo_cache.set(key, report.to_dict(), ttl=24 * 3600 * 30)  # 保存30天
            logger.info(f"数据质量报告已保存: {key}")
        except Exception as e:
            logger.error(f"保存数据质量报告失败: {e}")

    def _load_cache_stats(self):
        """加载缓存统计"""
        try:
            stats_file = f"{self.cache_dir}/cache_stats.json"
            import json
            import os

            if os.path.exists(stats_file):
                with open(stats_file) as f:
                    saved_stats = json.load(f)
                    self.cache_stats.update(saved_stats)
        except Exception as e:
            logger.warning(f"Failed to load cache stats: {e}")

    def _save_cache_stats(self):
        """保存缓存统计"""
        try:
            import json
            import os

            os.makedirs(self.cache_dir, exist_ok=True)
            stats_file = f"{self.cache_dir}/cache_stats.json"
            with open(stats_file, "w") as f:
                json.dump(dict(self.cache_stats), f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save cache stats: {e}")

    def get_cache_hit_ratio(self):
        """计算缓存命中率"""
        total_hits = self.cache_stats.get("redis_hits", 0) + self.cache_stats.get("mongo_hits", 0)
        total_requests = total_hits + self.cache_stats.get("cache_misses", 0)
        if total_requests == 0:
            return 0.0
        return total_hits / total_requests

    def get_cached_data(self, data_type, stock_code, start_date, end_date, adjust, source="akshare"):
        """从缓存获取数据"""
        cache_key = self._generate_cache_key(stock_code, start_date, end_date, adjust, source)

        # 1. 从内存缓存获取
        if self.memory_cache is not None:
            memory_data = self.memory_cache.get(cache_key)
            if memory_data is not None:
                logger.debug(f"Cache hit (Memory) for {stock_code} from {start_date} to {end_date}")
                return memory_data

        # 2. 从Redis缓存获取
        if self.redis_cache is not None:
            try:
                redis_data = self.redis_cache.get(cache_key)
                if redis_data is not None:
                    # 将数据加入内存缓存（与Redis一致，默认1小时TTL）
                    if self.memory_cache is not None:
                        self.memory_cache.set(cache_key, redis_data, ttl=3600)
                    self.cache_stats["redis_hits"] += 1
                    logger.debug(f"Cache hit (Redis) for {stock_code} from {start_date} to {end_date}")
                    return redis_data
            except Exception as e:
                logger.warning(f"Redis cache error: {e}")

        # 3. 从MongoDB获取
        if self.mongo_cache is not None:
            try:
                mongo_key = f"{data_type}:{cache_key}"
                mongo_data = self.mongo_cache.get(mongo_key)
                if mongo_data is not None:
                    # 回填到Redis（TTL 1小时）
                    if self.redis_cache is not None:
                        ttl = 3600  # Redis TTL 1小时
                        self.redis_cache.set(cache_key, mongo_data, ttl)
                    # 回填到内存缓存
                    if self.memory_cache is not None:
                        self.memory_cache.set(cache_key, mongo_data, ttl=3600)
                    self.cache_stats["mongo_hits"] += 1
                    logger.debug(f"Cache hit (MongoDB) for {stock_code} from {start_date} to {end_date}")
                    return mongo_data
            except Exception as e:
                logger.warning(f"MongoDB cache error: {e}")

        # 所有层都没有数据
        self.cache_stats["cache_misses"] += 1
        return None

    def save_data_to_cache(self, data_type, stock_code, start_date, end_date, adjust, data, source="akshare"):
        """保存数据到缓存"""
        cache_key = self._generate_cache_key(stock_code, start_date, end_date, adjust, source)

        # 1. 保存到内存缓存（默认1小时TTL）
        if self.memory_cache is not None:
            self.memory_cache.set(cache_key, data, ttl=3600)

        # 2. 保存到Redis（短期缓存）
        if self.redis_cache is not None:
            try:
                ttl = 3600  # Redis TTL 1小时
                self.redis_cache.set(cache_key, data, ttl)
                logger.debug(f"Saved data to Redis for {stock_code} from {start_date} to {end_date}")
            except Exception as e:
                logger.error(f"Failed to save data to Redis: {e}")

        # 3. 保存到MongoDB（长期存储）
        if self.mongo_cache is not None:
            try:
                mongo_key = f"{data_type}:{cache_key}"
                # MongoDB作为持久存储，不设置TTL
                self.mongo_cache.set(mongo_key, data, ttl=None)
                logger.debug(f"Saved data to MongoDB for {stock_code} from {start_date} to {end_date}")
            except Exception as e:
                logger.error(f"Failed to save data to MongoDB: {e}")

    def get(self, key, default=None):
        """通用的获取方法"""
        # 尝试从内存缓存获取
        if self.memory_cache is not None:
            result = self.memory_cache.get(key)
            if result is not None:
                self.cache_stats["redis_hits"] += 1
                return result

        # 尝试从Redis获取
        if self.redis_cache is not None:
            try:
                result = self.redis_cache.get(key)
                if result is not None:
                    # 回填至内存，默认1小时
                    if self.memory_cache is not None:
                        self.memory_cache.set(key, result, ttl=3600)
                    self.cache_stats["redis_hits"] += 1
                    return result
            except Exception as e:
                logger.error(f"Failed to get from Redis: {e}")

        # 尝试从MongoDB获取
        if self.mongo_cache is not None:
            try:
                result = self.mongo_cache.get(key)
                if result is not None:
                    # 回填到Redis
                    if self.redis_cache is not None:
                        self.redis_cache.set(key, result, 3600)
                    # 回填到内存，默认1小时
                    if self.memory_cache is not None:
                        self.memory_cache.set(key, result, ttl=3600)
                    self.cache_stats["mongo_hits"] += 1
                    return result
            except Exception as e:
                logger.error(f"Failed to get from MongoDB: {e}")

        # 所有层未命中
        self.cache_stats["cache_misses"] += 1
        return default

    def set(self, key, value, expire_seconds=None):
        """通用的设置方法"""
        # 保存到内存缓存
        if self.memory_cache is not None:
            try:
                # 内存层也支持TTL，若未指定则默认1小时
                ttl = expire_seconds if expire_seconds is not None else 3600
                self.memory_cache.set(key, value, ttl=ttl)
            except Exception as e:
                logger.warning(f"Memory cache set failed: {e}")

        # 保存到Redis
        if self.redis_cache is not None:
            try:
                ttl = expire_seconds or 3600  # 默认1小时
                self.redis_cache.set(key, value, ttl)
            except Exception as e:
                logger.error(f"Failed to save to Redis: {e}")

        # 保存到MongoDB（持久存储）
        if self.mongo_cache is not None:
            try:
                # MongoDB作为持久存储，不使用TTL
                self.mongo_cache.set(key, value, ttl=None)
            except Exception as e:
                logger.error(f"Failed to save to MongoDB: {e}")

    def delete(self, key):
        """删除缓存项"""
        # 从内存缓存删除
        if self.memory_cache is not None:
            try:
                self.memory_cache.delete(key)
            except Exception as e:
                logger.warning(f"Memory cache delete failed: {e}")

        # 从Redis删除
        if self.redis_cache is not None:
            try:
                self.redis_cache.delete(key)
            except Exception:
                logger.error("Failed to delete from Redis", exc_info=True)

        # 从MongoDB删除
        if self.mongo_cache is not None:
            try:
                self.mongo_cache.delete(key)
            except Exception:
                logger.error("Failed to delete from MongoDB", exc_info=True)

    def clear_cache(self):
        """清理所有缓存"""
        # 清理内存缓存
        if self.memory_cache is not None:
            self.memory_cache.clear()

        # 清理Redis缓存
        if self.redis_cache is not None:
            try:
                self.redis_cache.clear()
            except Exception as e:
                logger.error(f"Failed to clear Redis cache: {e}")

        # 清理MongoDB缓存
        if self.mongo_cache is not None:
            try:
                self.mongo_cache.clear()
            except Exception as e:
                logger.error(f"Failed to clear MongoDB cache: {e}")

        # 重置统计
        self.cache_stats.clear()
        self._save_cache_stats()
        logger.info("All caches cleared")

    def clear_expired_cache(self):
        """清理过期缓存"""
        logger.info("Clearing expired cache entries...")

        # 统一清理各层缓存的过期项
        for cache_instance in [self.memory_cache, self.redis_cache, self.mongo_cache]:
            if cache_instance is not None and hasattr(cache_instance, "cleanup_expired"):
                try:
                    cache_instance.cleanup_expired()
                except Exception as e:
                    logger.warning(f"{type(cache_instance).__name__} cleanup_expired 失败: {e}")

    def _get_cache_size(self):
        """获取当前缓存目录大小（MB）"""
        try:
            total_size = 0
            if os.path.exists(self.cache_dir):
                for dirpath, _, filenames in os.walk(self.cache_dir):
                    for filename in filenames:
                        filepath = os.path.join(dirpath, filename)
                        if os.path.exists(filepath):
                            total_size += os.path.getsize(filepath)
            # 转换为MB
            size_mb = total_size / (1024 * 1024)
            return size_mb
        except Exception as e:
            logger.warning(f"计算缓存大小失败: {e}")
            return 0.0

    def _clear_cache_by_type(self, data_type: str):
        """根据数据类型清理缓存"""
        try:
            # 清理业务缓存（按数据类型前缀）
            cache_key_pattern = f"biz:{self.biz_cache_key_version}:{data_type}:"

            # 清理Redis中匹配的键
            if self.redis_cache is not None and self.redis_cache.is_connected():
                try:
                    pattern = f"{self.redis_cache.key_prefix}{cache_key_pattern}*"
                    keys: list[str] = [key.decode('utf-8') for key in self.redis_cache.keys(pattern)]
                    if keys:
                        self.redis_cache.delete(*keys)
                        logger.debug(f"清理Redis中{data_type}类型缓存: {len(keys)}个键")
                except Exception as e:
                    logger.warning(f"清理Redis缓存失败: {e}")

            # 清理MongoDB中匹配的键
            if self.mongo_cache is not None and self.mongo_cache.col is not None:
                try:
                    pattern = {"key": {"$regex": f"^{cache_key_pattern}"}}
                    result = self.mongo_cache.col.delete_many(pattern)
                    logger.debug(f"清理MongoDB中{data_type}类型缓存: {result.deleted_count}个键")
                except Exception as e:
                    logger.warning(f"清理MongoDB缓存失败: {e}")

        except Exception as e:
            logger.warning(f"_clear_cache_by_type失败 data_type={data_type}: {e}")

    # =========================
    # 业务适配层接口
    # =========================
    def _build_business_cache_key(self, key_parts, data_type=None):
        """构建业务缓存键名"""
        if isinstance(key_parts, str):
            key_base = key_parts
        elif isinstance(key_parts, (list, tuple)):
            key_base = ":".join(str(part) for part in key_parts if part is not None)
        elif isinstance(key_parts, dict):
            source = key_parts.get("source", "default")
            stock_code = key_parts.get("stock_code", "all")
            start_date = key_parts.get("start_date", "")
            end_date = key_parts.get("end_date", "")
            adjust = key_parts.get("adjust", "")
            key_base = f"{source}:{stock_code}:{start_date}:{end_date}:{adjust}"
        else:
            key_base = str(key_parts)

        data_type_part = data_type or "default"
        return f"biz:{self.biz_cache_key_version}:{data_type_part}:{key_base}"

    def _get_ttl_for_data_type(self, data_type: str, ttl_hint: int | None = None) -> int:
        """获取数据类型对应的TTL（秒）
        优先级：ttl_hint > expire_days 覆盖 > data_type_ttl_days 默认
        """
        if ttl_hint is not None:
            return ttl_hint

        # 兼容测试：支持通过 self.expire_days 覆盖 TTL 行为
        if hasattr(self, "expire_days"):
            exp = getattr(self, "expire_days", None)
            if isinstance(exp, dict):
                days = exp.get(data_type)
                if isinstance(days, (int, float)) and days >= 0:
                    return int(days * 24 * 3600)
            elif isinstance(exp, (int, float)) and exp > 0:
                return int(exp * 24 * 3600)

        ttl_days = self.data_type_ttl_days.get(data_type, 7)  # 默认7天
        return int(ttl_days * 24 * 3600)  # 转换为秒

    def get_business_cache(self, key_parts, data_type=None, prefer=None, fallback=True):
        """业务适配层读取接口"""
        if not self.enable_biz_cache:
            return None

        self.cache_stats["biz_total_requests"] += 1

        cache_key = self._build_business_cache_key(key_parts, data_type)
        prefer_layer = prefer or self.biz_cache_prefer

        # 优先尝试KV层（Redis）
        if prefer_layer == "kv" and self.redis_cache is not None:
            data = self.redis_cache.get(cache_key)
            if data is not None:
                self.cache_stats["biz_kv_hits"] += 1
                return data

        # 尝试Legacy层（MongoDB）
        if self.mongo_cache is not None:
            data = self.mongo_cache.get(cache_key)
            if data is not None:
                # 回填到KV层
                if self.redis_cache is not None:
                    ttl_seconds = self._get_ttl_for_data_type(data_type)
                    self.redis_cache.set(cache_key, data, ttl_seconds)
                    self.cache_stats["biz_backfills"] += 1

                self.cache_stats["biz_legacy_hits"] += 1
                return data

        # 尝试fallback到传统缓存（当业务层未命中时）
        if fallback and isinstance(key_parts, dict):
            try:
                source = key_parts.get("source", "akshare")
                stock_code = key_parts.get("stock_code", "")
                start_date = key_parts.get("start_date", "")
                end_date = key_parts.get("end_date", "")
                adjust = key_parts.get("adjust", "")
                legacy_key = self._generate_cache_key(stock_code, start_date, end_date, adjust, source)
                legacy_data = self.get(legacy_key, default=None)
                if legacy_data is not None:
                    self.cache_stats["biz_legacy_hits"] += 1
                    return legacy_data
            except Exception as e:
                logger.debug(f"传统缓存回退失败: {e}")

        # 内存层fallback：当外部KV/Mongo都不可用时，尝试从内存读取
        if self.redis_cache is None and self.mongo_cache is None and self.memory_cache is not None:
            data = self.memory_cache.get(cache_key)
            if data is not None:
                if prefer_layer == "redis":
                    self.cache_stats["biz_kv_hits"] += 1
                else:
                    self.cache_stats["biz_legacy_hits"] += 1
                return data

        # 所有层都未命中
        self.cache_stats["biz_misses"] += 1
        return None

    def save_business_cache(self, key_parts, data, ttl_hint=None, data_type=None, dual_write=None):
        """业务适配层写入接口"""
        if not self.enable_biz_cache:
            return False

        cache_key = self._build_business_cache_key(key_parts, data_type)

        # 使用dual_write参数或配置中的默认策略
        strategy = dual_write or self.biz_cache_dual_write

        redis_success = False
        mongo_success = False

        # 计算TTL（秒）
        ttl_seconds = self._get_ttl_for_data_type(data_type, ttl_hint)

        try:
            if strategy in ("kv_then_legacy", "kv_only"):
                # 写入Redis
                if self.redis_cache is not None:
                    redis_success = self.redis_cache.set(cache_key, data, ttl_seconds)
                    if redis_success:
                        self.cache_stats["biz_kv_writes"] += 1

                # 如果是kv_only，只写Redis
                if strategy == "kv_only":
                    if redis_success:
                        self.cache_stats["biz_write_success"] += 1
                        return True
                    else:
                        # 如果外部KV不可用，尝试内存写入作为降级
                        if self.redis_cache is None and self.mongo_cache is None and self.memory_cache is not None:
                            # 内存降级写入，按业务TTL
                            self.memory_cache.set(cache_key, data, ttl=ttl_seconds if ttl_seconds is not None else 3600)
                            self.cache_stats["biz_write_success"] += 1
                            return True
                        self.cache_stats["biz_write_failures"] += 1
                        return False

            if strategy in ("kv_then_legacy", "legacy_only", "legacy_then_kv") and self.mongo_cache is not None:
                mongo_success = self.mongo_cache.set(cache_key, data, ttl=None)
                if mongo_success:
                    self.cache_stats["biz_legacy_writes"] += 1

            if strategy == "legacy_then_kv" and self.redis_cache is not None and mongo_success:
                redis_success = self.redis_cache.set(cache_key, data, ttl_seconds)
                if redis_success:
                    self.cache_stats["biz_kv_writes"] += 1

            # 如果外部层均不可用，使用内存层作为降级写入
            if (
                not redis_success
                and not mongo_success
                and self.redis_cache is None
                and self.mongo_cache is None
                and self.memory_cache is not None
            ):
                # 内存降级写入，按业务TTL
                self.memory_cache.set(cache_key, data, ttl=ttl_seconds if ttl_seconds is not None else 3600)
                self.cache_stats["biz_write_success"] += 1
                return True

            # 判断整体成功
            if redis_success or mongo_success:
                self.cache_stats["biz_write_success"] += 1
                return True
            else:
                self.cache_stats["biz_write_failures"] += 1
                return False

        except Exception as e:
            logger.warning(f"save_business_cache 失败 key={cache_key}: {e}")
            self.cache_stats["biz_errors"] += 1
            return False

    def get_cache_metrics(self):
        """获取缓存指标"""
        metrics = {
            "global": {
                "hit_ratio": self.get_cache_hit_ratio(),
                "total_requests": self.cache_stats.get("total_requests", 0),
                "redis_hits": self.cache_stats.get("redis_hits", 0),
                "mongo_hits": self.cache_stats.get("mongo_hits", 0),
                "cache_misses": self.cache_stats.get("cache_misses", 0),
                # 业务适配层指标（兼容测试期望）
                "biz_enabled": self.enable_biz_cache,
                "biz_total_requests": self.cache_stats.get("biz_total_requests", 0),
                "biz_kv_hits": self.cache_stats.get("biz_kv_hits", 0),
                "biz_legacy_hits": self.cache_stats.get("biz_legacy_hits", 0),
                "biz_misses": self.cache_stats.get("biz_misses", 0),
                "biz_kv_writes": self.cache_stats.get("biz_kv_writes", 0),
                "biz_legacy_writes": self.cache_stats.get("biz_legacy_writes", 0),
                "biz_backfills": self.cache_stats.get("biz_backfills", 0),
                "biz_write_success": self.cache_stats.get("biz_write_success", 0),
                "biz_write_failures": self.cache_stats.get("biz_write_failures", 0),
                "biz_errors": self.cache_stats.get("biz_errors", 0),
            }
        }
        return metrics

    def __del__(self):
        """析构函数，保存统计数据"""
        # 确保cache_stats已初始化，避免在__init__失败时出错
        if hasattr(self, "cache_stats"):
            try:
                self._save_cache_stats()
            except Exception as e:
                logging.error(f"Failed to save cache stats in __del__: {e}")


# 快速测试
if __name__ == "__main__":
    # 基本功能测试
    config = {
        "redis": {"host": "localhost", "port": 6379, "db": 0},
        "mongo": {"host": "localhost", "port": 27017, "db": "test_db"},
        "memory_capacity": 100,
    }

    cache = DataCache(config=config)

    # 测试数据
    test_data = {"price": 100, "volume": 1000, "timestamp": "2024-01-01"}

    print("开始缓存测试...")
    cache.save_data_to_cache("stock", "AAPL", "2024-01-01", "2024-01-31", "none", test_data)

    # 从缓存获取
    cached_data = cache.get_cached_data("stock", "AAPL", "2024-01-01", "2024-01-31", "none")
    print(f"缓存数据: {cached_data}")

    # 业务适配层测试
    biz_key = {
        "source": "yahoo",
        "stock_code": "AAPL",
        "start_date": "2024-01-01",
        "end_date": "2024-01-31",
        "adjust": "none",
    }
    biz_success = cache.save_business_cache(biz_key, test_data, data_type="stock")
    print(f"业务缓存写入: {biz_success}")

    biz_data = cache.get_business_cache(biz_key, data_type="stock")
    print(f"业务缓存数据: {biz_data}")

    # 打印统计
    print(f"缓存命中率: {cache.get_cache_hit_ratio():.2f}")
    print(f"Redis命中数: {cache.cache_stats.get('redis_hits', 0)}")
    print(f"MongoDB命中数: {cache.cache_stats.get('mongo_hits', 0)}")
    print(f"缓存未命中数: {cache.cache_stats.get('cache_misses', 0)}")
    print("缓存测试完成")

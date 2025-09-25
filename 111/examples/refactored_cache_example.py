#!/usr/bin/env python3
"""
重构后的缓存实现示例

展示如何使用CacheOperationTemplate消除重复代码，
提供统一的错误处理、性能监控和连接管理。
"""

import json
import threading
import time

from collections import OrderedDict
from typing import Any, Dict, Optional

from core.cache.cache_operation_template import BatchOperationTemplate, CacheOperationTemplate, cache_operation_handler

# 模拟Redis和MongoDB的导入
try:
    import redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False

try:
    from pymongo import MongoClient
    MONGO_AVAILABLE = True
except ImportError:
    MONGO_AVAILABLE = False


class RefactoredMemoryCache(CacheOperationTemplate[Any]):
    """重构后的内存缓存实现 - 消除重复的错误处理和性能监控代码"""
    
    def __init__(self, capacity: int = 1000, default_ttl: int = 3600):
        super().__init__("MemoryCache")
        self.capacity = capacity
        self.default_ttl = default_ttl
        self._cache: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._lock = threading.RLock()
        # 内存缓存总是连接的
        self.connection_manager.record_connection_attempt(True)
    
    def _connect(self) -> bool:
        """内存缓存无需连接"""
        return True
    
    def _disconnect(self):
        """内存缓存无需断开连接"""
        pass
    
    def _get_impl(self, key: str) -> Optional[Any]:
        """获取实现 - 无重复的错误处理代码"""
        with self._lock:
            if key not in self._cache:
                return None
            
            item = self._cache[key]
            # 检查是否过期
            if time.time() > item['expire_time']:
                del self._cache[key]
                return None
            
            # 更新访问时间（LRU）
            self._cache.move_to_end(key)
            return item['value']
    
    def _set_impl(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        """设置实现 - 无重复的错误处理代码"""
        with self._lock:
            if ttl is None:
                ttl = self.default_ttl
            
            # 如果缓存已满，且key不存在，则清理最旧的条目
            if len(self._cache) >= self.capacity and key not in self._cache:
                self._cleanup_lru()
            
            self._cache[key] = {
                'value': value,
                'expire_time': time.time() + ttl,
            }
            self._cache.move_to_end(key)
            return True
    
    def _delete_impl(self, key: str) -> bool:
        """删除实现 - 无重复的错误处理代码"""
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False
    
    def _cleanup_lru(self):
        """LRU清理策略"""
        if not self._cache:
            return
        self._cache.popitem(last=False)
    
    @cache_operation_handler('clear')
    def clear(self) -> bool:
        """清空所有缓存"""
        with self._lock:
            self._cache.clear()
            return True
    
    @cache_operation_handler('size')
    def size(self) -> int:
        """获取当前缓存大小"""
        with self._lock:
            return len(self._cache)


class RefactoredRedisCache(CacheOperationTemplate[Any]):
    """重构后的Redis缓存实现 - 消除重复的连接管理和错误处理代码"""
    
    def __init__(self, host: str = 'redis', port: int = 6379, db: int = 0,
                 password: Optional[str] = None, default_ttl: int = 3600):
        super().__init__("RedisCache")
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.default_ttl = default_ttl
        self.redis_client = None
        
        if REDIS_AVAILABLE:
            self._connect()
    
    def _connect(self) -> bool:
        """建立Redis连接"""
        if not REDIS_AVAILABLE:
            self.connection_manager.record_connection_attempt(False)
            return False
        
        try:
            pool = redis.ConnectionPool(
                host=self.host,
                port=self.port,
                db=self.db,
                password=self.password,
                max_connections=50,
                decode_responses=True
            )
            self.redis_client = redis.Redis(connection_pool=pool)
            self.redis_client.ping()
            self.connection_manager.record_connection_attempt(True)
            return True
        except Exception:
            self.connection_manager.record_connection_attempt(False)
            return False
    
    def _disconnect(self):
        """断开Redis连接"""
        if self.redis_client:
            self.redis_client.connection_pool.disconnect()
            self.redis_client = None
    
    def _get_impl(self, key: str) -> Optional[Any]:
        """获取实现 - 无重复的JSON处理和错误处理代码"""
        value = self.redis_client.get(key)
        if value is None:
            return None
        
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    
    def _set_impl(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        """设置实现 - 无重复的JSON序列化和TTL处理代码"""
        if not isinstance(value, (str, bytes, int, float)):
            value_to_set = json.dumps(value)
        else:
            value_to_set = value
        
        effective_ttl = ttl if ttl is not None else self.default_ttl
        
        if effective_ttl > 0:
            self.redis_client.setex(key, effective_ttl, value_to_set)
        else:
            self.redis_client.set(key, value_to_set)
        return True
    
    def _delete_impl(self, key: str) -> bool:
        """删除实现 - 无重复的错误处理代码"""
        return bool(self.redis_client.delete(key))
    
    @cache_operation_handler('clear')
    def clear(self) -> bool:
        """清空当前数据库"""
        with self.connection_manager.safe_operation() as can_operate:
            if not can_operate:
                return False
            return self.redis_client.flushdb()
    
    @cache_operation_handler('ttl')
    def ttl(self, key: str) -> int:
        """获取TTL"""
        with self.connection_manager.safe_operation() as can_operate:
            if not can_operate:
                return -1
            return self.redis_client.ttl(key)


class RefactoredDataCache:
    """重构后的三层缓存实现 - 消除重复的批量操作和回写逻辑"""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        
        # 初始化缓存层
        self.memory_cache = RefactoredMemoryCache(
            capacity=self.config.get('memory_capacity', 1000)
        )
        
        redis_config = self.config.get('redis', {})
        self.redis_cache = RefactoredRedisCache(
            host=redis_config.get('host', 'redis'),
            port=redis_config.get('port', 6379),
            db=redis_config.get('db', 0),
            password=redis_config.get('password')
        ) if REDIS_AVAILABLE else None
        
        # 缓存层列表（按优先级排序）
        self.cache_layers = [cache for cache in [self.memory_cache, self.redis_cache] if cache]
        
        # 本地字典作为最后的降级选项
        self._kv_dict: Dict[str, Any] = {}
    
    def get(self, key: str, default: Any = None) -> Any:
        """获取缓存值 - 使用统一的多层获取逻辑"""
        # 按优先级从各缓存层获取
        for i, cache in enumerate(self.cache_layers):
            value = cache.get(key)
            if value is not None:
                # 回写到上级缓存
                self._backfill_upper_caches(key, value, i)
                return value
        
        # 最后尝试本地字典
        return self._kv_dict.get(key, default)
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """设置缓存值 - 写入所有可用缓存层"""
        # 写入所有缓存层
        for cache in self.cache_layers:
            cache.set(key, value, ttl)
        
        # 总是写入本地字典作为最后保障
        self._kv_dict[key] = value
    
    def delete(self, key: str) -> bool:
        """删除缓存值 - 从所有缓存层删除"""
        success = True
        for cache in self.cache_layers:
            if not cache.delete(key):
                success = False
        
        # 从本地字典删除
        self._kv_dict.pop(key, None)
        return success
    
    def get_many(self, keys: list[str]) -> Dict[str, Any]:
        """批量获取 - 使用统一的批量操作模板"""
        return BatchOperationTemplate.batch_get_template(
            self.cache_layers + [self._create_dict_cache_adapter()],
            keys,
            self.memory_cache.metrics if self.memory_cache else None
        )
    
    def set_many(self, mapping: Dict[str, Any], ttl: Optional[int] = None) -> bool:
        """批量设置 - 使用统一的批量操作模板"""
        # 更新本地字典
        self._kv_dict.update(mapping)
        
        return BatchOperationTemplate.batch_set_template(
            self.cache_layers,
            mapping,
            ttl,
            self.memory_cache.metrics if self.memory_cache else None
        )
    
    def delete_many(self, keys: list[str]) -> bool:
        """批量删除 - 使用统一的批量操作模板"""
        # 从本地字典删除
        for key in keys:
            self._kv_dict.pop(key, None)
        
        return BatchOperationTemplate.batch_delete_template(
            self.cache_layers,
            keys,
            self.memory_cache.metrics if self.memory_cache else None
        )
    
    def _backfill_upper_caches(self, key: str, value: Any, start_index: int):
        """回写到上级缓存"""
        for i in range(start_index):
            try:
                self.cache_layers[i].set(key, value)
            except Exception:
                pass  # 回写失败不影响主流程
    
    def _create_dict_cache_adapter(self):
        """创建字典缓存适配器"""
        class DictCacheAdapter:
            def __init__(self, kv_dict):
                self.kv_dict = kv_dict
            
            def get(self, key: str):
                return self.kv_dict.get(key)
        
        return DictCacheAdapter(self._kv_dict)
    
    def get_stats(self) -> Dict[str, Any]:
        """获取所有缓存层的统计信息"""
        stats = {}
        for cache in self.cache_layers:
            if hasattr(cache, 'get_stats'):
                stats[cache.cache_name] = cache.get_stats()
        
        stats['local_dict_size'] = len(self._kv_dict)
        return stats
    
    def close(self):
        """关闭所有缓存连接"""
        for cache in self.cache_layers:
            cache.close()


# 使用示例
if __name__ == "__main__":
    # 创建重构后的缓存实例
    cache = RefactoredDataCache({
        'memory_capacity': 1000,
        'redis': {
            'host': 'redis',
            'port': 6379,
            'db': 0
        }
    })
    
    # 基本操作
    cache.set('test_key', {'data': 'test_value'}, ttl=300)
    value = cache.get('test_key')
    print(f"Retrieved value: {value}")
    
    # 批量操作
    cache.set_many({
        'key1': 'value1',
        'key2': 'value2',
        'key3': 'value3'
    })
    
    batch_results = cache.get_many(['key1', 'key2', 'key3', 'nonexistent'])
    print(f"Batch results: {batch_results}")
    
    # 获取统计信息
    stats = cache.get_stats()
    print(f"Cache stats: {stats}")
    
    # 清理
    cache.close()

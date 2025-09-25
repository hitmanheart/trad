"""缓存回写逻辑管理器

提取DataCache中重复的三层缓存回写逻辑，实现统一的缓存层级管理。
采用最小入侵方式重构，保持向后兼容性。
"""

import logging

from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class CacheLevel(Enum):
    """缓存层级枚举"""
    MEMORY = "memory"
    REDIS = "redis"
    MONGO = "mongo"


class CacheWritebackManager:
    """缓存回写管理器
    
    负责管理三层缓存之间的数据回写逻辑，确保数据一致性。
    """
    
    def __init__(self, memory_cache=None, redis_cache=None, mongo_cache=None):
        """初始化回写管理器
        
        Args:
            memory_cache: 内存缓存实例
            redis_cache: Redis缓存实例
            mongo_cache: MongoDB缓存实例
        """
        self.memory_cache = memory_cache
        self.redis_cache = redis_cache
        self.mongo_cache = mongo_cache
        
        # 缓存层级优先级（从高到低）
        self.cache_hierarchy = [
            (CacheLevel.MEMORY, memory_cache),
            (CacheLevel.REDIS, redis_cache),
            (CacheLevel.MONGO, mongo_cache)
        ]
    
    def get_with_writeback(self, key: str) -> Tuple[Any, Optional[CacheLevel]]:
        """从缓存获取数据并执行回写
        
        Args:
            key: 缓存键
            
        Returns:
            (数据, 命中的缓存层级)
        """
        hit_level = None
        data = None
        
        # 按优先级顺序查找数据
        for level, cache_instance in self.cache_hierarchy:
            if cache_instance is None:
                continue
                
            try:
                if level == CacheLevel.MEMORY:
                    data = cache_instance.get(key)
                elif level == CacheLevel.REDIS:
                    data = cache_instance.get(key)
                elif level == CacheLevel.MONGO:
                    data = cache_instance.get(key)
                
                if data is not None:
                    hit_level = level
                    break
                    
            except Exception as e:
                logger.warning(
                    f"Failed to get data from {level.value} cache: {str(e)}",
                    extra={'key': key, 'cache_level': level.value}
                )
                continue
        
        # 如果在低优先级缓存中找到数据，回写到高优先级缓存
        if data is not None and hit_level is not None:
            self._writeback_to_higher_levels(key, data, hit_level)
        
        return data, hit_level
    
    def set_with_cascade(self, key: str, value: Any, ttl: Optional[int] = None) -> bool:
        """设置缓存数据并级联到所有层级
        
        Args:
            key: 缓存键
            value: 缓存值
            ttl: 过期时间（秒）
            
        Returns:
            是否成功设置到至少一个缓存层级
        """
        success_count = 0
        
        for level, cache_instance in self.cache_hierarchy:
            if cache_instance is None:
                continue
                
            try:
                if level == CacheLevel.MEMORY:
                    cache_instance.set(key, value, ttl)
                elif level == CacheLevel.REDIS:
                    cache_instance.set(key, value, ttl)
                elif level == CacheLevel.MONGO:
                    cache_instance.set(key, value, ttl=ttl)
                
                success_count += 1
                logger.debug(
                    f"Successfully set data in {level.value} cache",
                    extra={'key': key, 'cache_level': level.value}
                )
                
            except Exception as e:
                logger.warning(
                    f"Failed to set data in {level.value} cache: {str(e)}",
                    extra={'key': key, 'cache_level': level.value}
                )
                continue
        
        return success_count > 0
    
    def delete_from_all_levels(self, key: str) -> int:
        """从所有缓存层级删除数据
        
        Args:
            key: 缓存键
            
        Returns:
            成功删除的层级数量
        """
        success_count = 0
        
        for level, cache_instance in self.cache_hierarchy:
            if cache_instance is None:
                continue
                
            try:
                if level == CacheLevel.MEMORY:
                    cache_instance.delete(key)
                elif level == CacheLevel.REDIS:
                    cache_instance.delete(key)
                elif level == CacheLevel.MONGO:
                    cache_instance.delete(key)
                
                success_count += 1
                logger.debug(
                    f"Successfully deleted data from {level.value} cache",
                    extra={'key': key, 'cache_level': level.value}
                )
                
            except Exception as e:
                logger.warning(
                    f"Failed to delete data from {level.value} cache: {str(e)}",
                    extra={'key': key, 'cache_level': level.value}
                )
                continue
        
        return success_count
    
    def _writeback_to_higher_levels(self, key: str, data: Any, hit_level: CacheLevel):
        """将数据回写到更高优先级的缓存层级
        
        Args:
            key: 缓存键
            data: 缓存数据
            hit_level: 命中的缓存层级
        """
        # 找到命中层级的索引
        hit_index = None
        for i, (level, _) in enumerate(self.cache_hierarchy):
            if level == hit_level:
                hit_index = i
                break
        
        if hit_index is None:
            return
        
        # 回写到更高优先级的缓存层级
        for i in range(hit_index):
            level, cache_instance = self.cache_hierarchy[i]
            
            if cache_instance is None:
                continue
                
            try:
                if level == CacheLevel.MEMORY:
                    cache_instance.set(key, data)
                elif level == CacheLevel.REDIS:
                    cache_instance.set(key, data)
                elif level == CacheLevel.MONGO:
                    cache_instance.set(key, data)
                
                logger.debug(
                    f"Writeback to {level.value} cache successful",
                    extra={
                        'key': key,
                        'source_level': hit_level.value,
                        'target_level': level.value
                    }
                )
                
            except Exception as e:
                logger.warning(
                    f"Failed to writeback to {level.value} cache: {str(e)}",
                    extra={
                        'key': key,
                        'source_level': hit_level.value,
                        'target_level': level.value
                    }
                )
                continue
    
    def batch_get_with_writeback(self, keys: List[str]) -> Dict[str, Any]:
        """批量获取数据并执行回写
        
        Args:
            keys: 缓存键列表
            
        Returns:
            键值对字典
        """
        results = {}
        
        for key in keys:
            data, hit_level = self.get_with_writeback(key)
            if data is not None:
                results[key] = data
        
        return results
    
    def batch_set_with_cascade(self, data_dict: Dict[str, Any], ttl: Optional[int] = None) -> int:
        """批量设置缓存数据并级联到所有层级
        
        Args:
            data_dict: 键值对字典
            ttl: 过期时间（秒）
            
        Returns:
            成功设置的键数量
        """
        success_count = 0
        
        for key, value in data_dict.items():
            if self.set_with_cascade(key, value, ttl):
                success_count += 1
        
        return success_count
    
    def get_cache_status(self) -> Dict[str, bool]:
        """获取各缓存层级的状态
        
        Returns:
            各缓存层级的可用状态
        """
        status = {}
        
        for level, cache_instance in self.cache_hierarchy:
            if cache_instance is None:
                status[level.value] = False
            else:
                try:
                    # 尝试执行一个简单的操作来检查缓存是否可用
                    test_key = "__cache_status_test__"
                    if level == CacheLevel.MEMORY:
                        cache_instance.get(test_key)
                    elif level == CacheLevel.REDIS:
                        cache_instance.get(test_key)
                    elif level == CacheLevel.MONGO:
                        cache_instance.get(test_key)
                    
                    status[level.value] = True
                    
                except Exception:
                    status[level.value] = False
        
        return status

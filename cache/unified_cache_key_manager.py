"""
统一缓存键管理器
"""

import logging

logger = logging.getLogger(__name__)


class UnifiedCacheKeyManager:
    """统一缓存键管理器"""

    def __init__(self):
        self._keys = set()
        logger.info("统一缓存键管理器已初始化")

    def generate_key(self, prefix: str, identifier: str) -> str:
        """生成缓存键"""
        key = f"{prefix}:{identifier}"
        self._keys.add(key)
        return key

    def is_valid_key(self, key: str) -> bool:
        """检查键是否有效"""
        return key in self._keys

    def clear_keys(self) -> None:
        """清空所有键"""
        self._keys.clear()


# 全局实例
_cache_key_manager = None


def get_cache_key_manager() -> UnifiedCacheKeyManager:
    """获取全局缓存键管理器实例"""
    global _cache_key_manager
    if _cache_key_manager is None:
        _cache_key_manager = UnifiedCacheKeyManager()
    return _cache_key_manager

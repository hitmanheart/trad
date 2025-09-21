"""缓存服务接口模块 (int_cache)

定义缓存管理的核心接口, 包括:
- 缓存管理器接口 (ICacheManager)
- 缓存统计信息 (CacheStats)

提供统一的缓存抽象, 支持多级缓存和不同存储后端.
"""

from .i_cache_manager import ICacheManager

__all__ = [
    "ICacheManager",
]

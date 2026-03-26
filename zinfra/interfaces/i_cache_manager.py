"""
文件路径：zinfra/interfaces/i_cache_manager.py
文件名：i_cache_manager.py
文件职责：迁移 shim：保持历史 import surface（zinfra.interfaces.i_cache_manager），转发到 SSOT：
  share.interfaces.i_cache_manager
"""

from share.interfaces.i_cache_manager import CacheStats, CacheStrategy, ICacheManager

__all__ = [
    "CacheStats",
    "CacheStrategy",
    "ICacheManager",
]

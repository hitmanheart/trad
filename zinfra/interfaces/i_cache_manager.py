"""基础设施层缓存接口（thin re-export）。

说明：ICacheManager 的 SSOT 位于 share.interfaces.i_cache_manager。
本模块仅保留导入面，避免历史路径脑裂。
"""

from __future__ import annotations

from share.interfaces.i_cache_manager import CacheStats, CacheStrategy, ICacheManager

__all__ = [
    "CacheStats",
    "CacheStrategy",
    "ICacheManager",
]

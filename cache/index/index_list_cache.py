"""
绱㈠紩鍒楄〃缂撳瓨
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class IndexListCache:
    """绱㈠紩鍒楄〃缂撳瓨"""

    def __init__(self):
        self._cache = {}
        logger.info("绱㈠紩鍒楄〃缂撳瓨宸插垵濮嬪寲")

    def get(self, key: str) -> Any | None:
        """获取缓存值"""
        return self._cache.get(key)

    def set(self, key: str, value: Any) -> None:
        """设置缓存值"""
        self._cache[key] = value

    def clear(self) -> None:
        """清空缓存"""
        self._cache.clear()

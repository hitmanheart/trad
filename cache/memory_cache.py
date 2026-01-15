"""
内存缓存
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class MemoryCache:
    """内存缓存"""

    def __init__(self):
        self._cache = {}
        logger.info("内存缓存已初始化")

    def get(self, key: str) -> Any | None:
        return self._cache.get(key)

    def set(self, key: str, value: Any) -> None:
        self._cache[key] = value

    def delete(self, key: str) -> None:
        self._cache.pop(key, None)

    def clear(self) -> None:
        self._cache.clear()

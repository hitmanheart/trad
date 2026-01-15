"""
Redis缓存
"""

import logging
from typing import Any

from zinfra.config.redis_settings import (
    DEFAULT_REDIS_HOST,
    DEFAULT_REDIS_PORT,
    resolve_redis_host,
    resolve_redis_port,
)

logger = logging.getLogger(__name__)


class RedisCache:
    """Redis缓存"""

    def __init__(self, host: str | None = None, port: int | None = None):
        self.host = host or resolve_redis_host(default=DEFAULT_REDIS_HOST)
        self.port = port or resolve_redis_port(default=DEFAULT_REDIS_PORT)
        logger.info("Redis缓存已初始化")

    def get(self, key: str) -> Any | None:
        return None

    def set(self, key: str, value: Any, ttl: int = 3600) -> None:
        pass

    def delete(self, key: str) -> None:
        pass

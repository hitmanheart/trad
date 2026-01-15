"""
MongoDB缓存
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class MongoCache:
    """MongoDB缓存"""

    def __init__(self, connection_string: str = ""):
        self.connection_string = connection_string
        logger.info("MongoDB缓存已初始化")

    def get(self, key: str) -> Any | None:
        return None

    def set(self, key: str, value: Any) -> None:
        pass

    def delete(self, key: str) -> None:
        pass

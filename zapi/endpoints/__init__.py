"""zapi endpoints package。"""

# 确保 legacy 兼容路径 `api.endpoints` 在应用启动时已加载，便于测试 patch
from api import endpoints as legacy_endpoints  # noqa: F401

from . import evolution
from .evolution import get_db_adapter

__all__ = ["evolution", "get_db_adapter"]

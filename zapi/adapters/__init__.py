"""API适配器模块

提供数据适配器，连接核心服务与API
"""

from .mongo_persistence import MongoPersistenceAdapter

__all__ = ["MongoPersistenceAdapter"]

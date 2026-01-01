"""自动策略生成系统持久化模块

提供统一的持久化接口和多种后端实现。

主要组件:
- BaseAdapter: 持久化适配器基类
- MongoPersistenceAdapter: MongoDB持久化实现
- FileSystemAdapter: 文件系统持久化实现
- ResultPersistence: 高级持久化服务

使用示例:
    # 使用MongoDB适配器
    from autogen.persistence import MongoPersistenceAdapter
    adapter = MongoPersistenceAdapter()

    # 使用文件系统适配器
    from autogen.persistence import FileSystemAdapter
    adapter = FileSystemAdapter("./data")

    # 使用高级服务
    from autogen.persistence import ResultPersistence
    service = ResultPersistence()

版本: v1.0.0
创建时间: 2024-09
"""

from __future__ import annotations

import warnings

from .base_adapter import BaseAdapter, PersistenceError
from .file_adapter import FileSystemAdapter
from .mongo_adapter import MongoPersistenceAdapter
from .result_persistence import ResultPersistence

def __getattr__(name: str):  # pragma: no cover
    if name != "MongoAdapter":
        raise AttributeError(name)

    warnings.warn(
        "autogen.persistence.MongoAdapter 是迁移期兼容别名；请迁移为 MongoPersistenceAdapter。",
        DeprecationWarning,
        stacklevel=2,
    )
    return MongoPersistenceAdapter


def __dir__() -> list[str]:  # pragma: no cover
    return sorted(set(globals().keys()) | {"MongoAdapter"})

__all__ = [
    "BaseAdapter",
    "FileSystemAdapter",
    "MongoAdapter",  # 向后兼容
    "MongoPersistenceAdapter",
    "PersistenceError",
    "ResultPersistence",
]

__version__ = "1.0.0"

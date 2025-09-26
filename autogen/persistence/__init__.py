"""
自动策略生成系统持久化模块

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

from .base_adapter import BaseAdapter, PersistenceError
from .file_adapter import FileSystemAdapter
from .mongo_adapter import MongoPersistenceAdapter
from .result_persistence import ResultPersistence

# 向后兼容的别名
MongoAdapter = MongoPersistenceAdapter

__all__ = [
    "BaseAdapter",
    "PersistenceError", 
    "MongoPersistenceAdapter",
    "FileSystemAdapter",
    "ResultPersistence",
    "MongoAdapter",  # 向后兼容
]

__version__ = "1.0.0"
"""核心基础模块

提供核心基础类和接口定义, 包括统一的数据加载器基类和工厂模式
"""

# 导入基础数据加载器
try:
    from zinfra.base import BaseDataLoader
    from zinfra.persistence.data_loader_factory import DataLoaderFactory
except ImportError:
    # 向后兼容处理
    BaseDataLoader = None
    DataLoaderFactory = None

__all__ = [
    "BaseDataLoader",
    "DataLoaderFactory",
]

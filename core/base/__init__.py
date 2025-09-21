"""核心基础模块

提供项目的基础类和接口定义, 包括统一的数据加载器基类和工厂模式."""

# 导入基础数据加载器
try:
    from .base_data_loader import BaseDataLoader
    from .data_loader_factory import DataLoaderFactory, create_data_loader, get_data_loader
except ImportError:
    # 向后兼容处理
    BaseDataLoader = None
    DataLoaderFactory = None
    get_data_loader = None
    create_data_loader = None

# 导入增强数据加载器（向后兼容）
try:
    from .enhanced_data_loader import EnhancedDataLoader
except ImportError:
    EnhancedDataLoader = None

__all__ = [
    "BaseDataLoader",
    "DataLoaderFactory",
    "get_data_loader",
    "create_data_loader",
    "EnhancedDataLoader",  # 向后兼容
]

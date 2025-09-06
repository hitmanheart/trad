"""数据加载器模块

提供统一的数据加载接口，支持多数据源的数据获取和缓存管理。
"""

from .data_loader import DataLoader


# DataSourceManager已整合到统一数据管理器中
# 为保持向后兼容性，提供占位符
class DataSourceManager:
    """已废弃：功能已整合到EnhancedDataManager中"""

    def __init__(self, *args, **kwargs):
        import warnings

        warnings.warn(
            "DataSourceManager已废弃，请使用core.unified_data_manager.EnhancedDataManager",
            DeprecationWarning,
            stacklevel=2,
        )

    @classmethod
    def get_instance(cls, *args, **kwargs):
        return cls()

    @classmethod
    def reset_instance(cls):
        pass


__all__ = ["DataLoader", "DataSourceManager"]

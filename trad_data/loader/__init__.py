"""数据加载器模块

提供统一的数据加载接口，支持多数据源的数据获取和缓存管理。

注意：DataSourceManager已废弃，请直接使用 zinfra.persistence.unified_data_manager.UnifiedDataManager
"""

from .data_loader import DataLoader

# 向后兼容：DataSourceManager已整合到EnhancedDataManager
# 如需使用数据管理功能，请导入：
# from zinfra.persistence.unified_data_manager import UnifiedDataManager

__all__ = ["DataLoader"]

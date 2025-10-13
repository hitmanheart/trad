"""ZServices适配器模块
提供Share层接口的具体实现，通过适配器模式委托给zinfra.persistence的具体服务。遵循统一的适配器设计模式，确保接口一致性和向后兼容性。
"""

# 保持向后兼容的现有适配器
from .catalog_service_adapter import CatalogServiceAdapter
from .catalog_service_impl import CatalogServiceImpl
from .data_integrity_service_impl import DataIntegrityServiceImpl
from .market_data_provider_impl import MarketDataProviderImpl
from .validation_cache_manager_impl import ValidationCacheManagerImpl

__all__ = [
    # 新的Share层接口实现
    "CatalogServiceImpl",
    "DataIntegrityServiceImpl",
    "MarketDataProviderImpl",
    "ValidationCacheManagerImpl",

    # 现有适配器（向后兼容）
    "CatalogServiceAdapter",
]

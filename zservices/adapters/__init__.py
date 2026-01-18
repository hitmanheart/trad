"""ZServices适配器模块
提供Share层接口的具体实现，通过适配器模式委托给zinfra.persistence的具体服务。遵循统一的适配器设计模式，确保接口一致性和向后兼容性。
"""

# 说明：仅保留仍被仓内调用方消费的实现/适配器；无消费者的 legacy adapter 已清零删除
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
]

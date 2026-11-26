"""ZServices适配器模块
提供Share层接口的具体实现，通过适配器模式委托给zinfra.persistence的具体服务。遵循统一的适配器设计模式，确保接口一致性和向后兼容性。
"""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .catalog_service_impl import CatalogServiceImpl as CatalogServiceImpl
    from .data_integrity_service_impl import DataIntegrityServiceImpl as DataIntegrityServiceImpl
    from .market_data_provider_impl import MarketDataProviderImpl as MarketDataProviderImpl
    from .validation_cache_manager_impl import ValidationCacheManagerImpl as ValidationCacheManagerImpl

_ADAPTER_MODULES = {
    "CatalogServiceImpl": ".catalog_service_impl",
    "DataIntegrityServiceImpl": ".data_integrity_service_impl",
    "MarketDataProviderImpl": ".market_data_provider_impl",
    "ValidationCacheManagerImpl": ".validation_cache_manager_impl",
}
__all__ = list(_ADAPTER_MODULES)


def __getattr__(name: str) -> object:
    module_name = _ADAPTER_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(module_name, __name__), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | _ADAPTER_MODULES.keys())

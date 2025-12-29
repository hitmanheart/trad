"""基础设施接口定义

定义各种服务的抽象接口。
"""

from .data_catalog_service import IDataCatalogService
from .i_cache_manager import ICacheManager
from .i_data_manager import IDataManager

__all__ = [
    "IDataCatalogService",
    "ICacheManager",
    "IDataManager",
]

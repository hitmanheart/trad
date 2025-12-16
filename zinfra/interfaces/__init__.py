"""基础设施接口定义

定义各种服务的抽象接口。
"""

from .data_catalog_service import IDataCatalogService
from .i_cache_manager import ICacheManager

__all__ = [
    "IDataCatalogService",
    "ICacheManager",
]

"""依赖注入模块

提供统一的服务依赖管理和注入能力。
"""

from .service_container import ServiceContainer, get_container, register_data_catalog_services
from .service_factory import (
    ServiceFactory,
    create_gap_analysis_service,
    create_unified_data_downloader,
    get_data_catalog_service,
    get_service_factory,
)

__all__ = [
    "ServiceContainer",
    "get_container",
    "register_data_catalog_services",
    "ServiceFactory",
    "get_service_factory",
    "create_unified_data_downloader",
    "create_gap_analysis_service",
    "get_data_catalog_service",
]

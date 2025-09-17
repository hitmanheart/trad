"""依赖注入模块

提供统一的服务依赖管理和注入能力。
"""

from .service_container import (
    ServiceContainer,
    get_container,
    register_data_catalog_services,
    reset_container,
)
from .service_factory import (
    ServiceFactory,
    create_gap_analysis_service,
    create_unified_data_downloader,
    get_data_catalog_service,
    get_factory,
    get_service_factory,
)

# 为了向后兼容，将ServiceContainer也作为Container导出
Container = ServiceContainer

__all__ = [
    "ServiceContainer",
    "Container",
    "get_container",
    "register_data_catalog_services",
    "reset_container",
    "ServiceFactory",
    "create_gap_analysis_service",
    "create_unified_data_downloader",
    "get_data_catalog_service",
    "get_service_factory",
    "get_factory",
]

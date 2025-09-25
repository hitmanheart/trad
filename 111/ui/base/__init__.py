"""UI基础模块

提供统一的UI基类架构和依赖注入机制。
"""

from .ui_base import (
    BaseComponent,
    BasePage,
    ServiceMixin,
    ServiceRegistry,
    get_service_registry,
    reset_service_registry,
)

__all__ = [
    "BasePage",
    "BaseComponent",
    "ServiceMixin",
    "ServiceRegistry",
    "get_service_registry",
    "reset_service_registry",
]

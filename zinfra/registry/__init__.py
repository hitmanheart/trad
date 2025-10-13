"""
服务注册�?(Service Registry)

提供服务注册和依赖管理功能�?"""

from .service_registry import ServiceRegistry, create_service_registry

__all__ = [
    "ServiceRegistry",
    "create_service_registry",
]

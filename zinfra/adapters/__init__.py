#!/usr/bin/env python3
"""
基础设施适配器模块
提供各种适配器实现，解决模块间的依赖和兼容性问题。适配器模式用于将现有接口适配到新的抽象接口。
Author: AI Assistant
Date: 2024-12-19
"""

from .service_factory_adapter import (
    ServiceFactoryAdapter,
    create_cache_manager,
    create_config_manager,
    create_data_manager,
    create_service,
    get_service,
    has_service,
    list_services,
    register_service,
    unregister_service,
)

__all__ = [
    "ServiceFactoryAdapter",
    "create_service",
    "get_service",
    "register_service",
    "unregister_service",
    "list_services",
    "has_service",
    "create_data_manager",
    "create_cache_manager",
    "create_config_manager",
]

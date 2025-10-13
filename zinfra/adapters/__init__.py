#!/usr/bin/env python3
"""
基础设施适配器模�?
提供各种适配器实现，解决模块间的依赖和兼容性问题�?适配器模式用于将现有接口适配到新的抽象接口�?
Author: AI Assistant
Date: 2024-12-19
"""

from .service_factory_adapter import (
    ServiceFactoryAdapter,
    create_service,
    get_service_factory_adapter,
    has_service,
)

__all__ = [
    "ServiceFactoryAdapter",
    "get_service_factory_adapter", 
    "create_service",
    "has_service"
]

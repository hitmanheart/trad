#!/usr/bin/env python3
"""基础设施模块

1. 审计日志系统
2. 统一基础管理器
3. 工厂模式基类
4. 数据加载器基类
5. 测试基础设施

Author: AI Assistant
Date: 2024-12-19
"""

# 审计日志
from .audit import AuditLevel, AuditLogger, audit_logger, generate_trace_id

# 基础数据加载器
from .base_data_loader import BaseDataLoader

# 增强数据加载器
from .enhanced_data_loader import BaseDataLoader as EnhancedBaseDataLoader, EnhancedDataLoader

# 工厂基类
from .factory_base import BaseFactory, FactoryRegistry, SingletonFactory

# 工厂测试基础设施
from .factory_testing import BaseFactoryTestCase, FactoryTestMixin

# 统一基础管理器
from .unified_base_manager import UnifiedBaseManager

__all__ = [
    # 审计日志
    "AuditLevel",
    "AuditLogger",
    "audit_logger",
    "generate_trace_id",

    # 数据加载器
    "BaseDataLoader",
    "EnhancedBaseDataLoader",
    "EnhancedDataLoader",

    # 工厂和管理器
    "BaseFactory",
    "SingletonFactory",
    "FactoryRegistry",
    "UnifiedBaseManager",

    # 测试基础设施
    "FactoryTestMixin",
    "BaseFactoryTestCase",
]

#!/usr/bin/env python3
"""基础设施模块

1. 审计日志系统
2. 统一基础管理器
3. 工厂模式基类
4. 数据加载器基类
5. 测试基础设施
6. 生命周期钩子Mixin

Author: AI Assistant
Date: 2024-12-19
"""

# 审计日志
from .audit import (
    AuditAction,
    AuditLevel,
    AuditLogger,
    AuditRecord,
    audit_log,
    audit_logger,
    clear_audit_records,
    export_audit_records,
    generate_trace_id,
    get_audit_logger,
    get_audit_records,
)

# 基础数据加载器
from .base_data_loader import BaseDataLoader

# 增强数据加载器
from .enhanced_data_loader import BaseDataLoader as EnhancedBaseDataLoader, EnhancedDataLoader

# 工厂基类
from .factory_base import BaseFactory, FactoryRegistry, SingletonFactory

# 工厂测试基础设施
from .factory_testing import BaseFactoryTestCase, FactoryTestMixin

# 生命周期钩子Mixin
from .lifecycle_hooks_mixin import LifecycleHooksMixin

# 统一基础管理器
from .unified_base_manager import BaseManager, UnifiedManager

# 向后兼容别名：历史代码使用 UnifiedBaseManager
UnifiedBaseManager = UnifiedManager

__all__ = [
    # 审计相关
    "AuditLevel",
    "AuditAction",
    "AuditRecord",
    "AuditLogger",
    "audit_log",
    "get_audit_records",
    "clear_audit_records",
    "export_audit_records",
    "get_audit_logger",
    "generate_trace_id",
    "audit_logger",
    # 数据加载器
    "BaseDataLoader",
    "EnhancedBaseDataLoader",
    "EnhancedDataLoader",
    # 工厂和管理器
    "BaseFactory",
    "SingletonFactory",
    "FactoryRegistry",
    "BaseManager",
    "UnifiedManager",
    "UnifiedBaseManager",
    # 生命周期钩子
    "LifecycleHooksMixin",
    # 测试基础设施
    "FactoryTestMixin",
    "BaseFactoryTestCase",
]

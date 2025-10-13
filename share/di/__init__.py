"""Share层依赖注入模块

提供零依赖的依赖注入机制，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础DI功能。

设计原则：
1. 抽象优先：只定义抽象接口，不提供具体实现
2. 接口隔离：将DI容器的接口与实现分离
3. 零依赖：不依赖任何业务模块
4. 扩展性：支持多种DI容器实现

抽象分类：
- 容器接口：DI容器的抽象定义
- 注册接口：服务注册的抽象规范
- 解析接口：依赖解析的抽象定义
- 生命周期接口：对象生命周期管理抽象

注意：
本层提供具体的服务注册表实现，用于解决循环依赖问题。
其他模块可以依赖这个零依赖的实现，避免循环依赖。

Author: AI Assistant
Date: 2025-01-25
"""

from .service_registry import (
    CircularDependencyError,
    ServiceNotFoundError,
    ServiceRegistry,
    get_global_registry,
    reset_global_registry,
)

__all__ = [
    "CircularDependencyError",
    "ServiceNotFoundError",
    "ServiceRegistry",
    "get_global_registry",
    "reset_global_registry",
]

"""共享类型层 (Shared Types)

定义系统中跨模块共享的基础类型、枚举和数据结构。

设计原则：
1. 类型安全：使用强类型定义，避免运行时错误
2. 不可变性：优先使用不可变数据结构
3. 零依赖：不依赖任何业务模块
4. 向后兼容：保持API稳定性

类型分类：
- 基础枚举：状态、类型等枚举定义
- 数据结构：通用的数据容器
- 类型别名：复杂类型的简化别名
- 泛型类型：可复用的泛型定义

Author: AI Assistant
Date: 2025-01-25
"""

from .data_types import DataType
from .market_environment_types import MarketEnvironment
from .ui_types import ComponentMetadata, ComponentStatus, RenderContext
from .validation_types import ValidationResult

__all__ = [
    "ComponentMetadata",
    "ComponentStatus",
    "DataType",
    "MarketEnvironment",
    "RenderContext",
    "ValidationResult",
]

"""共享内核层 (Shared Kernel)

本包定义系统的共享内核，包含：
1. 基础数据类型和枚举
2. 核心数据契约
3. 通用异常类型
4. 系统常量定义

设计原则：
- 零依赖：不依赖任何业务模块
- 稳定性：变更需要全系统评估
- 通用性：所有层都可以安全依赖
- 类型安全：提供强类型定义

Author: AI Assistant
Date: 2024-12-19
"""

# åºçæ°æ®ç±»å
# ç³»ç»å¸¸é
# 从DI模块导入循环依赖异常
# 从统一类型管理模块导入
# 核心异常 SSOT
from share.exceptions.core_exceptions import (
    BaseError,
    ConfigurationError,
    ServiceError,
    ValidationError,
)
from share.types import (
    DataStatus,
    HealthStatus,
    ServiceLifecycleState as ServiceStatus,  # 兼容性别名
    TaskStatus,
)
from zinfra.di.exceptions import CircularDependencyError

from .constants import (
    DEFAULT_CACHE_TTL,
    DEFAULT_TIMEOUT,
    MAX_RETRY_COUNT,
    SYSTEM_VERSION,
)

# æ°æ®å¥çº¦
from .contracts import (
    DataContract,
    ServiceContract,
    ValidationResult,
)

__all__ = [
    # 基础类型
    "DataStatus",
    "HealthStatus",
    "ServiceStatus",
    "TaskStatus",
    # æ°æ®å¥çº¦
    "DataContract",
    "ServiceContract",
    "ValidationResult",
    # 核心异常
    "BaseError",
    "ValidationError",
    "ConfigurationError",
    "ServiceError",
    "CircularDependencyError",
    # 系统常量
    "DEFAULT_CACHE_TTL",
    "DEFAULT_TIMEOUT",
    "MAX_RETRY_COUNT",
    "SYSTEM_VERSION",
]

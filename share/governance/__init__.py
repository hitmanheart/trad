"""Share层服务治理模块

提供零依赖的服务治理机制，避免循环依赖。
遵循新五层架构设计，Share层为其他层提供基础服务治理功能。
"""

from .service_factory import (
    ServiceGovernanceBase,
    ServiceGovernanceFactory,
    ServiceHealthStatus,
    ServiceRegistry,
    get_global_factory,
    reset_global_factory,
)

__all__ = [
    "ServiceGovernanceBase",
    "ServiceGovernanceFactory",
    "ServiceHealthStatus",
    "ServiceRegistry",
    "get_global_factory",
    "reset_global_factory",
]

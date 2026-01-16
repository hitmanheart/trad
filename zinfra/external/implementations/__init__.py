"""External implementations module for zinfra.

This module provides external implementations for various services and components.

Usage:
    from zinfra.external.implementations.config import YamlConfigManager
    # 注意：UnifiedDataAccessService和AuditServiceContainer已迁移到zinfra.di
    # ServiceFactory已迁移到zservices.governance
"""

from share.governance import ServiceGovernanceFactory
from zinfra.di import AuditServiceContainer

from .config import YamlConfigManager
from .data import CsvDataManager

__all__ = [
    # Config implementations
    "YamlConfigManager",
    # Data implementations
    "CsvDataManager",
    # DI implementations
    "AuditServiceContainer",
    "ServiceGovernanceFactory",
]

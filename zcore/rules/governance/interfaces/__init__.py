#!/usr/bin/env python3
"""治理接口模块

注意：ServiceState 已迁移到 share.types.performance_types
"""

# 向后兼容导入
from share.types.performance_types import ServiceState

from .i_service_orchestrator import IServiceOrchestrator

__all__ = ["IServiceOrchestrator", "ServiceState"]

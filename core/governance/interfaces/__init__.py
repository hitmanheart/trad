#!/usr/bin/env python3
"""
服务治理接口定义包

定义服务治理框架的核心接口, 包括:
- 服务编排器接口 (IServiceOrchestrator)
- 服务适配器接口 (IServiceAdapter)
- 服务工厂接口 (IServiceFactory)
"""

from .i_service_orchestrator import IServiceOrchestrator, ServiceState

__all__ = ["IServiceOrchestrator", "ServiceState"]

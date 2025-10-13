#!/usr/bin/env python3
"""服务提供者模块
提供依赖注入方式的服务提供功能，解决层级依赖问题。
"""

from .validation_service_provider import (
    DataDownloadServiceProvider,
    GapAnalysisServiceProvider,
    ValidationServiceProvider,
)

__all__ = [
    "DataDownloadServiceProvider",
    "GapAnalysisServiceProvider",
    "ValidationServiceProvider",
]

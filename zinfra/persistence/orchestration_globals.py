#!/usr/bin/env python3
"""编排层全局实例管理
提供数据服务注册。 数据编排器的全局实例管理确保整个应用程序中使用一致的编排层组件。注意: 已迁移至存档使用实现
"""

import logging
from typing import Any

# 注释:这些导入已迁移到trad_backup项目, 请注释
# from .data_orchestrator import DataOrchestrator
# from .data_service_coordinator import DataServiceCoordinator
# from .data_service_registry import DataServiceRegistry

logger = logging.getLogger(__name__)

# 全局实例
data_service_registry = None
data_orchestrator = None
data_service_coordinator = None

def initialize_orchestration_layer() -> dict[str, Any]:
    """初始化编排层组件"""
    return {"status": "编排层组件已迁移至trad_backup项目"}

def _register_core_services():
    """注册核心服务"""
    # 注册新闻数据下载服务
    # news_service = NewsDataDownloadService() # 已移除，请使用新实现
    # services.news_data_downloader.NewsDataDownloader
    # data_service_registry.register_service("data_download",
    # data_types=news_service.get_supported_data_types(),
    # service_factory=lambda **kwargs: news_service, # 忽略任何关键字参数
    # config={"tools": []})

def cleanup_orchestration_layer():
    """清理编排层组件"""
    global data_service_registry, data_orchestrator, data_service_coordinator

    # 清理组件
    if data_orchestrator:
        data_orchestrator = None
    if data_service_coordinator:
        data_service_coordinator = None
    if data_service_registry:
        data_service_registry = None

# 模块导入时自动初始化
try:
    initialization_result = initialize_orchestration_layer()
except Exception:
    # 不抛出异常，允许应用继续启动
    pass

# 后兼容性命名已移除 存档使用实现

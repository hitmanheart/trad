#!/usr/bin/env python3
"""
编排层全局实例

创建和管理编排层的全局实例，包括服务注册表、数据编排器和向后兼容适配器。
这些全局实例在应用启动时创建，并在整个应用生命周期中保持单例。
"""

import logging

from typing import Any, Dict

from .data_orchestrator import DataOrchestrator
from .data_service_coordinator_adapter import DataServiceCoordinatorAdapter
from .data_service_registry import DataServiceRegistry
from .services import NewsDataDownloadService, UnifiedDataDownloadService

# 配置日志
logger = logging.getLogger(__name__)

# 全局实例
data_service_registry = None
data_orchestrator = None
data_service_coordinator_adapter = None


def initialize_orchestration_layer() -> Dict[str, Any]:
    """初始化编排层

    创建并配置所有编排层组件的全局实例。

    Returns:
        Dict[str, Any]: 初始化结果信息
    """
    global data_service_registry, data_orchestrator, data_service_coordinator_adapter

    try:
        logger.info("开始初始化编排层...")

        # 1. 创建服务注册表
        if data_service_registry is None:
            data_service_registry = DataServiceRegistry()
            logger.info("服务注册表创建完成")

        # 2. 注册基础数据服务
        _register_core_services()

        # 3. 创建数据编排器
        if data_orchestrator is None:
            data_orchestrator = DataOrchestrator(data_service_registry)
            logger.info("数据编排器创建完成")

        # 4. 创建向后兼容适配器
        if data_service_coordinator_adapter is None:
            data_service_coordinator_adapter = DataServiceCoordinatorAdapter()
            logger.info("向后兼容适配器创建完成")

        logger.info("编排层初始化完成")

        return {
            "success": True,
            "message": "编排层初始化成功",
            "registered_services": [info.service_id for info in data_service_registry.list_services()],
            "service_count": len(data_service_registry.list_services()),
        }

    except Exception as e:
        error_msg = f"编排层初始化失败: {e}"
        logger.error(error_msg)
        return {"success": False, "error": error_msg}


def _register_core_services():
    """注册核心数据服务"""
    try:
        # 注册统一数据下载服务
        unified_service = UnifiedDataDownloadService()
        data_service_registry.register_service(
            service_id="unified_data_downloader",
            service_type="data_download",
            data_types=unified_service.get_supported_data_types(),
            service_factory=lambda **kwargs: unified_service,  # 接受任意关键字参数但忽略
            config={
                "description": "统一数据下载服务",
                "supported_data_types": [dt.value for dt in unified_service.get_supported_data_types()],
            },
            priority=1,
        )
        logger.info("统一数据下载服务注册完成")

        # 注册新闻数据下载服务
        news_service = NewsDataDownloadService()
        data_service_registry.register_service(
            service_id="news_data_downloader",
            service_type="data_download",
            data_types=news_service.get_supported_data_types(),
            service_factory=lambda **kwargs: news_service,  # 接受任意关键字参数但忽略
            config={
                "description": "新闻数据下载服务",
                "supported_data_types": [dt.value for dt in news_service.get_supported_data_types()],
            },
            priority=2,
        )
        logger.info("新闻数据下载服务注册完成")

    except Exception as e:
        logger.error(f"核心服务注册失败: {e}")
        raise


def get_orchestration_status() -> Dict[str, Any]:
    """获取编排层状态

    Returns:
        Dict[str, Any]: 编排层状态信息
    """
    global data_service_registry, data_orchestrator, data_service_coordinator_adapter

    return {
        "registry_initialized": data_service_registry is not None,
        "orchestrator_initialized": data_orchestrator is not None,
        "adapter_initialized": data_service_coordinator_adapter is not None,
        "registered_services": (
            [info.service_id for info in data_service_registry.list_services()] if data_service_registry else []
        ),
        "service_count": (len(data_service_registry.list_services()) if data_service_registry else 0),
    }


def cleanup_orchestration_layer():
    """清理编排层资源"""
    global data_service_registry, data_orchestrator, data_service_coordinator_adapter

    try:
        logger.info("开始清理编排层资源...")

        # 清理适配器
        if data_service_coordinator_adapter:
            data_service_coordinator_adapter = None
            logger.info("适配器资源已清理")

        # 清理编排器
        if data_orchestrator:
            data_orchestrator = None
            logger.info("编排器资源已清理")

        # 清理服务注册表
        if data_service_registry:
            data_service_registry.unregister_all_services()
            data_service_registry = None
            logger.info("服务注册表资源已清理")

        logger.info("编排层资源清理完成")

    except Exception as e:
        logger.error(f"编排层资源清理失败: {e}")
        raise


# 在模块导入时自动初始化
try:
    initialization_result = initialize_orchestration_layer()
    if not initialization_result["success"]:
        logger.warning(f"编排层初始化警告: {initialization_result.get('error')}")
except Exception as e:
    logger.error(f"编排层模块导入时初始化失败: {e}")
    # 不抛出异常，允许应用继续启动

# 向后兼容别名
data_service_coordinator = data_service_coordinator_adapter

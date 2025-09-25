#!/usr/bin/env python3
"""
编排层全局实例管理

提供数据服务注册表、数据编排器的全局实例管理.
确保整个应用程序中使用一致的编排层组件.

注意: 适配器已移除,直接使用实现类
"""

import logging
from typing import Any

# 注释:这些导入已迁移到trad_backup权威版本,暂时注释
# from .data_orchestrator import DataOrchestrator
# from .data_service_coordinator import DataServiceCoordinator
# from .data_service_registry import DataServiceRegistry

logger = logging.getLogger(__name__)

# 全局实例
data_service_registry = None
data_orchestrator = None
data_service_coordinator = None


def initialize_orchestration_layer() -> dict[str, Any]:
    """初始化编排层组件 - 已迁移到trad_backup

    注意:相关组件已迁移到trad_backup权威版本
    暂时返回空状态,等待正式迁移

    Returns:
        dict[str, Any]: 初始化状态信息
    """
    logger.info("编排层组件已迁移到trad_backup,暂时跳过初始化")
    return {"status": "migrated_to_backup", "message": "编排层组件已迁移到trad_backup权威版本"}


def _register_core_services():
    """注册核心数据服务"""
    try:
        # 注册统一数据下载服务
        # TODO: 这些服务类已迁移，暂时注释掉相关代码
        # unified_service = UnifiedDataDownloadService()
        # data_service_registry.register_service(
        #     service_id="unified_data_downloader",
        #     service_type="data_download",
        #     data_types=unified_service.get_supported_data_types(),
        #     service_factory=lambda **kwargs: unified_service,  # 接受任意关键字参数但忽略
        #     config={
        #         "description": "统一数据下载服务",
        #         "supported_data_types": [
        #             dt.value for dt in unified_service.get_supported_data_types()
        #         ],
        #     },
        #     priority=1,
        # )
        # logger.info("统一数据下载服务注册完成")

        # 注册新闻数据下载服务
        # news_service = NewsDataDownloadService()
        # data_service_registry.register_service(
        #     service_id="news_data_downloader",
        #     service_type="data_download",
        #     data_types=news_service.get_supported_data_types(),
        #     service_factory=lambda **kwargs: news_service,  # 接受任意关键字参数但忽略
        #     config={
        #         "description": "新闻数据下载服务",
        #         "supported_data_types": [
        #             dt.value for dt in news_service.get_supported_data_types()
        #         ],
        #     },
        #     priority=2,
        # )
        # logger.info("新闻数据下载服务注册完成")
        
        logger.info("核心服务注册已跳过 - 组件已迁移到trad_backup")

    except Exception as e:
        logger.error(f"核心服务注册失败: {e}")
        raise


def get_orchestration_status() -> dict[str, Any]:
    """获取编排层状态信息

    Returns:
        dict[str, Any]: 编排层组件状态
    """
    global data_service_registry, data_orchestrator, data_service_coordinator

    return {
        "initialized": True,
        "components": {
            "registry_initialized": data_service_registry is not None,
            "orchestrator_initialized": data_orchestrator is not None,
            "coordinator_initialized": data_service_coordinator is not None,
        },
        "service_count": len(data_service_registry.list_services()) if data_service_registry else 0,
    }


def cleanup_orchestration_layer() -> None:
    """清理编排层资源"""
    global data_service_registry, data_orchestrator, data_service_coordinator

    logger.info("开始清理编排层资源...")

    # 清理组件
    if data_orchestrator:
        data_orchestrator = None

    if data_service_coordinator:
        data_service_coordinator = None

    if data_service_registry:
        data_service_registry = None

    logger.info("编排层资源清理完成")


# 在模块导入时自动初始化
try:
    initialization_result = initialize_orchestration_layer()
    if not initialization_result["success"]:
        logger.warning(f"编排层初始化警告: {initialization_result.get('error')}")
except Exception as e:
    logger.error(f"编排层模块导入时初始化失败: {e}")
    # 不抛出异常, 允许应用继续启动

# 向后兼容别名已移除,直接使用实现类

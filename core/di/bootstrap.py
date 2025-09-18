"""依赖注入引导程序

在应用启动时初始化和注册所有服务。
"""

import logging

from core.di.service_container import get_container, register_data_catalog_services

# 全局缓存，用于确保单例行为
_container_cache = {}


def initialize_services():
    """初始化所有服务

    在应用启动时调用，注册所有必要的服务。

    Returns:
        ServiceContainer: 已初始化的服务容器
    """
    logger = logging.getLogger(__name__)

    # 检查是否已经初始化过
    if "initialized" in _container_cache:
        logger.info("服务容器已初始化，返回缓存实例")
        return _container_cache["initialized"]

    logger.info("开始初始化服务依赖注入容器")

    try:
        # 注册数据目录相关服务
        register_data_catalog_services()

        # 可以在这里添加其他服务的注册
        # register_other_services()

        logger.info("服务依赖注入容器初始化完成")

        # 返回已初始化的容器
        container = get_container()
        _container_cache["initialized"] = container
        return container

    except Exception as e:
        logger.error(f"服务依赖注入容器初始化失败: {e}")
        raise


def get_initialized_container():
    """获取已初始化的服务容器

    Returns:
        已初始化的服务容器
    """
    # 检查缓存
    if "initialized" in _container_cache:
        return _container_cache["initialized"]

    container = get_container()

    # 检查是否已初始化
    from core.interfaces.data_catalog_service import IDataCatalogService

    if not container.has(IDataCatalogService):
        return initialize_services()

    _container_cache["initialized"] = container
    return container

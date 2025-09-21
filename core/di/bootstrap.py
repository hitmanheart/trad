"""服务注册引导模块

该模块负责初始化和注册所有必要的服务组件。"""

import logging

from core.di.service_container import get_container, register_data_catalog_services

# 全局缓存，用于确保服务只初始化一次
_container_cache = {}


def initialize_services():
    """初始化服务
    该函数负责注册所有必要的服务组件。
    Returns:
        ServiceContainer: 已初始化的服务容器
    """
    logger = logging.getLogger(__name__)

    # 检查是否已初始化
    if "initialized" in _container_cache:
        logger.info("容器已初始化，跳过初始化")
        return _container_cache["initialized"]

    logger.info("开始注册服务容器")

    try:
        # 注册数据目录相关服务
        register_data_catalog_services()

        # 可以在这里添加注册其他服务
        # register_other_services()

        logger.info("服务容器注册完成")

        # 返回已初始化的容器
        container = get_container()
        _container_cache["initialized"] = container
        return container

    except Exception as e:
        logger.error(f"服务容器初始化失败: {e}")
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
    from infra.interfaces.data_catalog_service import IDataCatalogService

    if not container.has(IDataCatalogService):
        return initialize_services()

    _container_cache["initialized"] = container
    return container

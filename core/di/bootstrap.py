"""依赖注入引导程序

在应用启动时初始化和注册所有服务。
"""

import logging

from core.di.service_container import get_container, register_data_catalog_services


def initialize_services():
    """初始化所有服务

    在应用启动时调用，注册所有必要的服务。
    """
    logger = logging.getLogger(__name__)
    logger.info("开始初始化服务依赖注入容器")

    try:
        # 注册数据目录相关服务
        register_data_catalog_services()

        # 可以在这里添加其他服务的注册
        # register_other_services()

        logger.info("服务依赖注入容器初始化完成")

    except Exception as e:
        logger.error(f"服务依赖注入容器初始化失败: {e}")
        raise


def get_initialized_container():
    """获取已初始化的服务容器

    Returns:
        已初始化的服务容器
    """
    container = get_container()

    # 检查是否已初始化
    from core.interfaces.data_catalog_service import IDataCatalogService

    if not container.has(IDataCatalogService):
        initialize_services()

    return container

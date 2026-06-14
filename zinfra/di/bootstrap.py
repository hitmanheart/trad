"""服务注册引导模块

该模块负责初始化和注册所有必要的服务组件。
"""

import logging

from zinfra.di.container import Container, LifecycleScope

# 全局缓存，用于确保服务只初始化一次
_container_cache: dict[str, Container] = {}
_global_container: Container | None = None


def bootstrap_container() -> Container:
    """引导容器初始化

    Returns:
        Container: 已初始化的容器实例

    """
    global _global_container

    if _global_container is None:
        _global_container = Container.get_instance()

    return _global_container


def get_container() -> Container:
    """获取容器实例

    Returns:
        Container: 容器实例

    """
    global _global_container

    if _global_container is None:
        _global_container = bootstrap_container()

    return _global_container


def reset_container() -> None:
    """重置容器"""
    global _global_container, _container_cache

    if _global_container is not None:
        _global_container.clear_instance()
        _global_container = None

    _container_cache.clear()


def register_data_catalog_services() -> None:
    """注册数据目录服务（占位实现）"""
    # 占位实现，暂时不做任何操作


def initialize_services() -> Container:
    """初始化服务
    该函数负责注册所有必要的服务组件。
    Returns:
        Container: 已初始化的服务容器
    """
    logger = logging.getLogger(__name__)

    # 检查是否已初始化
    if "initialized" in _container_cache:
        logger.info("容器已初始化，跳过初始化")
        return _container_cache["initialized"]

    logger.info("开始注册服务容器")

    try:
        container = get_container()

        # 注册核心服务
        from share.interfaces.i_logger import ILogger
        from zinfra.adapters.logger_adapter import LoggerAdapter

        # 注册日志服务
        container.register(ILogger, LoggerAdapter, scope=LifecycleScope.SINGLETON)

        logger.info("服务容器注册完成")

        # 返回已初始化的容器
        _container_cache["initialized"] = container
        return container

    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        logger.error("服务容器初始化失败: %s", e)
        raise


def get_initialized_container() -> Container:
    """获取已初始化的服务容器
    Returns:
        已初始化的服务容器
    """
    # 检查缓存
    if "initialized" in _container_cache:
        return _container_cache["initialized"]

    container = get_container()

    # 检查是否已初始化
    from zinfra.interfaces.data_catalog_service import IDataCatalogService

    if not container.has(IDataCatalogService):
        return initialize_services()

    _container_cache["initialized"] = container
    return container

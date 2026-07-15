"""服务注册引导模块

该模块负责初始化和注册所有必要的服务组件。
"""

import logging

from zinfra.di.container import Container


class _ContainerBootstrapState:
    global_container: Container | None = None


_CONTAINER_BOOTSTRAP_STATE = _ContainerBootstrapState()


def bootstrap_container() -> Container:
    """引导容器初始化

    Returns:
        Container: 已初始化的容器实例

    """
    if _CONTAINER_BOOTSTRAP_STATE.global_container is None:
        _CONTAINER_BOOTSTRAP_STATE.global_container = Container.get_instance()

    return _CONTAINER_BOOTSTRAP_STATE.global_container


def get_container() -> Container:
    """获取进程级容器实例，但不执行应用服务装配。

    Returns:
        Container: 容器实例

    """
    if _CONTAINER_BOOTSTRAP_STATE.global_container is None:
        _CONTAINER_BOOTSTRAP_STATE.global_container = bootstrap_container()

    return _CONTAINER_BOOTSTRAP_STATE.global_container


def reset_container() -> None:
    """重置容器"""
    if _CONTAINER_BOOTSTRAP_STATE.global_container is not None:
        _CONTAINER_BOOTSTRAP_STATE.global_container.clear()
        _CONTAINER_BOOTSTRAP_STATE.global_container = None

    Container.clear_instance()

    from zinfra.persistence.unified_data_manager_factory import (
        clear_configured_unified_data_manager_factory,
    )

    clear_configured_unified_data_manager_factory()


def register_data_catalog_services() -> None:
    """注册数据目录服务（占位实现）"""
    # 占位实现，暂时不做任何操作


def initialize_services() -> Container:
    """完成应用服务装配并返回已就绪容器。
    Returns:
        Container: 已初始化的服务容器
    """
    logger = logging.getLogger(__name__)
    container = get_container()
    if container.is_application_bootstrapped():
        return container

    try:
        from zinfra.di.service_bootstrap import bootstrap_services

        bootstrap_services(container)
        logger.info("应用服务容器装配完成")
        return container
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        logger.error("应用服务容器装配失败: %s", e)
        raise


def get_initialized_container() -> Container:
    """获取已完成应用装配的服务容器。
    Returns:
        已初始化的服务容器
    """
    container = get_container()
    if not container.is_application_bootstrapped():
        return initialize_services()
    return container

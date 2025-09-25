"""UI基类架构

提供统一的依赖注入机制和基础UI组件功能。
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, TypeVar

import streamlit as st

from config import get_config
from core.logging.log_config import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


class ServiceRegistry:
    """服务注册表

    管理所有可注入的服务实例。
    """

    def __init__(self):
        self._services: Dict[str, Any] = {}
        self._config = get_config()

    def register_service(self, name: str, service: Any) -> None:
        """注册服务

        Args:
            name: 服务名称
            service: 服务实例
        """
        self._services[name] = service
        logger.debug(f"服务已注册: {name}")

    def get_service(self, name: str) -> Optional[Any]:
        """获取服务

        Args:
            name: 服务名称

        Returns:
            服务实例，如果不存在则返回None
        """
        service = self._services.get(name)
        if service is None:
            logger.warning(f"服务未找到: {name}")
        return service

    def has_service(self, name: str) -> bool:
        """检查服务是否存在

        Args:
            name: 服务名称

        Returns:
            服务是否存在
        """
        return name in self._services

    def list_services(self) -> list[str]:
        """列出所有已注册的服务

        Returns:
            服务名称列表
        """
        return list(self._services.keys())

    def clear_services(self) -> None:
        """清空所有服务（主要用于测试）"""
        self._services.clear()
        logger.info("所有服务已清空")


# 全局服务注册表
_service_registry = None


def get_service_registry() -> ServiceRegistry:
    """获取全局服务注册表"""
    global _service_registry
    if _service_registry is None:
        _service_registry = ServiceRegistry()
    return _service_registry


def reset_service_registry() -> None:
    """重置服务注册表（主要用于测试）"""
    global _service_registry
    if _service_registry:
        _service_registry.clear_services()
    _service_registry = None
    logger.info("服务注册表已重置")


class BasePage(ABC):
    """UI页面基类

    提供统一的依赖注入机制和基础页面功能。
    """

    def __init__(self, title: str = "", page_id: str = None):
        self.title = title
        self.page_id = page_id or self.__class__.__name__.lower()
        self._service_registry = get_service_registry()
        self._config = get_config()

        # 初始化页面状态
        self._initialize_page_state()

    def _initialize_page_state(self) -> None:
        """初始化页面状态"""
        if "page_initialized" not in st.session_state:
            st.session_state.page_initialized = True
            logger.debug(f"页面状态已初始化: {self.__class__.__name__}")

    def _get_service(self, service_name: str) -> Optional[Any]:
        """获取注入的服务

        Args:
            service_name: 服务名称

        Returns:
            服务实例，如果不存在则返回None
        """
        return self._service_registry.get_service(service_name)

    def _register_service(self, service_name: str, service: Any) -> None:
        """注册服务

        Args:
            service_name: 服务名称
            service: 服务实例
        """
        self._service_registry.register_service(service_name, service)

    def _has_service(self, service_name: str) -> bool:
        """检查服务是否存在

        Args:
            service_name: 服务名称

        Returns:
            服务是否存在
        """
        return self._service_registry.has_service(service_name)

    def get_config(self) -> Dict[str, Any]:
        """获取配置

        Returns:
            配置字典
        """
        return self._config_manager.get_config()

    def show_error(self, message: str, exception: Optional[Exception] = None) -> None:
        """显示错误信息

        Args:
            message: 错误消息
            exception: 异常对象（可选）
        """
        st.error(message)
        if exception:
            logger.error(f"{message}: {exception}", exc_info=True)
            if st.checkbox("显示详细错误信息", key=f"error_details_{id(exception)}"):
                st.exception(exception)
        else:
            logger.error(message)

    def show_warning(self, message: str) -> None:
        """显示警告信息

        Args:
            message: 警告消息
        """
        st.warning(message)
        logger.warning(message)

    def show_info(self, message: str) -> None:
        """显示信息

        Args:
            message: 信息消息
        """
        st.info(message)
        logger.info(message)

    def show_success(self, message: str) -> None:
        """显示成功信息

        Args:
            message: 成功消息
        """
        st.success(message)
        logger.info(message)

    @abstractmethod
    def render(self) -> None:
        """渲染页面内容

        子类必须实现此方法来定义页面的具体内容。
        """
        pass

    def run(self) -> None:
        """运行页面

        设置页面标题并渲染内容。
        """
        if self.title:
            st.title(self.title)

        try:
            self.render()
        except Exception as e:
            self.show_error(f"页面渲染失败: {self.__class__.__name__}", e)


class BaseComponent(ABC):
    """UI组件基类

    提供可重用的UI组件基础功能。
    """

    def __init__(self, component_id: str = ""):
        self.component_id = component_id or self.__class__.__name__.lower()
        self._service_registry = get_service_registry()

    def _get_service(self, service_name: str) -> Optional[Any]:
        """获取注入的服务

        Args:
            service_name: 服务名称

        Returns:
            服务实例，如果不存在则返回None
        """
        return self._service_registry.get_service(service_name)

    @abstractmethod
    def render(self) -> Any:
        """渲染组件

        子类必须实现此方法来定义组件的具体内容。

        Returns:
            组件的返回值（如果有）
        """
        pass


class ServiceMixin:
    """服务混入类

    为不继承BasePage的类提供服务注入功能。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._service_registry = get_service_registry()

    def _get_service(self, service_name: str) -> Optional[Any]:
        """获取注入的服务

        Args:
            service_name: 服务名称

        Returns:
            服务实例，如果不存在则返回None
        """
        return self._service_registry.get_service(service_name)

    def _register_service(self, service_name: str, service: Any) -> None:
        """注册服务

        Args:
            service_name: 服务名称
            service: 服务实例
        """
        self._service_registry.register_service(service_name, service)

    def _has_service(self, service_name: str) -> bool:
        """检查服务是否存在

        Args:
            service_name: 服务名称

        Returns:
            服务是否存在
        """
        return self._service_registry.has_service(service_name)

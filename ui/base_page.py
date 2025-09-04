"""
基础页面模块
提供所有UI页面的基类功能
"""

import logging

from abc import ABC, abstractmethod
from typing import Any, ClassVar, List

import streamlit as st

# 新增：统一从 utils.error_handler 暴露 error_handler，便于各页面导入
# 这样既兼容现有 from ui.base_page import error_handler 的写法，也不影响其它引用

# 设置日志
logger = logging.getLogger(__name__)


# 简单的服务容器模拟
class ServiceContainer:
    """简单的服务容器用于依赖注入"""

    def __init__(self):
        self._services = {}

    def register(self, name: str, service: Any) -> None:
        """注册服务"""
        self._services[name] = service

    def get(self, name: str, default: Any = None) -> Any:
        """获取服务"""
        return self._services.get(name, default)

    def has(self, name: str) -> bool:
        """检查服务是否存在"""
        return name in self._services


# 全局服务容器实例
service_container = ServiceContainer()


class BasePage(ABC):
    """所有页面的基类"""

    def __init__(self, page_id: str, title: str):
        self.page_id = page_id
        self.title = title

    @abstractmethod
    def render(self) -> None:
        """渲染页面内容"""
        pass

    def initialize(self) -> bool:
        """初始化页面"""
        return True


class PageStateMixin:
    """页面状态管理Mixin"""

    @staticmethod
    def set_state(key: str, value: Any) -> None:
        """设置页面状态"""
        st.session_state[key] = value

    @staticmethod
    def get_state(key: str, default: Any = None) -> Any:
        """获取页面状态"""
        return st.session_state.get(key, default)

    @staticmethod
    def clear_state(key: str) -> None:
        """清除页面状态"""
        if key in st.session_state:
            del st.session_state[key]

    @staticmethod
    def has_state(key: str) -> bool:
        """检查是否存在状态"""
        return key in st.session_state


class GlobalServiceMixin:
    """全局服务管理Mixin"""

    @staticmethod
    def register_global_service(name: str, service: Any) -> None:
        """注册全局服务"""
        service_container.register(name, service)

    @staticmethod
    def get_global_service(name: str, default: Any = None) -> Any:
        """获取全局服务"""
        return service_container.get(name, default)


class DefaultPageServicesMixin:
    """页面默认服务注入Mixin"""

    # 声明所需服务名称
    required_services: ClassVar[List[str]] = []

    def _initialize_services(self) -> None:
        """按需注入服务"""
        for service_name in self.required_services:
            try:
                service = service_container.get(service_name)
                if service is not None:
                    setattr(self, service_name, service)
                else:
                    logger.debug(f"服务未就绪: {service_name}")
            except Exception as e:
                logger.warning(f"注入服务 {service_name} 失败: {e}")


class DashboardPage(BasePage):
    """示例仪表盘页面"""

    def __init__(self):
        super().__init__("dashboard", "仪表盘")

    def render(self) -> None:
        """渲染仪表盘页面"""
        st.title(self.title)
        st.write("欢迎使用交易系统仪表盘")

        # 示例内容
        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("总资产", "¥100,000", "+5.2%")

        with col2:
            st.metric("今日收益", "¥1,200", "+1.2%")

        with col3:
            st.metric("持仓数量", "5", "+1")


# 页面注册函数
def register_page(page_class: type, page_id: str = None) -> None:
    """注册页面类"""
    if page_id is None:
        page_id = page_class.__name__.lower().replace("page", "")
    service_container.register(f"page_{page_id}", page_class)


# 注册默认页面
register_page(DashboardPage)

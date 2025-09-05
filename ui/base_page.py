"""基础页面模块
提供所有UI页面的基类功能
"""

import logging

from abc import ABC, abstractmethod
from typing import Any, ClassVar, Dict, List, Optional

import streamlit as st

from ui.utils.page_cache_manager import page_cache_manager
from ui.utils.performance_optimizer import measure_execution_time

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
        self.performance_metrics: dict = {}

    @abstractmethod
    def render(self) -> None:
        """渲染页面内容"""
        pass

    @measure_execution_time
    def initialize(self) -> bool:
        """初始化页面"""
        return True

    def record_performance_metric(self, name: str, value: float) -> None:
        """记录性能指标

        Args:
            name: 指标名称
            value: 指标值
        """
        self.performance_metrics[name] = value
        logger.debug(f"Performance metric: {name} = {value}")

    def get_performance_metrics(self) -> dict:
        """获取性能指标

        Returns:
            性能指标字典
        """
        return self.performance_metrics.copy()

    def optimize_rendering(self, use_cache: bool = True) -> None:
        """优化页面渲染

        Args:
            use_cache: 是否使用缓存
        """
        if use_cache:
            # 启用Streamlit缓存
            st.cache_data.clear()
        else:
            # 禁用Streamlit缓存
            st.cache_data.clear()
            # 清除页面缓存
            page_cache_manager.clear_page_cache(self.page_id)

    def cache_data(self, data_key: str, data: Any) -> Any:
        """缓存页面数据

        Args:
            data_key: 数据键名
            data: 要缓存的数据

        Returns:
            缓存后的数据
        """
        return page_cache_manager.cache_page_data(self.page_id, data_key, data)

    def get_cached_data(self, data_key: str, default: Any = None) -> Any:
        """获取页面缓存数据

        Args:
            data_key: 数据键名
            default: 默认值，缓存不存在时返回

        Returns:
            缓存数据或默认值
        """
        return page_cache_manager.get_page_data(self.page_id, data_key, default)

    def clear_cache(self, data_key: Optional[str] = None) -> None:
        """清除页面缓存

        Args:
            data_key: 数据键名，为None时清除页面所有缓存
        """
        page_cache_manager.clear_page_cache(self.page_id, data_key)

    def get_cache_stats(self) -> Dict[str, Any]:
        """获取页面缓存统计信息

        Returns:
            缓存统计信息
        """
        stats = page_cache_manager.get_cache_stats()
        return stats.get(self.page_id, {})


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

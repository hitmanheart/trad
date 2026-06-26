"""路由器
提供页面路由功能，用于在不同页面之间导航
"""


import streamlit as st

from zinfra.logging import get_logger

logger = get_logger(__name__)

ROUTER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class PageRouter:
    """页面路由器

    负责管理页面之间的导航和状态传递
    """

    def __init__(self) -> None:
        self.routes: dict[str, type] = {}
        self.history: list[str] = []
        self.current_route: str | None = None

    def register_route(self, route_name: str, page_class: type) -> None:
        """注册路由

        Args:
            route_name: 路由名称
            page_class: 页面类

        """
        self.routes[route_name] = page_class
        logger.debug("注册路由: %s", route_name)

    def navigate_to(self, route_name: str, **kwargs: object) -> None:
        """导航到指定路由

        Args:
            route_name: 路由名称
            **kwargs: 传递给页面的参数

        """
        if route_name not in self.routes:
            logger.error("路由不存在: %s", route_name)
            st.error(f"页面不存在: {route_name}")
            return

        try:
            # 更新历史记录
            self._update_history(route_name)

            # 获取页面类并实例化
            page_class = self.routes[route_name]
            page_instance = page_class()

            # 渲染页面
            self.current_route = route_name
            logger.info("导航到页面: %s", route_name)
            page_instance.render(**kwargs)

        except ROUTER_RECOVERABLE_EXCEPTIONS as e:
            logger.error("导航到页面 %s 失败: %s", route_name, e)
            st.error(f"页面加载失败: {e}")

    def go_back(self) -> None:
        """返回上一页"""
        if len(self.history) > 1:
            # 移除当前页面
            self.history.pop()
            # 导航到上一页
            previous_route = self.history[-1]
            self.navigate_to(previous_route)
        else:
            st.warning("没有可返回的页面")

    def get_routes(self) -> list[str]:
        """获取所有路由"""
        return list(self.routes.keys())

    def get_current_route(self) -> str | None:
        """获取当前路由"""
        return self.current_route

    def get_history(self) -> list[str]:
        """获取导航历史"""
        return self.history.copy()

    def clear_history(self) -> None:
        """清空导航历史"""
        self.history.clear()

    def _update_history(self, route_name: str) -> None:
        """更新导航历史"""
        # 如果当前路由已经在历史记录的最后，不重复添加
        if self.history and self.history[-1] == route_name:
            return

        self.history.append(route_name)

        # 限制历史记录长度
        max_history = 50
        if len(self.history) > max_history:
            self.history = self.history[-max_history:]


# 全局路由器实例
_global_router: PageRouter | None = None


def get_router() -> PageRouter:
    """获取全局路由器实例"""
    global _global_router
    if _global_router is None:
        _global_router = PageRouter()
    return _global_router


def register_route(route_name: str, page_class: type) -> None:
    """注册路由的便捷函数"""
    router = get_router()
    router.register_route(route_name, page_class)


def navigate_to(route_name: str, **kwargs: object) -> None:
    """导航的便捷函数"""
    router = get_router()
    router.navigate_to(route_name, **kwargs)

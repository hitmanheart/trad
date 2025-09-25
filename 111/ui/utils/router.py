"""路由器模块

提供页面路由功能，用于在不同页面之间导航。
"""

import logging

from typing import Dict, List, Optional, Type

from ui.base_page import BasePage

logger = logging.getLogger(__name__)


class Router:
    """页面路由器

    负责管理页面之间的导航和状态传递。
    """

    def __init__(self):
        """初始化路由器"""
        self.routes: Dict[str, Type[BasePage]] = {}
        self.current_page: Optional[BasePage] = None
        self.history: List[str] = []
        self.max_history = 10

    def register(self, route_name: str, page_class: Type[BasePage]) -> None:
        """注册路由

        Args:
            route_name: 路由名称
            page_class: 页面类
        """
        if not issubclass(page_class, BasePage):
            raise TypeError(f"页面类必须继承自BasePage，但收到了{page_class}")

        self.routes[route_name] = page_class
        logger.debug(f"注册路由: {route_name} -> {page_class.__name__}")

    def navigate(self, route_name: str, **kwargs) -> Optional[BasePage]:
        """导航到指定路由

        Args:
            route_name: 路由名称
            **kwargs: 传递给页面的参数

        Returns:
            Optional[BasePage]: 页面实例，如果路由不存在则返回None
        """
        if route_name not in self.routes:
            logger.error(f"路由不存在: {route_name}")
            return None

        # 创建新页面
        page_class = self.routes[route_name]
        new_page = page_class(**kwargs)

        # 更新当前页面和历史
        self.current_page = new_page
        self.history.append(route_name)

        # 限制历史记录长度
        if len(self.history) > self.max_history:
            self.history.pop(0)

        logger.info(f"导航到: {route_name}")
        return new_page

    def back(self) -> Optional[BasePage]:
        """返回上一页

        Returns:
            Optional[BasePage]: 上一页实例，如果没有历史记录则返回None
        """
        if len(self.history) <= 1:
            logger.warning("没有更多历史记录")
            return None

        # 移除当前页面
        self.history.pop()

        # 导航到上一页
        previous_route = self.history[-1]
        return self.navigate(previous_route)

    def get_available_routes(self) -> List[str]:
        """获取所有可用路由

        Returns:
            List[str]: 路由名称列表
        """
        return list(self.routes.keys())

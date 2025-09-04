"""页面路由管理器"""

import logging

from enum import Enum
from typing import Any, Callable, Dict, List, Optional

import streamlit as st

logger = logging.getLogger(__name__)


class PageType(Enum):
    """页面类型枚举"""

    DASHBOARD = "dashboard"
    DATA_MANAGEMENT = "data_management"
    STOCK_POOL_STATS = "stock_pool_stats"
    NEWS_POLICY_TRAINING = "news_policy_training"


class PageConfig:
    """页面配置"""

    def __init__(
        self,
        key: str,
        title: str,
        icon: str,
        render_func: Callable[[], Any],
        dependencies: Optional[List[str]] = None,
        cache_enabled: bool = False,
    ):
        self.key = key
        self.title = title
        self.icon = icon
        self.render_func = render_func
        self.dependencies = dependencies or []
        self.cache_enabled = cache_enabled


class PageRouter:
    """页面路由器"""

    def __init__(self):
        """初始化页面路由器"""
        self._pages: Dict[str, PageConfig] = {}
        self._page_cache: Dict[str, Any] = {}
        self._current_page: Optional[str] = None

    def register_page(
        self,
        key: str,
        title: str,
        icon: str,
        render_func: Callable[[], Any],
        dependencies: Optional[List[str]] = None,
        cache_enabled: bool = False,
    ) -> None:
        """注册页面"""
        self._pages[key] = PageConfig(
            key=key,
            title=title,
            icon=icon,
            render_func=render_func,
            dependencies=dependencies,
            cache_enabled=cache_enabled,
        )

    def navigate_to(self, page_key: str) -> None:
        """导航到指定页面"""
        if page_key in self._pages:
            st.session_state.current_page = page_key
            self._current_page = page_key
            logger.info(f"导航到页面: {page_key}")
        else:
            logger.error(f"尝试导航到不存在的页面: {page_key}")

    def get_current_page(self) -> Optional[str]:
        """获取当前页面"""
        return st.session_state.get("current_page", "dashboard")

    def render_navigation(self) -> None:
        """渲染导航栏"""
        current_page = self.get_current_page()
        with st.sidebar:
            st.markdown("## 📊 导航")
            sorted_pages = sorted(self._pages.items(), key=lambda x: x[1].title)
            for page_key, page_config in sorted_pages:
                if st.button(
                    f"{page_config.icon} {page_config.title}",
                    key=f"nav_{page_key}",
                    use_container_width=True,
                    type="primary" if page_key == current_page else "secondary",
                ):
                    self.navigate_to(page_key)
            st.markdown("---")
            st.caption("💡 点击切换页面")

    def render_current_page(self) -> None:
        """渲染当前页面"""
        current_page = self.get_current_page()
        if current_page in self._pages:
            page_config = self._pages[current_page]
            try:
                content = page_config.render_func()
                if page_config.cache_enabled and content:
                    self._page_cache[current_page] = content
            except Exception as e:
                logger.error(f"渲染页面 {current_page} 时发生错误: {e}")
                st.error(f"页面渲染失败: {e}")
        else:
            st.error(f"未知页面: {current_page}")


# 创建全局路由实例
router = PageRouter()

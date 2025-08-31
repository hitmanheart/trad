"""
统一页面路由系统
提供页面注册、导航和状态管理功能
"""

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, Optional

import streamlit as st


class PageType(Enum):
    """页面类型枚举"""

    DASHBOARD = "dashboard"
    DATA_MANAGEMENT = "data_management"
    STOCK_POOL = "stock_pool"
    DATA_QUALITY = "data_quality"
    NEWS_POLICY = "news_policy"
    SETTINGS = "settings"


@dataclass
class PageConfig:
    """页面配置数据类"""

    name: str
    title: str
    icon: str
    description: str
    render_func: Callable
    position: int = 0  # 排序位置
    visible: bool = True  # 是否可见
    requires_auth: bool = False  # 是否需要认证


class PageRouter:
    """统一页面路由管理器"""

    def __init__(self):
        self._pages: Dict[str, PageConfig] = {}
        self._current_page: str = "dashboard"
        self._session_key = "current_page"

    def register_page(self, page_type: PageType, config: PageConfig) -> None:
        """注册页面配置"""
        if not isinstance(page_type, PageType):
            raise ValueError(f"page_type必须是PageType枚举值，获得: {type(page_type)}")

        self._pages[page_type.value] = config

    def get_page(self, page_type: PageType) -> Optional[PageConfig]:
        """获取页面配置"""
        return self._pages.get(page_type.value)

    def navigate_to(self, page_type: PageType) -> None:
        """导航到指定页面"""
        st.session_state[self._session_key] = page_type.value
        self._current_page = page_type.value
        st.rerun()

    def get_current_page(self) -> str:
        """获取当前页面"""
        if self._session_key in st.session_state:
            return st.session_state[self._session_key]
        return self._current_page

    def get_visible_pages(self) -> Dict[str, PageConfig]:
        """获取所有可见页面"""
        return {key: config for key, config in self._pages.items() if config.visible}

    def render_navigation(self, sidebar: bool = True) -> None:
        """渲染导航菜单"""
        current_page = self.get_current_page()
        visible_pages = self.get_visible_pages()

        # 按position排序
        sorted_pages = sorted(visible_pages.items(), key=lambda x: x[1].position)

        if sidebar:
            with st.sidebar:
                st.markdown("### 📊 导航菜单")

                for page_key, config in sorted_pages:
                    is_active = page_key == current_page

                    # 创建按钮样式
                    button_type = "primary" if is_active else "secondary"

                    if (
                        st.button(
                            f"{config.icon} {config.title}",
                            key=f"nav_{page_key}",
                            use_container_width=True,
                            type=button_type if is_active else "secondary",
                        )
                        and not is_active
                    ):
                        self.navigate_to(PageType(page_key))

                # 添加分隔线
                st.markdown("---")
                st.caption("💡 点击切换页面")
        else:
            # 水平导航
            cols = st.columns(len(sorted_pages))
            for idx, (page_key, config) in enumerate(sorted_pages):
                with cols[idx]:
                    if (
                        st.button(
                            f"{config.icon} {config.title}",
                            key=f"top_nav_{page_key}",
                            use_container_width=True,
                            type="primary" if page_key == current_page else "secondary",
                        )
                        and page_key != current_page
                    ):
                        self.navigate_to(PageType(page_key))


# 创建全局路由实例
router = PageRouter()

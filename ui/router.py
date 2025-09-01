"""
统一页面路由系统
提供页面注册、导航、状态管理和页面缓存功能
"""

import logging
import time

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

import streamlit as st

from ui.base_page import error_handler

logger = logging.getLogger(__name__)


class PageType(Enum):
    """页面类型枚举"""

    DASHBOARD = "dashboard"
    DATA_MANAGEMENT = "data_management"
    STOCK_POOL = "stock_pool"
    DATA_QUALITY = "data_quality"
    NEWS_POLICY = "news_policy"
    ALERT_CENTER = "alert_center"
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
    cache_enabled: bool = True  # 是否启用页面缓存
    cache_ttl: int = 300  # 缓存过期时间（秒）
    preload: bool = False  # 是否预加载
    dependencies: List[str] = field(default_factory=list)  # 依赖的服务列表


class PageRouter:
    """统一页面路由管理器"""

    def __init__(self):
        self._pages: Dict[str, PageConfig] = {}
        self._current_page: str = "dashboard"
        self._session_key = "current_page"

        # 页面缓存相关
        self._cache: Dict[str, Dict] = {}
        self._cache_session_key = "router_page_cache"
        self._preloading: Dict[str, bool] = {}
        self._preload_threads: Dict[str, Any] = {}

        # 初始化缓存
        if self._cache_session_key not in st.session_state:
            st.session_state[self._cache_session_key] = {}
        self._cache = st.session_state[self._cache_session_key]

    @error_handler
    def register_page(self, page_type: PageType, config: PageConfig) -> None:
        """注册页面配置"""
        if not isinstance(page_type, PageType):
            raise ValueError(f"page_type必须是PageType枚举值，获得: {type(page_type)}")

        page_key = page_type.value
        self._pages[page_key] = config

        # 如果配置了预加载，并且页面不是当前页面，则启动预加载
        if config.preload:
            try:
                self.preload_page(page_type)
            except Exception as e:
                logger.error(f"预加载页面 {page_key} 失败: {e}")

    @error_handler
    def get_page(self, page_type: PageType) -> Optional[PageConfig]:
        """获取页面配置"""
        return self._pages.get(page_type.value)

    @error_handler
    def navigate_to(self, page_type: PageType) -> None:
        """导航到指定页面

        优化版本：优先使用缓存的页面内容，避免不必要的全页面刷新
        """
        page_key = page_type.value

        # 检查页面是否存在
        if page_key not in self._pages:
            logger.warning(f"页面 {page_key} 不存在")
            return

        # 如果是当前页面，无需导航
        current_page = self.get_current_page()
        if page_key == current_page:
            return

        # 更新当前页面状态
        st.session_state[self._session_key] = page_key
        self._current_page = page_key

        # 清除该页面的缓存，强制重新渲染（可以根据需要调整为使用缓存）
        self.clear_page_cache(page_key)

        # 触发重新渲染
        st.rerun()

    @error_handler
    def _is_cache_valid(self, page_key: str) -> bool:
        """检查页面缓存是否有效"""
        if page_key not in self._cache:
            return False

        cache_data = self._cache[page_key]
        if "timestamp" not in cache_data:
            return False

        # 检查缓存是否过期
        page_config = self._pages.get(page_key)
        if page_config and page_config.cache_enabled:
            elapsed = time.time() - cache_data["timestamp"]
            return elapsed < page_config.cache_ttl

        return False

    @error_handler
    def get_page_cache(self, page_key: str) -> Optional[Dict]:
        """获取页面缓存"""
        if self._is_cache_valid(page_key):
            return self._cache[page_key].get("content")
        return None

    @error_handler
    def set_page_cache(self, page_key: str, content: Any) -> None:
        """设置页面缓存"""
        page_config = self._pages.get(page_key)
        if page_config and page_config.cache_enabled:
            self._cache[page_key] = {"timestamp": time.time(), "content": content}
            # 保存到session state以持久化
            st.session_state[self._cache_session_key] = self._cache

    @error_handler
    def clear_page_cache(self, page_key: Optional[str] = None) -> None:
        """清除页面缓存"""
        if page_key:
            if page_key in self._cache:
                del self._cache[page_key]
        else:
            self._cache.clear()

        # 保存到session state
        st.session_state[self._cache_session_key] = self._cache

    @error_handler
    def preload_page(self, page_type: PageType) -> None:
        """预加载页面内容"""
        import threading

        page_key = page_type.value
        if page_key not in self._pages:
            return

        page_config = self._pages[page_key]
        if not page_config.preload or page_key in self._preloading:
            return

        self._preloading[page_key] = True

        def _preload_task():
            try:
                # 这里可以根据实际情况实现预加载逻辑
                # 例如初始化页面实例、加载必要数据等
                logger.info(f"开始预加载页面: {page_key}")

                # 等待预加载完成（模拟）
                time.sleep(1)  # 实际项目中应该替换为实际的预加载逻辑

                logger.info(f"页面预加载完成: {page_key}")
            except Exception as e:
                logger.error(f"页面预加载失败: {page_key}, 错误: {e}")
            finally:
                self._preloading[page_key] = False
                if page_key in self._preload_threads:
                    del self._preload_threads[page_key]

        # 启动异步预加载线程
        thread = threading.Thread(target=_preload_task)
        thread.daemon = True
        thread.start()
        self._preload_threads[page_key] = thread

    @error_handler
    def get_current_page(self) -> str:
        """获取当前页面"""
        if self._session_key in st.session_state:
            return st.session_state[self._session_key]
        return self._current_page

    @error_handler
    def get_visible_pages(self) -> Dict[str, PageConfig]:
        """获取所有可见页面"""
        return {key: config for key, config in self._pages.items() if config.visible}

    @error_handler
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

    @error_handler
    def _check_page_dependencies(self, page_key: str) -> tuple[bool, list]:
        """检查页面的依赖服务是否可用"""
        from ui.service_container import service_container

        if page_key not in self._pages:
            return False, []

        page_config = self._pages[page_key]
        missing_services = []

        # 检查所有依赖服务是否可用
        for service_name in page_config.dependencies:
            if not service_container.has(service_name) or not service_container.is_initialized(service_name):
                missing_services.append(service_name)

        return len(missing_services) == 0, missing_services

    @error_handler
    def render_current_page(self) -> None:
        """渲染当前页面"""
        current_page = self.get_current_page()
        if current_page in self._pages:
            page_config = self._pages[current_page]

            # 检查页面依赖
            dependencies_ok, missing_services = self._check_page_dependencies(current_page)

            if not dependencies_ok:
                st.warning("⚠️ 正在初始化必要的服务，请稍候...")
                st.info(f"等待服务: {', '.join(missing_services)}")

                # 显示加载动画
                with st.spinner(f"服务初始化中 ({', '.join(missing_services)})..."):
                    # 等待服务初始化完成，最多等待5秒
                    import time

                    start_time = time.time()
                    timeout = 5.0

                    while time.time() - start_time < timeout:
                        dependencies_ok, missing_services = self._check_page_dependencies(current_page)
                        if dependencies_ok:
                            break
                        time.sleep(0.5)

            # 如果依赖仍然缺失，显示错误信息
            dependencies_ok, missing_services = self._check_page_dependencies(current_page)
            if not dependencies_ok:
                st.error(f"无法渲染页面，缺少必要的服务: {', '.join(missing_services)}")
                logger.error(f"渲染页面 {current_page} 失败: 缺少必要的服务 {', '.join(missing_services)}")
                return

            try:
                # 尝试使用缓存的页面内容
                page_cache = self.get_page_cache(current_page)
                if page_cache and page_config.cache_enabled:
                    st.write(page_cache)  # 实际项目中应该根据缓存内容的类型进行适当的渲染
                else:
                    # 渲染页面并缓存结果
                    content = page_config.render_func()
                    if page_config.cache_enabled and content:
                        self.set_page_cache(current_page, content)
            except Exception as e:
                logger.error(f"渲染页面 {current_page} 时发生错误: {e}")
                st.error(f"页面渲染失败: {e}")
        else:
            st.error(f"未知页面: {current_page}")


# 创建全局路由实例
router = PageRouter()

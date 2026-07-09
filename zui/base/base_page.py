"""页面基类模块

提供所有页面的基础类和通用功能，包括：
- 基础页面类
- 页面生命周期管理
- 导航和路由支持
- 页面状态管理
"""

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Protocol, cast

import streamlit as st

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.logging import get_logger
from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
from zui.utils.ui_style import apply_global_ui_style

if TYPE_CHECKING:
    from zinfra.web_performance import get_web_performance_manager
else:
    try:
        from zinfra.web_performance import get_web_performance_manager
    except ImportError:
        def get_web_performance_manager() -> object:
            raise RuntimeError("zinfra.web_performance 不可用，无法启用刷新管理")

from zui.utils.router import get_router


class _RefreshManagerLike(Protocol):
    def should_refresh(self, component_id: str, trigger: object) -> bool: ...
    def refresh_component(self, component_id: str, force: bool = False) -> bool: ...


class _WebPerformanceManagerLike(Protocol):
    def get_refresh_manager(self) -> _RefreshManagerLike: ...


def _get_web_performance_manager_safe() -> _WebPerformanceManagerLike:
    manager = get_web_performance_manager()
    return cast(_WebPerformanceManagerLike, manager)


class BasePage(UnifiedBaseManager, ABC):
    """页面基类

    提供所有页面的基础功能：
    - 页面初始化和配置
    - 状态管理
    - 导航支持
    - 刷新机制
    - 错误处理
    """

    def __init__(
        self,
        page_name: str | None = None,
        title: str | None = None,
        config_manager: object | None = None,
    ) -> None:
        """初始化页面

        Args:
            page_name: 页面名称
            title: 页面标题
            config_manager: 配置管理器

        """
        resolved_page_name = page_name or self.__class__.__name__
        super().__init__(resolved_page_name, config=None)
        self.page_name = resolved_page_name
        self.title = title or resolved_page_name
        self._config_manager = config_manager
        self.web_performance_manager: _WebPerformanceManagerLike | None = None
        self.refresh_manager: _RefreshManagerLike | None = None

        # 安全初始化web_performance_manager和refresh_manager
        try:
            self.web_performance_manager = _get_web_performance_manager_safe()
            self.refresh_manager = self.web_performance_manager.get_refresh_manager()
        except (RuntimeError, AttributeError) as e:
            # 如果web_performance_manager未初始化，使用None（页面可选使用）
            get_logger(__name__).warning(
                "Web性能管理器初始化失败，将不使用刷新管理: %s",
                e,
            )
            self.web_performance_manager = None
            self.refresh_manager = None

        self.router = get_router()
        self._last_render_time: datetime | None = None
        self._render_count = 0

        # 初始化页面状态
        self._init_page_state()

    def _init_page_state(self):
        """初始化页面状态"""
        if f"{self.page_name}_page_state" not in st.session_state:
            st.session_state[f"{self.page_name}_page_state"] = {
                "initialized": True,
                "last_visit": datetime.now(),
                "visit_count": 0,
                "cache_valid": True,
                "navigation_history": [],
            }

    @abstractmethod
    def render_content(self) -> None:
        """渲染页面内容

        子类必须实现此方法来定义具体的页面内容
        """

    def render(self) -> None:
        """渲染完整页面

        包括页面标题、导航和内容
        """
        # Global UI style (readability only; no business semantics).
        apply_global_ui_style()

        # 设置页面标题
        if self.title:
            st.title(self.title)

        # 渲染页面内容
        self.render_content()

        # 更新页面状态
        self._update_page_state()

    def _update_page_state(self):
        """更新页面状态"""
        self._last_render_time = datetime.now()
        self._render_count += 1

        if f"{self.page_name}_page_state" in st.session_state:
            st.session_state[f"{self.page_name}_page_state"].update(
                {
                    "last_visit": self._last_render_time,
                    "visit_count": self._render_count,
                }
            )

    def should_refresh(self) -> bool:
        """检查页面是否需要刷新

        Returns:
            bool: 是否需要刷新

        """
        if self.refresh_manager is None:
            return False
        return self.refresh_manager.should_refresh(self.page_name, trigger=RefreshTrigger.MANUAL)

    def force_refresh(self) -> None:
        """强制刷新页面"""
        if self.refresh_manager is not None:
            self.refresh_manager.refresh_component(self.page_name, force=True)
        self.invalidate_cache()

    def invalidate_cache(self) -> None:
        """使页面缓存失效"""
        if f"{self.page_name}_page_state" in st.session_state:
            st.session_state[f"{self.page_name}_page_state"]["cache_valid"] = False

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: Sequence[Mapping[str, object]],
        num_columns: int = 2,
    ) -> None:
        """以网格布局渲染指标（数据驱动）"""
        if title:
            st.markdown(f"#### {title}")

        cols = st.columns(num_columns)

        for idx, metric_data in enumerate(metrics_data):
            if not isinstance(metric_data, Mapping):
                st.error("指标数据格式错误：期望 Mapping。")
                continue
            col = cols[idx % num_columns]
            with col:
                label = metric_data.get("label", "")
                value = metric_data.get("value", "")
                delta = metric_data.get("delta")
                help_text = metric_data.get("help")

                format_str = metric_data.get("format")
                if isinstance(format_str, str) and isinstance(value, (int, float)):
                    try:
                        formatted_value = format_str.format(value)
                    except (ValueError, TypeError):
                        formatted_value = str(value)
                else:
                    formatted_value = str(value)

                st.metric(
                    label=str(label),
                    value=formatted_value,
                    delta=delta if isinstance(delta, (str, int, float)) else None,
                    help=str(help_text) if help_text else None,
                )

    def get_page_state(self) -> dict[str, object]:
        """获取页面状态

        Returns:
            dict[str, object]: 页面状态信息

        """
        return st.session_state.get(f"{self.page_name}_page_state", {})

    def update_page_state(self, updates: dict[str, object]) -> None:
        """更新页面状态

        Args:
            updates: 要更新的状态字典

        """
        if f"{self.page_name}_page_state" in st.session_state:
            st.session_state[f"{self.page_name}_page_state"].update(updates)

    def navigate_to(self, route: str, params: dict[str, object] | None = None) -> None:
        """导航到指定路由

        Args:
            route: 目标路由
            params: 导航参数

        """
        if params:
            self.router.navigate_to(route, **params)
        else:
            self.router.navigate_to(route)

        # 更新导航历史
        page_state = self.get_page_state()
        navigation_history = page_state.get("navigation_history")
        if not isinstance(navigation_history, list):
            navigation_history = []
            page_state["navigation_history"] = navigation_history

        navigation_history.append(
            {
                "from": self.page_name,
                "to": route,
                "timestamp": datetime.now(),
                "params": params,
            }
        )

        self.update_page_state(page_state)

    def go_back(self) -> None:
        """返回上一页"""
        self.router.go_back()

    def safe_render(self) -> bool:
        """安全渲染页面，包含错误处理

        Returns:
            bool: 渲染是否成功

        """
        try:
            self.render()
            return True
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("页面 %s 渲染失败: %s", self.page_name, e)
            st.error(f"页面渲染失败: {e!s}")

            # 显示错误详情（开发模式）
            if st.checkbox("显示错误详情", key=f"error_details_{self.page_name}"):
                st.exception(e)

            return False

    def show_loading(self, message: str = "加载中...") -> object:
        """显示加载状态"""
        return st.spinner(message)

    def show_success(self, message: str) -> None:
        """显示成功消息"""
        st.success(message)

    def show_error(self, message: str) -> None:
        """显示错误消息"""
        st.error(message)

    def show_warning(self, message: str) -> None:
        """显示警告消息"""
        st.warning(message)

    def show_info(self, message: str) -> None:
        """显示信息消息"""
        st.info(message)

    def create_sidebar(self) -> None:
        """创建侧边栏

        子类可以重写此方法来自定义侧边栏内容
        """
        with st.sidebar:
            st.header("页面导航")

            # 显示当前页面信息
            st.info(f"当前页面: {self.title}")

            # 显示页面状态
            page_state = self.get_page_state()
            if page_state:
                st.write("页面状态:")
                st.json(page_state)

    def create_header(self) -> None:
        """创建页面头部

        子类可以重写此方法来自定义头部内容
        """
        # 默认显示页面标题
        if self.title:
            st.header(self.title)

    def create_footer(self) -> None:
        """创建页面底部

        子类可以重写此方法来自定义底部内容
        """
        # 默认显示页面信息
        st.divider()
        col1, col2, col3 = st.columns(3)

        with col1:
            st.caption(f"页面: {self.page_name}")

        with col2:
            if self._last_render_time:
                st.caption(f"最后更新: {self._last_render_time.strftime('%H:%M:%S')}")

        with col3:
            st.caption(f"访问次数: {self._render_count}")


class PageManager:
    """页面管理器，管理所有页面的注册和导航"""

    def __init__(self) -> None:
        self.pages: dict[str, BasePage] = {}
        self.current_page: str | None = None

    def register_page(self, page: BasePage) -> None:
        """注册页面

        Args:
            page: 页面实例

        """
        self.pages[page.page_name] = page

    def get_page(self, page_name: str) -> BasePage | None:
        """获取页面实例

        Args:
            page_name: 页面名称

        Returns:
            BasePage: 页面实例，如果不存在则返回None

        """
        return self.pages.get(page_name)

    def list_pages(self) -> list[str]:
        """获取所有页面名称

        Returns:
            List[str]: 页面名称列表

        """
        return list(self.pages.keys())

    def render_page(self, page_name: str) -> bool:
        """渲染指定页面

        Args:
            page_name: 页面名称

        Returns:
            bool: 渲染是否成功

        """
        page = self.get_page(page_name)
        if page:
            self.current_page = page_name
            return page.safe_render()
        st.error(f"页面不存在: {page_name}")
        return False


# 全局页面管理器实例
_page_manager = None


def get_page_manager() -> PageManager:
    """获取全局页面管理器实例

    Returns:
        PageManager: 页面管理器实例

    """
    global _page_manager
    if _page_manager is None:
        _page_manager = PageManager()
    return _page_manager

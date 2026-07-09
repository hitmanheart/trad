"""Page Factory Module - Unified Management of All Pages"""

import importlib
import traceback
from collections.abc import Callable
from typing import cast

import streamlit as st

from share.contracts.ui_components import ExtendedPageFactory, RenderContext, SubPageComponent
from zinfra.base.factory_base import SingletonFactory
from zinfra.logging import get_logger
from zinfra.utils.error_handler import error_handler

logger = get_logger(__name__)

PAGE_FACTORY_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    ImportError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

PageRender = Callable[[], object]


class PageFactory(SingletonFactory[PageRender], ExtendedPageFactory):
    """Page Factory - Register and manage sub-components

    Inherits SingletonFactory to provide standard singleton pattern with thread-safe implementation.
    """

    def __init__(self) -> None:
        """Initialize factory"""
        super().__init__(name="page_factory")
        self._pages: dict[str, PageRender] = {}
        self._current_page: str | None = None
        self._sub_components: dict[str, list[SubPageComponent]] = {}
        self._lazy_loaded: set[str] = set()
        self._initialize_pages()

    def _create_instance(self, **kwargs) -> PageRender:
        """Create page render function instance

        Args:
            **kwargs: Creation arguments, must include 'page_key'

        Returns:
            Page render function

        Raises:
            ValueError: If page doesn't exist

        """
        page_key = kwargs.get("page_key")
        if not page_key or page_key not in self._pages:
            raise ValueError(f"Page not found: {page_key}")
        return self._pages[page_key]

    def _initialize_pages(self) -> None:
        """Initialize pages with lazy loading"""
        # Use lazy loading to avoid importing all pages at startup
        # Pages are only imported when actually accessed
        # All pages now use lightweight render functions from page_renders module

        # 功能页面 - 使用轻量级render函数（延迟实例化+缓存）
        self._register_lazy_page(
            "data_management", "zui.pages.page_renders", "render_data_management"
        )
        self._register_lazy_page(
            "stock_pool_stats", "zui.pages.page_renders", "render_stock_pool_stats"
        )
        self._register_lazy_page(
            "stock_selection_info", "zui.pages.page_renders", "render_stock_selection_info"
        )
        self._register_lazy_page(
            "backtest_training", "zui.pages.page_renders", "render_backtest_training"
        )
        self._register_lazy_page(
            "rl_training_workspace", "zui.pages.page_renders", "render_rl_training_page"
        )
        self._register_lazy_page(
            "rl_research", "zui.pages.page_renders", "render_rl_research_page"
        )
        self._register_lazy_page(
            "system_overview", "zui.pages.page_renders", "render_system_overview"
        )
        self._register_lazy_page(
            "background_service", "zui.pages.page_renders", "render_background_service"
        )
        self._register_lazy_page("alert_center", "zui.pages.page_renders", "render_alert_center")
        self._register_lazy_page(
            "evolution_monitoring", "zui.pages.page_renders", "render_evolution_monitoring"
        )
        self._register_lazy_page(
            "system_introspection", "zui.pages.page_renders", "render_system_introspection_page"
        )
        self._register_lazy_page(
            "tools_catalog", "zui.pages.page_renders", "render_tools_catalog_page"
        )
        self._register_lazy_page(
            "optional_capabilities", "zui.pages.page_renders", "render_optional_capabilities_page"
        )
        self._register_lazy_page(
            "production_replay", "zui.pages.page_renders", "render_production_replay_page"
        )
        self._register_lazy_page(
            "stock_selection_quality", "zui.pages.page_renders", "render_stock_selection_quality_page"
        )
        self._register_lazy_page(
            "profit_path_diagnostics", "zui.pages.page_renders", "render_profit_path_diagnostics_page"
        )
        # 新增: 交易计划页面
        self._register_lazy_page("trading_plan", "zui.pages.page_renders", "render_trading_plan")
        # 新增: 交易关键开关面板（只读展示，避免靠人记开关）
        self._register_lazy_page("trade_switches", "zui.pages.page_renders", "render_trade_switches")
        # 新增: 人工审核中心（聚合页 + 详情页通过内部跳转访问）
        self._register_lazy_page(
            "manual_review", "zui.pages.page_renders", "render_manual_review"
        )
        self._register_lazy_page(
            "trade_gate_review", "zui.pages.page_renders", "render_trade_gate_review"
        )
        self._register_lazy_page(
            "market_env_review", "zui.pages.page_renders", "render_market_env_review"
        )
        self._register_lazy_page(
            "promotion_review", "zui.pages.page_renders", "render_promotion_review"
        )
        self._register_lazy_page(
            "cloud_review_settings", "zui.pages.page_renders", "render_cloud_review_settings"
        )
        logger.info("All pages registered with lazy loading")

    def _register_lazy_page(self, page_key: str, module_path: str, func_name: str) -> None:
        """Register a page with lazy loading

        Args:
            page_key: Page identifier key
            module_path: Python module path (e.g., 'zui.pages.page_renders')
            func_name: Function name to import (e.g., 'render_system_overview')
        """

        def lazy_loader() -> PageRender:
            """Lazy loader that imports the module only when called"""
            try:
                logger.debug("Lazy loading page: %s from %s.%s", page_key, module_path, func_name)
                mod = importlib.import_module(module_path)
                func = getattr(mod, func_name)
                logger.info("Successfully loaded page: %s", page_key)
                return func
            except (ImportError, AttributeError) as e:
                logger.error("Failed to load page %s: %s", page_key, e)

                # Return error page
                @error_handler()
                def error_page(_exc: Exception = e):
                    st.error(f"Failed to load page: {page_key}")
                    # Expose error details to speed up diagnosis; no fake UI.
                    st.caption(f"原因：{type(_exc).__name__}: {_exc}")

                return error_page

        # Store the lazy loader, not the actual function
        self._pages[page_key] = lazy_loader
        logger.debug("Registered lazy page: %s", page_key)

    def _register_optional_page(
        self, key: str, module_path: str, func_name: str, title: str, icon: str
    ) -> None:
        """Gracefully register optional pages
        - Only register if function exists
        - Avoid crashes during import errors
        """
        try:
            mod = importlib.import_module(module_path)
            render_func = getattr(mod, func_name)
            self.register_page(key, render_func)
            logger.info("Registered page: %s <- %s.%s", key, module_path, func_name)
        except (ImportError, AttributeError) as e:
            logger.warning(
                "Page %s not available (%s.%s): %s, using placeholder",
                key,
                module_path,
                func_name,
                e,
            )

            @error_handler()
            def _placeholder(_exc: Exception = e) -> None:
                st.title(f"{icon} {title}")
                # Hard constraint: no demo/placeholder fake capability.
                st.error("页面不可用：该功能未接入真实后端或依赖缺失（fail-fast）。")
                st.caption(f"原因：{type(_exc).__name__}: {_exc}")

            self.register_page(key, _placeholder)

    def register_page(self, page_key: str, render_func: PageRender) -> None:
        """Register page"""
        self._pages[page_key] = render_func
        logger.info("Registered page: %s", page_key)

    def register_sub_component(self, parent_page: str, component: SubPageComponent) -> bool:
        """Register sub-component to specific page

        Args:
            parent_page: Parent page name
            component: Sub-component instance

        Returns:
            bool: Registration success

        """
        try:
            if parent_page not in self._sub_components:
                self._sub_components[parent_page] = []

            # Check if component is already registered
            existing_names = [comp.metadata.name for comp in self._sub_components[parent_page]]
            if component.metadata.name in existing_names:
                logger.warning(
                    "Component %s already exists in page %s",
                    component.metadata.name,
                    parent_page,
                )
                return False

            # Activate component
            if component.activate():
                self._sub_components[parent_page].append(component)
                logger.info(
                    "Successfully registered sub-component %s to page %s",
                    component.metadata.name,
                    parent_page,
                )
                return True
            logger.error("Component %s activation failed", component.metadata.name)
            return False
        except PAGE_FACTORY_RECOVERABLE_EXCEPTIONS as e:
            logger.error("Failed to register sub-component: %s", e)
            return False

    def get_sub_components(self, page_name: str) -> list[SubPageComponent]:
        """Get sub-components for specific page

        Args:
            page_name: Page name

        Returns:
            List[SubPageComponent]: List of sub-components

        """
        return self._sub_components.get(page_name, [])

    def render_with_sub_components(self, page_name: str, context: RenderContext) -> None:
        """Render page with its sub-components

        Args:
            page_name: Page name
            context: Render context

        """
        # Get page sub-components
        components = self.get_sub_components(page_name)

        if not components:
            # If no sub-components, use default rendering
            if page_name in self._pages:
                self._pages[page_name]()
            return

        # Render active sub-components
        for component in components:
            if component.status.value == "active":
                try:
                    component.render(context)
                except PAGE_FACTORY_RECOVERABLE_EXCEPTIONS as e:
                    logger.error(
                        "Failed to render sub-component %s: %s",
                        component.metadata.name,
                        e,
                    )
                    st.error(f"Component {component.metadata.display_name} render failed")

    def get_page(self, page_key: str) -> PageRender | None:
        """Get page render function

        Args:
            page_key: Page key

        Returns:
            Page render function or None

        """
        return self.get_instance(page_key) if page_key in self._pages else None

    def create_page(self, page_key: str, **kwargs) -> PageRender:
        """Create page instance

        Args:
            page_key: Page key
            **kwargs: Creation arguments

        Returns:
            Page render function

        """
        kwargs["page_key"] = page_key
        return self.create(**kwargs)

    def get_available_pages(self) -> dict[str, dict[str, str]]:
        """Get available pages"""
        return {
            # 今日交易
            "trading_plan": {"title": "交易计划", "icon": "📋", "category": "今日交易"},
            "profit_path_diagnostics": {"title": "赚钱诊断", "icon": "💰", "category": "今日交易"},
            "trade_switches": {"title": "交易固定策略", "icon": "🎛️", "category": "今日交易"},
            # 选股与模型
            "stock_selection_info": {"title": "选股总览", "icon": "🧾", "category": "选股与模型"},
            "stock_selection_quality": {"title": "ICIR选股质量", "icon": "🧪", "category": "选股与模型"},
            "rl_training_workspace": {"title": "RL训练总览", "icon": "🧠", "category": "选股与模型"},
            "rl_research": {"title": "RL研究专项", "icon": "🧪", "category": "选股与模型"},
            "evolution_monitoring": {"title": "策略监控", "icon": "📡", "category": "选股与模型"},
            "backtest_training": {"title": "回测训练", "icon": "🔬", "category": "选股与模型"},
            # 人工介入
            "manual_review": {"title": "人工审核中心", "icon": "✅", "category": "人工介入"},
            "cloud_review_settings": {"title": "云端归因", "icon": "☁️", "category": "人工介入"},
            # 数据与事实
            "data_management": {"title": "数据管理", "icon": "📊", "category": "数据"},
            "stock_pool_stats": {"title": "基础股票池", "icon": "📈", "category": "数据"},
            "alert_center": {"title": "告警中心", "icon": "🔔", "category": "数据"},
            "production_replay": {"title": "生产对齐回放", "icon": "🎬", "category": "诊断"},
            # 系统工具
            "system_overview": {"title": "系统概览", "icon": "🖥️", "category": "系统工具"},
            "tools_catalog": {"title": "系统工具", "icon": "🧰", "category": "系统工具"},
            "optional_capabilities": {"title": "外挂能力看板", "icon": "🧩", "category": "系统工具"},
            "background_service": {"title": "后台服务", "icon": "⚙️", "category": "系统工具"},
        }

    def render_navigation(self) -> None:
        """Render navigation"""
        available_pages = self.get_available_pages()
        category_page_order = {
            "今日交易": ["trading_plan", "profit_path_diagnostics", "trade_switches"],
            "选股与模型": [
                "stock_selection_info",
                "stock_selection_quality",
                "rl_training_workspace",
                "evolution_monitoring",
                "backtest_training",
            ],
            "人工介入": ["manual_review", "cloud_review_settings"],
            "数据": ["data_management", "stock_pool_stats", "alert_center"],
            "系统工具": [
                "system_overview",
                "tools_catalog",
                "optional_capabilities",
                "background_service",
            ],
            "诊断": [
                "profit_path_diagnostics",
                "production_replay",
            ],
        }
        with st.sidebar:
            st.markdown("## 导航")
            current = self.get_current_page()
            categories_order = ["今日交易", "选股与模型", "人工介入", "数据", "系统工具", "诊断"]
            for category in categories_order:
                st.markdown(f"### {category}")
                ordered_keys = [
                    key
                    for key in category_page_order.get(category, [])
                    if key in available_pages and available_pages[key].get("category") == category
                ]
                fallback_keys = [
                    key
                    for key, page_info in available_pages.items()
                    if page_info.get("category") == category and key not in ordered_keys
                ]
                for page_key in ordered_keys + fallback_keys:
                    page_info = available_pages.get(page_key) or {}
                    if page_info.get("category") != category:
                        continue
                    if st.button(
                        f"{page_info['icon']} {page_info['title']}",
                        key=f"nav_{page_key}",
                        use_container_width=True,
                        type="primary" if page_key == current else "secondary",
                    ):
                        self.set_current_page(page_key)
                        st.rerun()
            st.markdown("---")
            st.caption("点击切换页面")

    def set_current_page(self, page_key: str) -> None:
        """Set current page"""
        if page_key in self._pages:
            st.session_state.current_page = page_key
            self._current_page = page_key
            logger.info("Switched to page: %s", page_key)
        else:
            logger.error("Attempted to switch to non-existent page: %s", page_key)

    def get_current_page(self) -> str:
        """Get current page"""
        default_page = "trading_plan"
        requested = st.session_state.get("current_page", default_page)
        if requested in self._pages:
            return requested

        # 兼容旧 session_state（例如历史保存了已删除的页面 key）
        st.session_state.current_page = default_page
        return default_page

    def _render_page_switch_placeholder(self, page_key: str):
        """Render the page slot shell so stale page content is replaced during switches."""
        page_info = self.get_available_pages().get(page_key) or {}
        title = str(page_info.get("title") or page_key)
        placeholder = st.empty()
        with placeholder.container():
            st.info(f"正在打开{title}...")
        return placeholder

    def render_current_page(self) -> None:
        """Render current page with lazy loading support"""
        page_slot = None
        try:
            current_page = self.get_current_page()

            if current_page not in self._pages:
                # get_current_page 已做兜底，这里只做防御
                default_page = "data_management"
                st.warning(f"Page '{current_page}' not found, fallback to '{default_page}'")
                logger.warning(
                    "Page '%s' not registered, fallback to '%s'",
                    current_page,
                    default_page,
                )
                self.set_current_page(default_page)
                current_page = default_page

            page_slot = self._render_page_switch_placeholder(current_page)
            page_entry = self._pages[current_page]

            # Lazy load page on first access
            if current_page not in self._lazy_loaded:
                logger.debug("Lazy loading page: %s", current_page)
                loaded = page_entry()  # Call lazy loader to get actual render function
                if not callable(loaded):
                    raise TypeError(f"Page loader returned non-callable page: {current_page}")
                render_func = cast(PageRender, loaded)
                self._pages[current_page] = render_func
                self._lazy_loaded.add(current_page)
            else:
                render_func = self._pages[current_page]

            # Render the whole page inside one replaceable slot. This prevents stale
            # elements from the previous page lingering below a slow or shorter page.
            page_slot.empty()
            with page_slot.container():
                render_func()

        except PAGE_FACTORY_RECOVERABLE_EXCEPTIONS as e:
            if page_slot is not None:
                page_slot.empty()
            logger.error("Error rendering page: %s", e, exc_info=True)
            st.error(f"❌ 页面渲染失败: {e}")
            with st.expander("查看详细错误信息"):
                st.code(traceback.format_exc())


# Global page factory instance - using singleton pattern
def get_page_factory() -> PageFactory:
    """Get global page factory instance

    Returns:
        PageFactory instance

    """
    return PageFactory()


# Create global page factory instance for backward compatibility
page_factory = get_page_factory()

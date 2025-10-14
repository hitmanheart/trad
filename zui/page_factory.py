"""Page Factory Module - Unified Management of All Pages"""

import importlib
import logging
from collections.abc import Callable
from typing import Any

import streamlit as st

from contracts.ui_components import ExtendedPageFactory, RenderContext, SubPageComponent
from zinfra.base.factory_base import SingletonFactory
from zinfra.utils.error_handler import error_handler

logger = logging.getLogger(__name__)


class PageFactory(SingletonFactory[Callable[[], Any]], ExtendedPageFactory):
    """Page Factory - Register and manage sub-components

    Inherits SingletonFactory to provide standard singleton pattern with thread-safe implementation.
    """

    def __init__(self):
        """Initialize factory"""
        super().__init__()
        self._pages: dict[str, Callable[[], Any]] = {}
        self._current_page: str | None = None
        self._sub_components: dict[str, list[SubPageComponent]] = {}
        self._initialize_pages()

    def _create_instance(self, **kwargs) -> Callable[[], Any]:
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
        """Initialize pages"""
        # Dynamically import page render functions
        from zui.pages import (
            render_alert_center,
            render_background_service as render_background_service_page,
            render_backtest_training,
            render_dashboard,
            render_data_management,
            render_evolution_monitoring,
            render_news_policy_training,
            render_opponent_analyzer_dashboard,
            render_stock_pool_stats,
            render_system_overview,
        )

        # Register pages
        self.register_page("dashboard", render_dashboard)
        self.register_page("data_management", render_data_management)
        self.register_page("stock_pool_stats", render_stock_pool_stats)
        self.register_page("news_policy_training", render_news_policy_training)
        self.register_page("backtest_training", render_backtest_training)
        self.register_page("system_overview", render_system_overview)
        self.register_page("background_service", render_background_service_page)
        self.register_page("alert_center", render_alert_center)
        self.register_page("evolution_monitoring", render_evolution_monitoring)
        self.register_page("opponent_analyzer", render_opponent_analyzer_dashboard)
        # System introspection page
        from zui.pages.system_introspection_page import render_system_introspection_page

        self.register_page("system_introspection", render_system_introspection_page)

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
            logger.info(f"Registered page: {key} <- {module_path}.{func_name}")
        except Exception as e:
            logger.warning(
                f"Page {key} not available ({module_path}.{func_name}): {e}, using placeholder",
            )

            @error_handler
            def _placeholder() -> None:
                st.title(f"{icon} {title}")
                st.info("Page under construction, will be online soon!")

            self.register_page(key, _placeholder)

    def register_page(self, page_key: str, render_func: Callable[[], Any]) -> None:
        """Register page"""
        self._pages[page_key] = render_func
        logger.info(f"Registered page: {page_key}")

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
                    f"Component {component.metadata.name} already exists in page {parent_page}",
                )
                return False

            # Activate component
            if component.activate():
                self._sub_components[parent_page].append(component)
                logger.info(
                    f"Successfully registered sub-component "
                    f"{component.metadata.name} to page {parent_page}",
                )
                return True
            logger.error(f"Component {component.metadata.name} activation failed")
            return False
        except Exception as e:
            logger.error(f"Failed to register sub-component: {e}")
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
                except Exception as e:
                    logger.error(f"Failed to render sub-component {component.metadata.name}: {e}")
                    st.error(f"Component {component.metadata.display_name} render failed")

    def get_page(self, page_key: str) -> Callable[[], Any] | None:
        """Get page render function

        Args:
            page_key: Page key

        Returns:
            Page render function or None

        """
        return self.get_instance(page_key) if page_key in self._pages else None

    def create_page(self, page_key: str, **kwargs) -> Callable[[], Any]:
        """Create page instance

        Args:
            page_key: Page key
            **kwargs: Creation arguments

        Returns:
            Page render function

        """
        kwargs["page_key"] = page_key
        return self.create(**kwargs)

    def get_available_pages(self) -> dict[str, Any]:
        """Get available pages"""
        return {
            "dashboard": {"title": "Dashboard", "icon": "🏠"},
            "data_management": {"title": "Data Management", "icon": "📊"},
            "stock_pool_stats": {"title": "Stock Pool Stats", "icon": "📈"},
            "news_policy_training": {"title": "News Policy Training", "icon": "📰"},
            "backtest_training": {"title": "Backtest Training Center", "icon": "🔬"},
            "system_overview": {"title": "System Overview", "icon": "🖥️"},
            "background_service": {"title": "Background Service Management", "icon": "⚙️"},
            "alert_center": {"title": "Alert Center", "icon": "🔔"},
            "evolution_monitoring": {"title": "Evolution Monitoring Dashboard", "icon": "🧬"},
            "opponent_analyzer": {"title": "Opponent Analyzer", "icon": "🎯"},
            "system_introspection": {"title": "System Introspection", "icon": "🔍"},
        }

    def render_navigation(self) -> None:
        """Render navigation"""
        available_pages = self.get_available_pages()
        with st.sidebar:
            st.markdown("## Navigation")
            for page_key, page_info in available_pages.items():
                if st.button(
                    f"{page_info['icon']} {page_info['title']}",
                    key=f"nav_{page_key}",
                    use_container_width=True,
                    type="primary" if page_key == self.get_current_page() else "secondary",
                ):
                    self.set_current_page(page_key)
            st.markdown("---")
            st.caption("Click to switch pages")

    def set_current_page(self, page_key: str) -> None:
        """Set current page"""
        if page_key in self._pages:
            st.session_state.current_page = page_key
            self._current_page = page_key
            logger.info(f"Switched to page: {page_key}")
        else:
            logger.error(f"Attempted to switch to non-existent page: {page_key}")

    def get_current_page(self) -> str:
        """Get current page"""
        return st.session_state.get("current_page", "dashboard")

    @error_handler
    def render_current_page(self) -> None:
        """Render current page"""
        current_page = self.get_current_page()
        if current_page in self._pages:
            render_func = self._pages[current_page]
            try:
                # Ensure page instance uses correct context: clear page instance cache
                try:
                    from zui.page_registry import clear_page_instance_cache

                    clear_page_instance_cache()
                except Exception:
                    pass
                # Render page
                render_func()
            except Exception as e:
                logger.error(f"Error rendering page {current_page}: {e}")
                st.error(f"Error rendering page: {e}")
                st.exception(e)
        else:
            st.error(f"Unknown page: {current_page}")
            st.info("Please select a page from the sidebar navigation")


# Global page factory instance - using singleton pattern
def get_page_factory() -> PageFactory:
    """Get global page factory instance

    Returns:
        PageFactory instance

    """
    return PageFactory()


# Create global page factory instance for backward compatibility
page_factory = get_page_factory()

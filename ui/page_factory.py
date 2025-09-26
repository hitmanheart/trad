"""页面工厂模块 - 统一管理和渲染所有页面"""

import importlib
import logging
from collections.abc import Callable
from typing import Any

import streamlit as st

from contracts.ui_components import ExtendedPageFactory, RenderContext, SubPageComponent
from utils.error_handler import error_handler

logger = logging.getLogger(__name__)


class PageFactory(ExtendedPageFactory):
    """页面工厂类 - 支持子组件注册和管理"""

    def __init__(self):
        """初始化页面工厂"""
        self._pages: dict[str, Callable[[], Any]] = {}
        self._current_page: str | None = None
        self._sub_components: dict[str, list[SubPageComponent]] = {}
        self._initialize_pages()

    def _initialize_pages(self) -> None:
        """初始化所有页面"""
        # 直接从ui.pages包导入所有页面渲染函数
        from ui.pages import (
            render_alert_center_page,
            render_background_service_page,
            render_backtest_training,
            render_dashboard,
            render_data_management_page,
            render_evolution_monitoring,
            render_news_policy_training,
            render_system_overview,
            show_stock_pool_stats,
        )

        # 注册所有页面
        self.register_page("dashboard", render_dashboard)
        self.register_page("data_management", render_data_management_page)
        self.register_page("stock_pool_stats", show_stock_pool_stats)
        self.register_page("news_policy_training", render_news_policy_training)
        self.register_page("backtest_training", render_backtest_training)
        self.register_page("system_overview", render_system_overview)
        self.register_page("background_service", render_background_service_page)
        self.register_page("alert_center", render_alert_center_page)
        self.register_page("evolution_monitoring", render_evolution_monitoring)

    def _register_optional_page(
        self, key: str, module_path: str, func_name: str, title: str, icon: str
    ) -> None:
        """带降级的可选页面注册
        - 若模块/函数存在则注册真实页面
        - 否则注册占位渲染，避免导入时直接崩溃（ImportError）
        """
        try:
            mod = importlib.import_module(module_path)
            render_func = getattr(mod, func_name)
            self.register_page(key, render_func)
            logger.info(f"注册页面: {key} <- {module_path}.{func_name}")
        except Exception as e:
            logger.warning(f"页面 {key} 未就绪（{module_path}.{func_name}）：{e}，使用占位渲染")

            @error_handler
            def _placeholder() -> None:
                st.title(f"{icon} {title}")
                st.info("页面建设中，功能即将上线。")

            self.register_page(key, _placeholder)

    def register_page(self, page_key: str, render_func: Callable[[], Any]) -> None:
        """注册页面"""
        self._pages[page_key] = render_func
        logger.info(f"注册页面: {page_key}")

    def register_sub_component(self, parent_page: str, component: SubPageComponent) -> bool:
        """
        注册子组件到指定页面
        
        Args:
            parent_page: 父页面名称
            component: 子组件实例
            
        Returns:
            bool: 注册是否成功
        """
        try:
            if parent_page not in self._sub_components:
                self._sub_components[parent_page] = []
            
            # 检查组件是否已注册
            existing_names = [comp.metadata.name for comp in self._sub_components[parent_page]]
            if component.metadata.name in existing_names:
                logger.warning(f"组件 {component.metadata.name} 已在页面 {parent_page} 中注册")
                return False
            
            # 激活组件
            if component.activate():
                self._sub_components[parent_page].append(component)
                logger.info(f"成功注册子组件 {component.metadata.name} 到页面 {parent_page}")
                return True
            else:
                logger.error(f"组件 {component.metadata.name} 激活失败")
                return False
        except Exception as e:
            logger.error(f"注册子组件失败: {e}")
            return False

    def get_sub_components(self, page_name: str) -> list[SubPageComponent]:
        """
        获取指定页面的所有子组件
        
        Args:
            page_name: 页面名称
            
        Returns:
            List[SubPageComponent]: 子组件列表
        """
        return self._sub_components.get(page_name, [])

    def render_with_sub_components(self, page_name: str, context: RenderContext) -> None:
        """
        渲染页面及其子组件
        
        Args:
            page_name: 页面名称
            context: 渲染上下文
        """
        # 获取页面的子组件
        components = self.get_sub_components(page_name)
        
        if not components:
            # 如果没有子组件，使用原有渲染方式
            if page_name in self._pages:
                self._pages[page_name]()
            return
        
        # 渲染所有激活的子组件
        for component in components:
            if component.status.value == "active":
                try:
                    component.render(context)
                except Exception as e:
                    logger.error(f"渲染子组件 {component.metadata.name} 失败: {e}")
                    st.error(f"组件 {component.metadata.display_name} 渲染失败")

    def get_page(self, page_key: str):
        """获取页面渲染函数"""
        return self._pages.get(page_key)

    def get_available_pages(self) -> dict[str, Any]:
        """获取可用页面列表"""
        return {
            "dashboard": {"title": "仪表盘", "icon": "📊"},
            "data_management": {"title": "数据管理", "icon": "🗃️"},
            "stock_pool_stats": {"title": "股票池统计", "icon": "📈"},
            "news_policy_training": {"title": "新闻策略训练", "icon": "📰"},
            "backtest_training": {"title": "回测训练中心", "icon": "🎯"},
            "system_overview": {"title": "系统概览", "icon": "⚙️"},
            "background_service": {"title": "后台服务管理", "icon": "🔧"},
            "alert_center": {"title": "告警中心", "icon": "📢"},
            "evolution_monitoring": {"title": "进化监控看板", "icon": "🧬"},
        }

    def render_navigation(self) -> None:
        """渲染导航栏"""
        available_pages = self.get_available_pages()
        with st.sidebar:
            st.markdown("## 🧭 导航")
            for page_key, page_info in available_pages.items():
                if st.button(
                    f"{page_info['icon']} {page_info['title']}",
                    key=f"nav_{page_key}",
                    use_container_width=True,
                    type="primary" if page_key == self.get_current_page() else "secondary",
                ):
                    self.set_current_page(page_key)
            st.markdown("---")
            st.caption("💡 点击切换页面")

    def set_current_page(self, page_key: str) -> None:
        """设置当前页面"""
        if page_key in self._pages:
            st.session_state.current_page = page_key
            self._current_page = page_key
            logger.info(f"切换到页面: {page_key}")
        else:
            logger.error(f"尝试切换到不存在的页面: {page_key}")

    def get_current_page(self) -> str:
        """获取当前页面"""
        return st.session_state.get("current_page", "dashboard")

    @error_handler
    def render_current_page(self) -> None:
        """渲染当前页面"""
        current_page = self.get_current_page()
        if current_page in self._pages:
            render_func = self._pages[current_page]
            try:
                # 渲染页面
                render_func()
            except Exception as e:
                logger.error(f"渲染页面 {current_page} 时发生错误: {e}")
                st.error(f"渲染页面时发生错误: {e}")
                st.exception(e)
        else:
            st.error(f"未知页面: {current_page}")
            st.info("请从左侧导航栏选择页面")


# 创建全局页面工厂实例
page_factory = PageFactory()

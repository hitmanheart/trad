"""
页面工厂和注册器
统一管理所有页面实例的创建和注册
"""

from typing import Any, Dict

import streamlit as st

from core.logging.log_config import get_logger
from ui.base_page import BasePage
from ui.pages.dashboard_page import DashboardPage
from ui.router import PageConfig, PageType, router

logger = get_logger("page_factory")


class PageFactory:
    """页面工厂类，负责创建和管理页面实例"""

    def __init__(self):
        self._page_instances: Dict[str, BasePage] = {}
        self._initialized = False

    def initialize(self, system_services: Dict[str, Any]) -> None:
        """初始化页面工厂和路由系统"""
        if self._initialized:
            return

        # 存储系统服务到session state
        from ui.base_page import PageStateManager

        for service_name, service_instance in system_services.items():
            PageStateManager.set_state(service_name, service_instance)

        # 注册所有页面
        self._register_pages()

        self._initialized = True

    def _register_pages(self) -> None:
        """注册所有可用页面"""

        # 系统概览页面
        router.register_page(
            PageType.DASHBOARD,
            PageConfig(
                name="dashboard",
                title="系统概览",
                icon="📊",
                description="实时监控系统状态、数据更新、回测进度和交易信号",
                render_func=self._create_dashboard_page,
                position=1,
            ),
        )

        # 数据管理页面
        router.register_page(
            PageType.DATA_MANAGEMENT,
            PageConfig(
                name="data_management",
                title="数据管理",
                icon="📈",
                description="管理股票、新闻、政策等各类数据源",
                render_func=self._create_data_management_page,
                position=2,
            ),
        )

        # 股票池统计页面
        router.register_page(
            PageType.STOCK_POOL,
            PageConfig(
                name="stock_pool",
                title="股票池统计",
                icon="🎯",
                description="查看股票池构成、统计信息和数据质量",
                render_func=self._create_stock_pool_page,
                position=3,
            ),
        )

        # 数据质量报告页面
        router.register_page(
            PageType.DATA_QUALITY,
            PageConfig(
                name="data_quality",
                title="数据质量",
                icon="✅",
                description="数据质量检查和报告分析",
                render_func=self._create_data_quality_page,
                position=4,
            ),
        )

        # 新闻政策训练页面
        router.register_page(
            PageType.NEWS_POLICY,
            PageConfig(
                name="news_policy",
                title="新闻政策训练",
                icon="📰",
                description="新闻政策影响分析和模型训练",
                render_func=self._create_news_policy_page,
                position=5,
            ),
        )

    def _create_dashboard_page(self):
        """创建系统概览页面"""
        if "dashboard" not in self._page_instances:
            self._page_instances["dashboard"] = DashboardPage()
        return self._page_instances["dashboard"]

    def _create_data_management_page(self):
        """创建数据管理页面"""
        try:
            import streamlit as st

            from ui.base_page import PageStateManager
            from ui.data_management_page import DataManagementPage

            if "data_management" not in self._page_instances:
                # 从多个来源获取系统服务
                system_status = None
                task_manager = None
                config = None

                # 1. 尝试从PageStateManager获取
                system_status = PageStateManager.get_state("system_status")
                task_manager = PageStateManager.get_state("task_manager")
                config = PageStateManager.get_state("config")

                # 2. 尝试从session state获取（dashboard.py中注册的）
                if not system_status and hasattr(st.session_state, "system_status"):
                    system_status = st.session_state.system_status
                if not task_manager and hasattr(st.session_state, "task_manager"):
                    task_manager = st.session_state.task_manager
                if not config and hasattr(st.session_state, "config"):
                    config = st.session_state.config

                # 3. 尝试直接从QuantSystem获取（最后手段）
                if not all([system_status, task_manager, config]):
                    try:
                        from quant_cli import QuantSystem

                        quant_system = QuantSystem()
                        system_status = quant_system.system_status
                        task_manager = quant_system.task_manager
                        from config.config_manager import ConfigManager

                        config = ConfigManager.get_instance().get_config()
                    except Exception as e:
                        logger.warning(f"从QuantSystem获取服务失败: {e}")

                if all([system_status, task_manager, config]):
                    # 确保服务注册到PageStateManager
                    PageStateManager.set_state("system_status", system_status)
                    PageStateManager.set_state("task_manager", task_manager)
                    PageStateManager.set_state("config", config)

                    self._page_instances["data_management"] = DataManagementPage(system_status, task_manager, config)
                else:
                    # 如果服务仍不可用，记录详细日志
                    missing_services = []
                    if not system_status:
                        missing_services.append("system_status")
                    if not task_manager:
                        missing_services.append("task_manager")
                    if not config:
                        missing_services.append("config")

                    logger.error(f"系统服务缺失: {missing_services}")
                    return self._create_placeholder_page("数据管理", f"系统服务未就绪: {', '.join(missing_services)}")
            return self._page_instances["data_management"]
        except ImportError as e:
            # 如果页面不存在，创建占位页面
            return self._create_placeholder_page("数据管理", f"数据管理功能暂不可用: {e}")
        except Exception as e:
            # 捕获任何其他错误，包括构造参数错误
            logger.error(f"创建数据管理页面失败: {e}")
            return self._create_placeholder_page("数据管理", f"创建数据管理页面失败: {e}")

    def _create_stock_pool_page(self):
        """创建股票池统计页面"""
        try:
            from ui.stock_pool_stats_ui import show_stock_pool_stats

            return show_stock_pool_stats
        except ImportError:
            return self._create_placeholder_page("股票池统计", "股票池统计功能正在开发中...")

    def _create_data_quality_page(self):
        """创建数据质量页面"""
        try:
            from pages.data_quality_dashboard import show_data_quality_dashboard

            return show_data_quality_dashboard
        except ImportError:
            return self._create_placeholder_page("数据质量", "数据质量检查功能正在开发中...")

    def _create_news_policy_page(self):
        """创建新闻政策训练页面"""
        try:
            from ui.news_policy_training_dashboard import NewsPolicyTrainingDashboard

            if "news_policy" not in self._page_instances:
                self._page_instances["news_policy"] = NewsPolicyTrainingDashboard()
            return self._page_instances["news_policy"]
        except ImportError:
            return self._create_placeholder_page("新闻政策训练", "新闻政策训练功能正在开发中...")

    def _create_placeholder_page(self, title: str, message: str):
        """创建占位页面"""

        def placeholder_page():
            st.title(f"{title}")
            st.info(message)

        return placeholder_page

    def render_current_page(self) -> None:
        """渲染当前页面"""
        current_page_key = router.get_current_page()
        page_config = router.get_page(PageType(current_page_key))

        if page_config:
            try:
                # 获取页面实例
                page_instance = page_config.render_func()

                # 渲染页面
                if isinstance(page_instance, BasePage):
                    page_instance.render()
                elif callable(page_instance):
                    page_instance()
                else:
                    st.error(f"无法渲染页面: {current_page_key}")

            except Exception as e:
                st.error(f"渲染页面时发生错误: {e}")
                st.exception(e)
        else:
            st.error(f"页面未找到: {current_page_key}")

    def get_navigation_info(self) -> Dict[str, Any]:
        """获取导航信息"""
        return {
            "current_page": router.get_current_page(),
            "available_pages": router.get_visible_pages(),
            "total_pages": len(router.get_visible_pages()),
        }


# 创建全局页面工厂实例
page_factory = PageFactory()


def initialize_ui_system(system_status, task_manager, config) -> None:
    """初始化UI系统"""
    services = {"system_status": system_status, "task_manager": task_manager, "config": config}

    page_factory.initialize(services)


def render_main_ui() -> None:
    """渲染主UI界面"""
    # 渲染导航
    router.render_navigation(sidebar=True)

    # 渲染当前页面
    page_factory.render_current_page()

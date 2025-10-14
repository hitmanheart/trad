"""页面模块

提供应用程序的各种页面组件：
- 数据管理页面
- 分析页面
- 配置页面
- 报告页面
"""

# 页面基类
from zui.base.base_page import BasePage, PageManager, get_page_manager

# Render functions for page factory
from zui.pages.alert_center_page import render_alert_center
from zui.pages.background_service_page import (
    render_background_service as render_background_service_page,
)
from zui.pages.backtest_training_page import render_backtest_training
from zui.pages.dashboard_page import render_dashboard
from zui.pages.data_management_page import render_data_management
from zui.pages.news_policy_training_page import render_news_policy_training
from zui.pages.opponent_analyzer_dashboard import render_opponent_analyzer_dashboard
from zui.pages.render_evolution_monitoring import render_evolution_monitoring
from zui.pages.stock_pool_stats_page import render_stock_pool_stats
from zui.pages.system_overview_page import render_system_overview

__all__ = [
    # 基础类
    "BasePage",
    "PageManager",
    "get_page_manager",

    # Render functions
    "render_alert_center",
    "render_background_service_page",
    "render_backtest_training",
    "render_dashboard",
    "render_data_management",
    "render_evolution_monitoring",
    "render_news_policy_training",
    "render_stock_pool_stats",
    "render_system_overview",
    "render_opponent_analyzer_dashboard",
]

"""页面模块包

包含所有UI页面的实现，每个页面都是一个独立的模块。
页面应该遵循以下规范：
1. 文件名使用 xxx_page.py 格式
2. 页面类使用 XxxPage 格式，继承自 BasePage
3. 对外提供 render_xxx 函数作为兼容入口
"""

# 导出所有页面的渲染函数，便于直接导入
from ui.pages.alert_center_page import AlertCenterPage, render_alert_center_page
from ui.pages.background_service_page import BackgroundServicePage, render_background_service_page
from ui.pages.backtest_training_page import BacktestTrainingPage, render_backtest_training

# 导出所有页面类，便于直接实例化
from ui.pages.dashboard_page import DashboardPage, render_dashboard
from ui.pages.data_management_page import DataManagementPage, render_data_management_page
from ui.pages.evolution_monitoring_page import EvolutionMonitoringPage
from ui.pages.news_policy_training_page import NewsPolicyTrainingPage, render_news_policy_training
from ui.pages.render_evolution_monitoring import render_evolution_monitoring
from ui.pages.stock_pool_stats_page import StockPoolStatsPage, show_stock_pool_stats
from ui.pages.system_overview_page import SystemOverviewPage, render_system_overview

__all__ = [
    # 页面类
    "AlertCenterPage",
    "BackgroundServicePage",
    "BacktestTrainingPage",
    "DashboardPage",
    "DataManagementPage",
    "EvolutionMonitoringPage",
    "NewsPolicyTrainingPage",
    "StockPoolStatsPage",
    "SystemOverviewPage",
    # 渲染函数
    "render_alert_center_page",
    "render_background_service_page",
    "render_backtest_training",
    "render_dashboard",
    "render_data_management_page",
    "render_evolution_monitoring",
    "render_news_policy_training",
    "show_stock_pool_stats",
    "render_system_overview",
]

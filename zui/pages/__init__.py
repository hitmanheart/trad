"""页面模块

提供应用程序的各种页面组件：
- 数据管理页面
- 分析页面
- 配置页面
- 报告页面
"""

# 页面基类
from zui.base.base_page import BasePage, PageManager, get_page_manager

# 具体页面实现
# from .data_management_page import DataManagementPage
# from .analysis_page import AnalysisPage
# from .config_page import ConfigPage
# from .report_page import ReportPage

__all__ = [
    # 基础类
    "BasePage",
    "PageManager",
    "get_page_manager",

    # 页面实现
    # "DataManagementPage",
    # "AnalysisPage",
    # "ConfigPage",
    # "ReportPage",
]

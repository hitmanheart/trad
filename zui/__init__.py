"""ZUI - 交易系统用户界面模块

提供完整的Web UI界面，包括：
- 数据管理界面
- 策略配置界面
- 监控仪表板
- 系统管理界面
"""

from .base import BasePage, BaseUIComponent, get_page_manager, get_ui_utils
from .components import DataOperationsComponent, DataOverviewComponent, DataStatisticsComponent
from .services import get_dashboard_data_adapter, get_status_query_service
from .utils import get_refresh_manager, get_router

__version__ = "1.0.0"

__all__ = [
    # 基础组件
    "BaseUIComponent",
    "BasePage",
    "get_ui_utils",
    "get_page_manager",

    # 数据管理组件
    "DataOverviewComponent",
    "DataStatisticsComponent",
    "DataOperationsComponent",

    # 服务
    "get_dashboard_data_adapter",
    "get_status_query_service",

    # 工具
    "get_refresh_manager",
    "get_router",
]

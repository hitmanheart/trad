"""UI工具模块

提供UI相关的工具函数和管理器：
- 路由管理器
- Dashboard数据适配器
"""

# Dashboard数据适配器
# 统一刷新管理器（从统一性能引擎获取）
from zinfra.web_performance.smart_refresh_engine.unified_refresh_manager import (
    get_unified_refresh_manager as get_refresh_manager,
)

from .dashboard_data_adapter import get_dashboard_data_adapter

# 路由管理器
from .router import get_router

__all__ = [
    "get_dashboard_data_adapter",
    "get_refresh_manager",
    "get_router",
]

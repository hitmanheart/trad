"""UI基础模块

提供UI系统的基础组件和工具：
- 基础UI组件类
- 页面基类
- UI工具函数
- 组件管理器
"""

from .base_page import BasePage, PageManager, get_page_manager
from .ui_base import BaseUIComponent, UIUtils, get_ui_utils

# 为了向后兼容，提供ZBasePage别名
ZBasePage = BasePage

__all__ = [
    "BasePage",
    "BaseUIComponent",
    "PageManager",
    "UIUtils",
    "ZBasePage",  # 添加ZBasePage别名
    "get_page_manager",
    "get_ui_utils",
]

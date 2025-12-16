"""页面模块

提供应用程序的各种页面组件：
- 数据管理页面
- 分析页面
- 配置页面
- 报告页面

注意：页面渲染函数现在通过懒加载机制按需导入，不在此处直接导入以提升启动性能。
"""

# 页面基类
from zui.base.base_page import BasePage, PageManager, get_page_manager

# 注意：移除了所有页面渲染函数的直接导入
# 这些函数现在通过 PageFactory 的懒加载机制按需导入
# 这样可以显著提升应用启动速度

__all__ = [
    # 基础类
    "BasePage",
    "PageManager",
    "get_page_manager",
    # 页面渲染函数现在通过懒加载按需导入，不在此处导出
]

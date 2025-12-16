"""数据管理页面子模块

此包包含 data_management_page.py 主脚本的所有子模块。
采用主脚本模式：子模块仅提供纯函数，由主脚本调用。
"""

from zui.pages.data_management_page_modules.config_tab_renderer import (
    render_config_tab,
)
from zui.pages.data_management_page_modules.download_business_logic import (
    execute_fill_missing_data,
    execute_initial_data_download_3years,
    execute_today_data_update,
    execute_unified_data_download,
    get_index_symbols_for_download,
    get_stock_symbols_for_download,
)
from zui.pages.data_management_page_modules.news_tab_renderer import render_news_tab
from zui.pages.data_management_page_modules.overview_tab_renderer import (
    render_overview_tab,
)
from zui.pages.data_management_page_modules.simplified_download_tab import (
    render_simplified_download_tab,
)
from zui.pages.data_management_page_modules.statistics_tab_renderer import (
    render_statistics_tab,
)

__all__ = [
    "render_simplified_download_tab",
    "render_overview_tab",
    "render_news_tab",
    "render_statistics_tab",
    "render_config_tab",
    "execute_unified_data_download",
    "execute_initial_data_download_3years",
    "execute_today_data_update",
    "execute_fill_missing_data",
    "get_stock_symbols_for_download",
    "get_index_symbols_for_download",
]

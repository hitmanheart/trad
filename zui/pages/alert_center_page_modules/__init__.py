"""告警中心页面子模块

此包包含 alert_center_page.py 主脚本的所有子模块。
采用主脚本模式：子模块仅提供纯函数，由主脚本调用。
"""

# 业务逻辑函数
from zui.pages.alert_center_page_modules.alert_business_logic import (
    get_filtered_alerts_mock,
    get_realtime_alerts_mock,
    load_alert_config_mock,
)

# UI组件函数
from zui.pages.alert_center_page_modules.alert_ui_components import (
    get_severity_color,
    render_alert_card,
    render_severity_distribution,
    render_type_distribution,
)
from zui.pages.alert_center_page_modules.config_management_renderer import (
    render_config_management_tab,
)
from zui.pages.alert_center_page_modules.history_alerts_renderer import (
    render_history_alerts_tab,
)
from zui.pages.alert_center_page_modules.realtime_alerts_renderer import (
    render_realtime_alerts_tab,
)

__all__ = [
    # Tab renderers
    "render_realtime_alerts_tab",
    "render_history_alerts_tab",
    "render_config_management_tab",
    # Business logic
    "get_realtime_alerts_mock",
    "get_filtered_alerts_mock",
    "load_alert_config_mock",
    # UI components
    "render_alert_card",
    "render_severity_distribution",
    "render_type_distribution",
    "get_severity_color",
]

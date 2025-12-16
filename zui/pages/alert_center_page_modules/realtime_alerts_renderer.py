"""实时告警标签页渲染器

此模块负责渲染实时告警标签页的UI界面。
采用纯函数设计,接收 page_instance 参数以访问页面状态。
"""

import logging

import streamlit as st

from zui.pages.alert_center_page_modules.alert_business_logic import (
    get_realtime_alerts_mock,
)
from zui.pages.alert_center_page_modules.alert_ui_components import render_alert_card

_module_logger = logging.getLogger(__name__)


def render_realtime_alerts_tab(page_instance) -> None:
    """渲染实时告警标签页

    Args:
        page_instance: AlertCenterPage 实例（访问其属性）
    """
    try:
        st.subheader("🔔 实时告警")

        # 获取告警数据（Mock）
        alerts = get_realtime_alerts_mock()

        if not alerts:
            st.info("✅ 当前没有活跃告警")
            return

        # 显示告警统计
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("总告警数", len(alerts))
        with col2:
            high_count = sum(1 for a in alerts if a.get("severity") == "high")
            st.metric("高危告警", high_count, delta=None if high_count == 0 else "⚠️")
        with col3:
            medium_count = sum(1 for a in alerts if a.get("severity") == "medium")
            st.metric("中危告警", medium_count)
        with col4:
            info_count = sum(1 for a in alerts if a.get("severity") == "info")
            st.metric("信息告警", info_count)

        st.markdown("---")

        # 显示告警列表
        st.subheader("告警列表")
        for alert in alerts:
            render_alert_card(alert)

    except Exception as e:
        _module_logger.error(f"渲染实时告警标签页失败: {e}", exc_info=True)
        st.error(f"渲染实时告警失败: {e!s}")

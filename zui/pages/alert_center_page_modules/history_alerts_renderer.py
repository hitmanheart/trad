"""历史告警标签页渲染器

此模块负责渲染历史告警标签页的UI界面。
采用纯函数设计，接收 page_instance 参数以访问页面状态。
"""

import logging
from datetime import datetime, timedelta

import streamlit as st

from zui.pages.alert_center_page_modules.alert_business_logic import (
    get_filtered_alerts_mock,
)
from zui.pages.alert_center_page_modules.alert_ui_components import (
    render_alert_card,
    render_severity_distribution,
    render_type_distribution,
)

_module_logger = logging.getLogger(__name__)


def render_history_alerts_tab(page_instance) -> None:
    """渲染历史告警标签页

    Args:
        page_instance: AlertCenterPage 实例（访问其属性）
    """
    try:
        st.subheader("📋 历史告警")

        # 搜索和过滤选项
        col1, col2, col3 = st.columns(3)
        with col1:
            search_term = st.text_input("搜索告警", placeholder="输入关键词...")
        with col2:
            severity_filter = st.selectbox(
                "严重级别",
                ["all", "high", "medium", "info"],
                format_func=lambda x: {
                    "all": "全部",
                    "high": "高危",
                    "medium": "中危",
                    "info": "信息",
                }.get(x, x),
            )
        with col3:
            date_range = st.date_input(
                "日期范围",
                value=(
                    datetime.now().date() - timedelta(days=7),
                    datetime.now().date(),
                ),
                key="history_date_range",
            )

        # 获取过滤后的告警（Mock）
        alerts = get_filtered_alerts_mock(search_term, severity_filter, date_range)

        if not alerts:
            st.info("没有找到匹配的告警")
            return

        # 显示告警统计
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("总数", len(alerts))
        with col2:
            active_count = sum(1 for a in alerts if a.get("status") == "active")
            st.metric("活跃", active_count)
        with col3:
            resolved_count = sum(1 for a in alerts if a.get("status") == "resolved")
            st.metric("已解决", resolved_count)

        st.markdown("---")

        # 显示图表
        col1, col2 = st.columns(2)
        with col1:
            render_severity_distribution(alerts)
        with col2:
            render_type_distribution(alerts)

        st.markdown("---")

        # 显示告警列表（分页）
        st.subheader("告警列表")

        # 分页设置
        items_per_page = 10
        total_items = len(alerts)
        total_pages = (total_items - 1) // items_per_page + 1 if total_items > 0 else 1

        if total_pages > 1:
            page = st.selectbox(
                "页码",
                range(1, total_pages + 1),
                key="history_page_selector",
            )
            start_idx = (page - 1) * items_per_page
            end_idx = min(start_idx + items_per_page, total_items)
            page_alerts = alerts[start_idx:end_idx]

            st.caption(f"显示第 {start_idx + 1}-{end_idx} 条，共 {total_items} 条记录")
        else:
            page_alerts = alerts[:items_per_page]

        # 显示当前页的告警
        for alert in page_alerts:
            col1, col2 = st.columns([4, 1])
            with col1:
                render_alert_card(alert)
            with col2:
                status_display = "🟢 已解决" if alert.get("status") == "resolved" else "🔴 活跃"
                st.write(f"**状态**: {status_display}")
                if st.button("详情", key=f"detail_{alert.get('id', '')}"):
                    st.json(alert)

    except Exception as e:
        _module_logger.error(f"渲染历史告警标签页失败: {e}", exc_info=True)
        st.error(f"渲染历史告警失败: {e!s}")

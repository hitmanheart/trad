"""告警UI组件模块

此模块提供告警相关的UI渲染组件（卡片、图表等）。
采用纯函数设计，供主脚本和渲染器调用。
"""

import pandas as pd
import plotly.express as px
import streamlit as st


def render_alert_card(alert: dict) -> None:
    """渲染单个告警卡片

    Args:
        alert: 告警数据字典，包含id、title、severity、message等字段
    """
    severity_color = get_severity_color(alert["severity"])

    with st.container():
        col1, col2 = st.columns([4, 1])
        with col1:
            st.markdown(f"**{severity_color} {alert['title']}**")
            st.caption(f"代码: {alert['symbol']} | {alert['timestamp'].strftime('%H:%M:%S')}")
            st.write(alert["message"])
        with col2:
            if alert["status"] == "active":
                if st.button("处理", key=f"handle_{alert['id']}"):
                    st.success("已标记为已处理")
            else:
                st.write("✅ 已处理")


def render_severity_distribution(alerts: list[dict]) -> None:
    """渲染严重程度分布图

    Args:
        alerts: 告警列表
    """
    if not alerts:
        st.info("暂无数据")
        return

    # 统计各严重程度数量
    severity_counts = {}
    for alert in alerts:
        severity = alert.get("severity", "unknown")
        severity_counts[severity] = severity_counts.get(severity, 0) + 1

    # 创建饼图
    df = pd.DataFrame(
        {
            "严重程度": list(severity_counts.keys()),
            "数量": list(severity_counts.values()),
        }
    )

    fig = px.pie(
        df,
        values="数量",
        names="严重程度",
        title="告警严重程度分布",
        color="严重程度",
        color_discrete_map={
            "high": "#ff4b4b",
            "medium": "#ffa500",
            "info": "#0068c9",
        },
    )

    st.plotly_chart(fig, use_container_width=True)


def render_type_distribution(alerts: list[dict]) -> None:
    """渲染告警类型分布图

    Args:
        alerts: 告警列表
    """
    if not alerts:
        st.info("暂无数据")
        return

    # 统计各类型数量
    type_counts = {}
    type_names = {
        "price": "价格异常",
        "volume": "成交量",
        "limit_up": "涨停监测",
        "money_flow": "资金流向",
        "indicator": "技术指标",
    }

    for alert in alerts:
        alert_type = alert.get("type", "unknown")
        display_name = type_names.get(alert_type, alert_type)
        type_counts[display_name] = type_counts.get(display_name, 0) + 1

    # 创建柱状图
    df = pd.DataFrame(
        {
            "告警类型": list(type_counts.keys()),
            "数量": list(type_counts.values()),
        }
    )

    fig = px.bar(
        df,
        x="告警类型",
        y="数量",
        title="告警类型分布",
        color="数量",
        color_continuous_scale="Blues",
    )

    st.plotly_chart(fig, use_container_width=True)


def get_severity_color(severity: str) -> str:
    """获取严重程度对应的颜色标识

    Args:
        severity: 严重程度（"high", "medium", "info"）

    Returns:
        str: 颜色标识（emoji）
    """
    severity_map = {
        "high": "🔴",
        "medium": "🟡",
        "info": "🔵",
    }
    return severity_map.get(severity, "⚪")

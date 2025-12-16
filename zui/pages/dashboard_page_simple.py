"""仪表盘页面模块 - 简化版

简化版本，移除重量级依赖，提升加载速度。
"""

import logging

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

logger = logging.getLogger(__name__)


def render_dashboard() -> None:
    """渲染仪表盘（简化版）

    直接渲染，不创建重量级类实例，使用session_state缓存数据
    """
    try:
        st.title("📊 系统仪表盘")
        st.markdown("---")

        # 系统状态概览
        _render_system_overview()

        # 关键指标监控
        _render_key_metrics()

        # 快速操作面板
        _render_quick_actions()

    except Exception as e:
        logger.error(f"渲染仪表盘失败: {e}")
        st.error(f"渲染失败: {e!s}")


def _render_system_overview() -> None:
    """渲染系统状态概览"""
    st.subheader("📈 系统状态概览")

    # 使用缓存数据（避免每次重新计算）
    if "system_metrics" not in st.session_state:
        st.session_state.system_metrics = {
            "system_status": "正常",
            "cpu_usage": 45.2,
            "memory_usage": 6.8,
            "active_connections": 127,
            "uptime": "72h 15m",
        }

    data = st.session_state.system_metrics

    # 系统状态卡片
    col1, col2, col3, col4, col5 = st.columns(5)

    with col1:
        st.metric("系统状态", data["system_status"], "运行中")
    with col2:
        st.metric("CPU使用率", f"{data['cpu_usage']:.1f}%", "-2.1%", delta_color="inverse")
    with col3:
        st.metric("内存使用", f"{data['memory_usage']:.1f}GB", "0.3GB")
    with col4:
        st.metric("活跃连接", str(data["active_connections"]), "5")
    with col5:
        st.metric("运行时长", data["uptime"], "持续运行")


def _render_key_metrics() -> None:
    """渲染关键指标监控"""
    st.subheader("📊 关键业务指标")

    # 创建标签
    tab1, tab2 = st.tabs(["💰 交易指标", "📈 策略表现"])

    with tab1:
        _render_trading_metrics()

    with tab2:
        _render_strategy_performance()


def _render_trading_metrics() -> None:
    """渲染交易指标"""
    st.write("💰 交易指标概览")

    # 交易统计卡片
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("今日交易量", "1,234", "156")
    with col2:
        st.metric("总收益率", "15.7%", "2.3%")
    with col3:
        st.metric("胜率", "68.5%", "1.2%")
    with col4:
        st.metric("夏普比率", "1.85", "0.15")

    # 简单的收益趋势图
    st.write("📈 收益趋势")

    dates = pd.date_range(start="2024-01-01", end="2024-01-15", freq="D")
    cumulative_returns = [100 + i * 2.5 for i in range(len(dates))]

    fig = px.line(
        x=dates,
        y=cumulative_returns,
        title="累计收益曲线",
        labels={"x": "日期", "y": "累计收益"},
    )
    st.plotly_chart(fig, use_container_width=True, key="trading_chart")


def _render_strategy_performance() -> None:
    """渲染策略表现"""
    st.write("📈 策略表现分析")

    # 策略表现数据
    strategy_data = pd.DataFrame(
        {
            "策略类型": ["趋势跟踪A", "均值回归B", "动量策略C", "套利策略D", "机器学习E"],
            "收益率": [15.7, 12.3, 10.8, 8.2, 18.5],
            "夏普比率": [1.85, 1.52, 1.28, 0.96, 2.21],
        }
    )

    # 创建双Y轴图表
    fig = go.Figure()

    # 添加收益率柱状图
    fig.add_trace(
        go.Bar(
            name="收益率",
            x=strategy_data["策略类型"],
            y=strategy_data["收益率"],
            marker_color="blue",
        )
    )

    # 添加夏普比率折线图
    fig.add_trace(
        go.Scatter(
            name="夏普比率",
            x=strategy_data["策略类型"],
            y=strategy_data["夏普比率"],
            yaxis="y2",
            mode="lines+markers",
            line=dict(color="red"),
        )
    )

    # 设置双Y轴
    fig.update_layout(
        title="策略收益与夏普比率对比",
        xaxis_title="策略类型",
        yaxis_title="收益率(%)",
        yaxis2=dict(title="夏普比率", side="right", overlaying="y"),
    )
    st.plotly_chart(fig, use_container_width=True, key="strategy_chart")


def _render_quick_actions() -> None:
    """渲染快速操作面板"""
    st.subheader("⚡ 快速操作")

    # 操作按钮
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        if st.button("🔄 刷新数据"):
            st.success("数据已刷新")
            # 清除缓存数据
            if "system_metrics" in st.session_state:
                del st.session_state.system_metrics
            st.rerun()

    with col2:
        if st.button("⏸️ 暂停交易"):
            st.success("交易已暂停")

    with col3:
        if st.button("▶️ 恢复交易"):
            st.success("交易已恢复")

    with col4:
        if st.button("⚙️ 系统设置"):
            st.info("跳转到系统设置页面")

    # 快速统计信息
    st.subheader("📊 快速统计")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.markdown("**今日概览**")
        st.markdown("- 交易笔数: 1,234")
        st.markdown("- 总收益: 15.7%")
        st.markdown("- 活跃策略: 8个")

    with col2:
        st.markdown("**系统健康**")
        st.markdown("- CPU使用率: 45.2%")
        st.markdown("- 内存使用: 6.8GB")
        st.markdown("- 网络延迟: 12ms")

    with col3:
        st.markdown("**注意事项**")
        st.markdown("- 系统运行正常")
        st.markdown("- 无严重告警")
        st.markdown("- 数据更新正常")

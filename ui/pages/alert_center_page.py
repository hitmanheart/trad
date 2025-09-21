#!/usr/bin/env python3
"""告警中心页面（类化实现）

- 继承BasePage基类
- 提供实时告警和历史告警管理功能
- 支持告警配置管理
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from ui.base_page import BasePage
from utils.error_handler import error_handler


class AlertCenterPage(BasePage):
    """告警中心页面类

    提供实时告警和历史告警管理功能，支持告警配置管理。
    """

    def __init__(self) -> None:
        """初始化告警中心页面"""
        super().__init__(page_id="alert_center", title="📢 告警中心")
        self.config_path = Path("config/alert_config.json")

    @error_handler
    def render(self) -> None:
        """渲染告警中心页面"""
        st.title(self.title)
        # 创建标签页
        tab1, tab2, tab3 = st.tabs(["实时告警", "历史告警", "配置管理"])
        with tab1:
            self.render_realtime_alerts()
        with tab2:
            self.render_history_alerts()
        with tab3:
            self.render_config_management()

    @error_handler
    def render_realtime_alerts(self) -> None:
        """渲染实时告警"""
        st.header("实时告警")
        # 获取实时告警数据
        alerts = self.get_realtime_alerts()
        if not alerts:
            st.info("当前没有活跃告警")
            return
        # 显示告警统计
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("总告警数", len(alerts))
        with col2:
            critical_count = sum(1 for a in alerts if a.get("severity") == "CRITICAL")
            st.metric("严重告警", critical_count)
        with col3:
            high_count = sum(1 for a in alerts if a.get("severity") == "HIGH")
            st.metric("高级告警", high_count)
        with col4:
            medium_count = sum(1 for a in alerts if a.get("severity") == "MEDIUM")
            st.metric("中级告警", medium_count)
        # 显示告警列表
        for alert in alerts:
            self.render_alert_card(alert)

    @error_handler
    def render_history_alerts(self) -> None:
        """渲染历史告警"""
        st.header("历史告警")
        # 搜索和过滤选项
        col1, col2, col3 = st.columns(3)
        with col1:
            search_term = st.text_input("搜索告警", placeholder="输入关键词...")
        with col2:
            severity_filter = st.multiselect(
                "严重级别",
                ["CRITICAL", "HIGH", "MEDIUM", "LOW"],
                default=["CRITICAL", "HIGH", "MEDIUM"],
            )
        with col3:
            date_range = st.date_input(
                "日期范围",
                value=(datetime.now().date() - timedelta(days=7), datetime.now().date()),
                key="history_date_range",
            )
        # 获取过滤后的告警
        alerts = self.get_filtered_alerts(search_term, severity_filter, date_range)
        if not alerts:
            st.info("没有找到匹配的告警")
            return
        # 显示图表
        col1, col2 = st.columns(2)
        with col1:
            self.render_severity_distribution(alerts)
        with col2:
            self.render_type_distribution(alerts)
        # 显示告警列表
        st.subheader("告警列表")
        for alert in alerts:
            self.render_history_alert_item(alert)

    @error_handler
    def render_config_management(self) -> None:
        """渲染配置管理"""
        st.header("告警配置管理")
        # 加载当前配置
        config = self.load_alert_config()
        col1, col2 = st.columns([2, 1])
        with col1:
            st.subheader("当前配置")
            st.json(config)
        with col2:
            st.subheader("配置操作")
            # 告警阈值设置
            st.subheader("告警阈值")
            cpu_threshold = st.slider("CPU使用率阈值 (%)", 0, 100, config.get("cpu_threshold", 80))
            memory_threshold = st.slider(
                "内存使用率阈值 (%)", 0, 100, config.get("memory_threshold", 85)
            )
            disk_threshold = st.slider(
                "磁盘使用率阈值 (%)", 0, 100, config.get("disk_threshold", 90)
            )
            # 通知设置
            st.subheader("通知设置")
            email_enabled = st.checkbox("启用邮件通知", config.get("email_enabled", True))
            sms_enabled = st.checkbox("启用短信通知", config.get("sms_enabled", False))
            email_address = st.text_input(
                "邮件地址", value=config.get("email_address", "admin@example.com")
            )
            # 保存配置
            if st.button("保存配置"):
                new_config = {
                    "cpu_threshold": cpu_threshold,
                    "memory_threshold": memory_threshold,
                    "disk_threshold": disk_threshold,
                    "email_enabled": email_enabled,
                    "sms_enabled": sms_enabled,
                    "email_address": email_address,
                    "updated_at": datetime.now().isoformat(),
                }
                self.save_alert_config(new_config)
                st.success("配置已保存")
                st.rerun()

    @error_handler
    def get_realtime_alerts(self) -> list[dict]:
        """获取实时告警数据"""
        try:
            # 从告警管理器获取实际告警数据
            from trad_data.alerting_manager import AlertingManager

            alerting_manager = AlertingManager()
            # 获取当前活跃的告警
            active_alerts = alerting_manager.get_active_alerts()

            # 转换为页面需要的格式
            alerts = []
            for alert in active_alerts:
                alerts.append(
                    {
                        "id": alert.get("id", "UNKNOWN"),
                        "timestamp": alert.get("timestamp", datetime.now().isoformat()),
                        "severity": alert.get("severity", "MEDIUM"),
                        "type": alert.get("type", "system"),
                        "title": alert.get("title", "未知告警"),
                        "message": alert.get("message", ""),
                        "source": alert.get("source", "unknown"),
                    }
                )

            return alerts

        except Exception:
            # 如果获取失败，返回空列表
            return []

    @error_handler
    def get_filtered_alerts(
        self, search_term: str, severity_filter: list[str], date_filter: tuple
    ) -> list[dict]:
        """获取过滤后的告警历史"""
        try:
            # 从告警管理器获取历史告警数据
            from trad_data.alerting_manager import AlertingManager

            alerting_manager = AlertingManager()

            # 构建查询条件
            query_params = {
                "search_term": search_term,
                "severity_filter": severity_filter,
                "start_date": date_filter[0] if date_filter and len(date_filter) > 0 else None,
                "end_date": date_filter[1] if date_filter and len(date_filter) > 1 else None,
            }

            # 获取历史告警
            history_alerts = alerting_manager.get_alert_history(**query_params)

            # 转换为页面需要的格式
            filtered = []
            for alert in history_alerts:
                filtered.append(
                    {
                        "id": alert.get("id", "UNKNOWN"),
                        "timestamp": alert.get("timestamp", datetime.now().isoformat()),
                        "severity": alert.get("severity", "MEDIUM"),
                        "type": alert.get("type", "system"),
                        "title": alert.get("title", "未知告警"),
                        "message": alert.get("message", ""),
                        "status": alert.get("status", "unknown"),
                        "resolution_time": alert.get("resolution_time", ""),
                        "source": alert.get("source", "unknown"),
                    }
                )

            return filtered

        except Exception:
            # 如果获取失败，返回空列表
            return []

    @error_handler
    def render_alert_card(self, alert: dict) -> None:
        """渲染单个告警卡片"""
        severity = alert.get("severity", "MEDIUM")
        color = self.get_severity_color(severity)
        with st.container():
            st.markdown(
                f"""
                <div style="border-left: 4px solid {color}; padding: 10px; margin: 5px 0;
                background-color: #f8f9fa; border-radius: 5px;">
                <h4 style="margin: 0; color: {color};">{alert.get("title", "未知告警")}</h4>
                <p style="margin: 5px 0; font-size: 14px;">{alert.get("message", "")}</p>
                <small style="color: #666;">
                {alert.get("source", "unknown")} • {alert.get("timestamp", "")}
                </small>
                </div>
                """,
                unsafe_allow_html=True,
            )

    @error_handler
    def render_history_alert_item(self, alert: dict) -> None:
        """渲染历史告警项"""
        col1, col2, col3 = st.columns([3, 1, 1])
        with col1:
            self.render_alert_card(alert)
        with col2:
            st.write(f"状态: {alert.get('status', 'unknown')}")
            if alert.get("resolution_time"):
                st.write(f"解决用时: {alert['resolution_time']}")
        with col3:
            if st.button("详情", key=f"detail_{alert.get('id', '')}"):
                st.json(alert)

    @error_handler
    def render_severity_distribution(self, data: list[dict]) -> None:
        """渲染严重程度分布图"""
        st.subheader("严重程度分布")
        if data:
            severity_counts = {}
            for alert in data:
                severity = alert.get("severity", "UNKNOWN")
                severity_counts[severity] = severity_counts.get(severity, 0) + 1
            df = pd.DataFrame(list(severity_counts.items()), columns=["severity", "count"])
            st.bar_chart(df.set_index("severity"))
        else:
            st.info("暂无数据")

    @error_handler
    def render_type_distribution(self, data: list[dict]) -> None:
        """渲染类型分布图"""
        st.subheader("告警类型分布")
        if data:
            type_counts = {}
            for alert in data:
                alert_type = alert.get("type", "unknown")
                type_counts[alert_type] = type_counts.get(alert_type, 0) + 1
            df = pd.DataFrame(list(type_counts.items()), columns=["type", "count"])
            fig = px.pie(
                df,
                values="count",
                names="type",
                title="告警类型分布",
                hole=0.3,
                color_discrete_sequence=px.colors.qualitative.Pastel,
            )
            fig.update_layout(showlegend=True, legend_title_text="")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("暂无数据")

    def get_severity_icon(self, severity: str) -> str:
        """获取严重程度图标"""
        icons = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢"}
        return icons.get(severity.upper(), "⚪")

    def get_severity_color(self, severity: str) -> str:
        """获取严重程度颜色"""
        colors = {"CRITICAL": "#dc3545", "HIGH": "#fd7e14", "MEDIUM": "#ffc107", "LOW": "#28a745"}
        return colors.get(severity.upper(), "#6c757d")

    @error_handler
    def save_alert_config(self, config: dict) -> None:
        """保存告警配置"""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)

    @error_handler
    def load_alert_config(self) -> dict:
        """加载告警配置"""
        if self.config_path.exists():
            with open(self.config_path, encoding="utf-8") as f:
                return json.load(f)
        return {}


# 兼容旧入口：保持对外方法名不变
@error_handler
def render_alert_center_page() -> None:
    """渲染告警中心页面（兼容旧入口）"""
    page = AlertCenterPage()
    page.render()


if __name__ == "__main__":
    render_alert_center_page()

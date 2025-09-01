"""
告警中心页面
提供统一的告警通知、分类查看、历史查询和统计图表功能
"""

import json
import logging

from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

import pandas as pd
import streamlit as st

from streamlit_autorefresh import st_autorefresh

from ui.base_page import BasePage, error_handler

logger = logging.getLogger(__name__)


class AlertCenterPage(BasePage):
    """告警中心页面"""

    def __init__(self):
        super().__init__(page_id="alert_center", title="告警中心", icon="🚨")
        self.alert_log_path = Path("/app/logs/alerts")
        self.alert_log_path.mkdir(parents=True, exist_ok=True)

    @error_handler
    def _get_description(self) -> str:
        """获取页面描述"""
        return "统一查看和管理系统告警，包括实时通知、历史记录和统计分析"

    @error_handler
    def _render_content(self) -> None:
        """渲染告警中心主要内容"""
        st.title("🚨 告警中心")
        st.markdown("---")

        # 创建标签页
        tab1, tab2, tab3, tab4 = st.tabs(["🔔 实时告警", "📊 告警统计", "📋 历史记录", "⚙️ 告警配置"])

        with tab1:
            self.render_realtime_alerts()

        with tab2:
            self.render_alert_statistics()

        with tab3:
            self.render_alert_history()

        with tab4:
            self.render_alert_configuration()

    @error_handler
    def render_realtime_alerts(self):
        """渲染实时告警面板"""
        st.header("🔔 实时告警")

        # 自动刷新实时告警
        st_autorefresh(interval=5000, key="realtime_alerts_refresh")

        # 获取最新告警
        alerts = self.get_recent_alerts(limit=20)

        if not alerts:
            st.info("✅ 当前无活跃告警")
            return

        # 按严重程度分组显示
        severity_groups = {"CRITICAL": [], "HIGH": [], "MEDIUM": [], "LOW": []}

        for alert in alerts:
            severity = alert.get("severity", "MEDIUM")
            if severity in severity_groups:
                severity_groups[severity].append(alert)

        # 显示不同严重程度的告警
        for severity, alert_list in severity_groups.items():
            if alert_list:
                st.subheader(f"{self.get_severity_icon(severity)} {severity} 级别")

                for alert in alert_list:
                    self.render_alert_card(alert)

    @error_handler
    def render_alert_statistics(self):
        """渲染告警统计分析"""
        st.header("📊 告警统计")

        # 时间范围选择
        col1, col2 = st.columns(2)
        with col1:
            time_range = st.selectbox("时间范围", ["最近24小时", "最近7天", "最近30天", "全部"], index=1)

        with col2:
            alert_type = st.selectbox("告警类型", ["全部", "数据加载", "回测", "交易", "模型", "系统"], index=0)

        # 获取统计数据
        stats = self.get_alert_statistics(time_range, alert_type)

        # 显示统计卡片
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("总告警数", stats.get("total_alerts", 0))
        with col2:
            st.metric("严重告警", stats.get("critical_count", 0))
        with col3:
            st.metric("已解决", stats.get("resolved_count", 0))
        with col4:
            st.metric("解决率", f"{stats.get('resolution_rate', 0):.1f}%")

        # 图表展示
        col1, col2 = st.columns(2)

        with col1:
            self.render_severity_distribution(stats.get("severity_data", []))

        with col2:
            self.render_type_distribution(stats.get("type_data", []))

        # 时间趋势图
        self.render_time_trend_chart(stats.get("time_data", []))

    @error_handler
    def render_alert_history(self):
        """渲染告警历史记录"""
        st.header("📋 告警历史记录")

        # 搜索和过滤
        col1, col2, col3 = st.columns(3)

        with col1:
            search_term = st.text_input("搜索告警内容", placeholder="输入关键词...")

        with col2:
            severity_filter = st.multiselect(
                "严重程度", ["CRITICAL", "HIGH", "MEDIUM", "LOW"], default=["CRITICAL", "HIGH", "MEDIUM", "LOW"]
            )

        with col3:
            date_filter = st.date_input(
                "日期范围",
                value=(datetime.now().date() - timedelta(days=7), datetime.now().date()),
                key="alert_date_filter",
            )

        # 获取过滤后的历史记录
        history_alerts = self.get_filtered_alerts(search_term, severity_filter, date_filter)

        # 分页显示
        page_size = 20
        total_pages = max(1, len(history_alerts) // page_size + (1 if len(history_alerts) % page_size else 0))

        col1, col2 = st.columns([3, 1])
        with col2:
            page = st.number_input("页码", 1, total_pages, 1)

        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size

        # 显示历史记录
        for alert in history_alerts[start_idx:end_idx]:
            self.render_history_alert_item(alert)

    @error_handler
    def render_alert_configuration(self):
        """渲染告警配置"""
        st.header("⚙️ 告警配置")

        # 配置选项
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("通知设置")
            enable_email = st.checkbox("启用邮件通知", value=True)
            enable_webhook = st.checkbox("启用Webhook通知", value=False)

            if enable_email:
                st.text_input("接收邮箱", placeholder="example@domain.com")

            if enable_webhook:
                st.text_input("Webhook URL", placeholder="https://...")

        with col2:
            st.subheader("阈值设置")

            st.write("数据加载超时阈值（分钟）")
            data_timeout = st.slider("", 5, 60, 30, key="data_timeout")

            st.write("回测失败重试次数")
            backtest_retry = st.slider("", 1, 5, 3, key="backtest_retry")

            st.write("交易信号置信度阈值")
            signal_confidence = st.slider("", 0.5, 0.95, 0.7, key="signal_confidence")

        # 保存配置
        if st.button("保存配置"):
            config = {
                "email_enabled": enable_email,
                "webhook_enabled": enable_webhook,
                "data_timeout_minutes": data_timeout,
                "backtest_retry_count": backtest_retry,
                "signal_confidence_threshold": signal_confidence,
            }
            self.save_alert_config(config)
            st.success("配置已保存")

    @error_handler
    def get_recent_alerts(self, limit: int = 20) -> List[Dict]:
        """获取最近告警"""
        # 模拟告警数据
        mock_alerts = [
            {
                "id": "ALERT_001",
                "timestamp": datetime.now().isoformat(),
                "severity": "CRITICAL",
                "type": "data_loading",
                "title": "数据加载超时",
                "message": "Tushare数据加载超过30分钟未完成",
                "status": "active",
                "source": "tushare_loader",
            },
            {
                "id": "ALERT_002",
                "timestamp": (datetime.now() - timedelta(minutes=15)).isoformat(),
                "severity": "HIGH",
                "type": "backtest",
                "title": "回测任务失败",
                "message": "策略回测在股票600000.SH上执行失败",
                "status": "resolved",
                "source": "backtest_engine",
            },
            {
                "id": "ALERT_003",
                "timestamp": (datetime.now() - timedelta(minutes=30)).isoformat(),
                "severity": "MEDIUM",
                "type": "trading",
                "title": "交易信号异常",
                "message": "置信度低于阈值的交易信号",
                "status": "active",
                "source": "signal_generator",
            },
        ]
        return mock_alerts

    @error_handler
    def get_alert_statistics(self, time_range: str, alert_type: str) -> Dict:
        """获取告警统计"""
        # 模拟统计数据
        return {
            "total_alerts": 45,
            "critical_count": 5,
            "resolved_count": 38,
            "resolution_rate": 84.4,
            "severity_data": [
                {"severity": "CRITICAL", "count": 5},
                {"severity": "HIGH", "count": 12},
                {"severity": "MEDIUM", "count": 20},
                {"severity": "LOW", "count": 8},
            ],
            "type_data": [
                {"type": "数据加载", "count": 15},
                {"type": "回测", "count": 10},
                {"type": "交易", "count": 12},
                {"type": "模型", "count": 5},
                {"type": "系统", "count": 3},
            ],
            "time_data": [
                {"date": "2024-12-01", "count": 8},
                {"date": "2024-11-30", "count": 12},
                {"date": "2024-11-29", "count": 5},
                {"date": "2024-11-28", "count": 7},
                {"date": "2024-11-27", "count": 13},
            ],
        }

    @error_handler
    def get_filtered_alerts(self, search_term: str, severity_filter: List[str], date_filter: tuple) -> List[Dict]:
        """获取过滤后的告警历史"""
        # 模拟历史告警数据
        mock_history = [
            {
                "id": "HIST_001",
                "timestamp": datetime.now().isoformat(),
                "severity": "CRITICAL",
                "type": "data_loading",
                "title": "数据源连接失败",
                "message": "无法连接到Tushare API",
                "status": "resolved",
                "resolution_time": "5分钟",
                "source": "tushare_loader",
            },
            {
                "id": "HIST_002",
                "timestamp": (datetime.now() - timedelta(hours=2)).isoformat(),
                "severity": "HIGH",
                "type": "backtest",
                "title": "内存不足",
                "message": "回测任务内存使用超过限制",
                "status": "resolved",
                "resolution_time": "10分钟",
                "source": "backtest_engine",
            },
        ]
        return mock_history

    @error_handler
    def render_alert_card(self, alert: Dict):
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
    def render_history_alert_item(self, alert: Dict):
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
    def render_severity_distribution(self, data: List[Dict]):
        """渲染严重程度分布图"""
        st.subheader("严重程度分布")

        if data:
            df = pd.DataFrame(data)
            st.bar_chart(df.set_index("severity"))
        else:
            st.info("暂无数据")

    @error_handler
    def render_type_distribution(self, data: List[Dict]):
        """渲染类型分布图"""
        st.subheader("告警类型分布")

        if data:
            df = pd.DataFrame(data)
            st.pie_chart(df.set_index("type"))
        else:
            st.info("暂无数据")

    @error_handler
    def render_time_trend_chart(self, data: List[Dict]):
        """渲染时间趋势图"""
        st.subheader("告警趋势")

        if data:
            df = pd.DataFrame(data)
            df["date"] = pd.to_datetime(df["date"])
            st.line_chart(df.set_index("date"))
        else:
            st.info("暂无数据")

    @error_handler
    def get_severity_icon(self, severity: str) -> str:
        """获取严重程度图标"""
        icons = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢"}
        return icons.get(severity, "⚪")

    @error_handler
    def get_severity_color(self, severity: str) -> str:
        """获取严重程度颜色"""
        colors = {"CRITICAL": "#dc3545", "HIGH": "#fd7e14", "MEDIUM": "#ffc107", "LOW": "#28a745"}
        return colors.get(severity, "#6c757d")

    @error_handler
    def save_alert_config(self, config: Dict):
        """保存告警配置"""
        config_path = self.alert_log_path / "config.json"
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)

    @error_handler
    def load_alert_config(self) -> Dict:
        """加载告警配置"""
        config_path = self.alert_log_path / "config.json"
        if config_path.exists():
            with open(config_path, encoding="utf-8") as f:
                return json.load(f)
        return {}

#!/usr/bin/env python3
"""
迁移监控仪表板组件

提供实时监控界面，显示：
1. 迁移进度
2. 关键指标
3. 告警状态
4. 性能趋势
"""

from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core.logging import get_logger
from core.monitoring.migration_monitor import (
    AlertLevel,
    get_migration_health,
    get_migration_monitor,
)

logger = get_logger(__name__)


class MigrationDashboard:
    """迁移监控仪表板"""

    def __init__(self):
        self.monitor = get_migration_monitor()

    def render(self):
        """渲染仪表板"""
        st.set_page_config(
            page_title="数据类型迁移监控",
            page_icon="📊",
            layout="wide",
            initial_sidebar_state="expanded",
        )

        st.title("🔄 数据类型迁移监控仪表板")
        st.markdown("---")

        # 获取健康状态
        health_data = get_migration_health()

        # 顶部状态卡片
        self._render_status_cards(health_data)

        # 主要内容区域
        col1, col2 = st.columns([2, 1])

        with col1:
            self._render_metrics_charts()
            self._render_progress_section(health_data)

        with col2:
            self._render_alerts_panel()
            self._render_health_status(health_data)

        # 底部详细信息
        st.markdown("---")
        self._render_detailed_metrics()

        # 自动刷新
        if st.sidebar.button("🔄 刷新数据"):
            st.experimental_rerun()

        # 自动刷新间隔设置
        auto_refresh = st.sidebar.selectbox(
            "自动刷新间隔", ["关闭", "5秒", "10秒", "30秒", "1分钟"], index=2
        )

        if auto_refresh != "关闭":
            refresh_seconds = {"5秒": 5, "10秒": 10, "30秒": 30, "1分钟": 60}[auto_refresh]

            # 使用JavaScript实现自动刷新
            st.markdown(
                f"""
            <script>
                setTimeout(function(){{
                    window.location.reload();
                }}, {refresh_seconds * 1000});
            </script>
            """,
                unsafe_allow_html=True,
            )

    def _render_status_cards(self, health_data: dict[str, Any]):
        """渲染状态卡片"""
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            progress = health_data["metrics"]["migration_progress_percentage"]
            st.metric(
                label="📈 迁移进度",
                value=f"{progress:.1f}%",
                delta=f"+{progress / 10:.1f}" if progress > 0 else None,
            )

        with col2:
            warnings_rate = health_data["metrics"]["deprecation_warnings_per_minute"]
            st.metric(
                label="⚠️ 弃用警告/分钟",
                value=f"{warnings_rate:.1f}",
                delta=f"-{warnings_rate / 5:.1f}"
                if warnings_rate < 10
                else f"+{warnings_rate / 5:.1f}",
                delta_color="inverse",
            )

        with col3:
            error_rate = health_data["metrics"]["compatibility_errors_per_minute"]
            st.metric(
                label="❌ 错误率/分钟",
                value=f"{error_rate:.1f}",
                delta=f"-{error_rate / 2:.1f}" if error_rate < 1 else f"+{error_rate / 2:.1f}",
                delta_color="inverse",
            )

        with col4:
            response_time = health_data["metrics"]["avg_response_time_ms"]
            st.metric(
                label="⏱️ 平均响应时间",
                value=f"{response_time:.0f}ms",
                delta=f"-{response_time / 10:.0f}ms"
                if response_time < 500
                else f"+{response_time / 10:.0f}ms",
                delta_color="inverse",
            )

    def _render_metrics_charts(self):
        """渲染指标图表"""
        st.subheader("📊 关键指标趋势")

        # 创建时间序列数据
        metrics_data = self._get_metrics_time_series()

        if metrics_data:
            # 弃用警告趋势
            fig_warnings = go.Figure()
            fig_warnings.add_trace(
                go.Scatter(
                    x=metrics_data["timestamps"],
                    y=metrics_data["deprecation_warnings"],
                    mode="lines+markers",
                    name="弃用警告",
                    line=dict(color="orange"),
                )
            )
            fig_warnings.update_layout(
                title="弃用警告趋势", xaxis_title="时间", yaxis_title="警告数量", height=300
            )
            st.plotly_chart(fig_warnings, use_container_width=True)

            # 错误率和响应时间
            col1, col2 = st.columns(2)

            with col1:
                fig_errors = go.Figure()
                fig_errors.add_trace(
                    go.Scatter(
                        x=metrics_data["timestamps"],
                        y=metrics_data["compatibility_errors"],
                        mode="lines+markers",
                        name="兼容性错误",
                        line=dict(color="red"),
                    )
                )
                fig_errors.update_layout(
                    title="兼容性错误趋势", xaxis_title="时间", yaxis_title="错误数量", height=250
                )
                st.plotly_chart(fig_errors, use_container_width=True)

            with col2:
                fig_response = go.Figure()
                fig_response.add_trace(
                    go.Scatter(
                        x=metrics_data["timestamps"],
                        y=metrics_data["response_times"],
                        mode="lines+markers",
                        name="响应时间",
                        line=dict(color="blue"),
                    )
                )
                fig_response.update_layout(
                    title="响应时间趋势",
                    xaxis_title="时间",
                    yaxis_title="响应时间 (ms)",
                    height=250,
                )
                st.plotly_chart(fig_response, use_container_width=True)
        else:
            st.info("暂无足够的历史数据显示趋势图")

    def _render_progress_section(self, health_data: dict[str, Any]):
        """渲染进度部分"""
        st.subheader("🎯 迁移进度")

        progress = health_data["metrics"]["migration_progress_percentage"]

        # 进度条
        st.progress(progress / 100)

        # 进度详情
        col1, col2 = st.columns(2)

        with col1:
            st.markdown(f"""
            **当前进度**: {progress:.1f}%

            **阶段状态**:
            - ✅ Phase 1: 准备阶段 (已完成)
            - ✅ Phase 2: 核心层迁移 (已完成)
            - 🔄 Phase 3: 服务层迁移 (进行中)
            - ⏳ Phase 4: UI层迁移 (待开始)
            - ⏳ Phase 5: 清理阶段 (待开始)
            """)

        with col2:
            # 迁移统计
            warnings_today = self.monitor.get_rate_per_minute(
                "migration.deprecation_warnings", 1440
            )  # 24小时
            errors_today = self.monitor.get_rate_per_minute("migration.compatibility_errors", 1440)

            st.markdown(f"""
            **今日统计**:
            - 弃用警告: {warnings_today:.0f} 次
            - 兼容性错误: {errors_today:.0f} 次
            - 成功操作: {self.monitor.get_rate_per_minute(
                "migration.operations_success", 1440
            ):.0f} 次

            **预计完成**: 基于当前进度，预计还需 {self._estimate_completion_time(progress)} 完成迁移
            """)

    def _render_alerts_panel(self):
        """渲染告警面板"""
        st.subheader("🚨 告警状态")

        active_alerts = self.monitor.get_active_alerts()

        if active_alerts:
            for alert in active_alerts:
                level_emoji = {
                    AlertLevel.INFO: "ℹ️",
                    AlertLevel.WARNING: "⚠️",
                    AlertLevel.ERROR: "❌",
                    AlertLevel.CRITICAL: "🔥",
                }[alert.level]

                level_color = {
                    AlertLevel.INFO: "blue",
                    AlertLevel.WARNING: "orange",
                    AlertLevel.ERROR: "red",
                    AlertLevel.CRITICAL: "red",
                }[alert.level]

                with st.container():
                    st.markdown(
                        f"""
                    <div style="
                        padding: 10px;
                        border-left: 4px solid {level_color};
                        background-color: rgba(255, 255, 255, 0.1);
                        margin: 5px 0;
                    ">
                        <strong>{level_emoji} {alert.level.value.upper()}</strong><br>
                        {alert.message}<br>
                        <small>触发时间: {alert.timestamp.strftime("%H:%M:%S")}</small>
                    </div>
                    """,
                        unsafe_allow_html=True,
                    )

                    if st.button(f"解决告警 {alert.rule_name}", key=f"resolve_{alert.rule_name}"):
                        self.monitor.resolve_alert(alert.rule_name)
                        st.success(f"告警 {alert.rule_name} 已解决")
                        st.experimental_rerun()
        else:
            st.success("✅ 当前无活跃告警")

        # 告警历史
        with st.expander("📜 告警历史 (最近24小时)"):
            alert_history = self.monitor.get_alert_history(24)
            if alert_history:
                history_df = pd.DataFrame(
                    [
                        {
                            "时间": alert.timestamp.strftime("%m-%d %H:%M"),
                            "级别": alert.level.value,
                            "消息": alert.message,
                            "状态": "已解决" if alert.resolved else "活跃",
                        }
                        for alert in alert_history[-10:]  # 最近10条
                    ]
                )
                st.dataframe(history_df, use_container_width=True)
            else:
                st.info("暂无告警历史")

    def _render_health_status(self, health_data: dict[str, Any]):
        """渲染健康状态"""
        st.subheader("💚 系统健康")

        status = health_data["health_status"]
        status_config = {
            "healthy": {"emoji": "💚", "text": "健康", "color": "green"},
            "warning": {"emoji": "⚠️", "text": "警告", "color": "orange"},
            "error": {"emoji": "❌", "text": "错误", "color": "red"},
            "critical": {"emoji": "🔥", "text": "严重", "color": "red"},
        }

        config = status_config.get(status, status_config["healthy"])

        st.markdown(
            f"""
        <div style="
            text-align: center;
            padding: 20px;
            border: 2px solid {config["color"]};
            border-radius: 10px;
            background-color: rgba(255, 255, 255, 0.05);
        ">
            <h2>{config["emoji"]}</h2>
            <h3 style="color: {config["color"]};">{config["text"]}</h3>
        </div>
        """,
            unsafe_allow_html=True,
        )

        # 健康检查项
        st.markdown("**健康检查项**:")

        checks = [
            ("兼容性层运行正常", status != "critical"),
            ("错误率在可接受范围内", health_data["metrics"]["compatibility_errors_per_minute"] < 5),
            ("响应时间正常", health_data["metrics"]["avg_response_time_ms"] < 1000),
            ("无严重告警", health_data["alert_summary"]["critical"] == 0),
        ]

        for check_name, is_ok in checks:
            emoji = "✅" if is_ok else "❌"
            st.markdown(f"{emoji} {check_name}")

    def _render_detailed_metrics(self):
        """渲染详细指标"""
        st.subheader("📋 详细指标")

        tab1, tab2, tab3 = st.tabs(["实时指标", "性能分析", "配置管理"])

        with tab1:
            self._render_realtime_metrics()

        with tab2:
            self._render_performance_analysis()

        with tab3:
            self._render_configuration_panel()

    def _render_realtime_metrics(self):
        """渲染实时指标"""
        col1, col2 = st.columns(2)

        with col1:
            st.markdown("**过去5分钟指标**:")
            metrics_5min = {
                "弃用警告": self.monitor.get_metric_summary("migration.deprecation_warnings", 5),
                "兼容性错误": self.monitor.get_metric_summary("migration.compatibility_errors", 5),
                "操作成功": self.monitor.get_metric_summary("migration.operations_success", 5),
                "操作失败": self.monitor.get_metric_summary("migration.operations_failure", 5),
            }

            for name, summary in metrics_5min.items():
                st.markdown(f"- **{name}**: {summary['count']} 次 (平均: {summary['avg']:.2f})")

        with col2:
            st.markdown("**过去1小时指标**:")
            metrics_1hour = {
                "弃用警告": self.monitor.get_metric_summary("migration.deprecation_warnings", 60),
                "兼容性错误": self.monitor.get_metric_summary("migration.compatibility_errors", 60),
                "操作成功": self.monitor.get_metric_summary("migration.operations_success", 60),
                "操作失败": self.monitor.get_metric_summary("migration.operations_failure", 60),
            }

            for name, summary in metrics_1hour.items():
                st.markdown(f"- **{name}**: {summary['count']} 次 (平均: {summary['avg']:.2f})")

    def _render_performance_analysis(self):
        """渲染性能分析"""
        st.markdown("**操作性能分析**:")

        # 获取操作性能数据
        operation_metrics = self._get_operation_performance()

        if operation_metrics:
            df = pd.DataFrame(operation_metrics)

            # 性能图表
            fig = px.box(df, x="operation", y="duration_ms", title="操作性能分布")
            fig.update_layout(height=400)
            st.plotly_chart(fig, use_container_width=True)

            # 性能统计表
            perf_stats = (
                df.groupby("operation")["duration_ms"]
                .agg(["count", "mean", "median", "std", "min", "max"])
                .round(2)
            )
            perf_stats.columns = ["调用次数", "平均耗时", "中位数", "标准差", "最小值", "最大值"]
            st.dataframe(perf_stats, use_container_width=True)
        else:
            st.info("暂无性能数据")

    def _render_configuration_panel(self):
        """渲染配置面板"""
        st.markdown("**监控配置**:")

        # 告警规则配置
        with st.expander("告警规则配置"):
            rules = self.monitor.alert_rules

            for rule_name, rule in rules.items():
                col1, col2, col3 = st.columns([2, 1, 1])

                with col1:
                    st.markdown(f"**{rule.name}**")
                    st.markdown(f"条件: {rule.metric_name} {rule.condition} {rule.threshold}")

                with col2:
                    enabled = st.checkbox("启用", value=rule.enabled, key=f"rule_{rule_name}")
                    if enabled != rule.enabled:
                        rule.enabled = enabled

                with col3:
                    if st.button("删除", key=f"delete_{rule_name}"):
                        self.monitor.remove_alert_rule(rule_name)
                        st.success(f"已删除规则: {rule_name}")
                        st.experimental_rerun()

        # 添加新规则
        with st.expander("添加新告警规则"):
            with st.form("new_alert_rule"):
                rule_name = st.text_input("规则名称")
                metric_name = st.selectbox(
                    "监控指标",
                    [
                        "migration.deprecation_warnings_per_minute",
                        "migration.compatibility_errors_per_minute",
                        "migration.avg_response_time_ms",
                        "migration.operations_failure_rate",
                    ],
                )
                condition = st.selectbox("条件", [">", "<", ">=", "<=", "=="])
                threshold = st.number_input("阈值", value=0.0)
                level = st.selectbox("告警级别", ["INFO", "WARNING", "ERROR", "CRITICAL"])
                message = st.text_area("告警消息模板", value="指标 {value} 超过阈值")

                if st.form_submit_button("添加规则"):
                    if rule_name and metric_name:
                        from core.monitoring.migration_monitor import AlertLevel, AlertRule

                        new_rule = AlertRule(
                            name=rule_name,
                            metric_name=metric_name,
                            condition=condition,
                            threshold=threshold,
                            level=AlertLevel(level.lower()),
                            message_template=message,
                        )
                        self.monitor.add_alert_rule(new_rule)
                        st.success(f"已添加规则: {rule_name}")
                        st.experimental_rerun()

    def _get_metrics_time_series(self) -> dict[str, list]:
        """获取指标时间序列数据"""
        # 这里应该从监控系统获取历史数据
        # 为演示目的，返回模拟数据
        now = datetime.now()
        timestamps = [now - timedelta(minutes=i * 5) for i in range(12, 0, -1)]

        return {
            "timestamps": timestamps,
            "deprecation_warnings": [10, 8, 12, 6, 4, 3, 2, 1, 1, 0, 0, 0],
            "compatibility_errors": [2, 1, 3, 1, 0, 0, 0, 0, 0, 0, 0, 0],
            "response_times": [450, 420, 480, 380, 350, 320, 300, 280, 260, 240, 220, 200],
        }

    def _get_operation_performance(self) -> list[dict]:
        """获取操作性能数据"""
        # 这里应该从监控系统获取实际数据
        # 为演示目的，返回模拟数据
        return [
            {"operation": "build_snapshot", "duration_ms": 245},
            {"operation": "build_snapshot", "duration_ms": 198},
            {"operation": "analyze_gaps", "duration_ms": 156},
            {"operation": "scan_data_directory", "duration_ms": 89},
            {"operation": "get_meta_manager", "duration_ms": 12},
        ]

    def _estimate_completion_time(self, progress: float) -> str:
        """估算完成时间"""
        if progress >= 95:
            return "即将完成"
        elif progress >= 80:
            return "1-2天"
        elif progress >= 60:
            return "3-5天"
        elif progress >= 40:
            return "1-2周"
        else:
            return "2-4周"


def render_migration_dashboard():
    """渲染迁移监控仪表板"""
    dashboard = MigrationDashboard()
    dashboard.render()


if __name__ == "__main__":
    render_migration_dashboard()

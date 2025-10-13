"""告警中心页面模块"""

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from zinfra.web_performance.contracts.i_refresh_manager import RefreshTrigger
from zinfra.web_performance.optimization_engine import get_unified_optimization_engine
from zui.base.base_page import BasePage


class AlertCenterPage(BasePage):
    """警报中心页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        """初始化告警中心页面"""
        super().__init__(page_name="alert_center", title="告警中心")
        self.metadata = metadata or {}
        self.optimizer = get_unified_optimization_engine()

        self.logger.info("告警中心页面初始化完成")

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "page_name": "alert_center",
            "page_title": "告警中心",
            "description": "系统告警监控和管理",
            "version": "1.0.0",
            "refresh_interval": 10,
        }

    def _initialize(self, **kwargs) -> None:
        """执行页面特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict[str, Any]:
        """执行页面特定的健康检查"""
        return {"page_health": "ok", "alerts_status": "monitoring"}

    def render_content(self) -> None:
        """渲染警报中心主界面"""
        try:
            st.title(self.title)

            # 警报概览
            self._render_alert_overview()

            # 创建标签页
            tab1, tab2, tab3, tab4 = st.tabs([
                "🔔 实时警报",
                "📊 警报统计",
                "⚙️ 规则配置",
                "📋 历史记录",
            ])

            with tab1:
                self._render_realtime_alerts()

            with tab2:
                self._render_alert_statistics()

            with tab3:
                self._render_rule_configuration()

            with tab4:
                self._render_alert_history()

        except Exception as e:
            self.logger.error(f"渲染警报中心页面失败: {e}")
            st.error(f"页面渲染失败: {e!s}")

    def _render_alert_overview(self) -> None:
        """渲染警报概览"""
        try:
            st.subheader("📊 警报概览")

            # 使用缓存加载警报统计数据
            def load_alert_stats():
                return {
                    "active_alerts": 23,
                    "critical_alerts": 3,
                    "today_alerts": 156,
                    "resolved_alerts": 133,
                    "resolution_rate": "85.3%",
                }

            alert_stats = self.optimizer.cached_data_loader(
                "alert_overview",
                load_alert_stats,
                cache_type="alert_data",
            )

            # 警报统计指标
            col1, col2, col3, col4, col5 = st.columns(5)

            with col1:
                st.metric("活跃警报", str(alert_stats["active_alerts"]), "↗️ 5")

            with col2:
                st.metric("严重警报", str(alert_stats["critical_alerts"]), "↗️ 1")

            with col3:
                st.metric("今日警报", str(alert_stats["today_alerts"]), "↗️ 28")

            with col4:
                st.metric("已处理", str(alert_stats["resolved_alerts"]), "↗️ 23")

            with col5:
                st.metric("处理率", alert_stats["resolution_rate"], "↗️ 2.1%")

            # 警报级别分布
            col_left, col_right = st.columns(2)

            with col_left:
                # 警报级别饼图
                alert_levels = {
                    "严重": 3,
                    "警告": 12,
                    "信息": 8,
                    "已处理": 133,
                }

                fig_levels = px.pie(
                    values=list(alert_levels.values()),
                    names=list(alert_levels.keys()),
                    title="警报级别分布",
                    color_discrete_map={
                        "严重": "#ff4444",
                        "警告": "#ffaa00",
                        "信息": "#4488ff",
                        "已处理": "#44aa44",
                    },
                )
                st.plotly_chart(fig_levels, use_container_width=True)

            with col_right:
                # 24小时警报趋势
                hours = list(range(24))
                alert_counts = np.random.poisson(8, 24)

                fig_trend = px.line(
                    x=hours,
                    y=alert_counts,
                    title="24小时警报趋势",
                    labels={"x": "小时", "y": "警报数量"},
                )
                fig_trend.update_traces(line_color="#ff6b6b")
                st.plotly_chart(fig_trend, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染警报概览失败: {e}")
            st.error(f"警报概览显示失败: {e!s}")

    def _render_realtime_alerts(self) -> None:
        """渲染实时警报标签页"""
        try:
            st.subheader("🔔 实时警报监控")

            # 过滤器
            col1, col2, col3, col4 = st.columns(4)

            with col1:
                level_filter = st.selectbox(
                    "警报级别",
                    ["全部", "严重", "警告", "信息"],
                )

            with col2:
                category_filter = st.selectbox(
                    "警报类别",
                    ["全部", "系统", "数据", "交易", "网络", "安全"],
                )

            with col3:
                status_filter = st.selectbox(
                    "处理状态",
                    ["全部", "未处理", "处理中", "已处理", "已忽略"],
                )

            with col4:
                # auto_refresh变量被赋值但从未使用，移除赋值
                # auto_refresh = st.checkbox("自动刷新", value=True)
                _ = st.checkbox("自动刷新", value=True)

            # 实时警报列表
            st.subheader("🚨 当前活跃警报")

            # 使用缓存加载实时警报数据
            def load_active_alerts():
                return [
                    {
                        "时间": "2024-01-15 14:32:15",
                        "级别": "严重",
                        "类别": "系统",
                        "标题": "数据库连接异常",
                        "描述": "主数据库连接超时，影响数据读写操作",
                        "状态": "未处理",
                        "持续时间": "5分钟",
                    },
                    {
                        "时间": "2024-01-15 14:28:42",
                        "级别": "警告",
                        "类别": "数据",
                        "标题": "数据延迟超阈值",
                        "描述": "股票数据更新延迟超过30秒",
                        "状态": "处理中",
                        "持续时间": "9分钟",
                    },
                    {
                        "时间": "2024-01-15 14:25:18",
                        "级别": "严重",
                        "类别": "交易",
                        "标题": "交易信号异常",
                        "描述": "检测到异常交易信号，可能存在策略错误",
                        "状态": "未处理",
                        "持续时间": "12分钟",
                    },
                    {
                        "时间": "2024-01-15 14:20:33",
                        "级别": "警告",
                        "类别": "网络",
                        "标题": "网络延迟增高",
                        "描述": "外部API响应时间超过正常范围",
                        "状态": "处理中",
                        "持续时间": "17分钟",
                    },
                    {
                        "时间": "2024-01-15 14:15:07",
                        "级别": "信息",
                        "类别": "系统",
                        "标题": "定时任务完成",
                        "描述": "日终数据处理任务已完成",
                        "状态": "已处理",
                        "持续时间": "已结束",
                    },
                ]

            active_alerts = self.optimizer.cached_data_loader(
                "active_alerts",
                load_active_alerts,
                cache_type="alert_data",
            )

            # 应用过滤器
            filtered_alerts = active_alerts
            if level_filter != "全部":
                filtered_alerts = [a for a in filtered_alerts if a["级别"] == level_filter]
            if category_filter != "全部":
                filtered_alerts = [a for a in filtered_alerts if a["类别"] == category_filter]
            if status_filter != "全部":
                filtered_alerts = [a for a in filtered_alerts if a["状态"] == status_filter]

            # 显示警报卡片
            for alert in filtered_alerts:
                with st.container():
                    # 根据级别设置颜色
                    if alert["级别"] == "严重":
                        # border_color变量被赋值但从未使用，移除赋值
                        # border_color = "#ff4444"
                        icon = "🔴"
                    elif alert["级别"] == "警告":
                        # border_color变量被赋值但从未使用，移除赋值
                        # border_color = "#ffaa00"
                        icon = "🟡"
                    else:
                        # border_color变量被赋值但从未使用，移除赋值
                        # border_color = "#4488ff"
                        icon = "🔵"

                    # 警报卡片
                    col_icon, col_content, col_actions = st.columns([1, 6, 2])

                    with col_icon:
                        st.markdown(f"<h2>{icon}</h2>", unsafe_allow_html=True)

                    with col_content:
                        st.markdown(f"**{alert['标题']}** ({alert['级别']})")
                        st.caption(f"{alert['时间']} | {alert['类别']} | 持续: {alert['持续时间']}")
                        st.write(alert["描述"])

                        # 状态标签
                        if alert["状态"] == "未处理":
                            st.error(f"状态: {alert['状态']}")
                        elif alert["状态"] == "处理中":
                            st.warning(f"状态: {alert['状态']}")
                        else:
                            st.success(f"状态: {alert['状态']}")

                    with col_actions:
                        if alert["状态"] == "未处理":
                            if st.button("🔧 处理", key=f"handle_{alert['时间']}"):
                                st.success("警报已标记为处理中")
                                # 使用统一刷新管理器，避免频繁刷新
                                self.refresh_manager.refresh_component(
                                    "handle_alert", RefreshTrigger.USER_ACTION,
                                )

                        if st.button("ℹ️ 详情", key=f"detail_{alert['时间']}"):
                            self._show_alert_detail(alert)

                        if st.button("🗑️ 忽略", key=f"ignore_{alert['时间']}"):
                            st.info("警报已忽略")
                            # 使用统一刷新管理器，避免频繁刷新
                            self.refresh_manager.refresh_component(
                                "ignore_alert", RefreshTrigger.USER_ACTION,
                            )

                    st.divider()

            if not filtered_alerts:
                st.info("当前没有符合条件的警报")

        except Exception as e:
            self.logger.error(f"渲染实时警报失败: {e}")
            st.error(f"实时警报显示失败: {e!s}")

    def _render_alert_statistics(self) -> None:
        """渲染警报统计标签页"""
        try:
            st.subheader("📊 警报统计分析")

            # 时间范围选择
            col1, col2 = st.columns(2)

            with col1:
                start_date = st.date_input(
                    "开始日期",
                    value=datetime.now().date() - timedelta(days=7),
                )

            with col2:
                end_date = st.date_input(
                    "结束日期",
                    value=datetime.now().date(),
                )

            # 统计图表
            col_left, col_right = st.columns(2)

            with col_left:
                # 警报趋势图
                dates = pd.date_range(start=start_date, end=end_date, freq="D")
                alert_counts = np.random.poisson(25, len(dates))

                fig_trend = px.line(
                    x=dates,
                    y=alert_counts,
                    title="警报数量趋势",
                    labels={"x": "日期", "y": "警报数量"},
                )
                st.plotly_chart(fig_trend, use_container_width=True)

                # 警报类别分布
                categories = ["系统", "数据", "交易", "网络", "安全"]
                category_counts = np.random.randint(10, 50, len(categories))

                fig_categories = px.bar(
                    x=categories,
                    y=category_counts,
                    title="警报类别分布",
                    labels={"x": "类别", "y": "警报数量"},
                )
                st.plotly_chart(fig_categories, use_container_width=True)

            with col_right:
                # 处理时间分布
                response_times = np.random.exponential(15, 100)  # 平均15分钟

                fig_response = px.histogram(
                    x=response_times,
                    title="警报处理时间分布",
                    labels={"x": "处理时间(分钟)", "y": "频次"},
                    nbins=20,
                )
                st.plotly_chart(fig_response, use_container_width=True)

                # 警报级别时间分布
                hours = list(range(24))
                critical_alerts = np.random.poisson(1, 24)
                warning_alerts = np.random.poisson(3, 24)
                info_alerts = np.random.poisson(4, 24)

                fig_hourly = go.Figure()
                fig_hourly.add_trace(go.Scatter(
                    x=hours, y=critical_alerts,
                    mode="lines+markers", name="严重",
                    line=dict(color="red"),
                ))
                fig_hourly.add_trace(go.Scatter(
                    x=hours, y=warning_alerts,
                    mode="lines+markers", name="警告",
                    line=dict(color="orange"),
                ))
                fig_hourly.add_trace(go.Scatter(
                    x=hours, y=info_alerts,
                    mode="lines+markers", name="信息",
                    line=dict(color="blue"),
                ))
                fig_hourly.update_layout(
                    title="24小时警报级别分布",
                    xaxis_title="小时",
                    yaxis_title="警报数量",
                )
                st.plotly_chart(fig_hourly, use_container_width=True)

            # 详细统计表格
            st.subheader("📋 详细统计数据")

            stats_data = [
                {"指标": "总警报数", "今日": 156, "昨日": 142, "变化": "+9.9%"},
                {"指标": "严重警报", "今日": 3, "昨日": 5, "变化": "-40.0%"},
                {"指标": "警告警报", "今日": 45, "昨日": 38, "变化": "+18.4%"},
                {"指标": "信息警报", "今日": 108, "昨日": 99, "变化": "+9.1%"},
                {"指标": "平均处理时间", "今日": "12.5分钟", "昨日": "15.2分钟", "变化": "-17.8%"},
                {"指标": "处理率", "今日": "85.3%", "昨日": "82.1%", "变化": "+3.9%"},
            ]

            df_stats = pd.DataFrame(stats_data)
            st.dataframe(df_stats, use_container_width=True)

            # 热力图 - 警报分布
            st.subheader("🔥 警报热力图")

            # 生成模拟热力图数据
            categories = ["系统", "数据", "交易", "网络", "安全"]
            hours = list(range(24))

            heatmap_data = np.random.poisson(3, (len(categories), len(hours)))

            fig_heatmap = px.imshow(
                heatmap_data,
                x=hours,
                y=categories,
                title="警报类别-时间热力图",
                labels={"x": "小时", "y": "类别", "color": "警报数量"},
                color_continuous_scale="Reds",
            )
            st.plotly_chart(fig_heatmap, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染警报统计失败: {e}")
            st.error(f"警报统计显示失败: {e!s}")

    def _render_rule_configuration(self) -> None:
        """渲染规则配置标签页"""
        try:
            st.subheader("⚙️ 警报规则配置")

            # 规则管理
            col1, col2 = st.columns([2, 1])

            with col1:
                # 现有规则列表
                st.subheader("📋 现有规则")

                rules_data = [
                    {
                        "规则名称": "数据库连接监控",
                        "类别": "系统",
                        "级别": "严重",
                        "条件": "连接超时 > 30秒",
                        "状态": "启用",
                        "创建时间": "2024-01-01",
                    },
                    {
                        "规则名称": "数据延迟警报",
                        "类别": "数据",
                        "级别": "警告",
                        "条件": "数据延迟 > 30秒",
                        "状态": "启用",
                        "创建时间": "2024-01-02",
                    },
                    {
                        "规则名称": "交易异常检测",
                        "类别": "交易",
                        "级别": "严重",
                        "条件": "异常交易信号",
                        "状态": "启用",
                        "创建时间": "2024-01-03",
                    },
                    {
                        "规则名称": "网络延迟监控",
                        "类别": "网络",
                        "级别": "警告",
                        "条件": "API响应时间 > 5秒",
                        "状态": "禁用",
                        "创建时间": "2024-01-04",
                    },
                ]

                for rule in rules_data:
                    with st.container():
                        col_name, col_status, col_actions = st.columns([4, 1, 2])

                        with col_name:
                            status_icon = "🟢" if rule["状态"] == "启用" else "🔴"
                            st.write(f"{status_icon} **{rule['规则名称']}** ({rule['级别']})")
                            st.caption(f"{rule['类别']} | {rule['条件']}")
                            st.caption(f"创建时间: {rule['创建时间']}")

                        with col_status:
                            st.write(rule["状态"])

                        with col_actions:
                            col_edit, col_toggle = st.columns(2)

                            with col_edit:
                                if st.button("✏️", key=f"edit_rule_{rule['规则名称']}"):
                                    self._show_edit_rule_dialog(rule)

                            with col_toggle:
                                action = "禁用" if rule["状态"] == "启用" else "启用"
                                if st.button("🔄", key=f"toggle_rule_{rule['规则名称']}"):
                                    st.success(f"规则已{action}")
                                    # 使用统一刷新管理器，避免频繁刷新
                                    self.refresh_manager.refresh_component(
                                        "toggle_rule", RefreshTrigger.USER_ACTION,
                                    )

                        st.divider()

            with col2:
                # 快速操作
                st.subheader("⚡ 快速操作")

                if st.button("➕ 新建规则", type="primary"):
                    self._show_create_rule_dialog()

                if st.button("📥 导入规则"):
                    st.info("导入规则功能")

                if st.button("📤 导出规则"):
                    st.success("规则已导出")

                if st.button("🔄 批量启用"):
                    st.success("所有规则已启用")

                if st.button("⏸️ 批量禁用"):
                    st.warning("所有规则已禁用")

                # 规则统计
                st.subheader("📊 规则统计")

                st.metric("总规则数", "12")
                st.metric("启用规则", "9")
                st.metric("禁用规则", "3")
                st.metric("今日触发", "156")

            # 规则模板
            st.subheader("📝 规则模板")

            templates = [
                {
                    "名称": "系统资源监控",
                    "描述": "监控CPU、内存、磁盘使用率",
                    "类别": "系统",
                },
                {
                    "名称": "数据质量检查",
                    "描述": "检查数据完整性和准确性",
                    "类别": "数据",
                },
                {
                    "名称": "交易风险控制",
                    "描述": "监控交易风险指标",
                    "类别": "交易",
                },
                {
                    "名称": "网络连接监控",
                    "描述": "监控网络连接状态和延迟",
                    "类别": "网络",
                },
            ]

            col_templates = st.columns(2)

            for i, template in enumerate(templates):
                with col_templates[i % 2], st.container():
                    st.write(f"**{template['名称']}**")
                    st.caption(template["描述"])
                    st.caption(f"类别: {template['类别']}")

                    if st.button("使用模板", key=f"template_{i}"):
                        st.info(f"正在使用模板: {template['名称']}")

                    st.divider()

        except Exception as e:
            self.logger.error(f"渲染规则配置失败: {e}")
            st.error(f"规则配置显示失败: {e!s}")

    def _render_alert_history(self) -> None:
        """渲染警报历史标签页"""
        try:
            st.subheader("📋 警报历史记录")

            # 搜索和过滤
            col1, col2, col3, col4 = st.columns(4)

            with col1:
                search_text = st.text_input("搜索关键词", placeholder="输入搜索内容")

            with col2:
                # date_range变量被赋值但从未使用，移除赋值
                # date_range = st.date_input(
                _ = st.date_input(
                    "日期范围",
                    value=(datetime.now().date() - timedelta(days=7), datetime.now().date()),
                )

            with col3:
                level_filter = st.selectbox(
                    "警报级别",
                    ["全部", "严重", "警告", "信息"],
                )

            with col4:
                category_filter = st.selectbox(
                    "警报类别",
                    ["全部", "系统", "数据", "交易", "网络", "安全"],
                )

            # 历史记录表格
            st.subheader("📊 历史记录")

            # 生成模拟历史数据
            history_data = []
            for i in range(50):
                history_data.append({
                    "时间": (datetime.now() - timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S"),
                    "级别": np.random.choice(["严重", "警告", "信息"], p=[0.1, 0.3, 0.6]),
                    "类别": np.random.choice(["系统", "数据", "交易", "网络", "安全"]),
                    "标题": f"警报事件 {i+1}",
                    "描述": f"这是第 {i+1} 个警报事件的描述信息",
                    "状态": np.random.choice(["已处理", "已忽略"], p=[0.8, 0.2]),
                    "处理时间": f"{np.random.randint(1, 60)}分钟",
                    "处理人": np.random.choice(["系统管理员", "运维工程师", "数据分析师"]),
                })

            # 应用过滤器
            filtered_history = history_data
            if search_text:
                filtered_history = [h for h in filtered_history
                                  if search_text.lower() in h["标题"].lower()
                                  or search_text.lower() in h["描述"].lower()]

            if level_filter != "全部":
                filtered_history = [h for h in filtered_history if h["级别"] == level_filter]

            if category_filter != "全部":
                filtered_history = [h for h in filtered_history if h["类别"] == category_filter]

            # 分页显示
            items_per_page = 10
            total_items = len(filtered_history)
            total_pages = (total_items - 1) // items_per_page + 1

            if total_pages > 1:
                page = st.selectbox("页码", range(1, total_pages + 1))
                start_idx = (page - 1) * items_per_page
                end_idx = min(start_idx + items_per_page, total_items)
                page_data = filtered_history[start_idx:end_idx]
            else:
                page_data = filtered_history

            # 显示历史记录
            if page_data:
                df_history = pd.DataFrame(page_data)
                st.dataframe(df_history, use_container_width=True)

                # 显示分页信息
                if total_pages > 1:
                    st.caption(f"显示第 {start_idx + 1}-{end_idx} 条，共 {total_items} 条记录")
            else:
                st.info("没有找到符合条件的历史记录")

            # 导出功能
            col1, col2, col3 = st.columns(3)

            with col1:
                if st.button("📤 导出Excel"):
                    st.success("历史记录已导出为Excel文件")

            with col2:
                if st.button("📋 导出CSV"):
                    st.success("历史记录已导出为CSV文件")

            with col3:
                if st.button("🗑️ 清理历史"):
                    st.warning("历史记录清理功能")

            # 统计信息
            st.subheader("📊 历史统计")

            col1, col2, col3, col4 = st.columns(4)

            with col1:
                st.metric("总记录数", len(history_data))

            with col2:
                processed_count = len([h for h in history_data if h["状态"] == "已处理"])
                st.metric("已处理", processed_count)

            with col3:
                ignored_count = len([h for h in history_data if h["状态"] == "已忽略"])
                st.metric("已忽略", ignored_count)

            with col4:
                avg_time = np.mean([int(h["处理时间"].replace("分钟", "")) for h in history_data])
                st.metric("平均处理时间", f"{avg_time:.1f}分钟")

        except Exception as e:
            self.logger.error(f"渲染警报历史失败: {e}")
            st.error(f"警报历史显示失败: {e!s}")

    def _show_alert_detail(self, alert: dict[str, Any]) -> None:
        """显示警报详情对话框"""
        try:
            with st.expander(f"警报详情: {alert['标题']}", expanded=True):
                col1, col2 = st.columns(2)

                with col1:
                    st.write("**基本信息**")
                    st.write(f"时间: {alert['时间']}")
                    st.write(f"级别: {alert['级别']}")
                    st.write(f"类别: {alert['类别']}")
                    st.write(f"状态: {alert['状态']}")
                    st.write(f"持续时间: {alert['持续时间']}")

                with col2:
                    st.write("**详细描述**")
                    st.write(alert["描述"])

                    st.write("**建议操作**")
                    if alert["级别"] == "严重":
                        st.error("立即处理此警报")
                    elif alert["级别"] == "警告":
                        st.warning("建议尽快处理")
                    else:
                        st.info("可稍后处理")

                # 处理记录
                st.write("**处理记录**")
                st.write("暂无处理记录")

        except Exception as e:
            self.logger.error(f"显示警报详情失败: {e}")
            st.error(f"警报详情显示失败: {e!s}")

    def _show_create_rule_dialog(self) -> None:
        """显示创建规则对话框"""
        try:
            with st.form("create_rule_form"):
                st.subheader("➕ 创建新规则")

                rule_name = st.text_input("规则名称", placeholder="输入规则名称")
                # rule_description变量被赋值但从未使用，移除赋值
                # rule_description = st.text_area("规则描述", placeholder="输入规则描述")
                _ = st.text_area("规则描述", placeholder="输入规则描述")

                col1, col2 = st.columns(2)

                with col1:
                    # rule_category变量被赋值但从未使用，移除赋值
                    # rule_category = st.selectbox(
                    _ = st.selectbox(
                        "警报类别",
                        ["系统", "数据", "交易", "网络", "安全"],
                    )

                    # rule_level变量被赋值但从未使用，移除赋值
                    # rule_level = st.selectbox(
                    _ = st.selectbox(
                        "警报级别",
                        ["信息", "警告", "严重"],
                    )

                with col2:
                    rule_condition = st.text_area(
                        "触发条件",
                        placeholder="输入触发条件表达式",
                    )

                    # rule_action变量被赋值但从未使用，移除赋值
                    # rule_action = st.multiselect(
                    _ = st.multiselect(
                        "触发动作",
                        ["发送邮件", "发送短信", "推送通知", "记录日志", "执行脚本"],
                    )

                # 高级设置
                with st.expander("高级设置"):
                    col1, col2 = st.columns(2)

                    with col1:
                        # check_interval变量被赋值但从未使用，移除赋值
                        # check_interval = st.number_input("检查间隔(秒)", min_value=1, value=60)
                        _ = st.number_input("检查间隔(秒)", min_value=1, value=60)
                        # max_alerts变量被赋值但从未使用，移除赋值
                        # max_alerts = st.number_input("最大警报数", min_value=1, value=10)
                        _ = st.number_input("最大警报数", min_value=1, value=10)

                    with col2:
                        # cooldown_period变量被赋值但从未使用，移除赋值
                        # cooldown_period = st.number_input("冷却期(分钟)", min_value=0, value=5)
                        _ = st.number_input("冷却期(分钟)", min_value=0, value=5)
                        # auto_resolve变量被赋值但从未使用，移除赋值
                        # auto_resolve = st.checkbox("自动解决", value=False)
                        _ = st.checkbox("自动解决", value=False)

                submitted = st.form_submit_button("创建规则", type="primary")

                if submitted:
                    if rule_name and rule_condition:
                        st.success(f"规则 '{rule_name}' 创建成功！")
                        st.rerun()
                    else:
                        st.error("请填写规则名称和触发条件")

        except Exception as e:
            self.logger.error(f"创建规则对话框失败: {e}")
            st.error(f"创建规则失败: {e!s}")

    def _show_edit_rule_dialog(self, rule: dict[str, Any]) -> None:
        """显示编辑规则对话框"""
        try:
            with st.expander(f"编辑规则: {rule['规则名称']}", expanded=True):
                st.write("**当前规则信息**")
                st.write(f"名称: {rule['规则名称']}")
                st.write(f"类别: {rule['类别']}")
                st.write(f"级别: {rule['级别']}")
                st.write(f"条件: {rule['条件']}")
                st.write(f"状态: {rule['状态']}")

                st.write("**编辑功能**")
                st.info("规则编辑功能正在开发中...")

        except Exception as e:
            self.logger.error(f"编辑规则对话框失败: {e}")
            st.error(f"编辑规则失败: {e!s}")

    def _get_mock_alert_manager(self):
        """获取模拟警报管理器"""
        class MockAlertManager:
            def get_active_alerts(self):
                return {
                    "total": 23,
                    "critical": 3,
                    "warning": 12,
                    "info": 8,
                }

            def get_alert_history(self, days=7):
                return []

            def get_alert_rules(self):
                return []

        return MockAlertManager()


# 兼容旧入口的警报中心渲染函数
def render_alert_center() -> None:
    """兼容旧入口的警报中心渲染函数
    """
    page = AlertCenterPage()
    page.render()


# 导出
__all__ = ["AlertCenterPage", "render_alert_center"]

"""告警中心页面模块"""

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from zinfra.web_performance.optimization_engine import get_unified_optimization_engine
from zui.base.base_page import BasePage

# 忽略导入错误的类型检查
# pyright: reportMissingImports=false


class AlertCenterPage(BasePage):
    """警报中心页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        """初始化告警中心页面"""
        super().__init__(page_name="alert_center", title="告警中心")
        self.metadata = metadata or {}
        self.optimizer = get_unified_optimization_engine()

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
            tab1, tab2, tab3, tab4 = st.tabs(
                [
                    "🔔 实时警报",
                    "📊 警报统计",
                    "⚙️ 规则配置",
                    "📋 历史记录",
                ]
            )

            with tab1:
                st.write("实时警报功能")

            with tab2:
                st.write("警报统计功能")

            with tab3:
                st.write("规则配置功能")

            with tab4:
                st.write("历史记录功能")

        except Exception as e:
            st.error(f"页面渲染失败: {e!s}")

    def _render_metrics_grid(
        self, title: str | None, metrics_data: list[dict], num_columns: int = 4
    ) -> None:
        """数据驱动的指标网格渲染方法

        Args:
            title: 指标网格标题
            metrics_data: 指标数据列表，每个元素包含 label, value, delta, delta_color 等字段
            num_columns: 列数
        """
        if title:
            st.subheader(title)

        # 创建列布局
        columns = st.columns(num_columns)

        for i, metric in enumerate(metrics_data):
            col_index = i % num_columns
            with columns[col_index]:
                st.metric(
                    label=metric["label"],
                    value=metric["value"],
                    delta=metric.get("delta"),
                    delta_color=metric.get("delta_color", "normal"),
                )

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

            # 修复cached_data_loader调用
            alert_stats = self.optimizer.cached_data_loader("alert_overview")

            # 警报统计指标 - 数据驱动配置
            alert_overview_metrics = [
                {
                    "label": "活跃警报",
                    "value": str(alert_stats["active_alerts"]),
                    "delta": "↗️ 5",
                },
                {
                    "label": "严重警报",
                    "value": str(alert_stats["critical_alerts"]),
                    "delta": "↗️ 1",
                },
                {
                    "label": "今日警报",
                    "value": str(alert_stats["today_alerts"]),
                    "delta": "↗️ 28",
                },
                {
                    "label": "已处理",
                    "value": str(alert_stats["resolved_alerts"]),
                    "delta": "↗️ 23",
                },
                {
                    "label": "处理率",
                    "value": alert_stats["resolution_rate"],
                    "delta": "↗️ 2.1%",
                },
            ]

            self._render_metrics_grid(
                title=None,  # 已在上级容器中有标题
                metrics_data=alert_overview_metrics,
                num_columns=5,
            )

            # 警报级别分布 - 数据驱动配置
            chart_layout_config = [
                {"width_ratio": 1, "chart_type": "pie"},
                {"width_ratio": 1, "chart_type": "line"},
            ]

            chart_cols = st.columns([config["width_ratio"] for config in chart_layout_config])

            with chart_cols[0]:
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

            with chart_cols[1]:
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
            st.error(f"警报概览显示失败: {e!s}")

    def _render_24h_alert_trend(self) -> None:
        """渲染24小时警报趋势"""
        st.write("24小时警报趋势图表")

    def _render_real_time_alert_list(self) -> None:
        """渲染实时警报列表"""
        st.write("实时警报列表")

    def _render_weekly_alert_trend(self) -> None:
        """渲染周警报趋势"""
        st.write("周警报趋势图表")

    def _render_alert_type_distribution(self) -> None:
        """渲染警报类型分布"""
        st.write("警报类型分布图表")

    def _render_alert_statistics(self) -> None:
        """渲染警报统计分析"""
        try:
            st.subheader("📈 警报统计分析")

            # 统计概览 - 使用数据驱动的指标网格
            stats_overview_data = [
                {
                    "label": "本周警报",
                    "value": "1,234",
                    "delta": "+156",
                    "help": "本周总警报数量",
                },
                {
                    "label": "平均响应时间",
                    "value": "2.3分钟",
                    "delta": "-0.5分钟",
                    "help": "警报平均响应时间",
                },
                {
                    "label": "误报率",
                    "value": "12.5%",
                    "delta": "-2.1%",
                    "help": "误报警报占比",
                },
                {
                    "label": "自动处理率",
                    "value": "67.8%",
                    "delta": "+5.2%",
                    "help": "自动处理警报占比",
                },
            ]

            self._render_metrics_grid(
                title="统计概览",
                metrics_data=stats_overview_data,
                num_columns=4,
            )

            # 警报趋势分析
            st.subheader("📊 警报趋势分析")

            # 创建两列布局 - 数据驱动配置
            trend_analysis_config = [
                {"width_ratio": 1, "content_type": "weekly_trend"},
                {"width_ratio": 1, "content_type": "type_distribution"},
            ]

            trend_cols = st.columns([config["width_ratio"] for config in trend_analysis_config])

            with trend_cols[0]:
                self._render_weekly_alert_trend()

            with trend_cols[1]:
                self._render_alert_type_distribution()

            # 警报源分析
            st.subheader("🔍 警报源分析")

            # 警报源统计 - 使用数据驱动的指标网格
            alert_source_data = [
                {
                    "label": "交易系统",
                    "value": "45%",
                    "help": "来自交易系统的警报占比",
                },
                {
                    "label": "风控系统",
                    "value": "28%",
                    "help": "来自风控系统的警报占比",
                },
                {
                    "label": "数据服务",
                    "value": "18%",
                    "help": "来自数据服务的警报占比",
                },
                {
                    "label": "其他",
                    "value": "9%",
                    "help": "其他来源的警报占比",
                },
            ]

            self._render_metrics_grid(
                title=None,  # 已在上级容器中有标题
                metrics_data=alert_source_data,
                num_columns=4,
            )

        except Exception as e:
            st.error(f"警报统计显示失败: {e!s}")

    def _render_rule_configuration(self) -> None:
        """渲染规则配置"""
        try:
            st.subheader("⚙️ 警报规则配置")

            # 规则概览 - 使用数据驱动的指标网格
            rule_overview_data = [
                {
                    "label": "活跃规则",
                    "value": "45",
                    "help": "当前活跃的警报规则数量",
                },
                {
                    "label": "暂停规则",
                    "value": "8",
                    "help": "暂时停用的警报规则数量",
                },
                {
                    "label": "自定义规则",
                    "value": "23",
                    "help": "用户自定义的警报规则数量",
                },
                {
                    "label": "系统规则",
                    "value": "22",
                    "help": "系统预设的警报规则数量",
                },
            ]

            self._render_metrics_grid(
                title="规则概览",
                metrics_data=rule_overview_data,
                num_columns=4,
            )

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

        except Exception as e:
            st.error(f"规则配置显示失败: {e!s}")

    def _render_alert_history(self) -> None:
        """渲染警报历史标签页"""
        try:
            st.subheader("📋 警报历史记录")

            # 搜索和过滤 - 数据驱动配置
            filter_config = [
                {
                    "width_ratio": 1,
                    "filter_type": "search",
                    "label": "搜索关键词",
                    "placeholder": "输入搜索内容",
                },
                {"width_ratio": 1, "filter_type": "date", "label": "日期范围"},
                {
                    "width_ratio": 1,
                    "filter_type": "select",
                    "label": "警报级别",
                    "options": ["全部", "严重", "警告", "信息"],
                },
                {
                    "width_ratio": 1,
                    "filter_type": "select",
                    "label": "警报类别",
                    "options": ["全部", "系统", "数据", "交易", "网络", "安全"],
                },
            ]

            filter_cols = st.columns([config["width_ratio"] for config in filter_config])

            with filter_cols[0]:
                search_text = st.text_input("搜索关键词", placeholder="输入搜索内容")

            with filter_cols[1]:
                _ = st.date_input(
                    "日期范围",
                    value=(datetime.now().date() - timedelta(days=7), datetime.now().date()),
                )

            with filter_cols[2]:
                level_filter = st.selectbox(
                    "警报级别",
                    ["全部", "严重", "警告", "信息"],
                )

            with filter_cols[3]:
                category_filter = st.selectbox(
                    "警报类别",
                    ["全部", "系统", "数据", "交易", "网络", "安全"],
                )

            # 历史记录表格
            st.subheader("📊 历史记录")

            # 生成模拟历史数据
            history_data = []
            for i in range(50):
                history_data.append(
                    {
                        "时间": (datetime.now() - timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S"),
                        "级别": np.random.choice(["严重", "警告", "信息"], p=[0.1, 0.3, 0.6]),
                        "类别": np.random.choice(["系统", "数据", "交易", "网络", "安全"]),
                        "标题": f"警报事件 {i + 1}",
                        "描述": f"这是第 {i + 1} 个警报事件的描述信息",
                        "状态": np.random.choice(["已处理", "已忽略"], p=[0.8, 0.2]),
                        "处理时间": f"{np.random.randint(1, 60)}分钟",
                        "处理人": np.random.choice(["系统管理员", "运维工程师", "数据分析师"]),
                    }
                )

            # 应用过滤器
            filtered_history = history_data
            if search_text:
                filtered_history = [
                    h
                    for h in filtered_history
                    if search_text.lower() in h["标题"].lower()
                    or search_text.lower() in h["描述"].lower()
                ]

            if level_filter != "全部":
                filtered_history = [h for h in filtered_history if h["级别"] == level_filter]

            if category_filter != "全部":
                filtered_history = [h for h in filtered_history if h["类别"] == category_filter]

            # 分页显示
            items_per_page = 10
            total_items = len(filtered_history)
            total_pages = (total_items - 1) // items_per_page + 1

            # 初始化 start_idx 和 end_idx
            start_idx = 0
            end_idx = min(items_per_page, total_items)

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

            # 导出功能 - 数据驱动配置
            export_config = [
                {
                    "width_ratio": 1,
                    "action_type": "export_excel",
                    "label": "📤 导出Excel",
                    "message": "历史记录已导出为Excel文件",
                },
                {
                    "width_ratio": 1,
                    "action_type": "export_csv",
                    "label": "📋 导出CSV",
                    "message": "历史记录已导出为CSV文件",
                },
                {
                    "width_ratio": 1,
                    "action_type": "clear_history",
                    "label": "🗑️ 清理历史",
                    "message": "历史记录清理功能",
                },
            ]

            export_cols = st.columns([config["width_ratio"] for config in export_config])

            with export_cols[0]:
                if st.button("📤 导出Excel"):
                    st.success("历史记录已导出为Excel文件")

            with export_cols[1]:
                if st.button("📋 导出CSV"):
                    st.success("历史记录已导出为CSV文件")

            with export_cols[2]:
                if st.button("🗑️ 清理历史"):
                    st.warning("历史记录清理功能")

            # 统计信息 - 数据驱动配置
            history_stats_data = [
                {
                    "label": "总记录数",
                    "value": len(history_data),
                },
                {
                    "label": "已处理",
                    "value": len([h for h in history_data if h["状态"] == "已处理"]),
                },
                {
                    "label": "已忽略",
                    "value": len([h for h in history_data if h["状态"] == "已忽略"]),
                },
                {
                    "label": "平均处理时间",
                    "value": "{}分钟".format(
                        round(
                            np.mean(
                                [int(item["处理时间"].replace("分钟", "")) for item in history_data]
                            ),
                            1,
                        )
                    ),
                },
            ]

            self._render_metrics_grid(
                title=None,  # 已在上级容器中有标题
                metrics_data=history_stats_data,
                num_columns=4,
            )

        except Exception as e:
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
            st.error(f"警报详情显示失败: {e!s}")

    def _show_create_rule_dialog(self) -> None:
        """显示创建规则对话框"""
        try:
            with st.form("create_rule_form"):
                st.subheader("➕ 创建新规则")

                rule_name = st.text_input("规则名称", placeholder="输入规则名称")
                _ = st.text_area("规则描述", placeholder="输入规则描述")

                col1, col2 = st.columns(2)

                with col1:
                    _ = st.selectbox(
                        "警报类别",
                        ["系统", "数据", "交易", "网络", "安全"],
                    )

                    _ = st.selectbox(
                        "警报级别",
                        ["信息", "警告", "严重"],
                    )

                with col2:
                    rule_condition = st.text_area(
                        "触发条件",
                        placeholder="输入触发条件表达式",
                    )

                    _ = st.multiselect(
                        "触发动作",
                        ["发送邮件", "发送短信", "推送通知", "记录日志", "执行脚本"],
                    )

                # 高级设置
                with st.expander("高级设置"):
                    col1, col2 = st.columns(2)

                    with col1:
                        _ = st.number_input("检查间隔(秒)", min_value=1, value=60)
                        _ = st.number_input("最大警报数", min_value=1, value=10)

                    with col2:
                        _ = st.number_input("冷却期(分钟)", min_value=0, value=5)
                        _ = st.checkbox("自动解决", value=False)

                submitted = st.form_submit_button("创建规则", type="primary")

                if submitted:
                    if rule_name and rule_condition:
                        st.success(f"规则 '{rule_name}' 创建成功！")
                        st.rerun()
                    else:
                        st.error("请填写规则名称和触发条件")

        except Exception as e:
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
            st.error(f"编辑规则失败: {e!s}")


# Page Factory兼容的render函数
def render_alert_center():
    """渲染告警中心页面（Page Factory入口）"""
    page = AlertCenterPage()
    page.render_content()

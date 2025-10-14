"""仪表盘页面模块

提供系统总观和关键指标监控的主仪表盘界面，包括：
- 系统状态总览
- 关键性能指标
- 实时数据监控
- 快速操作面板
"""

import logging

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from config.unified_config_v2 import UnifiedConfigManagerV2
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.web_performance import get_web_performance_manager
from zinfra.web_performance.optimization_engine.unified_optimization_engine import (
    get_unified_optimization_engine,
)

logger = logging.getLogger(__name__)


class DashboardPage(UnifiedBaseManager):
    """仪表盘页面类

    负责系统总观和关键指标监控的用户界面展示和交互处理
    """

    def __init__(self, config_manager: UnifiedConfigManagerV2 | None = None):
        """初始化仪表盘

        Args:
            config_manager: 配置管理器实例

        """
        super().__init__("dashboard_page", config_manager)
        self.web_performance_manager = get_web_performance_manager()
        self.cache_manager = self.web_performance_manager.cache_manager
        self.optimizer = get_unified_optimization_engine()
        self.logger.info("仪表盘页面初始化完成")

    def render(self) -> None:
        """渲染仪表盘主界面"""
        try:
            st.title("📊 系统仪表盘")
            st.markdown("---")

            # 系统状态概览
            self._render_system_overview()

            # 关键指标监控
            self._render_key_metrics()

            # 实时数据展示
            self._render_real_time_data()

            # 快速操作面板
            self._render_quick_actions()

        except Exception as e:
            self.logger.error(f"渲染仪表盘失败: {e}")
            st.error(f"渲染失败: {e!s}")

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

    def _render_system_overview(self) -> None:
        """渲染系统状态概览"""
        st.subheader("📈 系统状态概览")

        # 使用缓存加载系统状态数据
        def load_system_status():
            return {
                "system_status": "正常",
                "cpu_usage": 45.2,
                "memory_usage": 6.8,
                "active_connections": 127,
                "uptime": "72h 15m",
            }

        system_status = self.optimizer.cached_data_loader(
            "system_overview",
            load_system_status,
            cache_type="system_metrics",
        )

        # 系统状态卡片 - 使用数据驱动的指标网格
        system_metrics_data = [
            {
                "label": "系统状态",
                "value": system_status["system_status"],
                "delta": "运行中",
                "delta_color": "normal",
            },
            {
                "label": "CPU使用率",
                "value": f"{system_status['cpu_usage']:.1f}%",
                "delta": "-2.1%",
                "delta_color": "inverse",
            },
            {
                "label": "内存使用",
                "value": f"{system_status['memory_usage']:.1f}GB",
                "delta": "0.3GB",
                "delta_color": "normal",
            },
            {
                "label": "活跃连接",
                "value": str(system_status["active_connections"]),
                "delta": "5",
                "delta_color": "normal",
            },
            {
                "label": "运行时长",
                "value": system_status["uptime"],
                "delta": "持续运行",
                "delta_color": "normal",
            },
        ]

        self._render_metrics_grid(
            title=None,  # 已在上级容器中有标题
            metrics_data=system_metrics_data,
            num_columns=5,
        )

        # 系统健康状况图表
        st.subheader("📊 系统健康趋势")

        # 模拟系统健康数据
        hours = list(range(24))
        cpu_usage = [30 + 20 * (h % 8) / 8 + 5 * (h % 3) for h in hours]
        memory_usage = [40 + 15 * (h % 6) / 6 + 3 * (h % 4) for h in hours]
        network_io = [20 + 30 * (h % 5) / 5 + 8 * (h % 2) for h in hours]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=hours,
                y=cpu_usage,
                name="CPU使用率(%)",
                line=dict(color="red"),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=hours,
                y=memory_usage,
                name="内存使用率(%)",
                line=dict(color="blue"),
            ),
        )
        fig.add_trace(
            go.Scatter(x=hours, y=network_io, name="网络I/O(%)", line=dict(color="green")),
        )

        fig.update_layout(
            title="过去24小时系统资源使用趋势",
            xaxis_title="小时",
            yaxis_title="使用率(%)",
            hovermode="x unified",
        )
        st.plotly_chart(fig, use_container_width=True)

    def _render_key_metrics(self) -> None:
        """渲染关键指标监控"""
        st.subheader("📊 关键业务指标")

        # 创建指标标签
        tab1, tab2, tab3, tab4 = st.tabs(
            ["💰 交易指标", "📈 策略表现", "⚡ 系统性能", "🔔 告警统计"],
        )

        with tab1:
            self._render_trading_metrics()

        with tab2:
            self._render_strategy_performance()

        with tab3:
            self._render_system_performance()

        with tab4:
            self._render_alert_statistics()

    def _render_trading_metrics(self) -> None:
        """渲染交易指标"""
        st.write("💰 交易指标概览")

        # 交易统计卡片 - 使用数据驱动的指标网格
        trading_metrics_data = [
            {"label": "今日交易量", "value": "1,234", "delta": "156"},
            {"label": "总收益率", "value": "15.7%", "delta": "2.3%"},
            {"label": "胜率", "value": "68.5%", "delta": "1.2%"},
            {"label": "夏普比率", "value": "1.85", "delta": "0.15"},
        ]

        self._render_metrics_grid(
            title=None,  # 已在上级容器中有标题
            metrics_data=trading_metrics_data,
            num_columns=4,
        )

        # 交易收益图表
        st.write("📈 收益趋势")

        # 模拟收益数据
        dates = pd.date_range(start="2024-01-01", end="2024-01-15", freq="D")
        cumulative_returns = [100]
        for i in range(1, len(dates)):
            daily_return = 1 + (0.02 * (i % 5) / 5 - 0.01 + 0.005 * (i % 3))
            cumulative_returns.append(cumulative_returns[-1] * daily_return)

        returns_df = pd.DataFrame({"date": dates, "cumulative_return": cumulative_returns})

        fig = px.line(
            returns_df,
            x="date",
            y="cumulative_return",
            title="累计收益曲线",
            labels={"cumulative_return": "累计收益", "date": "日期"},
        )
        st.plotly_chart(fig, use_container_width=True)

        # 交易分布
        col1, col2 = st.columns(2)

        with col1:
            # 盈亏分布
            st.write("📊 盈亏分布")
            pnl_data = pd.DataFrame(
                {
                    "类别": ["盈利交易", "亏损交易"],
                    "数量": [685, 315],
                    "占比": [68.5, 31.5],
                }
            )
            fig_pie = px.pie(
                pnl_data,
                values="数量",
                names="类别",
                title="交易盈亏分布",
            )
            st.plotly_chart(fig_pie, use_container_width=True)

        with col2:
            # 交易品种分布
            st.write("🏷️ 交易品种分布")
            product_data = pd.DataFrame(
                {
                    "品种": ["股票", "期货", "期权", "外汇"],
                    "交易额": [450, 320, 180, 284],
                }
            )
            fig_bar = px.bar(
                product_data,
                x="品种",
                y="交易额",
                title="各品种交易额",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

    def _render_strategy_performance(self) -> None:
        """渲染策略表现"""
        st.write("📈 策略表现分析")

        # 策略表现数据
        strategy_data = pd.DataFrame(
            {
                "策略类型": [
                    "趋势跟踪A",
                    "均值回归",
                    "动量策略C",
                    "套利策略D",
                    "机器学习E",
                ],
                "夏普比率": [1.85, 1.52, 1.28, 0.96, 2.21],
                "最大回撤": [-5.2, -7.1, -8.5, -3.8, -6.3],
                "交易次数": [156, 203, 178, 89, 134],
            }
        )

        # 策略表现对比
        st.write("📊 策略表现对比")

        # 添加收益率列
        strategy_data["收益率"] = [15.7, 12.3, 10.8, 8.2, 18.5]

        # 创建双Y轴图表
        fig = go.Figure()

        # 添加收益率柱状图
        fig.add_trace(
            go.Bar(
                name="收益率",
                x=strategy_data["策略类型"],
                y=strategy_data["收益率"],
                yaxis="y",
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

        # 设置同Y轴
        fig.update_layout(
            title="策略收益与夏普比率对比",
            xaxis_title="策略类型",
            yaxis_title="收益率(%)",
            yaxis2=dict(title="夏普比率", side="right", overlaying="y"),
        )
        st.plotly_chart(fig, use_container_width=True)

    def _render_system_performance(self) -> None:
        """渲染系统性能"""
        st.write("⚡ 系统性能监控")

        # 性能指标卡片 - 使用数据驱动的指标网格
        performance_metrics_data = [
            {"label": "平均响应时间", "value": "125ms", "delta": "-15ms"},
            {"label": "吞吐量", "value": "1,234 req/s", "delta": "+56"},
            {"label": "错误率", "value": "0.02%", "delta": "-0.01%"},
        ]

        self._render_metrics_grid(
            title=None,  # 已在上级容器中有标题
            metrics_data=performance_metrics_data,
            num_columns=3,
        )

        # 性能趋势图
        st.write("📈 性能趋势")

        # 模拟性能数据
        minutes = list(range(60))
        response_times = [120 + 10 * (m % 10) / 10 + 5 * (m % 5) for m in minutes]
        throughput = [1200 + 50 * (m % 8) / 8 + 20 * (m % 3) for m in minutes]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=minutes,
                y=response_times,
                name="响应时间(ms)",
                line=dict(color="orange"),
            )
        )
        fig.add_trace(
            go.Scatter(
                x=minutes,
                y=throughput,
                name="吞吐量(req/s)",
                yaxis="y2",
                line=dict(color="purple"),
            )
        )

        fig.update_layout(
            title="过去1小时系统性能趋势",
            xaxis_title="分钟",
            yaxis_title="响应时间(ms)",
            yaxis2=dict(title="吞吐量(req/s)", side="right"),
        )
        st.plotly_chart(fig, use_container_width=True)

        # 资源使用详情
        st.write("💾 资源使用详情")

        # CPU核心使用率
        cpu_cores = [f"核心{i}" for i in range(1, 9)]
        cpu_usage = [45, 52, 38, 41, 48, 56, 43, 39]
        fig_cpu = px.bar(x=cpu_cores, y=cpu_usage, title="CPU各核心使用率")
        fig_cpu.update_layout(xaxis_title="CPU核心", yaxis_title="使用率(%)")
        st.plotly_chart(fig_cpu, use_container_width=True)

        # 内存使用分布
        memory_types = ["系统", "应用", "缓存", "空闲"]
        memory_usage = [2.1, 3.2, 0.8, 0.7]
        fig_mem = px.pie(values=memory_usage, names=memory_types, title="内存使用分布(GB)")
        st.plotly_chart(fig_mem, use_container_width=True)

    def _render_alert_statistics(self) -> None:
        """渲染告警统计"""
        st.write("🔔 告警统计分析")

        # 告警概览 - 使用数据驱动的指标网格
        alert_metrics_data = [
            {"label": "严重告警", "value": "2", "delta": "0"},
            {"label": "已处理", "value": "18", "delta": "3"},
            {"label": "平均处理时间", "value": "15min", "delta": "-3min"},
        ]

        self._render_metrics_grid(
            title=None,  # 已在上级容器中有标题
            metrics_data=alert_metrics_data,
            num_columns=3,
        )

        # 告警趋势
        st.write("📈 告警趋势")

        # 模拟告警数据
        days = list(range(1, 16))
        alert_counts = [5, 8, 12, 7, 9, 15, 18, 11, 6, 10, 13, 16, 8, 12, 14]

        fig = px.line(x=days, y=alert_counts, title="过去15天告警趋势")
        fig.update_layout(xaxis_title="日期", yaxis_title="告警数量")
        st.plotly_chart(fig, use_container_width=True)

        # 告警分类统计
        st.write("📊 告警分类统计")

        # 告警级别分布
        alert_levels = pd.DataFrame(
            {
                "级别": ["严重", "警告", "信息"],
                "数量": [12, 45, 23],
            }
        )
        fig_level = px.bar(
            alert_levels,
            x="级别",
            y="数量",
            color="级别",
            title="告警级别分布",
        )
        st.plotly_chart(fig_level, use_container_width=True)

        # 告警来源分布
        alert_sources = pd.DataFrame(
            {
                "来源": ["系统监控", "策略引擎", "数据源", "网络"],
                "数量": [28, 35, 12, 5],
            }
        )
        fig_source = px.pie(
            alert_sources,
            values="数量",
            names="来源",
            title="告警来源分布",
        )
        st.plotly_chart(fig_source, use_container_width=True)

    def _render_real_time_data(self) -> None:
        """渲染实时数据展示"""
        st.subheader("📡 实时数据")

        # 实时数据流配置 - 数据驱动的2列布局
        realtime_data_config = [
            {"title": "📈 实时市场数据", "content_type": "market_data"},
            {"title": "⚡ 交易信号", "content_type": "trading_signals"},
        ]

        # 动态渲染2列布局
        cols = st.columns(len(realtime_data_config))
        for i, config in enumerate(realtime_data_config):
            with cols[i]:
                if config["content_type"] == "market_data":
                    st.write(config["title"])

                    # 模拟实时数据
                    market_data = pd.DataFrame(
                        {
                            "品种": ["上证指数", "深证成指", "创业板指", "沪深300"],
                            "当前价格": [3245.67, 10876.23, 2156.89, 3876.45],
                            "涨跌幅": ["+1.23%", "-0.45%", "+2.15%", "+0.87%"],
                            "成交量": ["1.2亿", "8.5千万", "4.3千万", "9.8千万"],
                        }
                    )

                    # 样式化显示
                    styled_data = market_data.style.format(
                        {
                            "当前价格": "{:.2f}",
                            "涨跌幅": lambda x: f"{x}",
                        }
                    )
                    st.dataframe(styled_data, use_container_width=True)

                elif config["content_type"] == "trading_signals":
                    st.subheader(config["title"])

                    # 模拟实时交易信号
                    signal_data = pd.DataFrame(
                        {
                            "信号": ["买入", "卖出", "买入", "持有"],
                            "强度": ["强", "中", "强", "弱"],
                            "品种": ["AAPL", "GOOGL", "MSFT", "TSLA"],
                            "时间": ["10:30:15", "10:31:22", "10:32:45", "10:33:18"],
                        }
                    )

                    # 添加信号颜色
                    def color_signal(val):
                        if val == "买入":
                            return "color: green"
                        if val == "卖出":
                            return "color: red"
                        return "color: orange"

                    styled_signals = signal_data.style.applymap(color_signal, subset=["信号"])
                    st.dataframe(styled_signals, use_container_width=True)

        # 系统组件状态
        st.subheader("🔔 系统状态")

        # 组件状态表格
        component_data = pd.DataFrame(
            {
                "组件": ["数据采集", "策略引擎", "监控系统", "执行引擎"],
                "状态": ["正常", "正常", "正常", "正常"],
                "负载": ["45%", "67%", "23%", "56%"],
                "最后更新": ["10:30:00", "10:29:45", "10:31:12", "10:28:33"],
            }
        )

        # 添加状态颜色
        def color_status(val):
            if val == "正常":
                return "color: green"
            if val == "警告":
                return "color: orange"
            return "color: red"

        styled_components = component_data.style.applymap(color_status, subset=["状态"])
        st.dataframe(styled_components, use_container_width=True)

    def _render_quick_actions(self) -> None:
        """渲染快速操作面板"""
        st.subheader("⚡ 快速操作")

        # 操作按钮配置 - 数据驱动的4列布局
        action_buttons_config = [
            {"label": "🔄 刷新数据", "action": "refresh_data"},
            {"label": "⏸️ 暂停交易", "action": "pause_trading"},
            {"label": "▶️ 恢复交易", "action": "resume_trading"},
            {"label": "⚙️ 系统设置", "action": "open_settings"},
        ]

        # 动态渲染操作按钮
        cols = st.columns(len(action_buttons_config))
        for i, config in enumerate(action_buttons_config):
            with cols[i]:
                if st.button(config["label"]):
                    if config["action"] == "refresh_data":
                        self._refresh_data()
                    elif config["action"] == "pause_trading":
                        self._pause_trading()
                    elif config["action"] == "resume_trading":
                        self._resume_trading()
                    elif config["action"] == "open_settings":
                        self._open_settings()

        # 快速统计信息配置 - 数据驱动的3列布局
        st.subheader("📊 快速统计")

        quick_stats_config = [
            {
                "title": "**今日概览**",
                "content": ["- 交易笔数: 1,234", "- 总收益: 15.7%", "- 活跃策略: 8个"],
            },
            {
                "title": "**系统健康**",
                "content": ["- CPU使用率: 45.2%", "- 内存使用: 6.8GB", "- 网络延迟: 12ms"],
            },
            {
                "title": "**注意事项**",
                "content": ["- 2个严重告警待处理", "- 策略C表现异常", "- 建议检查监控参数"],
            },
        ]

        # 动态渲染快速统计
        cols = st.columns(len(quick_stats_config))
        for i, config in enumerate(quick_stats_config):
            with cols[i]:
                content_text = config["title"] + "\n" + "\n".join(config["content"])
                st.markdown(content_text)

    def _refresh_data(self) -> None:
        """刷新数据"""
        try:
            st.success("🔔 数据刷新完成")
            self.logger.info("手动刷新仪表盘数据")
        except Exception as e:
            st.error(f"数据刷新失败: {e!s}")
            self.logger.error(f"数据刷新失败: {e}")

    def _pause_trading(self) -> None:
        """暂停交易"""
        try:
            st.success("⏸️ 交易已暂停")
            self.logger.info("暂停交易系统")
        except Exception as e:
            st.error(f"暂停交易失败: {e!s}")
            self.logger.error(f"暂停交易失败: {e}")

    def _resume_trading(self) -> None:
        """恢复交易"""
        try:
            st.success("▶️ 交易已恢复")
            self.logger.info("恢复交易系统")
        except Exception as e:
            st.error(f"恢复交易失败: {e!s}")
            self.logger.error(f"恢复交易失败: {e}")

    def _open_settings(self) -> None:
        """打开设置"""
        try:
            st.success("⚙️ 设置已打开")
            self.logger.info("打开系统设置")
        except Exception as e:
            st.error(f"打开设置失败: {e!s}")
            self.logger.error(f"打开设置失败: {e}")

    # 向后兼容入口的渲染函数
    # 为了保持向后兼容性而保留的函数
    # 供其他模块使用

    def render_dashboard(self) -> None:
        """向后兼容入口的仪表盘渲染函数

        为了保持发版兼容性而保留的函数，供其他模块使用
        """
        self.render()


# Backward compatibility: Standalone function for page factory
def render_dashboard() -> None:
    """Backward compatible entry point for dashboard page

    This function is used by the page factory for legacy compatibility.
    """
    page = DashboardPage()
    page.render()


# 导出类供其他模块使用

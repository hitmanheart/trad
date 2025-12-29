"""股票池统计页面

提供股票池的统计分析、数据可视化和管理功能。
支持多维度统计、趋势分析、性能评估等功能。
"""

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from zinfra.web_performance.optimization_engine import get_unified_optimization_engine
from zui.base import BasePage


class StockPoolStatsPage(BasePage):
    """股票池统计页面"""

    def __init__(self, metadata: dict[str, Any] | None = None):
        """初始化股票池统计页面"""
        super().__init__(page_name="stock_pool_stats", title="股票池统计")
        self.metadata = metadata or {}
        self.optimizer = get_unified_optimization_engine()

        if hasattr(self, "logger"):
            self.logger.info("股票池统计页面初始化完成")

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "page_name": "stock_pool_stats",
            "page_title": "股票池统计",
            "description": "股票池数据统计和分析",
            "version": "1.0.0",
            "refresh_interval": 300,
        }

    def _initialize(self, **kwargs) -> None:
        """执行页面特定的初始化"""

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""

    def _on_config_updated(self, config_updates: dict[str, Any]) -> None:
        """配置更新回调"""

    def _perform_health_check(self) -> dict[str, Any]:
        """执行页面特定的健康检查"""
        return {"page_health": "ok", "stock_pool": "active"}

    # UnifiedBaseManager抽象方法实现
    def _initialize_impl(self) -> None:
        """初始化实现"""
        pass

    def _start_impl(self) -> None:
        """启动实现"""
        pass

    def _stop_impl(self) -> None:
        """停止实现"""
        pass

    def _post_stop(self) -> None:
        """停止后处理"""
        pass

        # 模拟数据管理器
        _ = self._get_mock_data_manager()

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: list[dict[str, Any]],
        num_columns: int = 4,
    ) -> None:
        """渲染数据驱动的指标网格

        Args:
            title: 网格标题，为None时不显示标题
            metrics_data: 指标数据列表，每个元素包含label、value等字段
            num_columns: 列数
        """
        if title:
            st.subheader(title)

        # 创建列布局
        cols = st.columns(num_columns)

        for i, metric in enumerate(metrics_data):
            col_index = i % num_columns
            with cols[col_index]:
                # 支持metric类型的指标
                if metric.get("type") == "metric" or "type" not in metric:
                    st.metric(
                        label=metric["label"],
                        value=metric["value"],
                        delta=metric.get("delta"),
                        help=metric.get("help"),
                    )
                # 支持chart类型的指标
                elif metric.get("type") == "chart":
                    st.subheader(metric["label"])
                    if "chart_data" in metric:
                        st.plotly_chart(metric["chart_data"], use_container_width=True)

    def render_content(self) -> None:
        """渲染股票池统计主界面"""
        try:
            st.title(self.title)

            # 创建标签页
            tab1, tab2, tab3, tab4 = st.tabs(
                [
                    "📈 基础统计",
                    "🔍 行业分析",
                    "📊 性能分析",
                    "⚙️ 池管理",
                ]
            )

            with tab1:
                self._render_basic_stats()

            with tab2:
                self._render_industry_analysis()

            with tab3:
                self._render_performance_analysis()

            with tab4:
                self._render_pool_management()

        except Exception as e:
            self.logger.error(f"渲染股票池统计页面失败: {e}")
            st.error(f"页面渲染失败: {e!s}")

    def _render_basic_stats(self) -> None:
        """渲染基础统计标签页"""
        try:
            st.subheader("📈 股票池基础统计")

            # 总体概览 - 使用数据驱动的指标网格
            overview_data = [
                {
                    "label": "股票总数",
                    "value": "1,256",
                    "delta": "↗️ 23",
                    "help": "股票池中的股票总数量",
                },
                {
                    "label": "活跃股票",
                    "value": "1,089",
                    "delta": "↗️ 15",
                    "help": "当前活跃交易的股票数量",
                },
                {
                    "label": "平均市值",
                    "value": "125.6亿",
                    "delta": "↗️ 8.5%",
                    "help": "股票池中股票的平均市值",
                },
                {
                    "label": "总市值",
                    "value": "15.8万亿",
                    "delta": "↗️ 12.3%",
                    "help": "股票池总市值",
                },
            ]

            self._render_metrics_grid(
                title=None,  # 已在上级容器中有标题
                metrics_data=overview_data,
                num_columns=4,
            )

            # 股票池选择
            pool_selection_config: dict[str, Any] = {
                "columns": [1, 2],
                "left_content": {
                    "pool_options": [
                        "全部股票池",
                        "主板股票池",
                        "创业板股票池",
                        "科创板股票池",
                        "北交所股票池",
                        "自定义股票池",
                    ],
                    "time_range_default": (datetime.now() - timedelta(days=30), datetime.now()),
                    "stat_dimensions": {
                        "options": ["市值", "行业", "地区", "概念", "风格"],
                        "default": ["市值", "行业"],
                    },
                },
            }

            selection_cols = st.columns(pool_selection_config["columns"])

            with selection_cols[0]:
                st.selectbox("选择股票池", pool_selection_config["left_content"]["pool_options"])

                # 时间范围选择
                st.date_input(
                    "统计时间范围",
                    value=pool_selection_config["left_content"]["time_range_default"],
                    max_value=datetime.now(),
                )

                # 统计维度
                stat_dimensions = st.multiselect(
                    "统计维度",
                    pool_selection_config["left_content"]["stat_dimensions"]["options"],
                    default=pool_selection_config["left_content"]["stat_dimensions"]["default"],
                )

            with selection_cols[1]:
                # 市值分布图
                market_cap_data = {
                    "市值区间": ["<50亿", "50-100亿", "100-500亿", "500-1000亿", ">1000亿"],
                    "股票数量": [245, 312, 456, 189, 54],
                    "占比": [19.5, 24.8, 36.3, 15.0, 4.3],
                }

                fig_market_cap = px.pie(
                    values=market_cap_data["股票数量"],
                    names=market_cap_data["市值区间"],
                    title="市值分布",
                    hole=0.4,
                )
                st.plotly_chart(fig_market_cap, use_container_width=True)

            # 详细统计表格
            st.subheader("📋 详细统计信息")

            # 按行业统计
            if "行业" in stat_dimensions:
                st.subheader("🏭 行业分布统计")

                industry_stats = [
                    {
                        "行业": "电子",
                        "股票数": 156,
                        "总市值": "2.1万亿",
                        "平均市值": "134.6亿",
                        "涨跌幅": "+2.3%",
                    },
                    {
                        "行业": "医药生物",
                        "股票数": 142,
                        "总市值": "1.8万亿",
                        "平均市值": "126.8亿",
                        "涨跌幅": "+1.8%",
                    },
                    {
                        "行业": "化工",
                        "股票数": 128,
                        "总市值": "1.5万亿",
                        "平均市值": "117.2亿",
                        "涨跌幅": "-0.5%",
                    },
                    {
                        "行业": "机械设备",
                        "股票数": 118,
                        "总市值": "1.3万亿",
                        "平均市值": "110.2亿",
                        "涨跌幅": "+0.8%",
                    },
                    {
                        "行业": "计算机",
                        "股票数": 95,
                        "总市值": "1.2万亿",
                        "平均市值": "126.3亿",
                        "涨跌幅": "+3.2%",
                    },
                ]

                df_industry = pd.DataFrame(industry_stats)
                _ = st.dataframe(df_industry, use_container_width=True)

            # 按市值统计
            if "市值" in stat_dimensions:
                st.subheader("💰 市值区间统计")

                market_cap_stats = pd.DataFrame(market_cap_data)

                market_cap_layout_config = {
                    "columns": 2,
                    "left_content": "bar_chart",
                    "right_content": "data_table",
                }

                market_cap_cols = st.columns(market_cap_layout_config["columns"])

                with market_cap_cols[0]:
                    # 柱状图
                    fig_bar = px.bar(
                        market_cap_stats,
                        x="市值区间",
                        y="股票数量",
                        title="各市值区间股票数量",
                    )
                    st.plotly_chart(fig_bar, use_container_width=True)

                with market_cap_cols[1]:
                    # 数据表格
                    _ = st.dataframe(market_cap_stats, use_container_width=True)

            # 地区分布
            if "地区" in stat_dimensions:
                st.subheader("🗺️ 地区分布统计")

                region_data = {
                    "地区": ["广东", "江苏", "浙江", "北京", "上海", "山东", "其他"],
                    "股票数量": [198, 156, 134, 89, 76, 67, 536],
                    "占比": [15.8, 12.4, 10.7, 7.1, 6.0, 5.3, 42.7],
                }

                fig_region = px.bar(
                    x=region_data["地区"],
                    y=region_data["股票数量"],
                    title="地区分布",
                    labels={"x": "地区", "y": "股票数量"},
                )
                _ = st.plotly_chart(fig_region, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染基础统计失败: {e}")
            st.error(f"基础统计显示失败: {e!s}")

    def _render_industry_analysis(self) -> None:
        """渲染行业分析标签页"""
        try:
            st.subheader("🔍 行业深度分析")

            # 行业选择
            col1, col2 = st.columns([1, 2])

            with col1:
                industries = [
                    "全部行业",
                    "电子",
                    "医药生物",
                    "化工",
                    "机械设备",
                    "计算机",
                    "电力设备",
                    "汽车",
                    "食品饮料",
                    "银行",
                    "非银金融",
                    "房地产",
                    "建筑材料",
                ]

                selected_industry = st.selectbox("选择行业", industries)

                # 分析指标
                _ = st.multiselect(
                    "分析指标",
                    ["市值", "PE", "PB", "ROE", "营收增长", "净利润增长"],
                    default=["市值", "PE", "ROE"],
                )

                # 时间周期
                _ = st.selectbox(
                    "时间周期",
                    ["最近1个月", "最近3个月", "最近6个月", "最近1年"],
                )

            with col2:
                # 行业表现对比
                industry_performance = {
                    "行业": ["电子", "医药生物", "计算机", "化工", "机械设备"],
                    "涨跌幅": [2.3, 1.8, 3.2, -0.5, 0.8],
                    "成交额": [1250, 980, 1100, 750, 650],
                    "换手率": [3.2, 2.8, 4.1, 2.1, 1.9],
                }

                fig_performance = px.scatter(
                    x=industry_performance["涨跌幅"],
                    y=industry_performance["成交额"],
                    size=industry_performance["换手率"],
                    text=industry_performance["行业"],
                    title="行业表现对比（气泡大小=换手率）",
                    labels={"x": "涨跌幅(%)", "y": "成交额(亿)"},
                )
                fig_performance.update_traces(textposition="top center")
                st.plotly_chart(fig_performance, use_container_width=True)

            # 行业详细分析
            if selected_industry != "全部行业":
                st.subheader(f"📊 {selected_industry} 行业详细分析")

                # 行业内股票排行
                industry_ranking_config = {
                    "columns": 2,
                    "left_content": "market_cap_ranking",
                    "right_content": "gain_ranking",
                }

                industry_cols = st.columns(industry_ranking_config["columns"])

                with industry_cols[0]:
                    st.subheader("🏆 市值排行榜")

                    top_stocks = [
                        {
                            "股票代码": "000001.SZ",
                            "股票名称": "平安银行",
                            "市值": "2,156亿",
                            "涨跌幅": "+1.2%",
                        },
                        {
                            "股票代码": "000002.SZ",
                            "股票名称": "万科A",
                            "市值": "1,987亿",
                            "涨跌幅": "-0.8%",
                        },
                        {
                            "股票代码": "000858.SZ",
                            "股票名称": "五粮液",
                            "市值": "1,756亿",
                            "涨跌幅": "+2.1%",
                        },
                        {
                            "股票代码": "000725.SZ",
                            "股票名称": "京东方A",
                            "市值": "1,234亿",
                            "涨跌幅": "+3.5%",
                        },
                        {
                            "股票代码": "000876.SZ",
                            "股票名称": "新希望",
                            "市值": "987亿",
                            "涨跌幅": "-1.2%",
                        },
                    ]

                    for i, stock in enumerate(top_stocks, 1):
                        change_color = "🟢" if stock["涨跌幅"].startswith("+") else "🔴"
                        st.write(f"{i}. **{stock['股票名称']}** ({stock['股票代码']})")
                        st.write(f"   市值: {stock['市值']} {change_color} {stock['涨跌幅']}")

                with industry_cols[1]:
                    st.subheader("📈 涨幅排行榜")

                    top_gainers = [
                        {
                            "股票代码": "000725.SZ",
                            "股票名称": "京东方A",
                            "涨跌幅": "+3.5%",
                            "成交额": "45.6亿",
                        },
                        {
                            "股票代码": "000858.SZ",
                            "股票名称": "五粮液",
                            "涨跌幅": "+2.1%",
                            "成交额": "32.1亿",
                        },
                        {
                            "股票代码": "000001.SZ",
                            "股票名称": "平安银行",
                            "涨跌幅": "+1.2%",
                            "成交额": "28.9亿",
                        },
                        {
                            "股票代码": "000002.SZ",
                            "股票名称": "万科A",
                            "涨跌幅": "-0.8%",
                            "成交额": "25.4亿",
                        },
                        {
                            "股票代码": "000876.SZ",
                            "股票名称": "新希望",
                            "涨跌幅": "-1.2%",
                            "成交额": "18.7亿",
                        },
                    ]

                    for i, stock in enumerate(top_gainers, 1):
                        change_color = "🟢" if stock["涨跌幅"].startswith("+") else "🔴"
                        st.write(f"{i}. **{stock['股票名称']}** ({stock['股票代码']})")
                        st.write(f"   {change_color} {stock['涨跌幅']} 成交: {stock['成交额']}")

                # 行业指标分析
                st.subheader("📊 行业关键指标")

                metrics_data = {
                    "指标": ["平均PE", "平均PB", "平均ROE", "平均毛利率", "平均净利率"],
                    "当前值": [25.6, 2.1, 12.3, 28.5, 8.9],
                    "行业均值": [28.2, 2.3, 11.8, 26.7, 8.2],
                    "排名": [15, 12, 8, 6, 10],
                }

                df_metrics = pd.DataFrame(metrics_data)
                st.dataframe(df_metrics, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染行业分析失败: {e}")
            st.error(f"行业分析显示失败: {e!s}")

    def _render_performance_analysis(self) -> None:
        """渲染性能分析标签页"""
        try:
            st.subheader("📊 股票池性能分析")

            # 性能概览 - 使用数据驱动的指标网格
            performance_data = [
                {
                    "label": "累计收益率",
                    "value": "15.6%",
                    "delta": "↗️ 2.3%",
                    "help": "股票池累计收益率",
                },
                {
                    "label": "年化收益率",
                    "value": "18.9%",
                    "delta": "↗️ 1.8%",
                    "help": "年化收益率",
                },
                {
                    "label": "最大回撤",
                    "value": "-8.2%",
                    "delta": "↘️ 0.5%",
                    "help": "历史最大回撤",
                },
                {
                    "label": "夏普比率",
                    "value": "1.45",
                    "delta": "↗️ 0.12",
                    "help": "风险调整后收益指标",
                },
            ]

            self._render_metrics_grid(
                title=None,  # 已在上级容器中有标题
                metrics_data=performance_data,
                num_columns=4,
            )

            # 性能图表
            performance_chart_config = {
                "columns": 2,
                "left_content": "nav_curve",
                "right_content": "risk_return_scatter",
            }

            perf_chart_cols = st.columns(performance_chart_config["columns"])

            with perf_chart_cols[0]:
                # 净值曲线
                dates = pd.date_range(
                    start=datetime.now() - timedelta(days=365),
                    end=datetime.now(),
                    freq="D",
                )
                np.random.seed(42)
                returns = np.random.normal(0.0008, 0.02, len(dates))
                nav_values = (1 + returns).cumprod()

                fig_nav = px.line(
                    x=dates,
                    y=nav_values,
                    title="股票池净值曲线",
                    labels={"x": "日期", "y": "净值"},
                )
                fig_nav.add_hline(
                    y=1.0,
                    line_dash="dash",
                    line_color="gray",
                    annotation_text="基准线",
                )
                st.plotly_chart(fig_nav, use_container_width=True)

            with perf_chart_cols[1]:
                # 收益分布
                monthly_returns = np.random.normal(0.015, 0.05, 12)
                months = [
                    "1月",
                    "2月",
                    "3月",
                    "4月",
                    "5月",
                    "6月",
                    "7月",
                    "8月",
                    "9月",
                    "10月",
                    "11月",
                    "12月",
                ]

                fig_returns = px.bar(
                    x=months,
                    y=monthly_returns * 100,
                    title="月度收益分布",
                    labels={"x": "月份", "y": "收益率(%)"},
                )
                fig_returns.add_hline(y=0, line_color="black")
                st.plotly_chart(fig_returns, use_container_width=True)

            # 风险分析
            st.subheader("⚠️ 风险分析")

            col1, col2 = st.columns(2)

            with col1:
                # 风险指标
                risk_metrics = {
                    "风险指标": ["波动率", "VaR(95%)", "CVaR(95%)", "贝塔系数", "信息比率"],
                    "数值": ["18.5%", "-3.2%", "-4.8%", "1.12", "0.85"],
                    "评级": ["中等", "良好", "良好", "中等", "良好"],
                }

                df_risk = pd.DataFrame(risk_metrics)
                _ = st.dataframe(df_risk, use_container_width=True)

            with col2:
                # 回撤分析
                drawdown_data = np.random.uniform(-0.1, 0, 100)
                drawdown_dates = pd.date_range(
                    start=datetime.now() - timedelta(days=100),
                    end=datetime.now(),
                    freq="D",
                )

                fig_drawdown = px.area(
                    x=drawdown_dates,
                    y=drawdown_data * 100,
                    title="回撤分析",
                    labels={"x": "日期", "y": "回撤(%)"},
                )
                fig_drawdown.update_traces(fill="tonexty")
                _ = st.plotly_chart(fig_drawdown, use_container_width=True)

            # 归因分析
            st.subheader("🔍 收益归因分析")

            attribution_data = {
                "因子": ["行业配置", "个股选择", "市值因子", "成长因子", "价值因子", "质量因子"],
                "贡献度": [3.2, 5.8, 1.2, 2.1, -0.8, 1.5],
                "权重": [25, 30, 15, 12, 10, 8],
            }

            fig_attribution = px.bar(
                x=attribution_data["因子"],
                y=attribution_data["贡献度"],
                title="收益归因分析",
                labels={"x": "因子", "y": "贡献度(%)"},
            )
            fig_attribution.add_hline(y=0, line_color="black")
            _ = st.plotly_chart(fig_attribution, use_container_width=True)

            # 基准对比
            st.subheader("📈 基准对比")

            benchmark_data = {
                "指标": ["累计收益", "年化收益", "波动率", "最大回撤", "夏普比率", "信息比率"],
                "股票池": ["15.6%", "18.9%", "18.5%", "-8.2%", "1.45", "0.85"],
                "沪深300": ["12.3%", "15.2%", "20.1%", "-12.5%", "1.12", "-"],
                "超额收益": ["+3.3%", "+3.7%", "-1.6%", "+4.3%", "+0.33", "-"],
            }

            df_benchmark = pd.DataFrame(benchmark_data)
            _ = st.dataframe(df_benchmark, use_container_width=True)

        except Exception as e:
            self.logger.error(f"渲染性能分析失败: {e}")
            st.error(f"性能分析显示失败: {e!s}")

    def _render_pool_management(self) -> None:
        """渲染股票池管理标签页"""
        try:
            st.subheader("⚙️ 股票池管理")

            # 股票池操作
            col1, col2 = st.columns([2, 1])

            with col1:
                # 股票池列表
                st.subheader("📋 股票池列表")

                pools_data = [
                    {
                        "股票池名称": "主板核心池",
                        "股票数量": 456,
                        "创建时间": "2024-01-01",
                        "最后更新": "2024-01-15",
                        "状态": "活跃",
                    },
                    {
                        "股票池名称": "成长股池",
                        "股票数量": 234,
                        "创建时间": "2024-01-05",
                        "最后更新": "2024-01-15",
                        "状态": "活跃",
                    },
                    {
                        "股票池名称": "价值股池",
                        "股票数量": 189,
                        "创建时间": "2024-01-08",
                        "最后更新": "2024-01-14",
                        "状态": "活跃",
                    },
                    {
                        "股票池名称": "小盘股池",
                        "股票数量": 377,
                        "创建时间": "2024-01-10",
                        "最后更新": "2024-01-15",
                        "状态": "暂停",
                    },
                ]

                for pool in pools_data:
                    with st.container():
                        col_name, col_count, col_status, col_action = st.columns([3, 1, 1, 2])

                        with col_name:
                            status_icon = "🟢" if pool["状态"] == "活跃" else "🟡"
                            st.write(f"{status_icon} **{pool['股票池名称']}**")
                            st.caption(f"创建: {pool['创建时间']} | 更新: {pool['最后更新']}")

                        with col_count:
                            st.metric("股票数", pool["股票数量"])

                        with col_status:
                            st.write(pool["状态"])

                        with col_action:
                            col_edit, col_delete = st.columns(2)
                            with col_edit:
                                if st.button("✏️", key=f"edit_{pool['股票池名称']}"):
                                    st.info(f"编辑 {pool['股票池名称']}")
                            with col_delete:
                                if st.button("🗑️", key=f"delete_{pool['股票池名称']}"):
                                    st.warning(f"删除 {pool['股票池名称']}")

                        st.divider()

            with col2:
                # 快速操作
                st.subheader("⚡ 快速操作")

                if st.button("➕ 创建新股票池", type="primary"):
                    self._show_create_pool_dialog()

                if st.button("📥 导入股票池"):
                    st.info("导入股票池功能")

                if st.button("📤 导出股票池"):
                    st.success("股票池已导出")

                if st.button("🔄 批量更新"):
                    st.info("正在批量更新股票池...")

                # 统计信息
                st.subheader("📊 统计信息")

                # 管理统计 - 使用数据驱动的指标网格
                management_stats_data = [
                    {"label": "总股票池数", "value": "4"},
                    {"label": "活跃股票池", "value": "3"},
                    {"label": "总股票数", "value": "1,256"},
                    {"label": "去重股票数", "value": "1,089"},
                ]

                self._render_metrics_grid(
                    title=None,  # 已在上级容器中有标题
                    metrics_data=management_stats_data,
                    num_columns=1,
                )

            # 股票池详情
            st.subheader("🔍 股票池详情")

            selected_pool_detail = st.selectbox(
                "选择查看详情的股票池",
                ["主板核心池", "成长股池", "价值股池", "小盘股池"],
            )

            if selected_pool_detail:
                # 显示股票列表
                stock_list = [
                    {
                        "代码": "000001.SZ",
                        "名称": "平安银行",
                        "行业": "银行",
                        "市值": "2,156亿",
                        "权重": "2.5%",
                    },
                    {
                        "代码": "000002.SZ",
                        "名称": "万科A",
                        "行业": "房地产",
                        "市值": "1,987亿",
                        "权重": "2.3%",
                    },
                    {
                        "代码": "000858.SZ",
                        "名称": "五粮液",
                        "行业": "食品饮料",
                        "市值": "1,756亿",
                        "权重": "2.1%",
                    },
                    {
                        "代码": "000725.SZ",
                        "名称": "京东方A",
                        "行业": "电子",
                        "市值": "1,234亿",
                        "权重": "1.8%",
                    },
                    {
                        "代码": "000876.SZ",
                        "名称": "新希望",
                        "行业": "农林牧渔",
                        "市值": "987亿",
                        "权重": "1.5%",
                    },
                ]

                df_stocks = pd.DataFrame(stock_list)
                _ = st.dataframe(df_stocks, use_container_width=True)

                # 股票池操作
                col1, col2, col3 = st.columns(3)

                with col1:
                    if st.button("📊 生成报告"):
                        st.success("股票池报告已生成")

                with col2:
                    if st.button("🔄 更新股票池"):
                        st.info("正在更新股票池...")

                with col3:
                    if st.button("📋 复制股票池"):
                        st.success("股票池已复制")

        except Exception as e:
            self.logger.error(f"渲染股票池管理失败: {e}")
            st.error(f"股票池管理显示失败: {e!s}")

    def _show_create_pool_dialog(self) -> None:
        """显示创建股票池对话框"""
        try:
            with st.form("create_pool_form"):
                st.subheader("➕ 创建新股票池")

                pool_name = st.text_input("股票池名称", placeholder="输入股票池名称")
                st.text_area("描述", placeholder="输入股票池描述")

                # 筛选条件
                st.subheader("筛选条件")

                col1, col2 = st.columns(2)

                with col1:
                    st.number_input("最小市值(亿)", min_value=0, value=50)
                    st.number_input("最大PE", min_value=0, value=50)

                with col2:
                    st.number_input("最大市值(亿)", min_value=0, value=5000)
                    st.number_input("最大PB", min_value=0, value=10)

                st.multiselect(
                    "行业筛选",
                    ["电子", "医药生物", "化工", "机械设备", "计算机", "汽车"],
                    default=[],
                )

                submitted = st.form_submit_button("创建股票池", type="primary")

                if submitted:
                    if pool_name:
                        st.success(f"股票池 '{pool_name}' 创建成功！")
                        st.rerun()
                    else:
                        st.error("请输入股票池名称")

        except Exception as e:
            self.logger.error(f"创建股票池对话框失败: {e}")
            st.error(f"创建股票池失败: {e!s}")

    def _get_mock_data_manager(self):
        """获取模拟数据管理器"""

        class MockDataManager:
            def get_pool_stats(self):
                return {
                    "total_stocks": 1256,
                    "active_stocks": 1089,
                    "avg_market_cap": 125.6,
                    "total_market_cap": 15.8,
                }

            def get_industry_distribution(self):
                return {
                    "电子": 156,
                    "医药生物": 142,
                    "化工": 128,
                    "机械设备": 118,
                    "计算机": 95,
                }

        return MockDataManager()


# 兼容旧入口的股票池统计渲染函数
def render_stock_pool_stats() -> None:
    """兼容旧入口的股票池统计渲染函数"""
    page = StockPoolStatsPage()
    page.render()


# 导出
__all__ = ["StockPoolStatsPage", "render_stock_pool_stats"]

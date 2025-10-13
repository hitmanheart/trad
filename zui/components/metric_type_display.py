"""MetricType驱动指标可视化组件

用于氢氟系统指标展示，实现MetricType指标组展示评估结果
"""

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from contracts.evaluation_contracts import MetricType
from contracts.unified_evaluator_schema import PerformanceMetrics


class MetricTypeDisplay:
    """MetricType驱动指标显示组件"""

    # MetricType 显示名称和提示
    METRIC_TYPE_INFO = {
        MetricType.RETURN: {
            "name": "收益指标",
            "icon": "📈",
            "color": "#4CAF50",
            "description": "评估资产收益表现",
        },
        MetricType.RISK: {
            "name": "风险指标",
            "icon": "⚠️",
            "color": "#FF5722",
            "description": "衡量资产风险水平",
        },
        MetricType.EFFICIENCY: {
            "name": "效率指标",
            "icon": "⚡",
            "color": "#2196F3",
            "description": "评估风险调整收益",
        },
        MetricType.STABILITY: {
            "name": "稳定指标",
            "icon": "🔒",
            "color": "#9C27B0",
            "description": "衡量策略稳定性",
        },
        MetricType.BEHAVIORAL: {
            "name": "行为指标",
            "icon": "👤",
            "color": "#FF9800",
            "description": "分析交易行为特征",
        },
        MetricType.DRAWDOWN: {
            "name": "回撤指标",
            "icon": "📉",
            "color": "#F44336",
            "description": "评估回撤风险",
        },
        MetricType.CORRELATION: {
            "name": "相关指标",
            "icon": "🔗",
            "color": "#607D8B",
            "description": "与基准的相关性",
        },
        MetricType.TIMING: {
            "name": "时机指标",
            "icon": "⏰",
            "color": "#5D4037",
            "description": "时机把握能力评估",
        },
        MetricType.DIVERSIFICATION: {
            "name": "多样指标",
            "icon": "🎨",
            "color": "#E64A19",
            "description": "投资组合多样化",
        },
        MetricType.LIQUIDITY: {
            "name": "流动指标",
            "icon": "💧",
            "color": "#0288D1",
            "description": "流动性风险",
        },
        MetricType.OVERALL: {
            "name": "综合指标",
            "icon": "🏆",
            "color": "#FFD700",
            "description": "总体评估得分",
        },
    }

    @classmethod
    def render_categorized_metrics(
        cls,
        metrics: PerformanceMetrics,
        title: str = "📊 指标概览",
        show_charts: bool = True,
        categories_filter: list[MetricType] | None = None,
    ) -> None:
        """渲染MetricType分类指标

        Args:
            metrics: 指标实例
            title: 标题
            show_charts: 是否显示图表
            categories_filter: 过滤指定MetricType类别

        """
        st.subheader(title)

        # 提取分类数据
        categorized_data = metrics.to_categorized_dict(serialize_keys=False)
        category_scores = metrics.aggregate_by_metric_type()
        category_summary = {}

        # 应用过滤器
        if categories_filter:
            categorized_data = {k: v for k, v in categorized_data.items() if k in categories_filter}
            category_scores = {k: v for k, v in category_scores.items() if k in categories_filter}

        # 修正类别摘要
        for metric_type in categorized_data:
            # k 可能是MetricType 或str
            if isinstance(metric_type, MetricType):
                category_summary[metric_type] = {
                    "count": len(categorized_data[metric_type]),
                    "avg_score": (
                        category_scores.get(metric_type, 0.0) /
                        max(len(categorized_data[metric_type]), 1)
                    ),
                }

        # 显示分类卡片
        cls._render_category_cards(category_scores, category_summary)

        # 显示详细指标
        cls._render_detailed_metrics(categorized_data)

        # 显示图表
        if show_charts:
            cls._render_charts(category_scores)

    @classmethod
    def _render_category_cards(
        cls,
        category_scores: dict[MetricType, float],
        category_summary: dict[MetricType, dict],
    ) -> None:
        """渲染分类卡片概览"""
        # 计算需要的列数
        n_categories = len(category_scores)
        n_cols = min(4, n_categories)  # 最多4列

        if n_categories == 0:
            st.info("暂无指标数据")
            return

        # 创建行来容纳分类
        rows_needed = (n_categories + n_cols - 1) // n_cols

        categories = list(category_scores.items())
        for row in range(rows_needed):
            cols = st.columns(n_cols)
            for col_idx in range(n_cols):
                category_idx = row * n_cols + col_idx
                if category_idx < len(categories):
                    metric_type, score = categories[category_idx]
                    summary = category_summary.get(metric_type, {})
                    with cols[col_idx]:
                        cls._render_single_category_card(metric_type, score, summary)

    @classmethod
    def _render_single_category_card(
        cls,
        metric_type: MetricType,
        score: float,
        summary: dict,
    ) -> None:
        """渲染单个分类卡片"""
        info = cls.METRIC_TYPE_INFO.get(metric_type, {})

        # 卡片容器
        with st.container():
            # 使用自定义样式
            st.markdown(
                f"""
                <div style="
                    border: 2px solid {info.get('color', '#888888')};
                    border-radius: 10px;
                    padding: 15px;
                    margin: 10px 0;
                    background: linear-gradient(
                        135deg,
                        {info.get('color', '#888888')}20,
                        transparent
                    );
                ">
                    <div style="text-align: center;">
                        <div style="font-size: 2em; margin-bottom: 5px;">
                            {info.get("icon", "📊")}
                        </div>
                        <div style="font-weight: bold; font-size: 1.1em; margin-bottom: 5px;">
                            {info.get('name', metric_type.value)}
                        </div>
                        <div style="
                            font-size: 1.5em;
                            font-weight: bold;
                            color: {info.get('color', '#888888')};
                        ">
                            {score:.3f}
                        </div>
                        <div style="font-size: 0.8em; color: #666; margin-top: 5px;">
                            {info.get('description', '')}
                        </div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            # 显示汇总信息
            if summary:
                with st.expander(f"详细信息 - {info.get('name', metric_type.value)}"):
                    for key, value in summary.items():
                        if isinstance(value, (int, float)):
                            st.metric(key, f"{value:.4f}")
                        else:
                            st.text(f"{key}: {value}")

    @classmethod
    def _render_detailed_metrics(cls, categorized_data: dict[MetricType, dict[str, Any]]) -> None:
        """渲染详细指标"""
        if not categorized_data:
            return

        st.subheader("📋 详细指标")

        # 创建选项卡，每个MetricType一个
        if len(categorized_data) > 1:
            tabs = st.tabs([
                cls.METRIC_TYPE_INFO.get(mt, {}).get("name", mt.value)
                for mt in categorized_data
            ])

            for i, (metric_type, metrics_data) in enumerate(categorized_data.items()):
                with tabs[i]:
                    cls._render_metrics_table(metrics_data, metric_type)
        else:
            # 只有一个类别时直接显示
            metric_type, metrics_data = next(iter(categorized_data.items()))
            cls._render_metrics_table(metrics_data, metric_type)

    @classmethod
    def _render_metrics_table(cls, metrics_data: dict[str, Any], metric_type: MetricType) -> None:
        """渲染指标表格"""
        if not metrics_data:
            st.info(f"暂无 {metric_type.value} 类别详细指标")
            return

        # 转换为DataFrame以便展示
        df_data = []
        for metric_name, metric_value in metrics_data.items():
            df_data.append({
                "指标名称": metric_name,
                "指标值": (
                    f"{metric_value:.6f}" if isinstance(metric_value, float)
                    else str(metric_value) if metric_value is not None
                    else "N/A"
                ),
                "类别": metric_type.value,
            })

        if df_data:
            df = pd.DataFrame(df_data)
            st.dataframe(df, use_container_width=True)
        else:
            st.info("暂无可显示的指标数据")

    @classmethod
    def _render_charts(cls, category_scores: dict[MetricType, float]) -> None:
        """渲染指标图表"""
        if not category_scores:
            return

        st.subheader("📊 指标图表")

        # 创建两列布局
        col1, col2 = st.columns(2)

        with col1:
            # 分类得分柱状图
            cls._render_category_scores_chart(category_scores)

        with col2:
            # 分类得分雷达图
            cls._render_category_radar_chart(category_scores)

    @classmethod
    def _render_category_scores_chart(cls, category_scores: dict[MetricType, float]) -> None:
        """渲染分类得分柱状图"""
        try:
            # 准备数据
            chart_data = []
            for metric_type, score in category_scores.items():
                info = cls.METRIC_TYPE_INFO.get(metric_type, {})
                chart_data.append({
                    "类别": info.get("name", metric_type.value),
                    "得分": score,
                    "颜色": info.get("color", "#888888"),
                })

            if not chart_data:
                st.info("暂无图表数据")
                return

            df = pd.DataFrame(chart_data)

            # 创建柱状图
            fig = px.bar(
                df,
                x="类别",
                y="得分",
                title="📊 分类得分对比",
                color="得分",
                color_continuous_scale="viridis",
            )
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)

        except Exception as e:
            st.error(f"渲染分类得分图表失败: {e}")

    @classmethod
    def _render_category_radar_chart(cls, category_scores: dict[MetricType, float]) -> None:
        """渲染分类得分雷达图"""
        try:
            if len(category_scores) < 3:
                st.info("需要至少3个指标类别才能绘制雷达图")
                return

            # 准备雷达图数据
            categories = []
            values = []

            for metric_type, score in category_scores.items():
                info = cls.METRIC_TYPE_INFO.get(metric_type, {})
                categories.append(info.get("name", metric_type.value))
                values.append(score)

            # 闭合雷达图
            categories.append(categories[0])
            values.append(values[0])

            # 创建雷达图
            fig = go.Figure()

            fig.add_trace(go.Scatterpolar(
                r=values,
                theta=categories,
                fill="toself",
                name="指标得分",
                line_color="rgb(1,90,200)",
                fillcolor="rgba(1,90,200,0.25)",
            ))

            fig.update_layout(
                polar=dict(
                    radialaxis=dict(
                        visible=True,
                        range=[0, max(values[:-1]) * 1.1] if values[:-1] else [0, 1],
                    )),
                title="🎯 指标雷达图",
                showlegend=True,
            )

            st.plotly_chart(fig, use_container_width=True)

        except Exception as e:
            st.error(f"渲染雷达图失败: {e}")

    @staticmethod
    def _hex_to_rgb(hex_color: str) -> str:
        """将十六进制颜色转换为RGB字符串"""
        try:
            hex_color = hex_color.lstrip("#")
            rgb = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))
            return f"{rgb[0]}, {rgb[1]}, {rgb[2]}"
        except (ValueError, IndexError):
            return "136, 136, 136"  # 默认灰色

    @classmethod
    def render_strategy_comparison(
        cls,
        metrics_list: list[PerformanceMetrics],
        labels: list[str],
        title: str = "📊 策略指标对比",
    ) -> None:
        """渲染多个策略指标对比

        Args:
            metrics_list: 指标列表
            labels: 策略标签
            title: 标题

        """
        if len(metrics_list) != len(labels):
            st.error("指标列表与标签列表长度不匹配")
            return

        st.subheader(title)

        # 收集各策略的分类得分
        comparison_data = []
        for i, metrics in enumerate(metrics_list):
            label = labels[i]
            category_scores = metrics.aggregate_by_metric_type()
            for metric_type, score in category_scores.items():
                info = cls.METRIC_TYPE_INFO.get(metric_type, {})
                comparison_data.append({
                    "策略": label,
                    "指标类别": info.get("name", metric_type.value),
                    "得分": score,
                })

        if not comparison_data:
            st.warning("暂无对比数据")
            return

        df = pd.DataFrame(comparison_data)

        # 创建对比图表
        col1, col2 = st.columns(2)

        with col1:
            # 分组柱状图
            fig_bar = px.bar(
                df,
                x="指标类别",
                y="得分",
                color="策略",
                title="📊 策略对比 - 柱状图",
                barmode="group",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

        with col2:
            # 线图对比
            fig_line = px.line(
                df,
                x="指标类别",
                y="得分",
                color="策略",
                title="📈 策略对比 - 趋势图",
                markers=True,
            )
            st.plotly_chart(fig_line, use_container_width=True)

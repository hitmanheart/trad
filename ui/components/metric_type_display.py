"""
MetricType驱动的指标可视化组件

基于枚举分类系统的指标展示，支持按MetricType分组展示评估结果
"""

from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from contracts.evaluation_contracts import MetricType
from contracts.unified_evaluator_schema import PerformanceMetrics


class MetricTypeDisplayComponent:
    """MetricType驱动的指标显示组件"""

    # MetricType的中文显示名称和描述
    METRIC_TYPE_INFO = {
        MetricType.RETURN: {
            "name": "收益指标", 
            "icon": "📈", 
            "color": "#2E7D32", 
            "description": "评估投资收益表现"
        },
        MetricType.RISK: {
            "name": "风险指标", 
            "icon": "⚠️", 
            "color": "#D32F2F", 
            "description": "衡量投资风险水平"
        },
        MetricType.EFFICIENCY: {
            "name": "效率指标",
            "icon": "⚡",
            "color": "#1976D2",
            "description": "评估风险调整后收益",
        },
        MetricType.STABILITY: {
            "name": "稳定性指标", 
            "icon": "🎯", 
            "color": "#388E3C", 
            "description": "衡量策略稳定性"
        },
        MetricType.BEHAVIORAL: {
            "name": "行为指标",
            "icon": "🔄",
            "color": "#7B1FA2",
            "description": "分析交易行为特征",
        },
        MetricType.DRAWDOWN: {
            "name": "回撤指标", 
            "icon": "📉", 
            "color": "#F57C00", 
            "description": "评估回撤风险"
        },
        MetricType.CORRELATION: {
            "name": "相关性指标",
            "icon": "🔗",
            "color": "#00796B",
            "description": "与基准的相关性",
        },
        MetricType.TIMING: {
            "name": "择时指标", 
            "icon": "⏰", 
            "color": "#5D4037", 
            "description": "择时能力评估"
        },
        MetricType.DIVERSIFICATION: {
            "name": "多样化指标",
            "icon": "🎨",
            "color": "#E64A19",
            "description": "投资组合多样性",
        },
        MetricType.LIQUIDITY: {
            "name": "流动性指标", 
            "icon": "💧", 
            "color": "#0288D1", 
            "description": "流动性风险评估"
        },
        MetricType.OVERALL: {
            "name": "综合指标", 
            "icon": "🏆", 
            "color": "#FFD700", 
            "description": "整体评估得分"
        },
    }

    def render_categorized_metrics(
        self,
        metrics: PerformanceMetrics,
        title: str = "📊 性能指标概览",
        show_charts: bool = True,
        categories_filter: list[MetricType] | None = None,
    ) -> None:
        """渲染按MetricType分类的指标

        Args:
            metrics: 性能指标实例
            title: 标题
            show_charts: 是否显示图表
            categories_filter: 过滤特定的MetricType类别
        """
        st.subheader(title)

        # 获取分类数据
        categorized_data = metrics.to_categorized_dict(serialize_keys=False)
        category_scores = metrics.aggregate_by_metric_type()
        category_summary = metrics.get_category_summary()

        # 应用过滤器
        if categories_filter:
            categorized_data = {k: v for k, v in categorized_data.items() if k in categories_filter}
            category_scores = {k: v for k, v in category_scores.items() if k in categories_filter}
            # 修复类型问题
            filtered_summary = {}
            for k, v in category_summary.items():
                # k 可能是 MetricType 或 str
                metric_type_key = k if isinstance(k, str) else k.value
                if categories_filter is None or any(
                    mt.value == metric_type_key for mt in categories_filter
                ):
                    filtered_summary[metric_type_key] = v
            category_summary = filtered_summary

        # 显示分类卡片
        self._render_category_cards(category_scores, category_summary)

        # 显示详细指标
        self._render_detailed_metrics(categorized_data)

        # 显示图表
        if show_charts:
            self._render_metrics_charts(category_scores, categorized_data)

    def _render_category_cards(
        self, category_scores: dict[MetricType, float], category_summary: dict[str, dict[str, Any]]
    ) -> None:
        """渲染分类卡片概览"""

        # 计算需要的列数
        n_categories = len(category_scores)
        n_cols = min(4, n_categories)  # 最多4列

        if n_categories == 0:
            st.info("暂无指标数据")
            return

        # 创建行来容纳所有类别
        rows_needed = (n_categories + n_cols - 1) // n_cols

        for row in range(rows_needed):
            cols = st.columns(n_cols)
            start_idx = row * n_cols
            end_idx = min(start_idx + n_cols, n_categories)

            categories_in_row = list(category_scores.keys())[start_idx:end_idx]

            for i, metric_type in enumerate(categories_in_row):
                with cols[i]:
                    self._render_single_category_card(
                        metric_type, 
                    category_scores[metric_type], 
                    category_summary.get(metric_type.value, {})
                    )

    def _render_single_category_card(
        self, 
        metric_type: MetricType, 
        score: float, 
        summary: dict[str, Any]
    ) -> None:
        """渲染单个分类卡片"""
        info = self.METRIC_TYPE_INFO.get(metric_type, {})

        # 卡片容器
        with st.container():
            # 使用自定义样式
            st.markdown(
                f"""
            <div style="
                border: 2px solid {info.get('color', '#888888')};
                border-radius: 10px;
                padding: 15px;
                text-align: center;
                background-color: rgba({self._hex_to_rgb(info.get('color', '#888888'))}, 0.1);
                margin-bottom: 10px;
            ">
                <div style="font-size: 2em; margin-bottom: 5px;">
                    {info.get('icon', '📊')}
                </div>
                <div style="
                    font-weight: bold; 
                    font-size: 1.1em; 
                    color: {info.get('color', '#888888')};
                ">
                    {info.get('name', metric_type.value)}
                </div>
                <div style="font-size: 1.5em; font-weight: bold; margin: 10px 0;">
                    {score:.3f}
                </div>
                <div style="font-size: 0.8em; color: #666;">
                    {summary.get('count', 0)} 项指标
                </div>
                <div style="font-size: 0.7em; color: #888; margin-top: 5px;">
                    {info.get('description', '')}
                </div>
            </div>
            """,
                unsafe_allow_html=True,
            )

    def _render_detailed_metrics(self, categorized_data: dict[MetricType, dict[str, Any]]) -> None:
        """渲染详细指标展开面板"""
        st.subheader("📋 详细指标")

        for metric_type, metrics_dict in categorized_data.items():
            info = self.METRIC_TYPE_INFO.get(metric_type, {})

            with st.expander(
                f"{info.get('icon', '📊')} {info.get('name', metric_type.value)} "
                f"- {len(metrics_dict)} 项指标"
            ):
                # 创建指标表格
                metrics_df = pd.DataFrame(
                    [
                        {
                            "指标名称": field_name,
                            "数值": (
                                f"{value:.4f}" if isinstance(value, (int, float)) 
                                else str(value)
                            ),
                            "类型": (
                                "整数" if isinstance(value, int) 
                                else "浮点数" if isinstance(value, float) 
                                else "其他"
                            ),
                        }
                        for field_name, value in metrics_dict.items()
                        if value is not None
                    ]
                )

                if not metrics_df.empty:
                    st.dataframe(metrics_df, use_container_width=True, hide_index=True)
                else:
                    st.info("该类别下暂无有效指标数据")

    def _render_metrics_charts(
        self, 
        category_scores: dict[MetricType, float], 
        categorized_data: dict[MetricType, dict[str, Any]]
    ) -> None:
        """渲染指标图表"""
        st.subheader("📈 指标可视化")

        col1, col2 = st.columns([1, 1])

        with col1:
            # 类别得分雷达图
            self._render_category_radar_chart(category_scores)

        with col2:
            # 类别得分柱状图
            self._render_category_bar_chart(category_scores)

        # 各类别详细分布
        self._render_category_distribution_charts(categorized_data)

    def _render_category_radar_chart(self, category_scores: dict[MetricType, float]) -> None:
        """渲染类别得分雷达图"""
        if not category_scores:
            st.info("无数据可显示")
            return

        categories = [
            self.METRIC_TYPE_INFO.get(mt, {}).get('name', mt.value) 
            for mt in category_scores.keys()
        ]
        values = list(category_scores.values())

        fig = go.Figure()

        fig.add_trace(
            go.Scatterpolar(
                r=values, 
                theta=categories, 
                fill='toself', 
                name='指标得分', 
                line_color='rgb(32, 201, 151)'
            )
        )

        fig.update_layout(
            polar=dict(
                radialaxis=dict(
                    visible=True, 
                    range=[min(0, min(values) * 1.1), max(values) * 1.1]
                )
            ),
            showlegend=True,
            title="指标类别雷达图",
            height=400,
        )

        st.plotly_chart(fig, use_container_width=True)

    def _render_category_bar_chart(self, category_scores: dict[MetricType, float]) -> None:
        """渲染类别得分柱状图"""
        if not category_scores:
            st.info("无数据可显示")
            return

        df = pd.DataFrame(
            [
                {
                    'category': self.METRIC_TYPE_INFO.get(mt, {}).get('name', mt.value),
                    'score': score,
                    'color': self.METRIC_TYPE_INFO.get(mt, {}).get('color', '#888888'),
                }
                for mt, score in category_scores.items()
            ]
        )

        fig = px.bar(
            df,
            x='category',
            y='score',
            color='color',
            color_discrete_map={color: color for color in df['color'].unique()},
            title="指标类别得分对比",
        )

        fig.update_layout(
            xaxis_title="指标类别", 
            yaxis_title="得分", 
            legend_title="策略", 
            height=500
        )

        st.plotly_chart(fig, use_container_width=True)

    def _render_category_distribution_charts(
        self, 
        categorized_data: dict[MetricType, dict[str, Any]]
    ) -> None:
        """渲染各类别内部分布图表"""

        # 选择要展示的类别
        selected_categories = st.multiselect(
            "选择要查看详细分布的指标类别：",
            options=list(categorized_data.keys()),
            default=list(categorized_data.keys())[:3],  # 默认选择前3个
            format_func=lambda x: self.METRIC_TYPE_INFO.get(x, {}).get('name', x.value),
        )

        if not selected_categories:
            return

        # 为每个选中的类别创建分布图
        for metric_type in selected_categories:
            metrics_dict = categorized_data[metric_type]
            numeric_metrics = {
                k: v for k, v in metrics_dict.items() 
                if isinstance(v, (int, float)) and v != 0
            }

            if not numeric_metrics:
                continue

            info = self.METRIC_TYPE_INFO.get(metric_type, {})

            st.subheader(f"{info.get('icon', '📊')} {info.get('name', metric_type.value)} 分布")

            # 创建水平柱状图
            df = pd.DataFrame([{'metric': k, 'value': v} for k, v in numeric_metrics.items()])

            fig = px.bar(
                df,
                x='value',
                y='metric',
                orientation='h',
                title=f"{info.get('name', metric_type.value)} 各指标数值",
                color_discrete_sequence=[info.get('color', '#888888')],
            )

            fig.update_layout(
                xaxis_title="数值", 
                yaxis_title="指标名称", 
                height=max(300, len(numeric_metrics) * 30)
            )

            st.plotly_chart(fig, use_container_width=True)

    def _hex_to_rgb(self, hex_color: str) -> str:
        """将十六进制颜色转换为RGB字符串"""
        hex_color = hex_color.lstrip('#')
        try:
            rgb = tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
            return f"{rgb[0]}, {rgb[1]}, {rgb[2]}"
        except (ValueError, IndexError):
            return "136, 136, 136"  # 默认灰色

    def render_metrics_comparison(
        self, 
        metrics_list: list[PerformanceMetrics], 
        labels: list[str], 
        title: str = "📊 多策略指标对比"
    ) -> None:
        """渲染多个指标的对比图表

        Args:
            metrics_list: 多个PerformanceMetrics实例
            labels: 对应的标签列表
            title: 图表标题
        """
        if len(metrics_list) != len(labels):
            st.error("指标列表和标签列表长度不匹配")
            return

        st.subheader(title)

        # 准备对比数据
        comparison_data = []
        for i, (metrics, label) in enumerate(zip(metrics_list, labels, strict=False)):
            category_scores = metrics.aggregate_by_metric_type()
            for metric_type, score in category_scores.items():
                comparison_data.append({
                    'strategy': label,
                    'category': self.METRIC_TYPE_INFO.get(
                        metric_type, {}
                    ).get('name', metric_type.value),
                    'score': score,
                    'metric_type': metric_type,
                })

        if not comparison_data:
            st.info("无对比数据")
            return

        df = pd.DataFrame(comparison_data)

        # 分组柱状图
        fig = px.bar(
            df, 
            x='category', 
            y='score', 
            color='strategy', 
            barmode='group', 
            title="策略指标类别对比"
        )

        fig.update_layout(
            xaxis_title="指标类别", 
            yaxis_title="得分", 
            legend_title="策略", 
            height=500
        )

        st.plotly_chart(fig, use_container_width=True)

        # 详细对比表格
        st.subheader("📋 详细对比表格")

        pivot_df = df.pivot(index='category', columns='strategy', values='score')
        pivot_df = pivot_df.round(4)

        # 添加差异列（如果有多个策略）
        if len(labels) == 2:
            pivot_df['差异'] = (pivot_df.iloc[:, 1] - pivot_df.iloc[:, 0]).round(4)
            pivot_df['相对差异(%)'] = (
                (pivot_df.iloc[:, 1] / pivot_df.iloc[:, 0] - 1) * 100
            ).round(2)

        st.dataframe(pivot_df, use_container_width=True)


# 全局实例，便于在UI中使用
metric_display = MetricTypeDisplayComponent()

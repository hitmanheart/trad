"""进化可视化增强组件
基于666目录设计，完美融合现有架构

提供进化监控的高级可视化功能：
- 适应度趋势分析
- 部落性能对比
- 收敛分析
- 多样性追踪
- 代际对比分析
"""

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from config.unified_config_v2 import get_unified_config
from share.contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
)
from share.types.business_types import TraderType
from zinfra.logging import get_logger


class EvolutionVisualizationEnhanced:
    """进化可视化增强组件

    基于666目录的进化监控设计，与现有架构完美融合
    直接使用现有EvolutionMonitor作为数据源，避免适配器模式
    """

    def __init__(self, evolution_monitor=None):
        """初始化进化可视化组件

        Args:
            evolution_monitor: 现有的EvolutionMonitor实例，如果为None则尝试自动获取

        """
        self.evolution_monitor = evolution_monitor
        self.logger = get_logger(__name__)
        self.config = get_unified_config()

        # 部落颜色映射，与现有TraderType对应
        self.color_palette = {
            TraderType.STABLE: "#1f77b4",      # 蓝色 - 稳健型
            TraderType.TREND: "#ff7f0e",       # 橙色 - 趋势型
            TraderType.OPPORTUNISTIC: "#2ca02c", # 绿色 - 机会型
            TraderType.EXPLORER: "#d62728",     # 红色 - 探索型
        }

        # 可视化配置
        self.chart_config = {
            "height": 500,
            "margin": dict(l=50, r=50, t=50, b=50),
            "font_size": 12,
            "line_width": 2,
            "marker_size": 6,
        }

        self.logger.info("进化可视化增强组件初始化完成")

    def render_fitness_trend(self,
                           trader_types: list[TraderType],
                           time_range: EvolutionTimeRange,
                           show_smoothed: bool = True) -> None:
        """渲染适应度趋势图

        Args:
            trader_types: 要显示的交易员类型列表
            time_range: 时间范围
            show_smoothed: 是否显示平滑趋势线

        """
        try:
            st.subheader("🎯 适应度趋势分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据源")
                return

            # 从现有EvolutionMonitor获取数据
            trend_data = self._get_fitness_trend_data(trader_types, time_range)

            if trend_data.empty:
                st.info("暂无适应度趋势数据")
                return

            # 创建趋势图
            fig = go.Figure()

            for trader_type in trader_types:
                type_data = trend_data[trend_data["trader_type"] == trader_type.value]
                if not type_data.empty:
                    # 原始数据线
                    fig.add_trace(go.Scatter(
                        x=type_data["generation"],
                        y=type_data["fitness"],
                        mode="lines+markers",
                        name=f"{trader_type.value.title()}",
                        line=dict(
                            color=self.color_palette[trader_type],
                            width=self.chart_config["line_width"],
                        ),
                        marker=dict(size=self.chart_config["marker_size"]),
                        hovertemplate=(
                            f"<b>{trader_type.value.title()}</b><br>"
                            "代数: %{x}<br>"
                            "适应度: %{y:.4f}<br>"
                            "<extra></extra>"
                        ),
                    ))

                    # 平滑趋势线
                    if show_smoothed and len(type_data) > 3:
                        smoothed_fitness = self._smooth_data(type_data["fitness"].values)
                        fig.add_trace(go.Scatter(
                            x=type_data["generation"],
                            y=smoothed_fitness,
                            mode="lines",
                            name=f"{trader_type.value.title()} (趋势)",
                            line=dict(
                                color=self.color_palette[trader_type],
                                width=1,
                                dash="dash",
                            ),
                            opacity=0.7,
                            showlegend=False,
                            hoverinfo="skip",
                        ))

            # 更新布局
            fig.update_layout(
                title="适应度进化趋势",
                xaxis_title="代数",
                yaxis_title="适应度",
                height=self.chart_config["height"],
                margin=self.chart_config["margin"],
                hovermode="x unified",
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="right",
                    x=1,
                ),
            )

            st.plotly_chart(fig, use_container_width=True)

            # 显示统计信息
            self._show_fitness_statistics(trend_data, trader_types)

        except Exception as e:
            self.logger.error(f"渲染适应度趋势图失败: {e}")
            st.error(f"渲染适应度趋势图失败: {e}")

    def render_tribe_performance_comparison(self,
                                          generation_range: tuple[int, int] | None = None) -> None:
        """渲染部落性能对比

        Args:
            generation_range: 代数范围，格式为(start, end)

        """
        try:
            st.subheader("🏆 部落性能对比")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据源")
                return

            # 获取部落KPI数据
            kpi_data = self._get_tribe_kpi_data(generation_range)

            if not kpi_data:
                st.info("暂无部落性能数据")
                return

            # 创建性能对比图表
            col1, col2 = st.columns(2)

            with col1:
                # 适应度对比柱状图
                self._render_fitness_comparison_bar(kpi_data)

            with col2:
                # 性能雷达图
                self._render_performance_radar(kpi_data)

            # 详细性能表格
            self._render_performance_table(kpi_data)

        except Exception as e:
            self.logger.error(f"渲染部落性能对比失败: {e}")
            st.error(f"渲染部落性能对比失败: {e}")

    def render_convergence_analysis(self,
                                  trader_type: TraderType | None = None,
                                  analysis_window: int = 20) -> None:
        """渲染收敛分析

        Args:
            trader_type: 特定交易员类型，None表示分析所有类型
            analysis_window: 分析窗口大小

        """
        try:
            st.subheader("📈 收敛分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据源")
                return

            # 获取收敛分析数据
            convergence_data = self._get_convergence_data(trader_type, analysis_window)

            if convergence_data.empty:
                st.info("暂无收敛分析数据")
                return

            # 创建收敛分析图表
            fig = make_subplots(
                rows=2, cols=2,
                subplot_titles=("适应度收敛", "方差变化", "改进率", "收敛状态"),
                specs=[[{"secondary_y": False}, {"secondary_y": False}],
                       [{"secondary_y": False}, {"secondary_y": False}]],
            )

            # 适应度收敛曲线
            self._add_convergence_curve(fig, convergence_data, row=1, col=1)

            # 方差变化
            self._add_variance_curve(fig, convergence_data, row=1, col=2)

            # 改进率
            self._add_improvement_rate(fig, convergence_data, row=2, col=1)

            # 收敛状态指示器
            self._add_convergence_indicator(fig, convergence_data, row=2, col=2)

            fig.update_layout(
                height=800,
                showlegend=True,
                title_text="收敛分析仪表盘",
            )

            st.plotly_chart(fig, use_container_width=True)

            # 收敛诊断
            self._show_convergence_diagnosis(convergence_data)

        except Exception as e:
            self.logger.error(f"渲染收敛分析失败: {e}")
            st.error(f"渲染收敛分析失败: {e}")

    def render_diversity_tracking(self,
                                generations: int = 50,
                                diversity_metrics: list[str] = None) -> None:
        """渲染多样性追踪

        Args:
            generations: 追踪的代数
            diversity_metrics: 多样性指标列表

        """
        try:
            st.subheader("🌈 多样性追踪")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据源")
                return

            if diversity_metrics is None:
                diversity_metrics = ["novelty_score", "strategy_diversity", "performance_spread"]

            # 获取多样性数据
            diversity_data = self._get_diversity_data(generations, diversity_metrics)

            if diversity_data.empty:
                st.info("暂无多样性追踪数据")
                return

            # 多样性趋势图
            fig = go.Figure()

            for metric in diversity_metrics:
                if metric in diversity_data.columns:
                    fig.add_trace(go.Scatter(
                        x=diversity_data["generation"],
                        y=diversity_data[metric],
                        mode="lines+markers",
                        name=metric.replace("_", " ").title(),
                        line=dict(width=2),
                        marker=dict(size=4),
                    ))

            fig.update_layout(
                title="多样性指标趋势",
                xaxis_title="代数",
                yaxis_title="多样性指数",
                height=self.chart_config["height"],
                hovermode="x unified",
            )

            st.plotly_chart(fig, use_container_width=True)

            # 多样性热力图
            self._render_diversity_heatmap(diversity_data)

            # 多样性统计
            self._show_diversity_statistics(diversity_data, diversity_metrics)

        except Exception as e:
            self.logger.error(f"渲染多样性追踪失败: {e}")
            st.error(f"渲染多样性追踪失败: {e}")

    def render_generation_comparison(self,
                                   generation_list: list[int],
                                   comparison_metrics: list[str] = None) -> None:
        """渲染代际对比分析

        Args:
            generation_list: 要对比的代数列表
            comparison_metrics: 对比指标列表

        """
        try:
            st.subheader("⚖️ 代际对比分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据源")
                return

            if comparison_metrics is None:
                comparison_metrics = ["fitness", "total_return", "sharpe_ratio", "win_rate"]

            # 获取代际对比数据
            comparison_data = self._get_generation_comparison_data(
                generation_list, comparison_metrics,
            )

            if comparison_data.empty:
                st.info("暂无代际对比数据")
                return

            # 创建对比图表
            tabs = st.tabs(["指标对比", "分布对比", "进化轨迹"])

            with tabs[0]:
                self._render_metrics_comparison(comparison_data, comparison_metrics)

            with tabs[1]:
                self._render_distribution_comparison(comparison_data, generation_list)

            with tabs[2]:
                self._render_evolution_trajectory(comparison_data, generation_list)

        except Exception as e:
            self.logger.error(f"渲染代际对比分析失败: {e}")
            st.error(f"渲染代际对比分析失败: {e}")

    # ==================== 私有辅助方法 ====================

    def _get_fitness_trend_data(self,
                               trader_types: list[TraderType],
                               time_range: EvolutionTimeRange) -> pd.DataFrame:
        """从EvolutionMonitor获取适应度趋势数据"""
        try:
            if not hasattr(self.evolution_monitor, "performance_archive"):
                return pd.DataFrame()

            # 构建数据
            trend_records = []
            for trader_type in trader_types:
                type_key = trader_type.value
                if type_key in self.evolution_monitor.performance_archive:
                    type_data = self.evolution_monitor.performance_archive[type_key]
                    for generation, records in type_data.items():
                        for record in records:
                            trend_records.append({
                                "generation": generation,
                                "trader_type": trader_type.value,
                                "fitness": record.get("fitness", 0.0),
                                "total_return": record.get("total_return", 0.0),
                                "sharpe_ratio": record.get("sharpe_ratio", 0.0),
                                "timestamp": record.get("timestamp", datetime.now()),
                            })

            df = pd.DataFrame(trend_records)

            # 应用时间范围过滤
            if not df.empty:
                df = self._apply_time_range_filter(df, time_range)

            return df

        except Exception as e:
            self.logger.error(f"获取适应度趋势数据失败: {e}")
            return pd.DataFrame()

    def _get_tribe_kpi_data(
        self,
        generation_range: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        """获取部落KPI数据"""
        try:
            if not hasattr(self.evolution_monitor, "tribe_kpis"):
                return {}

            # 如果有DataFrame格式的KPI数据
            if hasattr(self.evolution_monitor.tribe_kpis, "to_dict"):
                kpi_dict = self.evolution_monitor.tribe_kpis.to_dict("records")
                return {record["trader_type"]: record for record in kpi_dict}

            # 否则从performance_archive计算KPI
            kpi_data = {}
            for trader_type in TraderType:
                type_key = trader_type.value
                if type_key in self.evolution_monitor.performance_archive:
                    type_data = self.evolution_monitor.performance_archive[type_key]

                    # 计算KPI指标
                    all_fitness = []
                    all_returns = []
                    generations = []

                    for gen, records in type_data.items():
                        if (generation_range is None or
                                (generation_range[0] <= gen <=
                                 generation_range[1])):
                            generations.append(gen)
                            for record in records:
                                all_fitness.append(record.get("fitness", 0.0))
                                all_returns.append(record.get("total_return", 0.0))

                    if all_fitness:
                        kpi_data[type_key] = {
                            "trader_type": type_key,
                            "avg_fitness": np.mean(all_fitness),
                            "best_fitness": np.max(all_fitness),
                            "worst_fitness": np.min(all_fitness),
                            "fitness_std": np.std(all_fitness),
                            "generations_tracked": len(generations),
                            "avg_return": np.mean(all_returns),
                            "stability_score": max(0.0, min(1.0,
                                1.0 - (np.std(all_fitness) /
                                      (np.mean(all_fitness) + 1e-8)),
                            )),
                        }

            return kpi_data

        except Exception as e:
            self.logger.error(f"获取部落KPI数据失败: {e}")
            return {}

    def _get_convergence_data(
        self,
        trader_type: TraderType | None,
        analysis_window: int,
    ) -> pd.DataFrame:
        """获取收敛分析数据"""
        try:
            # 实现收敛数据获取逻辑
            # 这里需要根据实际的EvolutionMonitor数据结构来实现
            convergence_records = []

            # 示例实现 - 需要根据实际数据结构调整
            if hasattr(self.evolution_monitor, "performance_archive"):
                target_types = [trader_type] if trader_type else list(TraderType)

                for t_type in target_types:
                    type_key = t_type.value
                    if type_key in self.evolution_monitor.performance_archive:
                        type_data = self.evolution_monitor.performance_archive[type_key]

                        # 计算滑动窗口统计
                        generations = sorted(type_data.keys())
                        for i, gen in enumerate(generations):
                            window_start = max(0, i - analysis_window + 1)
                            window_gens = generations[window_start:i+1]

                            window_fitness = []
                            for w_gen in window_gens:
                                for record in type_data[w_gen]:
                                    window_fitness.append(record.get("fitness", 0.0))

                            if window_fitness:
                                convergence_records.append({
                                    "generation": gen,
                                    "trader_type": type_key,
                                    "avg_fitness": np.mean(window_fitness),
                                    "fitness_variance": np.var(window_fitness),
                                    "improvement_rate": self._calculate_improvement_rate(
                                        window_fitness,
                                    ),
                                    "convergence_score": self._calculate_convergence_score(
                                        window_fitness,
                                    ),
                                })

        except Exception as e:
            self.logger.error(f"获取收敛分析数据失败: {e}")
            return pd.DataFrame()

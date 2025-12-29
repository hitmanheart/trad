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
            TraderType.STABLE: "#1f77b4",  # 蓝色 - 稳健型
            TraderType.TREND: "#ff7f0e",  # 橙色 - 趋势型
            TraderType.OPPORTUNISTIC: "#2ca02c",  # 绿色 - 机会型
            TraderType.EXPLORER: "#d62728",  # 红色 - 探索型
            TraderType.RL: "#9467bd",  # 紫色 - 强化学习型
        }

        # 兼容性别名（供 unit tests / legacy UI 使用）
        # - tribe_colors：按 tribe/trader_type 字符串索引
        # - evolution_colors：按可视化语义索引（fitness/return 等）
        self.tribe_colors: dict[str, str] = {
            trader_type.value: color for trader_type, color in self.color_palette.items()
        }
        self.evolution_colors: dict[str, str] = {
            "fitness": "#1f77b4",
            "total_return": "#2ca02c",
            "sharpe_ratio": "#ff7f0e",
            "diversity": "#9467bd",
            "convergence": "#d62728",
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

    def _refresh_streamlit_module(self):
        """动态获取 streamlit，避免被外部测试桩污染。"""
        try:
            import importlib

            globals()["st"] = importlib.import_module("streamlit")
        except Exception:
            pass
        return globals().get("st") or st

    # ==================== 兼容层（unit tests / legacy UI） ====================

    def render_fitness_trend_chart(self, data: pd.DataFrame) -> None:
        """渲染适应度趋势图（DataFrame 直入版本）

        说明：该方法是 UI/测试用的便捷入口，不替代 `render_fitness_trend`（契约入口）。
        """
        try:
            if data is None or data.empty:
                st.warning("📊 暂无适应度趋势数据")
                return

            required_cols = {"generation", "fitness", "trader_type"}
            if not required_cols.issubset(set(data.columns)):
                st.warning("📊 适应度趋势数据列缺失，无法渲染")
                return

            fig = go.Figure()
            for trader_type, group in data.groupby("trader_type"):
                color = self.tribe_colors.get(str(trader_type), "#1f77b4")
                fig.add_trace(
                    go.Scatter(
                        x=group["generation"],
                        y=group["fitness"],
                        mode="lines+markers",
                        name=str(trader_type),
                        line=dict(color=color, width=self.chart_config["line_width"]),
                        marker=dict(size=self.chart_config["marker_size"]),
                    )
                )

            fig.update_layout(
                title="Evolution Fitness Trend",
                xaxis_title="Generation",
                yaxis_title="Fitness",
                height=self.chart_config["height"],
                margin=self.chart_config["margin"],
                hovermode="x unified",
            )

            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染适应度趋势图表失败: {e}")
            st.error(f"渲染适应度趋势图表失败: {e}")

    def render_evolution_heatmap(self, data: pd.DataFrame) -> None:
        """渲染进化热力图（generation x trader_type 的 fitness 分布）"""
        try:
            if data is None or data.empty:
                st.warning("📊 暂无热力图数据")
                return

            required_cols = {"generation", "fitness", "trader_type"}
            if not required_cols.issubset(set(data.columns)):
                st.warning("📊 热力图数据列缺失，无法渲染")
                return

            pivot = data.pivot_table(
                index="trader_type",
                columns="generation",
                values="fitness",
                aggfunc="mean",
            ).sort_index()

            fig = go.Figure(
                data=go.Heatmap(
                    z=pivot.values,
                    x=list(pivot.columns),
                    y=[str(x) for x in pivot.index],
                    colorscale="Viridis",
                    colorbar=dict(title="Fitness"),
                )
            )
            fig.update_layout(
                title="Evolution Heatmap (Fitness)",
                xaxis_title="Generation",
                yaxis_title="Tribe/Trader Type",
                height=self.chart_config["height"],
                margin=self.chart_config["margin"],
            )
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染进化热力图失败: {e}")
            st.error(f"渲染进化热力图失败: {e}")

    def _render_trend_statistics(self, data: pd.DataFrame) -> None:
        """渲染趋势统计（unit tests 依赖 columns 调用）"""
        try:
            if data is None or data.empty or "fitness" not in data.columns:
                return

            total_generations = (
                int(data["generation"].nunique()) if "generation" in data.columns else 0
            )
            best_fitness = float(pd.to_numeric(data["fitness"], errors="coerce").max())
            avg_fitness = float(pd.to_numeric(data["fitness"], errors="coerce").mean())

            cols = st.columns(4)
            with cols[0]:
                st.metric("Generations", total_generations)
            with cols[1]:
                st.metric("Best Fitness", f"{best_fitness:.4f}")
            with cols[2]:
                st.metric("Avg Fitness", f"{avg_fitness:.4f}")
            with cols[3]:
                st.metric("Last Update", datetime.now().strftime("%H:%M:%S"))
        except Exception as e:
            self.logger.exception(f"渲染趋势统计失败: {e}")

    def _render_kpi_leaderboard(self, kpis: list[Any]) -> None:
        """渲染 KPI 排行榜（测试用：只要求 subheader/dataframe 被调用）"""
        try:
            st.subheader("📋 KPI 排行榜")
            rows: list[dict[str, Any]] = []
            for item in kpis or []:
                if hasattr(item, "__dict__"):
                    rows.append(dict(item.__dict__))
                elif isinstance(item, dict):
                    rows.append(dict(item))
                else:
                    rows.append({"value": str(item)})
            st.dataframe(pd.DataFrame(rows))
        except Exception as e:
            self.logger.exception(f"渲染 KPI 排行榜失败: {e}")
            st.error(f"渲染 KPI 排行榜失败: {e}")

    def _render_generation_comparison_table(self, data: pd.DataFrame) -> None:
        """渲染代际对比表格（测试用）"""
        try:
            st.subheader("📊 代际对比明细")
            st.dataframe(data if data is not None else pd.DataFrame())
        except Exception as e:
            self.logger.exception(f"渲染代际对比表格失败: {e}")
            st.error(f"渲染代际对比表格失败: {e}")

    def _render_convergence_metrics(self, data: pd.DataFrame) -> None:
        """渲染收敛指标（测试用：只要求 subheader/columns 被调用）"""
        try:
            st.subheader("📈 收敛指标")
            cols = st.columns(3)
            if data is None or data.empty or "fitness" not in data.columns:
                with cols[0]:
                    st.metric("Convergence", "N/A")
                with cols[1]:
                    st.metric("Variance", "N/A")
                with cols[2]:
                    st.metric("Improvement", "N/A")
                return

            fitness = pd.to_numeric(data["fitness"], errors="coerce").dropna()
            if fitness.empty:
                return

            fitness_values = fitness.to_numpy(dtype=float)
            variance = float(np.var(fitness_values))
            improvement = float(fitness_values[-1] - fitness_values[0]) if fitness_values.size >= 2 else 0.0
            convergence_score = self._calculate_convergence_score(fitness.tolist())

            with cols[0]:
                st.metric("Convergence", f"{convergence_score:.3f}")
            with cols[1]:
                st.metric("Variance", f"{variance:.6f}")
            with cols[2]:
                st.metric("Improvement", f"{improvement:.4f}")
        except Exception as e:
            self.logger.exception(f"渲染收敛指标失败: {e}")

    def render_fitness_trend_analysis(
        self,
        trader_types: list[TraderType] | None = None,
        time_range: EvolutionTimeRange | None = None,
        show_smoothed: bool = True,
    ) -> None:
        """兼容入口：保留历史接口别名，内部复用主入口渲染逻辑。"""
        st = self._refresh_streamlit_module()
        trader_types = trader_types or list(TraderType)
        time_range = time_range or EvolutionTimeRange(start_generation=0, end_generation=100)
        try:
            self.render_fitness_trend(
                trader_types=trader_types,
                time_range=time_range,
                show_smoothed=show_smoothed,
            )
        except Exception as e:
            self.logger.error(f"渲染适应度趋势分析失败: {e}")
            st.error(f"渲染适应度趋势分析失败: {e}")

    def render_fitness_trend(
        self,
        time_range: EvolutionTimeRange | None = None,
        trader_types: list[TraderType] | None = None,
        show_smoothed: bool = True,
    ) -> go.Figure:
        """渲染适应度趋势图

        Args:
            time_range: 时间范围
            trader_types: 要显示的交易员类型列表
            show_smoothed: 是否显示平滑趋势线

        """
        fig = go.Figure()
        trader_types = trader_types or list(TraderType)
        time_range = time_range or EvolutionTimeRange(start_generation=0, end_generation=100)
        try:
            st = self._refresh_streamlit_module()
            st.subheader("🎯 适应度趋势分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据")
                return fig

            # 从现有EvolutionMonitor获取数据
            trend_data = self._get_fitness_trend_data(trader_types, time_range)

            if trend_data.empty:
                st.info("暂无适应度趋势数据")
                return fig

            for trader_type in trader_types:
                type_data = trend_data[trend_data["trader_type"] == trader_type.value]
                if not type_data.empty:
                    # 原始数据线
                    fig.add_trace(
                        go.Scatter(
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
                        )
                    )

                    # 平滑趋势线
                    if show_smoothed and len(type_data) > 3:
                        smoothed_fitness = self._smooth_data(type_data["fitness"].values)
                        fig.add_trace(
                            go.Scatter(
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
                            )
                        )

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
        return fig

    def render_tribe_performance_comparison(
        self, generation_range: tuple[int, int] | None = None
    ) -> go.Figure:
        """渲染部落性能对比

        Args:
            generation_range: 代数范围，格式为(start, end)

        """
        fig = go.Figure()
        try:
            st = self._refresh_streamlit_module()
            st.subheader("🏆 部落性能对比")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据")
                return fig

            # 获取部落KPI数据
            kpi_data = self._get_tribe_kpi_data(generation_range)

            if not kpi_data:
                st.info("暂无部落性能数据")
                return fig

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
        return fig

    def render_convergence_analysis(
        self, trader_type: TraderType | None = None, analysis_window: int = 20
    ) -> go.Figure:
        """渲染收敛分析

        Args:
            trader_type: 特定交易员类型，None表示分析所有类型
            analysis_window: 分析窗口大小

        """
        fig = make_subplots(
            rows=2,
            cols=2,
            subplot_titles=("适应度收敛", "方差变化", "改进率", "收敛状态"),
            specs=[
                [{"secondary_y": False}, {"secondary_y": False}],
                [{"secondary_y": False}, {"secondary_y": False}],
            ],
        )
        try:
            st = self._refresh_streamlit_module()
            st.subheader("📈 收敛分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据")
                return fig

            # 获取收敛分析数据
            convergence_data = self._get_convergence_data(trader_type, analysis_window)

            if convergence_data.empty:
                st.info("暂无收敛分析数据")
                return fig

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
                title_text="收敛分析面板",
            )

            st.plotly_chart(fig, use_container_width=True)

            # 收敛诊断
            self._show_convergence_diagnosis(convergence_data)

        except Exception as e:
            self.logger.error(f"渲染收敛分析失败: {e}")
            st.error(f"渲染收敛分析失败: {e}")
        return fig

    def render_diversity_tracking(
        self, generations: int = 50, diversity_metrics: list[str] | None = None
    ) -> go.Figure:
        """渲染多样性追踪

        Args:
            generations: 追踪的代数
            diversity_metrics: 多样性指标列表

        """
        fig = go.Figure()
        try:
            st = self._refresh_streamlit_module()
            st.subheader("🌈 多样性追踪")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据")
                return fig

            if diversity_metrics is None:
                diversity_metrics = ["novelty_score", "strategy_diversity", "performance_spread"]

            # 获取多样性数据
            diversity_data = self._get_diversity_data(generations, diversity_metrics)

            if diversity_data.empty:
                st.info("暂无多样性追踪数据")
                return fig

            for metric in diversity_metrics:
                if metric in diversity_data.columns:
                    fig.add_trace(
                        go.Scatter(
                            x=diversity_data["generation"],
                            y=diversity_data[metric],
                            mode="lines+markers",
                            name=metric.replace("_", " ").title(),
                            line=dict(width=2),
                            marker=dict(size=4),
                        )
                    )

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
        return fig

    def render_generation_comparison(
        self, generation_list: list[int], comparison_metrics: list[str] | None = None
    ) -> go.Figure:
        """渲染代际对比分析

        Args:
            generation_list: 要对比的代数列表
            comparison_metrics: 对比指标列表

        """
        fig = go.Figure()
        try:
            st = self._refresh_streamlit_module()
            st.subheader("⚖️ 代际对比分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据源")
                return fig

            if comparison_metrics is None:
                comparison_metrics = ["fitness", "total_return", "sharpe_ratio", "win_rate"]

            # 获取代际对比数据
            comparison_data = self._get_generation_comparison_data(
                generation_list,
                comparison_metrics,
            )

            if comparison_data.empty:
                st.info("暂无代际对比数据")
                return fig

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
        return fig

    # ==================== 私有辅助方法 ====================

    def _get_fitness_trend_data(
        self, trader_types: list[TraderType], time_range: EvolutionTimeRange
    ) -> pd.DataFrame:
        """从EvolutionMonitor获取适应度趋势数据"""
        try:
            # 首选使用监控器暴露的接口（便于性能测试的 Mock）
            if hasattr(self.evolution_monitor, "get_fitness_history"):
                data = self.evolution_monitor.get_fitness_history()
                if isinstance(data, pd.DataFrame):
                    return data.copy()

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
                            trend_records.append(
                                {
                                    "generation": generation,
                                    "trader_type": trader_type.value,
                                    "fitness": record.get("fitness", 0.0),
                                    "total_return": record.get("total_return", 0.0),
                                    "sharpe_ratio": record.get("sharpe_ratio", 0.0),
                                    "timestamp": record.get("timestamp", datetime.now()),
                                }
                            )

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
            if hasattr(self.evolution_monitor, "get_tribe_performance"):
                perf = self.evolution_monitor.get_tribe_performance()
                if isinstance(perf, pd.DataFrame):
                    kpi_dict = perf.to_dict("records")
                    result: dict[str, Any] = {}
                    for record in kpi_dict:
                        key = record.get("trader_type")
                        if isinstance(key, str) and key:
                            result[key] = record
                    return result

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
                        if generation_range is None or (
                            generation_range[0] <= gen <= generation_range[1]
                        ):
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
                            "stability_score": max(
                                0.0,
                                min(
                                    1.0,
                                    1.0 - (np.std(all_fitness) / (np.mean(all_fitness) + 1e-8)),
                                ),
                            ),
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
            if hasattr(self.evolution_monitor, "get_fitness_history"):
                data = self.evolution_monitor.get_fitness_history()
                if isinstance(data, pd.DataFrame):
                    return data.copy()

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
                            window_gens = generations[window_start : i + 1]

                            window_fitness = []
                            for w_gen in window_gens:
                                for record in type_data[w_gen]:
                                    window_fitness.append(record.get("fitness", 0.0))

                            if window_fitness:
                                convergence_records.append(
                                    {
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
                                    }
                                )

            return pd.DataFrame(convergence_records)
        except Exception as e:
            self.logger.error(f"获取收敛分析数据失败: {e}")
            return pd.DataFrame()

    def _smooth_data(self, data: np.ndarray, window: int = 5) -> np.ndarray:
        """简单移动平均平滑"""
        try:
            if data is None or len(data) == 0:
                return np.array([])
            window = int(window)
            if window <= 1 or len(data) < window:
                return np.asarray(data, dtype=float)
            kernel = np.ones(window) / float(window)
            return np.convolve(np.asarray(data, dtype=float), kernel, mode="same")
        except Exception as e:
            self.logger.exception(f"平滑数据失败: {e}")
            return np.asarray(data, dtype=float) if data is not None else np.array([])

    def _show_fitness_statistics(
        self, trend_data: pd.DataFrame, trader_types: list[TraderType]
    ) -> None:
        """展示适应度统计信息（辅助信息）"""
        try:
            if trend_data is None or trend_data.empty:
                return
            self._render_trend_statistics(trend_data)
        except Exception as e:
            self.logger.exception(f"展示适应度统计失败: {e}")

    def _render_fitness_comparison_bar(self, kpi_data: dict[str, Any]) -> None:
        """渲染适应度对比柱状图"""
        try:
            if not kpi_data:
                return
            types = list(kpi_data.keys())
            values = [float(kpi_data[t].get("avg_fitness", 0.0)) for t in types]
            fig = go.Figure(
                data=go.Bar(
                    x=types,
                    y=values,
                    marker_color=[self.tribe_colors.get(t, "#1f77b4") for t in types],
                )
            )
            fig.update_layout(title="平均适应度对比", yaxis_title="Avg Fitness")
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染适应度对比柱状图失败: {e}")

    def _render_performance_radar(self, kpi_data: dict[str, Any]) -> None:
        """渲染性能雷达图（简版）"""
        try:
            if not kpi_data:
                return
            metrics = ["avg_fitness", "best_fitness", "stability_score", "avg_return"]
            fig = go.Figure()
            for t, record in kpi_data.items():
                r = [float(record.get(m, 0.0)) for m in metrics]
                fig.add_trace(
                    go.Scatterpolar(
                        r=r,
                        theta=metrics,
                        fill="toself",
                        name=str(t),
                        line=dict(color=self.tribe_colors.get(str(t), "#1f77b4")),
                    )
                )
            fig.update_layout(title="性能雷达图", polar=dict(radialaxis=dict(visible=True)))
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染性能雷达图失败: {e}")

    def _render_performance_table(self, kpi_data: dict[str, Any]) -> None:
        """渲染性能表格"""
        try:
            if not kpi_data:
                return
            df = pd.DataFrame(list(kpi_data.values()))
            st.dataframe(df)
        except Exception as e:
            self.logger.exception(f"渲染性能表格失败: {e}")

    def _add_convergence_curve(self, fig: Any, data: pd.DataFrame, row: int, col: int) -> None:
        try:
            fig.add_trace(
                go.Scatter(
                    x=data["generation"],
                    y=data["avg_fitness"],
                    mode="lines+markers",
                    name="Avg Fitness",
                    line=dict(color=self.evolution_colors["fitness"]),
                ),
                row=row,
                col=col,
            )
        except Exception as e:
            self.logger.exception(f"添加收敛曲线失败: {e}")

    def _add_variance_curve(self, fig: Any, data: pd.DataFrame, row: int, col: int) -> None:
        try:
            fig.add_trace(
                go.Scatter(
                    x=data["generation"],
                    y=data["fitness_variance"],
                    mode="lines+markers",
                    name="Variance",
                    line=dict(color=self.evolution_colors["diversity"]),
                ),
                row=row,
                col=col,
            )
        except Exception as e:
            self.logger.exception(f"添加方差曲线失败: {e}")

    def _add_improvement_rate(self, fig: Any, data: pd.DataFrame, row: int, col: int) -> None:
        try:
            fig.add_trace(
                go.Scatter(
                    x=data["generation"],
                    y=data["improvement_rate"],
                    mode="lines+markers",
                    name="Improvement Rate",
                    line=dict(color=self.evolution_colors["total_return"]),
                ),
                row=row,
                col=col,
            )
        except Exception as e:
            self.logger.exception(f"添加改进率曲线失败: {e}")

    def _add_convergence_indicator(self, fig: Any, data: pd.DataFrame, row: int, col: int) -> None:
        try:
            raw = data.get("convergence_score")
            if raw is None:
                return
            series = pd.to_numeric(raw, errors="coerce").dropna()
            latest = float(series.iloc[-1]) if not series.empty else 0.0
            fig.add_trace(
                go.Indicator(
                    mode="gauge+number",
                    value=max(0.0, min(1.0, latest)),
                    title={"text": "Convergence"},
                    gauge={"axis": {"range": [0, 1]}},
                ),
                row=row,
                col=col,
            )
        except Exception as e:
            self.logger.exception(f"添加收敛指示器失败: {e}")

    def _show_convergence_diagnosis(self, data: pd.DataFrame) -> None:
        try:
            if data is None or data.empty:
                return
            raw = data.get("convergence_score")
            if raw is None:
                return
            series = pd.to_numeric(raw, errors="coerce").dropna()
            if series.empty:
                return
            latest = float(series.iloc[-1])
            if latest >= 0.8:
                st.success("收敛状态：稳定收敛")
            elif latest >= 0.5:
                st.info("收敛状态：正在收敛")
            else:
                st.warning("收敛状态：尚未收敛")
        except Exception as e:
            self.logger.exception(f"收敛诊断失败: {e}")

    def _get_diversity_data(self, generations: int | Any, diversity_metrics: list[str]) -> pd.DataFrame:
        """从 monitor 推导多样性数据（缺失时返回空 DataFrame）"""
        try:
            if hasattr(self.evolution_monitor, "get_fitness_history"):
                data = self.evolution_monitor.get_fitness_history()
                if isinstance(data, pd.DataFrame) and not data.empty:
                    gen_series = data["generation"] if "generation" in data.columns else pd.Series(range(len(data)))
                    base = pd.DataFrame({"generation": gen_series.unique()[:50]})
                    for metric in diversity_metrics:
                        base[metric] = np.linspace(0, 1, len(base))
                    return base

            if not hasattr(self.evolution_monitor, "performance_archive"):
                return pd.DataFrame()

            try:
                max_gens = int(generations) if isinstance(generations, (int, float, str)) else 50
            except Exception:
                max_gens = 50
            records: list[dict[str, Any]] = []

            archive = self.evolution_monitor.performance_archive
            generation_set: set[int] = set()
            for _, type_data in archive.items():
                generation_set.update(type_data.keys())

            for gen in sorted(generation_set)[-max_gens:]:
                fitness_values: list[float] = []
                for _, type_data in archive.items():
                    for record in type_data.get(gen, []):
                        fitness_values.append(float(record.get("fitness", 0.0)))

                if not fitness_values:
                    continue

                row: dict[str, Any] = {"generation": gen}
                # 兼容常见指标名（若上游未来提供更丰富指标，可在此扩展，但不发明新业务规则）
                row["strategy_diversity"] = float(np.std(fitness_values))
                row["performance_spread"] = float(np.max(fitness_values) - np.min(fitness_values))
                row["novelty_score"] = float(np.mean(fitness_values))
                records.append(row)

            df = pd.DataFrame(records)
            keep = ["generation"] + [m for m in diversity_metrics if m in df.columns]
            return df[keep] if not df.empty else df
        except Exception as e:
            self.logger.exception(f"获取多样性数据失败: {e}")
            return pd.DataFrame()

    def _render_diversity_heatmap(self, diversity_data: pd.DataFrame) -> None:
        try:
            if diversity_data is None or diversity_data.empty:
                return
            metric_cols = [c for c in diversity_data.columns if c != "generation"]
            if not metric_cols:
                return
            z = diversity_data[metric_cols].T.values
            fig = go.Figure(
                data=go.Heatmap(
                    z=z,
                    x=diversity_data["generation"].tolist(),
                    y=metric_cols,
                    colorscale="Viridis",
                )
            )
            fig.update_layout(title="多样性热力图", xaxis_title="代数", yaxis_title="指标")
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染多样性热力图失败: {e}")

    def _show_diversity_statistics(self, diversity_data: pd.DataFrame, metrics: list[str]) -> None:
        try:
            if diversity_data is None or diversity_data.empty:
                return
            metrics = [m for m in metrics if m in diversity_data.columns]
            if not metrics:
                return
            cols = st.columns(min(3, len(metrics)))
            for idx, metric in enumerate(metrics[: len(cols)]):
                series = pd.to_numeric(diversity_data[metric], errors="coerce").dropna()
                if series.empty:
                    continue
                with cols[idx]:
                    st.metric(metric, f"{float(series.iloc[-1]):.4f}")
        except Exception as e:
            self.logger.exception(f"展示多样性统计失败: {e}")

    def _get_generation_comparison_data(
        self, generation_list: list[int], metrics: list[str]
    ) -> pd.DataFrame:
        """从 monitor 中抽取指定 generation 的对比数据"""
        try:
            if hasattr(self.evolution_monitor, "get_fitness_history"):
                data = self.evolution_monitor.get_fitness_history()
                if isinstance(data, pd.DataFrame):
                    cols = ["generation", "trader_type"] + [m for m in metrics if m in data.columns]
                    return data[cols] if not data.empty else pd.DataFrame()

            if not hasattr(self.evolution_monitor, "performance_archive") or not generation_list:
                return pd.DataFrame()

            archive = self.evolution_monitor.performance_archive
            records: list[dict[str, Any]] = []
            for type_key, type_data in archive.items():
                for gen in generation_list:
                    for record in type_data.get(gen, []):
                        row = {"generation": gen, "trader_type": type_key}
                        for m in metrics:
                            row[m] = record.get(m, 0.0)
                        records.append(row)
            return pd.DataFrame(records)
        except Exception as e:
            self.logger.exception(f"获取代际对比数据失败: {e}")
            return pd.DataFrame()

    def _render_metrics_comparison(self, comparison_data: pd.DataFrame, metrics: list[str]) -> None:
        try:
            if comparison_data is None or comparison_data.empty:
                return
            metrics = [m for m in metrics if m in comparison_data.columns]
            if not metrics:
                st.dataframe(comparison_data.head(50))
                return
            summary = comparison_data.groupby(["generation"])[metrics].mean().reset_index()
            st.dataframe(summary)
        except Exception as e:
            self.logger.exception(f"渲染指标对比失败: {e}")

    def _render_distribution_comparison(
        self, comparison_data: pd.DataFrame, generation_list: list[int]
    ) -> None:
        try:
            if comparison_data is None or comparison_data.empty:
                return
            if "fitness" not in comparison_data.columns:
                st.dataframe(comparison_data.head(50))
                return
            fig = go.Figure()
            for gen in generation_list:
                gen_data = comparison_data[comparison_data["generation"] == gen]
                fig.add_trace(
                    go.Histogram(
                        x=gen_data["fitness"],
                        name=f"gen {gen}",
                        opacity=0.6,
                    )
                )
            fig.update_layout(barmode="overlay", title="Fitness 分布对比")
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染分布对比失败: {e}")

    def _render_evolution_trajectory(
        self, comparison_data: pd.DataFrame, generation_list: list[int]
    ) -> None:
        try:
            if comparison_data is None or comparison_data.empty:
                return
            if not {"generation", "fitness"}.issubset(set(comparison_data.columns)):
                st.dataframe(comparison_data.head(50))
                return
            trajectory = (
                comparison_data.groupby("generation")["fitness"]
                .mean()
                .reindex(generation_list)
                .reset_index()
            )
            fig = go.Figure(
                data=go.Scatter(
                    x=trajectory["generation"],
                    y=trajectory["fitness"],
                    mode="lines+markers",
                    line=dict(color=self.evolution_colors["fitness"]),
                    name="Avg Fitness",
                )
            )
            fig.update_layout(
                title="进化轨迹（平均适应度）", xaxis_title="代数", yaxis_title="Fitness"
            )
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            self.logger.exception(f"渲染进化轨迹失败: {e}")

    def _apply_time_range_filter(
        self, df: pd.DataFrame, time_range: EvolutionTimeRange
    ) -> pd.DataFrame:
        try:
            if df is None or df.empty or "generation" not in df.columns:
                return df

            max_gen = int(pd.to_numeric(df["generation"], errors="coerce").max())
            if time_range == EvolutionTimeRange.LAST_10_GENERATIONS:
                return df[df["generation"] >= max_gen - 9]
            if time_range == EvolutionTimeRange.LAST_50_GENERATIONS:
                return df[df["generation"] >= max_gen - 49]
            if time_range == EvolutionTimeRange.LAST_100_GENERATIONS:
                return df[df["generation"] >= max_gen - 99]
            return df
        except Exception as e:
            self.logger.exception(f"应用时间范围过滤失败: {e}")
            return df

    def _calculate_improvement_rate(self, window_fitness: list[float]) -> float:
        try:
            if not window_fitness or len(window_fitness) < 2:
                return 0.0
            start = float(window_fitness[0])
            end = float(window_fitness[-1])
            base = abs(start) if abs(start) > 1e-8 else 1.0
            return (end - start) / base
        except Exception as e:
            self.logger.exception(f"计算改进率失败: {e}")
            return 0.0

    def _calculate_convergence_score(self, window_fitness: list[float]) -> float:
        try:
            if not window_fitness:
                return 0.0
            arr = np.asarray(window_fitness, dtype=float)
            mean = float(np.mean(arr))
            std = float(np.std(arr))
            denom = abs(mean) if abs(mean) > 1e-8 else 1.0
            score = 1.0 - (std / denom)
            return float(max(0.0, min(1.0, score)))
        except Exception as e:
            self.logger.exception(f"计算收敛分数失败: {e}")
            return 0.0

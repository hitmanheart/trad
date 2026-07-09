"""
文件路径：zui/components/evolution_visualization_enhanced_heavy_mixin.py
文件名：evolution_visualization_enhanced_heavy_mixin.py
主要职责：EvolutionVisualizationEnhanced 的重型渲染/数据方法同层拆分（超大文件治理，>800）。

说明：
- 仅做同层拆分与职责聚合，不改业务语义；
- 对外 import surface 保持由 evolution_visualization_enhanced.py 统一提供。
"""

from __future__ import annotations

import logging
from types import TracebackType
from typing import TYPE_CHECKING, Protocol, SupportsFloat, SupportsIndex, cast

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from share.contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
)
from share.types.business_types import TraderType


class _StreamlitContext(Protocol):
    def __enter__(self) -> object: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> object: ...


class _StreamlitLike(Protocol):
    def subheader(self, body: object, *args: object, **kwargs: object) -> object: ...

    def warning(self, body: object, *args: object, **kwargs: object) -> object: ...

    def info(self, body: object, *args: object, **kwargs: object) -> object: ...

    def error(self, body: object, *args: object, **kwargs: object) -> object: ...

    def plotly_chart(self, figure_or_data: object, *args: object, **kwargs: object) -> object: ...

    def tabs(self, tabs: list[str]) -> list[_StreamlitContext]: ...


class _PerformanceArchiveMonitor(Protocol):
    performance_archive: dict[str, dict[int, list[dict[str, object]]]]


def _as_streamlit_like(value: object) -> _StreamlitLike:
    return cast(_StreamlitLike, value)


def _as_performance_archive_monitor(value: object) -> _PerformanceArchiveMonitor | None:
    archive = getattr(value, "performance_archive", None)
    if isinstance(archive, dict):
        return cast(_PerformanceArchiveMonitor, value)
    return None


def _to_float(value: object, default: float = 0.0) -> float:
    try:
        if isinstance(value, (str, bytes, bytearray, SupportsFloat, SupportsIndex)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


class EvolutionVisualizationEnhancedHeavyMixin:
    # Type-only contract for composed class (implemented by EvolutionVisualizationEnhanced).
    evolution_monitor: object | None
    logger: logging.Logger
    color_palette: dict[TraderType, str]
    chart_config: dict[str, object]

    if TYPE_CHECKING:
        def _refresh_streamlit_module(self) -> _StreamlitLike: ...

        def _get_fitness_trend_data(
            self,
            trader_types: list[TraderType],
            time_range: EvolutionTimeRange,
        ) -> pd.DataFrame: ...

        def _smooth_data(self, data: np.ndarray, window: int = 5) -> np.ndarray: ...
        def _show_fitness_statistics(self, trend_data: pd.DataFrame, trader_types: list[TraderType]) -> None: ...

        def _add_convergence_curve(self, fig: go.Figure, df: pd.DataFrame, *, row: int, col: int) -> None: ...
        def _add_variance_curve(self, fig: go.Figure, df: pd.DataFrame, *, row: int, col: int) -> None: ...
        def _add_improvement_rate(self, fig: go.Figure, df: pd.DataFrame, *, row: int, col: int) -> None: ...
        def _add_convergence_indicator(self, fig: go.Figure, df: pd.DataFrame, *, row: int, col: int) -> None: ...
        def _show_convergence_diagnosis(self, df: pd.DataFrame) -> None: ...
        def _calculate_improvement_rate(self, window_fitness: list[float]) -> float: ...
        def _calculate_convergence_score(self, window_fitness: list[float]) -> float: ...

        def _get_generation_comparison_data(
            self,
            generation_list: list[int],
            comparison_metrics: list[str],
        ) -> pd.DataFrame: ...

        def _render_metrics_comparison(self, df: pd.DataFrame, comparison_metrics: list[str]) -> None: ...
        def _render_distribution_comparison(self, df: pd.DataFrame, generation_list: list[int]) -> None: ...
        def _render_evolution_trajectory(self, df: pd.DataFrame, generation_list: list[int]) -> None: ...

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
        time_range = time_range or EvolutionTimeRange.LAST_100_GENERATIONS
        st: _StreamlitLike | None = None
        try:
            st = _as_streamlit_like(self._refresh_streamlit_module())
            st.subheader("🎯 适应度趋势分析")

            if not self.evolution_monitor:
                st.warning("未找到进化监控器数据")
                return fig

            # 从现有策略监控正式服务获取数据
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
                        smoothed_fitness = self._smooth_data(np.asarray(type_data["fitness"].values))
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

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("渲染适应度趋势图失败: %s", e)
            if st is not None:
                st.error(f"渲染适应度趋势图失败: {e}")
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
        st: _StreamlitLike | None = None
        try:
            st = _as_streamlit_like(self._refresh_streamlit_module())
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

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("渲染收敛分析失败: %s", e)
            if st is not None:
                st.error(f"渲染收敛分析失败: {e}")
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
        st: _StreamlitLike | None = None
        try:
            st = _as_streamlit_like(self._refresh_streamlit_module())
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

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("渲染代际对比分析失败: %s", e)
            if st is not None:
                st.error(f"渲染代际对比分析失败: {e}")
        return fig

    def _get_tribe_kpi_data(
        self,
        generation_range: tuple[int, int] | None = None,
    ) -> dict[str, object]:
        """获取 Trader KPI 数据"""
        try:
            monitor = self.evolution_monitor
            if monitor is None:
                return {}

            if hasattr(monitor, "get_tribe_performance"):
                perf = monitor.get_tribe_performance()
                if isinstance(perf, pd.DataFrame):
                    kpi_dict = perf.to_dict("records")
                    result: dict[str, object] = {}
                    for kpi_record in kpi_dict:
                        key = kpi_record.get("trader_type")
                        if isinstance(key, str) and key:
                            result[key] = dict(kpi_record)
                    return result

            if not hasattr(monitor, "tribe_kpis"):
                return {}

            # 如果有 DataFrame 格式的 Trader KPI 数据
            if hasattr(monitor.tribe_kpis, "to_dict"):
                kpi_dict = monitor.tribe_kpis.to_dict("records")
                return {str(record["trader_type"]): dict(record) for record in kpi_dict}

            # 否则从 performance_archive 计算 Trader KPI（兼容只读历史样本）
            archive_monitor = _as_performance_archive_monitor(monitor)
            if archive_monitor is None:
                return {}
            kpi_data: dict[str, object] = {}
            for trader_type in TraderType:
                type_key = trader_type.value
                if type_key in archive_monitor.performance_archive:
                    type_data = archive_monitor.performance_archive[type_key]

                    # 计算 KPI 指标
                    all_fitness = []
                    all_returns = []
                    generations = []

                    for gen, records in type_data.items():
                        if generation_range is None or (
                            generation_range[0] <= gen <= generation_range[1]
                        ):
                            generations.append(gen)
                            for archive_record in records:
                                all_fitness.append(_to_float(archive_record.get("fitness"), 0.0))
                                all_returns.append(_to_float(archive_record.get("total_return"), 0.0))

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

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取 Trader KPI 数据失败: %s", e)
            return {}

    def _get_convergence_data(
        self,
        trader_type: TraderType | None,
        analysis_window: int,
    ) -> pd.DataFrame:
        """获取收敛分析数据"""
        try:
            monitor = self.evolution_monitor
            if monitor is None:
                return pd.DataFrame()

            if hasattr(monitor, "get_fitness_history"):
                data = monitor.get_fitness_history()
                if isinstance(data, pd.DataFrame):
                    if data.empty:
                        return pd.DataFrame()

                    expected_cols = {
                        "generation",
                        "avg_fitness",
                        "fitness_variance",
                        "improvement_rate",
                        "convergence_score",
                    }
                    if expected_cols.issubset(set(data.columns)):
                        display = data.copy()
                        if trader_type is not None and "trader_type" in display.columns:
                            display = display[
                                display["trader_type"].astype(str).str.lower() == trader_type.value
                            ]
                        return display.reset_index(drop=True)

                    required_raw_cols = {"generation", "fitness"}
                    if not required_raw_cols.issubset(set(data.columns)):
                        return pd.DataFrame()

                    raw = data.copy()
                    raw["generation"] = pd.to_numeric(raw["generation"], errors="coerce")
                    raw["fitness"] = pd.to_numeric(raw["fitness"], errors="coerce")
                    raw = raw.dropna(subset=["generation", "fitness"])
                    if raw.empty:
                        return pd.DataFrame()
                    raw["generation"] = raw["generation"].astype(int)

                    if "trader_type" in raw.columns:
                        raw["trader_type"] = raw["trader_type"].astype(str).str.lower()
                    else:
                        raw["trader_type"] = "all"

                    target_types = (
                        [trader_type.value]
                        if trader_type is not None
                        else sorted({str(x) for x in raw["trader_type"].dropna().tolist() if str(x).strip()})
                    )
                    convergence_records: list[dict[str, object]] = []
                    for type_key in target_types:
                        type_df = raw[raw["trader_type"] == type_key]
                        if type_df.empty:
                            continue
                        generations = sorted({int(x) for x in type_df["generation"].tolist()})
                        for i, gen in enumerate(generations):
                            window_start = max(0, i - analysis_window + 1)
                            window_gens = generations[window_start : i + 1]
                            window_df = type_df[type_df["generation"].isin(window_gens)]
                            window_fitness = pd.to_numeric(window_df["fitness"], errors="coerce").dropna().tolist()
                            if not window_fitness:
                                continue
                            convergence_records.append(
                                {
                                    "generation": gen,
                                    "trader_type": type_key,
                                    "avg_fitness": float(np.mean(window_fitness)),
                                    "fitness_variance": float(np.var(window_fitness)),
                                    "improvement_rate": float(
                                        self._calculate_improvement_rate(window_fitness)
                                    ),
                                    "convergence_score": float(
                                        self._calculate_convergence_score(window_fitness)
                                    ),
                                }
                            )
                    return pd.DataFrame(convergence_records)

            # 实现收敛数据获取逻辑
            # 这里根据当前策略监控服务/历史兼容 archive 结构读取
            convergence_records = []

            # 示例实现 - 需要根据实际数据结构调整
            archive_monitor = _as_performance_archive_monitor(monitor)
            if archive_monitor is not None:
                archive_target_types: list[TraderType] = (
                    [trader_type] if trader_type is not None else list(TraderType)
                )

                for t_type in archive_target_types:
                    type_key = t_type.value
                    if type_key in archive_monitor.performance_archive:
                        type_data = archive_monitor.performance_archive[type_key]

                        # 计算滑动窗口统计
                        generations = sorted(type_data.keys())
                        for i, gen in enumerate(generations):
                            window_start = max(0, i - analysis_window + 1)
                            window_gens = generations[window_start : i + 1]

                            window_fitness = []
                            for w_gen in window_gens:
                                for record in type_data[w_gen]:
                                    window_fitness.append(_to_float(record.get("fitness"), 0.0))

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
        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            self.logger.error("获取收敛分析数据失败: %s", e)
            return pd.DataFrame()

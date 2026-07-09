"""进化可视化组件

用于显示策略进化、模型优化等过程的可视化图表。
支持多种图表类型和交互式展示。
"""

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from zinfra.logging import get_logger

logger = get_logger(__name__)


JsonDict = dict[str, object]
JsonRows = Sequence[Mapping[str, object]]


def _float_or_zero(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip() or "0")
        except (TypeError, ValueError, OverflowError):
            return 0.0
    return 0.0


def _sequence_or_empty(value: object) -> Sequence[object]:
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return value
    return ()


class EvolutionVisualization:
    """进化可视化组件"""

    def __init__(self) -> None:
        """初始化进化可视化组件"""
        self.color_palette = [
            "#1f77b4",
            "#ff7f0e",
            "#2ca02c",
            "#d62728",
            "#9467bd",
            "#8c564b",
            "#e377c2",
            "#7f7f7f",
            "#bcbd22",
            "#17becf",
        ]

    def render_evolution_timeline(self, evolution_data: JsonRows) -> None:
        """渲染进化时间线

        Args:
            evolution_data: 进化数据列表

        """
        try:
            if not evolution_data:
                st.info("暂无进化数据")
                return

            st.subheader("📈 策略进化时间线")

            # 准备数据
            df = pd.DataFrame(evolution_data)

            # 创建时间线图表
            fig = go.Figure()

            # 添加性能指标线
            if "performance" in df.columns:
                fig.add_trace(
                    go.Scatter(
                        x=df["timestamp"] if "timestamp" in df.columns else range(len(df)),
                        y=df["performance"],
                        mode="lines+markers",
                        name="性能指标",
                        line=dict(color="#1f77b4", width=2),
                        marker=dict(size=6),
                    )
                )

            # 添加适应度线
            if "fitness" in df.columns:
                fig.add_trace(
                    go.Scatter(
                        x=df["timestamp"] if "timestamp" in df.columns else range(len(df)),
                        y=df["fitness"],
                        mode="lines+markers",
                        name="适应度",
                        line=dict(color="#ff7f0e", width=2),
                        marker=dict(size=6),
                        yaxis="y2",
                    )
                )

            # 更新布局
            fig.update_layout(
                title="策略进化趋势",
                xaxis_title="时间",
                yaxis_title="性能指标",
                yaxis2=dict(
                    title="适应度",
                    overlaying="y",
                    side="right",
                ),
                hovermode="x unified",
                height=400,
            )

            st.plotly_chart(fig, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染进化时间线失败: %s", e)
            st.error(f"显示进化时间线时出错: {e!s}")

    def render_parameter_evolution(self, param_history: dict[str, list[float]]) -> None:
        """渲染参数进化过程

        Args:
            param_history: 参数历史数据

        """
        try:
            if not param_history:
                st.info("暂无参数进化数据")
                return

            st.subheader("🔧 参数进化过程")

            # 创建子图
            fig = go.Figure()

            # 为每个参数添加线条
            for i, (param_name, values) in enumerate(param_history.items()):
                color = self.color_palette[i % len(self.color_palette)]
                fig.add_trace(
                    go.Scatter(
                        x=list(range(len(values))),
                        y=values,
                        mode="lines+markers",
                        name=param_name,
                        line=dict(color=color, width=2),
                        marker=dict(size=4),
                    )
                )

            fig.update_layout(
                title="参数优化轨迹",
                xaxis_title="迭代次数",
                yaxis_title="参数值",
                hovermode="x unified",
                height=400,
            )

            st.plotly_chart(fig, use_container_width=True)

            # 显示参数统计
            self._render_parameter_statistics(param_history)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染参数进化失败: %s", e)
            st.error(f"显示参数进化时出错: {e!s}")

    def render_fitness_landscape(self, fitness_data: JsonRows) -> None:
        """渲染适应度景观

        Args:
            fitness_data: 适应度数据

        """
        try:
            if not fitness_data:
                st.info("暂无适应度数据")
                return

            st.subheader("🏔️ 适应度景观")

            df = pd.DataFrame(fitness_data)

            # 3D散点图
            if all(col in df.columns for col in ["param1", "param2", "fitness"]):
                fig = go.Figure(
                    data=[
                        go.Scatter3d(
                            x=df["param1"],
                            y=df["param2"],
                            z=df["fitness"],
                            mode="markers",
                            marker=dict(
                                size=5,
                                color=df["fitness"],
                                colorscale="Viridis",
                                showscale=True,
                                colorbar=dict(title="适应度"),
                            ),
                            text=[f"适应度: {f:.4f}" for f in df["fitness"]],
                            hovertemplate="参数1: %{x}<br>参数2: %{y}<br>%{text}<extra></extra>",
                        )
                    ]
                )

                fig.update_layout(
                    title="适应度景观 (3D)",
                    scene=dict(
                        xaxis_title="参数1",
                        yaxis_title="参数2",
                        zaxis_title="适应度",
                    ),
                    height=500,
                )

                st.plotly_chart(fig, use_container_width=True)
            # 2D热力图
            elif "generation" in df.columns and "fitness" in df.columns:
                fig = px.line(df, x="generation", y="fitness", title="适应度进化曲线")
                st.plotly_chart(fig, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染适应度景观失败: %s", e)
            st.error(f"显示适应度景观时出错: {e!s}")

    def render_population_diversity(self, diversity_data: JsonRows) -> None:
        """渲染种群多样性

        Args:
            diversity_data: 多样性数据

        """
        try:
            if not diversity_data:
                st.info("暂无多样性数据")
                return

            st.subheader("🌈 种群多样性分析")

            df = pd.DataFrame(diversity_data)

            col1, col2 = st.columns(2)

            with col1:
                # 多样性指标趋势
                if "diversity_index" in df.columns:
                    fig = go.Figure()
                    fig.add_trace(
                        go.Scatter(
                            x=df.index,
                            y=df["diversity_index"],
                            mode="lines+markers",
                            name="多样性指数",
                            line=dict(color="#2ca02c", width=2),
                        )
                    )

                    fig.update_layout(
                        title="多样性指数变化",
                        xaxis_title="代数",
                        yaxis_title="多样性指数",
                        height=300,
                    )

                    st.plotly_chart(fig, use_container_width=True)

            with col2:
                # 种群分布
                if "fitness_std" in df.columns:
                    fig = go.Figure()
                    fig.add_trace(
                        go.Scatter(
                            x=df.index,
                            y=df["fitness_std"],
                            mode="lines+markers",
                            name="适应度标准差",
                            line=dict(color="#d62728", width=2),
                        )
                    )

                    fig.update_layout(
                        title="适应度分布离散度",
                        xaxis_title="代数",
                        yaxis_title="标准差",
                        height=300,
                    )

                    st.plotly_chart(fig, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染种群多样性失败: %s", e)
            st.error(f"显示种群多样性时出错: {e!s}")

    def render_convergence_analysis(self, convergence_data: Mapping[str, object]) -> None:
        """渲染收敛性分析

        Args:
            convergence_data: 收敛性数据

        """
        try:
            st.subheader("📊 收敛性分析")

            col1, col2, col3 = st.columns(3)

            with col1:
                # 收敛速度
                convergence_rate = _float_or_zero(convergence_data.get("convergence_rate", 0.0))
                st.metric("收敛速度", f"{convergence_rate:.4f}")

            with col2:
                # 收敛代数
                convergence_generation = convergence_data.get("convergence_generation", 0)
                st.metric("收敛代数", str(convergence_generation))

            with col3:
                # 最终适应度
                final_fitness = _float_or_zero(convergence_data.get("final_fitness", 0.0))
                st.metric("最终适应度", f"{final_fitness:.4f}")

            # 收敛曲线
            if "fitness_history" in convergence_data:
                fitness_history = convergence_data["fitness_history"]

                fig = go.Figure()

                # 最佳适应度
                if isinstance(fitness_history, Mapping) and "best_fitness" in fitness_history:
                    best_fitness = _sequence_or_empty(fitness_history["best_fitness"])
                    fig.add_trace(
                        go.Scatter(
                            x=list(range(len(best_fitness))),
                            y=list(best_fitness),
                            mode="lines",
                            name="最佳适应度",
                            line=dict(color="#1f77b4", width=3),
                        )
                    )

                # 平均适应度
                if isinstance(fitness_history, Mapping) and "avg_fitness" in fitness_history:
                    avg_fitness = _sequence_or_empty(fitness_history["avg_fitness"])
                    fig.add_trace(
                        go.Scatter(
                            x=list(range(len(avg_fitness))),
                            y=list(avg_fitness),
                            mode="lines",
                            name="平均适应度",
                            line=dict(color="#ff7f0e", width=2),
                        )
                    )

                # 最差适应度
                if isinstance(fitness_history, Mapping) and "worst_fitness" in fitness_history:
                    worst_fitness = _sequence_or_empty(fitness_history["worst_fitness"])
                    fig.add_trace(
                        go.Scatter(
                            x=list(range(len(worst_fitness))),
                            y=list(worst_fitness),
                            mode="lines",
                            name="最差适应度",
                            line=dict(color="#d62728", width=2),
                        )
                    )

                fig.update_layout(
                    title="适应度收敛曲线",
                    xaxis_title="代数",
                    yaxis_title="适应度",
                    hovermode="x unified",
                    height=400,
                )

                st.plotly_chart(fig, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染收敛性分析失败: %s", e)
            st.error(f"显示收敛性分析时出错: {e!s}")

    def render_strategy_comparison(self, strategies: JsonRows) -> None:
        """渲染策略对比

        Args:
            strategies: 策略列表

        """
        try:
            if not strategies:
                st.info("暂无策略数据")
                return

            st.subheader("⚖️ 策略性能对比")

            # 准备数据
            strategy_names = [s.get("name", f"策略{i + 1}") for i, s in enumerate(strategies)]
            performance_metrics = ["收益率", "夏普比率", "最大回撤", "胜率"]

            # 创建雷达图
            fig = go.Figure()

            for i, strategy in enumerate(strategies):
                values = [
                    _float_or_zero(strategy.get("return", 0.0)) * 100,  # 转换为百分比
                    _float_or_zero(strategy.get("sharpe_ratio", 0.0)),
                    abs(_float_or_zero(strategy.get("max_drawdown", 0.0))) * 100,  # 转换为正值百分比
                    _float_or_zero(strategy.get("win_rate", 0.0)) * 100,  # 转换为百分比
                ]

                fig.add_trace(
                    go.Scatterpolar(
                        r=values,
                        theta=performance_metrics,
                        fill="toself",
                        name=strategy_names[i],
                        line_color=self.color_palette[i % len(self.color_palette)],
                    )
                )

            fig.update_layout(
                polar=dict(
                    radialaxis=dict(
                        visible=True,
                        range=[0, 100],
                    )
                ),
                showlegend=True,
                title="策略性能雷达图",
                height=500,
            )

            st.plotly_chart(fig, use_container_width=True)

            # 详细对比表格
            self._render_strategy_table(strategies)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染策略对比失败: %s", e)
            st.error(f"显示策略对比时出错: {e!s}")

    def _render_parameter_statistics(self, param_history: dict[str, list[float]]) -> None:
        """渲染参数统计信息"""
        try:
            st.write("**参数统计:**")

            stats_data = []
            for param_name, values in param_history.items():
                if values:
                    stats_data.append(
                        {
                            "参数名称": param_name,
                            "初始值": f"{values[0]:.4f}",
                            "最终值": f"{values[-1]:.4f}",
                            "最小值": f"{min(values):.4f}",
                            "最大值": f"{max(values):.4f}",
                            "平均值": f"{np.mean(values):.4f}",
                            "标准差": f"{np.std(values):.4f}",
                        }
                    )

            if stats_data:
                df = pd.DataFrame(stats_data)
                st.dataframe(df, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染参数统计失败: %s", e)

    def _render_strategy_table(self, strategies: JsonRows) -> None:
        """渲染策略对比表格"""
        try:
            st.write("**详细对比:**")

            table_data = []
            for i, strategy in enumerate(strategies):
                table_data.append(
                    {
                        "策略名称": strategy.get("name", f"策略{i + 1}"),
                        "年化收益率": f"{_float_or_zero(strategy.get('return', 0.0)):.2%}",
                        "夏普比率": f"{_float_or_zero(strategy.get('sharpe_ratio', 0.0)):.4f}",
                        "最大回撤": f"{_float_or_zero(strategy.get('max_drawdown', 0.0)):.2%}",
                        "胜率": f"{_float_or_zero(strategy.get('win_rate', 0.0)):.2%}",
                        "交易次数": str(strategy.get("trade_count", 0)),
                        "平均持仓天数": f"{_float_or_zero(strategy.get('avg_holding_days', 0.0)):.1f}",
                    }
                )

            if table_data:
                df = pd.DataFrame(table_data)
                st.dataframe(df, use_container_width=True)

        except (RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            logger.error("渲染策略表格失败: %s", e)


# 全局可视化实例
_evolution_viz: EvolutionVisualization | None = None


def get_evolution_visualization() -> EvolutionVisualization:
    """获取全局进化可视化实例"""
    global _evolution_viz
    if _evolution_viz is None:
        _evolution_viz = EvolutionVisualization()
    return _evolution_viz


# 便捷函数
def show_evolution_timeline(evolution_data: JsonRows) -> None:
    """显示进化时间线的便捷函数"""
    viz = get_evolution_visualization()
    viz.render_evolution_timeline(evolution_data)


def show_parameter_evolution(param_history: dict[str, list[float]]) -> None:
    """显示参数进化的便捷函数"""
    viz = get_evolution_visualization()
    viz.render_parameter_evolution(param_history)


def show_fitness_landscape(fitness_data: JsonRows) -> None:
    """显示适应度景观的便捷函数"""
    viz = get_evolution_visualization()
    viz.render_fitness_landscape(fitness_data)


def show_convergence_analysis(convergence_data: Mapping[str, object]) -> None:
    """显示收敛性分析的便捷函数"""
    viz = get_evolution_visualization()
    viz.render_convergence_analysis(convergence_data)


def show_strategy_comparison(strategies: JsonRows) -> None:
    """显示策略对比的便捷函数"""
    viz = get_evolution_visualization()
    viz.render_strategy_comparison(strategies)


# 导出所有公共类和函数
__all__ = [
    "EvolutionVisualization",
    "get_evolution_visualization",
    "show_convergence_analysis",
    "show_evolution_timeline",
    "show_fitness_landscape",
    "show_parameter_evolution",
    "show_strategy_comparison",
]

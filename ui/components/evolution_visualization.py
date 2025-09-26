"""
进化可视化组件

继承MetricTypeDisplayComponent的基础能力，专门用于进化监控的时序分析
提供适应度趋势图、代际对比、部落性能雷达图等专业可视化功能
"""

import logging
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from contracts.evolution_monitoring_contracts import (
    EVOLUTION_VISUALIZATION_CONFIGS,
    EvolutionGenerationRecord,
    EvolutionTribeKPI,
    EvolutionVisualizationType,
)
from core.enums import TraderType
from ui.components.metric_type_display import MetricTypeDisplayComponent


class EvolutionVisualizationComponent(MetricTypeDisplayComponent):
    """进化可视化组件
    
    继承MetricTypeDisplayComponent的基础图表能力
    专门用于进化监控的时序分析和代际对比
    """
    
    def __init__(self):
        """初始化进化可视化组件"""
        super().__init__()
        self.logger = logging.getLogger(__name__)
        
        # 进化专用配色方案
        self.evolution_colors = {
            "fitness": "#1f77b4",
            "return": "#ff7f0e", 
            "risk": "#d62728",
            "novelty": "#9467bd",
            "stability": "#2ca02c"
        }
        
        # 部落颜色映射
        self.tribe_colors = {
            TraderType.STABLE.value: "#2E8B57",  # 海绿色
            TraderType.TREND.value: "#DC143C",   # 深红色
            TraderType.OPPORTUNISTIC.value: "#4169E1",     # 皇家蓝
            TraderType.EXPLORER.value: "#FF8C00",     # 深橙色
        }
        
        self.logger.info("进化可视化组件已初始化")
    
    def render_fitness_trend_chart(
        self, 
        data: pd.DataFrame,
        config: dict[str, Any] | None = None
    ) -> None:
        """渲染适应度趋势图
        
        Args:
            data: 适应度趋势数据
            config: 图表配置
        """
        if data.empty:
            st.warning("📊 暂无适应度趋势数据")
            return
        
        try:
            # 使用默认配置
            chart_config = EVOLUTION_VISUALIZATION_CONFIGS[EvolutionVisualizationType.FITNESS_TREND]
            if config:
                chart_config.update(config)
            
            # 创建趋势图
            fig = px.line(
                data,
                x="generation",
                y="fitness", 
                color="trader_type",
                title="🎯 适应度进化趋势",
                labels={
                    "generation": "代数",
                    "fitness": "适应度",
                    "trader_type": "交易者类型"
                },
                color_discrete_map=self.tribe_colors
            )
            
            # 添加标记点
            if chart_config.get("show_markers", True):
                fig.update_traces(mode='lines+markers', marker=dict(size=6))
            
            # 平滑线条
            if chart_config.get("smooth_line", True):
                fig.update_traces(line_shape='spline')
            
            # 添加最佳适应度注释
            if chart_config.get("annotations") and "best_fitness" in chart_config["annotations"]:
                best_fitness_row = data.loc[data["fitness"].idxmax()]
                fig.add_annotation(
                    x=best_fitness_row["generation"],
                    y=best_fitness_row["fitness"],
                    text=f"最佳: {best_fitness_row['fitness']:.4f}",
                    showarrow=True,
                    arrowhead=2,
                    arrowcolor="red",
                    bgcolor="yellow",
                    bordercolor="red"
                )
            
            # 更新布局
            fig.update_layout(
                height=500,
                hovermode='x unified',
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="right",
                    x=1
                )
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # 显示趋势统计
            self._render_trend_statistics(data)
            
        except Exception as e:
            self.logger.error(f"渲染适应度趋势图失败: {e}")
            st.error(f"渲染适应度趋势图失败: {e}")
    
    def render_generation_comparison(
        self, 
        records: list[EvolutionGenerationRecord],
        config: dict[str, Any] | None = None
    ) -> None:
        """渲染代际对比图
        
        Args:
            records: 代际记录列表
            config: 图表配置
        """
        if not records:
            st.warning("📊 暂无代际对比数据")
            return
        
        try:
            # 转换为DataFrame
            data = []
            for record in records:
                data.append({
                    "generation": record.generation,
                    "trader_type": record.trader_type,
                    "fitness": record.fitness,
                    "total_return": record.total_return,
                    "sharpe_ratio": record.sharpe_ratio,
                    "strategy_name": record.strategy_name
                })
            
            df = pd.DataFrame(data)
            
            # 获取最近几代进行对比
            recent_generations = df["generation"].nlargest(5).unique()
            recent_data = df[df["generation"].isin(recent_generations)]
            
            # 创建分组柱状图
            fig = px.bar(
                recent_data,
                x="trader_type",
                y="fitness",
                color="generation",
                title="📈 最近代际适应度对比",
                labels={
                    "trader_type": "交易者类型",
                    "fitness": "适应度",
                    "generation": "代数"
                },
                barmode="group"
            )
            
            # 更新布局
            fig.update_layout(
                height=400,
                xaxis_tickangle=-45,
                legend=dict(
                    orientation="h",
                    yanchor="bottom", 
                    y=1.02,
                    xanchor="right",
                    x=1
                )
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # 显示详细对比表
            self._render_generation_comparison_table(recent_data)
            
        except Exception as e:
            self.logger.error(f"渲染代际对比图失败: {e}")
            st.error(f"渲染代际对比图失败: {e}")
    
    def render_tribe_performance_radar(
        self, 
        kpis: list[EvolutionTribeKPI],
        config: dict[str, Any] | None = None
    ) -> None:
        """渲染部落性能雷达图
        
        Args:
            kpis: 部落KPI列表
            config: 图表配置
        """
        if not kpis:
            st.warning("📊 暂无部落性能数据")
            return
        
        try:
            # 准备雷达图数据
            metrics = ["avg_fitness", "stability_score", "improvement_rate"]
            
            fig = go.Figure()
            
            for kpi in kpis:
                # 标准化指标值到0-1范围
                values = [
                    kpi.avg_fitness,
                    min(1.0, kpi.stability_score),  # 限制在1以内
                    min(1.0, max(0.0, kpi.improvement_rate))  # 限制在0-1范围
                ]
                
                # 添加第一个值到末尾以闭合雷达图
                values.append(values[0])
                
                fig.add_trace(go.Scatterpolar(
                    r=values,
                    theta=metrics + [metrics[0]],  # 闭合
                    fill='toself',
                    name=kpi.trader_type,
                    line_color=self.tribe_colors.get(kpi.trader_type, "#1f77b4")
                ))
            
            # 更新布局
            fig.update_layout(
                polar=dict(
                    radialaxis=dict(
                        visible=True,
                        range=[0, 1]
                    )
                ),
                title="🎯 部落性能雷达图",
                height=500,
                showlegend=True
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # 显示KPI排行榜
            self._render_kpi_leaderboard(kpis)
            
        except Exception as e:
            self.logger.error(f"渲染部落性能雷达图失败: {e}")
            st.error(f"渲染部落性能雷达图失败: {e}")
    
    def render_convergence_analysis(
        self, 
        data: pd.DataFrame,
        config: dict[str, Any] | None = None
    ) -> None:
        """渲染收敛分析图
        
        Args:
            data: 收敛分析数据
            config: 图表配置
        """
        if data.empty:
            st.warning("📊 暂无收敛分析数据")
            return
        
        try:
            # 创建双Y轴图表
            fig = make_subplots(
                specs=[[{"secondary_y": True}]],
                subplot_titles=("🔄 进化收敛分析",)
            )
            
            # 主要指标：适应度
            for trader_type in data["trader_type"].unique():
                type_data = data[data["trader_type"] == trader_type]
                
                fig.add_trace(
                    go.Scatter(
                        x=type_data["generation"],
                        y=type_data["fitness"],
                        mode='lines+markers',
                        name=f"{trader_type} 适应度",
                        line=dict(color=self.tribe_colors.get(trader_type, "#1f77b4"))
                    ),
                    secondary_y=False
                )
            
            # 次要指标：新颖性分数
            if "novelty_score" in data.columns:
                novelty_avg = data.groupby("generation")["novelty_score"].mean().reset_index()
                
                fig.add_trace(
                    go.Scatter(
                        x=novelty_avg["generation"],
                        y=novelty_avg["novelty_score"],
                        mode='lines',
                        name="平均新颖性",
                        line=dict(color="#9467bd", dash="dash"),
                        opacity=0.7
                    ),
                    secondary_y=True
                )
            
            # 设置Y轴标签
            fig.update_yaxes(title_text="适应度", secondary_y=False)
            fig.update_yaxes(title_text="新颖性分数", secondary_y=True)
            
            # 设置X轴标签
            fig.update_xaxes(title_text="代数")
            
            # 更新布局
            fig.update_layout(
                height=500,
                hovermode='x unified',
                legend=dict(
                    orientation="h",
                    yanchor="bottom",
                    y=1.02,
                    xanchor="right", 
                    x=1
                )
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # 显示收敛指标
            self._render_convergence_metrics(data)
            
        except Exception as e:
            self.logger.error(f"渲染收敛分析图失败: {e}")
            st.error(f"渲染收敛分析图失败: {e}")
    
    def render_evolution_heatmap(
        self, 
        data: pd.DataFrame,
        metric: str = "fitness"
    ) -> None:
        """渲染进化热力图
        
        Args:
            data: 进化数据
            metric: 要显示的指标
        """
        if data.empty:
            st.warning("📊 暂无进化热力图数据")
            return
        
        try:
            # 创建透视表
            pivot_data = data.pivot_table(
                values=metric,
                index="trader_type",
                columns="generation",
                aggfunc="mean"
            )
            
            # 创建热力图
            fig = px.imshow(
                pivot_data,
                title=f"🔥 {metric} 进化热力图",
                labels=dict(x="代数", y="交易者类型", color=metric),
                aspect="auto",
                color_continuous_scale="Viridis"
            )
            
            # 更新布局
            fig.update_layout(height=400)
            
            st.plotly_chart(fig, use_container_width=True)
            
        except Exception as e:
            self.logger.error(f"渲染进化热力图失败: {e}")
            st.error(f"渲染进化热力图失败: {e}")
    
    def _render_trend_statistics(self, data: pd.DataFrame) -> None:
        """渲染趋势统计信息"""
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            best_fitness = data["fitness"].max()
            st.metric("🏆 最佳适应度", f"{best_fitness:.4f}")
        
        with col2:
            avg_fitness = data["fitness"].mean()
            st.metric("📊 平均适应度", f"{avg_fitness:.4f}")
        
        with col3:
            fitness_std = data["fitness"].std()
            st.metric("📈 适应度标准差", f"{fitness_std:.4f}")
        
        with col4:
            generations = data["generation"].nunique()
            st.metric("🔄 总代数", generations)
    
    def _render_generation_comparison_table(self, data: pd.DataFrame) -> None:
        """渲染代际对比表格"""
        st.subheader("📋 详细对比数据")
        
        # 按代数和适应度排序
        sorted_data = data.sort_values(["generation", "fitness"], ascending=[False, False])
        
        # 选择关键列显示
        display_columns = ["generation", "trader_type", "fitness", "total_return", "sharpe_ratio"]
        display_data = sorted_data[display_columns].copy()
        
        # 格式化数值
        display_data["fitness"] = display_data["fitness"].round(4)
        display_data["total_return"] = display_data["total_return"].round(4)
        display_data["sharpe_ratio"] = display_data["sharpe_ratio"].round(4)
        
        # 重命名列
        display_data.columns = ["代数", "交易者类型", "适应度", "总收益", "夏普比率"]
        
        st.dataframe(display_data, use_container_width=True)
    
    def _render_kpi_leaderboard(self, kpis: list[EvolutionTribeKPI]) -> None:
        """渲染KPI排行榜"""
        st.subheader("🏆 部落排行榜")
        
        # 创建排行榜数据
        leaderboard_data = []
        for i, kpi in enumerate(kpis, 1):
            leaderboard_data.append({
                "排名": i,
                "部落": kpi.trader_type,
                "平均适应度": f"{kpi.avg_fitness:.4f}",
                "最佳适应度": f"{kpi.best_fitness:.4f}",
                "稳定性": f"{kpi.stability_score:.4f}",
                "追踪代数": kpi.generations_tracked
            })
        
        df = pd.DataFrame(leaderboard_data)
        st.dataframe(df, use_container_width=True)
    
    def _render_convergence_metrics(self, data: pd.DataFrame) -> None:
        """渲染收敛指标"""
        st.subheader("🎯 收敛指标")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            # 计算适应度变异系数
            recent_fitness = data.tail(20)["fitness"]
            cv = recent_fitness.std() / recent_fitness.mean() if recent_fitness.mean() > 0 else 0
            st.metric("📊 变异系数", f"{cv:.4f}")
        
        with col2:
            # 计算改进趋势
            if len(data) >= 10:
                recent_trend = data.tail(10)["fitness"].diff().mean()
                trend_text = "上升" if recent_trend > 0 else "下降" if recent_trend < 0 else "平稳"
                st.metric("📈 近期趋势", trend_text)
            else:
                st.metric("📈 近期趋势", "数据不足")
        
        with col3:
            # 计算多样性指数
            diversity = data["trader_type"].nunique() / len(TraderType)
            st.metric("🌈 多样性指数", f"{diversity:.2f}")
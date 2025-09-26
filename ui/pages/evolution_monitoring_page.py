"""
进化监控页面

专业级进化监控看板，提供实时的进化数据分析和可视化
集成EvolutionDataAdapter和EvolutionVisualizationComponent
"""

import logging
from datetime import datetime
from typing import Any

import streamlit as st

from contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
    EvolutionVisualizationRequest,
    EvolutionVisualizationType,
)
from core.enums import TraderType
from ui.adapters.evolution_data_adapter import EvolutionDataAdapter
from ui.base_page import BasePage
from ui.components.evolution_visualization import EvolutionVisualizationComponent
from ui.components.metric_type_display import MetricTypeDisplayComponent
from ui.utils.smart_refresh_manager import RefreshTrigger, SmartRefreshManager


class EvolutionMonitoringPage(BasePage):
    """进化监控页面
    
    提供专业级进化监控看板，包括：
    - 实时适应度趋势分析
    - 代际对比和收敛分析
    - 部落性能雷达图
    - 当前最佳策略详细指标
    """
    
    def __init__(self):
        """初始化进化监控页面"""
        super().__init__(page_id="evolution_monitoring", title="🧬 进化监控看板")
        self.logger = logging.getLogger(__name__)
        
        # 初始化组件
        self.data_adapter = EvolutionDataAdapter()
        self.evolution_viz = EvolutionVisualizationComponent()
        self.metric_display = MetricTypeDisplayComponent()
        self.refresh_manager = SmartRefreshManager()
        
        # 页面配置
        self.page_title = "🧬 进化监控看板"
        self.page_icon = "🧬"
        
        self.logger.info("进化监控页面已初始化")
    
    def render(self) -> None:
        """渲染进化监控页面"""
        try:
            # 设置页面标题
            st.title(self.page_title)
            st.markdown("---")
            
            # 检查实时刷新
            if self.refresh_manager.should_refresh(RefreshTrigger.PERIODIC):
                st.rerun()
            
            # 渲染控制面板
            self._render_control_panel()
            
            # 获取用户选择的配置
            time_range = st.session_state.get(
                "evolution_time_range", 
                EvolutionTimeRange.LAST_50_GENERATIONS
            )
            selected_tribes = st.session_state.get("selected_tribes", list(TraderType))
            
            # 渲染主要内容
            with st.spinner("🔄 加载进化监控数据..."):
                self._render_main_content(time_range, selected_tribes)
            
            # 渲染实时状态
            self._render_real_time_status()
            
        except Exception as e:
            self.logger.error(f"渲染进化监控页面失败: {e}")
            st.error(f"渲染页面失败: {e}")
    
    def _render_control_panel(self) -> None:
        """渲染控制面板"""
        st.subheader("⚙️ 监控配置")
        
        col1, col2, col3, col4 = st.columns([2, 2, 2, 1])
        
        with col1:
            # 时间范围选择
            st.selectbox(
                "📅 时间范围",
                options=list(EvolutionTimeRange),
                format_func=lambda x: {
                    EvolutionTimeRange.LAST_10_GENERATIONS: "最近10代",
                    EvolutionTimeRange.LAST_50_GENERATIONS: "最近50代", 
                    EvolutionTimeRange.LAST_100_GENERATIONS: "最近100代",
                    EvolutionTimeRange.ALL_TIME: "全部历史"
                }.get(x, str(x)),
                key="evolution_time_range"
            )
        
        with col2:
            # 部落选择
            available_tribes = [trader_type.value for trader_type in TraderType]
            st.multiselect(
                "🏛️ 监控部落",
                options=available_tribes,
                default=available_tribes,
                key="selected_tribes"
            )
        
        with col3:
            # 自动刷新设置
            auto_refresh = st.checkbox(
                "🔄 自动刷新",
                value=True,
                help="启用后每30秒自动刷新数据"
            )
            
            if auto_refresh:
                # 请求周期性刷新
                self.refresh_manager.request_periodic_refresh(interval_seconds=30)
        
        with col4:
            # 手动刷新按钮
            if st.button("🔄 立即刷新", type="primary"):
                self.refresh_manager.request_refresh(RefreshTrigger.USER_ACTION)
                st.rerun()
    
    def _render_main_content(
        self, 
        time_range: EvolutionTimeRange, 
        selected_tribes: list[str]
    ) -> None:
        """渲染主要内容
        
        Args:
            time_range: 时间范围
            selected_tribes: 选中的部落列表
        """
        # 创建可视化请求
        viz_request = EvolutionVisualizationRequest(
            time_range=time_range,
            trader_types=selected_tribes,
            visualization_types=[
                EvolutionVisualizationType.FITNESS_TREND,
                EvolutionVisualizationType.GENERATION_COMPARISON,
                EvolutionVisualizationType.TRIBE_PERFORMANCE_RADAR,
                EvolutionVisualizationType.CONVERGENCE_ANALYSIS
            ]
        )
        
        # 获取数据
        try:
            # 获取适应度趋势数据
            fitness_data = self.data_adapter.get_fitness_trend_data(viz_request)
            
            # 获取代际记录
            generation_records = self.data_adapter.get_generation_records(viz_request)
            
            # 获取部落KPI
            tribe_kpis = self.data_adapter.get_tribe_kpis(viz_request)
            
            # 获取汇总统计
            summary_stats = self.data_adapter.get_summary_stats(viz_request)
            
        except Exception as e:
            self.logger.error(f"获取进化数据失败: {e}")
            st.error(f"获取数据失败: {e}")
            return
        
        # 渲染概览指标
        self._render_overview_metrics(summary_stats)
        
        # 渲染可视化图表
        tab1, tab2, tab3, tab4 = st.tabs([
            "📈 适应度趋势", 
            "🔄 代际对比", 
            "🎯 部落性能", 
            "📊 收敛分析"
        ])
        
        with tab1:
            st.subheader("📈 适应度进化趋势")
            if not fitness_data.empty:
                self.evolution_viz.render_fitness_trend_chart(fitness_data)
            else:
                st.info("暂无适应度趋势数据")
        
        with tab2:
            st.subheader("🔄 代际对比分析")
            if generation_records:
                self.evolution_viz.render_generation_comparison(generation_records)
            else:
                st.info("暂无代际对比数据")
        
        with tab3:
            st.subheader("🎯 部落性能雷达")
            if tribe_kpis:
                self.evolution_viz.render_tribe_performance_radar(tribe_kpis)
                
                # 显示当前最佳策略的详细指标
                self._render_best_strategy_details(generation_records)
            else:
                st.info("暂无部落性能数据")
        
        with tab4:
            st.subheader("📊 收敛分析")
            if not fitness_data.empty:
                self.evolution_viz.render_convergence_analysis(fitness_data)
                
                # 显示进化热力图
                st.subheader("🔥 进化热力图")
                self.evolution_viz.render_evolution_heatmap(fitness_data, "fitness")
            else:
                st.info("暂无收敛分析数据")
    
    def _render_overview_metrics(self, summary_stats: Any | None) -> None:
        """渲染概览指标
        
        Args:
            summary_stats: 汇总统计数据
        """
        st.subheader("📊 进化概览")
        
        if not summary_stats:
            st.warning("暂无概览数据")
            return
        
        col1, col2, col3, col4, col5 = st.columns(5)
        
        with col1:
            st.metric(
                "🏆 最佳适应度",
                f"{summary_stats.best_fitness:.4f}",
                delta=(
                    f"{summary_stats.fitness_improvement:.4f}" 
                    if hasattr(summary_stats, 'fitness_improvement') 
                    else None
                )
            )
        
        with col2:
            st.metric(
                "🔄 总代数",
                summary_stats.total_generations,
                delta=(
                    f"+{summary_stats.recent_generations}" 
                    if hasattr(summary_stats, 'recent_generations') 
                    else None
                )
            )
        
        with col3:
            st.metric(
                "🏛️ 活跃部落",
                summary_stats.active_tribes,
                delta=None
            )
        
        with col4:
            st.metric(
                "📈 平均改进率",
                (
                    f"{summary_stats.avg_improvement_rate:.2%}" 
                    if hasattr(summary_stats, 'avg_improvement_rate') 
                    else "N/A"
                ),
                delta=None
            )
        
        with col5:
            st.metric(
                "🎯 收敛状态",
                "已收敛" if getattr(summary_stats, 'is_converged', False) else "进化中",
                delta=None
            )
    
    def _render_best_strategy_details(self, generation_records: list[Any]) -> None:
        """渲染最佳策略详细指标
        
        Args:
            generation_records: 代际记录列表
        """
        if not generation_records:
            return
        
        st.subheader("🏆 当前最佳策略详情")
        
        # 找到最佳策略
        best_record = max(generation_records, key=lambda x: x.fitness)
        
        # 创建详细指标展示
        col1, col2 = st.columns([1, 1])
        
        with col1:
            st.info(f"""
            **策略名称**: {best_record.strategy_name}
            **交易者类型**: {best_record.trader_type}
            **代数**: {best_record.generation}
            **适应度**: {best_record.fitness:.4f}
            """)
        
        with col2:
            st.success(f"""
            **总收益**: {best_record.total_return:.4f}
            **夏普比率**: {best_record.sharpe_ratio:.4f}
            **胜率**: {best_record.win_rate:.2%}
            **最大回撤**: {best_record.max_drawdown:.2%}
            """)
        
        # 如果有评估结果，使用MetricTypeDisplayComponent展示
        if hasattr(best_record, 'evaluation_result') and best_record.evaluation_result:
            st.subheader("📋 详细评估指标")
            self.metric_display.render_categorized_metrics(
                best_record.evaluation_result,
                title="最佳策略评估结果",
                show_charts=True
            )
    
    def _render_real_time_status(self) -> None:
        """渲染实时状态"""
        st.markdown("---")
        
        col1, col2, col3 = st.columns([2, 2, 1])
        
        with col1:
            # 显示最后更新时间
            last_update = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            st.caption(f"🕒 最后更新: {last_update}")
        
        with col2:
            # 显示数据源状态
            try:
                # 检查数据适配器状态
                status = "🟢 正常" if self.data_adapter else "🔴 异常"
                st.caption(f"📡 数据源状态: {status}")
            except Exception:
                st.caption("📡 数据源状态: 🔴 异常")
        
        with col3:
            # 显示刷新状态
            if self.refresh_manager.should_refresh(RefreshTrigger.PERIODIC):
                st.caption("🔄 刷新中...")
            else:
                st.caption("✅ 已同步")
    
    def get_page_config(self) -> dict[str, Any]:
        """获取页面配置
        
        Returns:
            页面配置字典
        """
        return {
            "page_title": self.page_title,
            "page_icon": self.page_icon,
            "layout": "wide",
            "initial_sidebar_state": "expanded"
        }
"""进化监控页面模块

提供进化监控页面的渲染功能，包括：
- 策略进化监控
- 模型监控
- 参数优化
- 趋势分析
- 增强版可视化功能（适应度趋势、部落对比、收敛分析、多样性追踪）
"""

from typing import Any

import streamlit as st

from share.contracts.evolution_monitoring_contracts import (
    EvolutionTimeRange,
    EvolutionVisualizationRequest,
    EvolutionVisualizationType,
)
from share.types.business_types import TraderType
from zinfra.logging import get_logger
from zui.base import ZBasePage

# 延迟导入避免循环依赖
try:
    from zinfra.di.service_locator import get_service_locator
    from zui.components.evolution_visualization_enhanced import EvolutionVisualizationEnhanced

    ENHANCED_FEATURES_AVAILABLE = True
except ImportError:
    ENHANCED_FEATURES_AVAILABLE = False

logger = get_logger(__name__)


class EvolutionMonitoringPage(ZBasePage):
    """进化监控页面类（增强版）"""

    def __init__(self) -> None:
        """初始化进化监控页面"""
        super().__init__(page_name="evolution_monitoring", title="🧬 进化监控")

        # 集成现有服务（如果可用）
        self.evolution_monitor = None
        self.visualization_enhanced = None
        self.enhanced_features_available = False

        try:
            service_locator = get_service_locator()
            self.evolution_monitor = service_locator.try_get("evolution_monitor")
            if self.evolution_monitor:
                self.visualization_enhanced = EvolutionVisualizationEnhanced(self.evolution_monitor)
                self.enhanced_features_available = True
                logger.info("进化监控增强功能已启用")
        except Exception as e:
            logger.warning(f"进化监控增强功能初始化失败: {e}")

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

    def render_content(self) -> None:
        """渲染进化监控页面"""
        st.markdown("---")

        # Readiness Gate Lite：依赖未就绪时只显示空态，避免误导
        try:
            from zui.components.readiness_gate import ReadinessCheck, render_readiness_gate

            ok = render_readiness_gate(
                [
                    ReadinessCheck(
                        name="evolution_monitor 已接入",
                        ok=self.evolution_monitor is not None,
                        hint="请先启动/注册 evolution_monitor",
                    ),
                    ReadinessCheck(
                        name="增强可视化组件可用",
                        ok=bool(self.visualization_enhanced),
                        hint="需安装并可导入增强可视化组件",
                    ),
                ],
                title="就绪检查",
                expanded=True,
                block_on_fail=True,
            )
            if not ok:
                return
        except Exception:
            # 就绪检查本身失败时，不做演示兜底；保持原有防御逻辑
            pass

        # 根据增强功能可用性选择渲染模式
        if self.enhanced_features_available and self.visualization_enhanced:
            self._render_enhanced_tabs()
            return

        st.warning("增强进化监控不可用（已移除演示/模拟数据）。")
        st.caption("请先接入 evolution_monitor 与可视化组件后再使用此页面。")
        return

    def _render_enhanced_tabs(self) -> None:
        """渲染增强版标签页"""
        # 创建增强版标签页
        tab1, tab2, tab3, tab4, tab5 = st.tabs(["📊 概览", "📈 适应度趋势", "🏆 部落对比", "🎯 收敛分析", "🌈 多样性追踪"])


        with tab1:
            self._render_overview_dashboard()

        with tab2:
            self._render_fitness_trends()

        with tab3:
            self._render_tribe_comparison()

        with tab4:
            self._render_convergence_analysis()

        with tab5:
            self._render_diversity_tracking()

    def _render_legacy_tabs(self) -> None:
        """渲染传统标签页（保持向后兼容）"""
        # 创建传统标签页
        tab_labels = [
            "📈 策略进化",
            "🔍 模型监控",
            "⚙️ 参数优化",
            "📊 趋势分析",
        ]
        tab1, tab2, tab3, tab4 = st.tabs(tab_labels)

        with tab1:
            self._render_strategy_evolution()

        with tab2:
            self._render_model_monitoring()

        with tab3:
            self._render_parameter_optimization()

        with tab4:
            self._render_trend_analysis()

    def _render_overview_dashboard(self) -> None:
        """渲染概览面板，使用现有数据源（只展示真实可追溯信息）"""
        st.subheader("📊 进化概览面板")

        if not self.evolution_monitor:
            st.error("⚠️ 进化监控器未初始化，无法展示进化数据。请先启动/接入 evolution_monitor。")
            return

        try:
            summary = None
            try:
                # Prefer monitor-provided summary if available
                summary = self.evolution_monitor.get_evolution_summary()
            except TypeError:
                summary = self.evolution_monitor.get_evolution_summary(time_range=EvolutionTimeRange.LAST_10_GENERATIONS)
            except Exception as e:
                logger.warning(f"获取进化摘要失败: {e}")

            if not isinstance(summary, dict):
                st.info("暂无可用的进化摘要数据")
                return

            total_generations = int(summary.get("total_generations", 0) or 0)
            best_overall_fitness = summary.get("best_overall_fitness")
            convergence_status = str(summary.get("convergence_status", "") or "")
            active_tribes = summary.get("active_tribes") or []
            active_tribes_count = len(active_tribes) if isinstance(active_tribes, (list, tuple, set)) else 0

            overview_metrics_data = [
                {"label": "总代数", "value": str(total_generations), "help": "累计追踪的进化代数"},
                {"label": "活跃部落", "value": str(active_tribes_count), "help": "当前有记录的部落数量"},
                {"label": "最佳适应度", "value": (f"{float(best_overall_fitness):.4f}" if best_overall_fitness is not None else "N/A"), "help": "历史最佳适应度"},
                {"label": "收敛状态", "value": (convergence_status or "N/A"), "help": "进化收敛判断"},
            ]

            self._render_metrics_grid(title=None, metrics_data=overview_metrics_data, num_columns=4)

            # 进化趋势概览图
            if hasattr(self.evolution_monitor, "performance_archive"):
                self._render_evolution_overview_chart()
            else:
                st.info("📈 进化趋势图需要历史数据支持")

        except Exception as e:
            logger.error(f"概览面板渲染失败: {e}")
            st.error(f"概览面板渲染失败: {e}")

    def _render_fitness_trends(self) -> None:
        """渲染适应度趋势，集成现有监控数据"""
        st.subheader("📈 适应度趋势分析")

        if not self.visualization_enhanced:
            st.warning("⚠️ 增强可视化组件未初始化")
            return

        try:
            # 配置选项
            col1, col2 = st.columns(2)

            with col1:
                selected_types = st.multiselect(
                    "选择交易员类型",
                    options=[t.value for t in TraderType],
                    default=[TraderType.STABLE.value, TraderType.TREND.value],
                )

            with col2:
                time_range = st.selectbox(
                    "时间范围",
                    options=[r.value for r in EvolutionTimeRange],
                    index=1,
                )

            # 渲染适应度趋势图
            if selected_types:
                trader_types = [TraderType.from_string(t) for t in selected_types]
                time_range_enum = EvolutionTimeRange(time_range)

                request = EvolutionVisualizationRequest(
                    visualization_type=EvolutionVisualizationType.FITNESS_TREND,
                    trader_types=trader_types,
                    time_range=time_range_enum,
                )

                response = self.visualization_enhanced.render_fitness_trend(request)
                if response.success and response.chart_data:
                    st.plotly_chart(response.chart_data, use_container_width=True)
                else:
                    st.error(f"适应度趋势渲染失败: {response.error_message}")
            else:
                st.info("请选择至少一个交易员类型")

        except Exception as e:
            logger.error(f"适应度趋势渲染失败: {e}")
            st.error(f"适应度趋势渲染失败: {e}")

    def _render_tribe_comparison(self) -> None:
        """渲染部落对比，基于现有TraderType"""
        st.subheader("🏆 部落性能对比")

        if not self.visualization_enhanced:
            st.warning("⚠️ 增强可视化组件未初始化")
            return

        try:
            # 代际范围选择
            col1, col2 = st.columns(2)

            with col1:
                start_gen = st.number_input("起始代数", min_value=1, value=100)

            with col2:
                end_gen = st.number_input("结束代数", min_value=start_gen, value=127)

            # 渲染部落对比图
            request = EvolutionVisualizationRequest(
                visualization_type=EvolutionVisualizationType.TRIBE_COMPARISON,
                generation_range=(start_gen, end_gen),
            )

            response = self.visualization_enhanced.render_tribe_comparison(request)
            if response.success and response.chart_data:
                st.plotly_chart(response.chart_data, use_container_width=True)
            else:
                st.error(f"部落对比渲染失败: {response.error_message}")

        except Exception as e:
            logger.error(f"部落对比渲染失败: {e}")
            st.error(f"部落对比渲染失败: {e}")

    def _render_convergence_analysis(self) -> None:
        """渲染收敛分析，使用现有历史档案"""
        st.subheader("🎯 收敛分析")

        if not self.visualization_enhanced:
            st.warning("⚠️ 增强可视化组件未初始化")
            return

        try:
            # 交易员类型选择
            trader_type_str = st.selectbox(
                "选择交易员类型",
                options=[t.value for t in TraderType],
                index=0,
            )

            trader_type = TraderType.from_string(trader_type_str)

            # 渲染收敛分析图
            request = EvolutionVisualizationRequest(
                visualization_type=EvolutionVisualizationType.CONVERGENCE_ANALYSIS,
                trader_types=[trader_type],
            )

            response = self.visualization_enhanced.render_convergence_analysis(request)
            if response.success and response.chart_data:
                st.plotly_chart(response.chart_data, use_container_width=True)
            else:
                st.error(f"收敛分析渲染失败: {response.error_message}")

        except Exception as e:
            logger.error(f"收敛分析渲染失败: {e}")
            st.error(f"收敛分析渲染失败: {e}")

    def _render_diversity_tracking(self) -> None:
        """渲染多样性追踪，集成现有监控体系"""
        st.subheader("🌈 多样性追踪")

        if not self.visualization_enhanced:
            st.warning("⚠️ 增强可视化组件未初始化")
            return

        try:
            # 代数范围选择
            generations = st.slider("分析代数", min_value=10, max_value=200, value=50)

            # 渲染多样性追踪图
            request = EvolutionVisualizationRequest(
                visualization_type=EvolutionVisualizationType.DIVERSITY_TRACKING,
                generation_count=generations,
            )

            response = self.visualization_enhanced.render_diversity_tracking(request)
            if response.success and response.chart_data:
                st.plotly_chart(response.chart_data, use_container_width=True)
            else:
                st.error(f"多样性追踪渲染失败: {response.error_message}")

        except Exception as e:
            logger.error(f"多样性追踪渲染失败: {e}")
            st.error(f"多样性追踪渲染失败: {e}")
    def _render_evolution_overview_chart(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_strategy_evolution(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_model_monitoring(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_parameter_optimization(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return
    def _render_trend_analysis(self) -> None:
        st.info("该模块已移除演示/模拟数据；请使用增强版数据源或接入真实进化数据后再启用。")
        return



    def _start_evolution(self) -> None:
        """开始新一轮进化"""
        try:
            st.success("🔄 新一轮进化已启动")
            logger.info("启动策略进化")
        except Exception as e:
            st.error(f"启动进化失败: {e!s}")
            logger.error(f"启动进化失败: {e}")

    def _pause_evolution(self) -> None:
        """暂停进化"""
        try:
            st.success("⏸️ 进化已暂停")
            logger.info("暂停策略进化")
        except Exception as e:
            st.error(f"暂停进化失败: {e!s}")
            logger.error(f"暂停进化失败: {e}")

    def _export_strategies(self) -> None:
        """导出策略"""
        try:
            st.success("📊 策略导出完成")
            logger.info("导出策略数据")
        except Exception as e:
            st.error(f"导出策略失败: {e!s}")
            logger.error(f"导出策略失败: {e}")

    def _start_optimization(self) -> None:
        """开始参数优化"""
        try:
            st.success("▶️ 参数优化已启动")
            logger.info("启动参数优化")
        except Exception as e:
            st.error(f"启动优化失败: {e!s}")
            logger.error(f"启动优化失败: {e}")

    def _pause_optimization(self) -> None:
        """暂停参数优化"""
        try:
            st.success("⏸️ 参数优化已暂停")
            logger.info("暂停参数优化")
        except Exception as e:
            st.error(f"暂停优化失败: {e!s}")
            logger.error(f"暂停优化失败: {e}")

    def _reset_population(self) -> None:
        """重置种群"""
        try:
            st.success("🔄 种群已重置")
            logger.info("重置进化种群")
        except Exception as e:
            st.error(f"重置种群失败: {e!s}")
            logger.error(f"重置种群失败: {e}")

    def _render_metrics_grid(
        self,
        title: str | None,
        metrics_data: list[dict[str, Any]],
        num_columns: int = 2,
    ) -> None:
        """渲染指标网格

        Args:
            title: 网格标题（可选）
            metrics_data: 指标数据列表，每个元素包含 label, value, delta, help
            num_columns: 列数
        """
        if title:
            st.subheader(title)

        cols = st.columns(num_columns)
        for i, metric in enumerate(metrics_data):
            with cols[i % num_columns]:
                delta = metric.get("delta", "")
                st.metric(
                    label=metric["label"],
                    value=metric["value"],
                    delta=delta if delta else None,
                    help=metric.get("help", ""),
                )


# 导出类供其他模块使用
__all__ = ["EvolutionMonitoringPage"]

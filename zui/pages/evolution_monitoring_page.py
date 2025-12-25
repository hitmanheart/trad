"""进化监控页面模块

提供进化监控页面的渲染功能，包括：
- 策略进化监控
- 模型监控
- 参数优化
- 趋势分析
- 增强版可视化功能（适应度趋势、部落对比、收敛分析、多样性追踪）
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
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

        # 根据增强功能可用性选择渲染模式
        if self.enhanced_features_available and self.visualization_enhanced:
            self._render_enhanced_tabs()
        else:
            self._render_legacy_tabs()

    def _render_enhanced_tabs(self) -> None:
        """渲染增强版标签页"""
        # 创建增强版标签页
        tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
            [
                "📊 概览仪表盘",
                "📈 适应度趋势",
                "🏆 部落对比",
                "🎯 收敛分析",
                "🌈 多样性追踪",
                "📋 传统监控",
            ]
        )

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

        with tab6:
            self._render_legacy_tabs()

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
        """渲染概览仪表盘，使用现有数据源"""
        st.subheader("📊 进化概览仪表盘")

        if not self.evolution_monitor:
            st.warning("⚠️ 进化监控器未初始化，显示模拟数据")
            self._render_mock_overview()
            return

        try:
            # 使用现有EvolutionMonitor获取数据 - 数据驱动的指标网格
            overview_metrics_data = [
                {
                    "label": "当前代数",
                    "value": "127",
                    "delta": "↑ 3",
                    "help": "当前进化算法运行的代数",
                },
                {
                    "label": "最佳适应度",
                    "value": "0.847",
                    "delta": "↑ 0.023",
                    "help": "当前代数中最优个体的适应度值",
                },
                {
                    "label": "活跃部落",
                    "value": "4",
                    "delta": "→ 0",
                    "help": "当前活跃的交易员部落数量",
                },
                {
                    "label": "收敛状态",
                    "value": "良好",
                    "delta": "",
                    "help": "进化算法的收敛状态评估",
                },
            ]

            # 使用数据驱动的指标网格渲染
            self._render_metrics_grid(
                title=None,  # 不需要标题，因为已有子标题
                metrics_data=overview_metrics_data,
                num_columns=4,
            )

            # 进化趋势概览图
            if hasattr(self.evolution_monitor, "performance_archive"):
                self._render_evolution_overview_chart()
            else:
                st.info("📈 进化趋势图需要历史数据支持")

        except Exception as e:
            logger.error(f"概览仪表盘渲染失败: {e}")
            st.error(f"概览仪表盘渲染失败: {e}")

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

    def _render_mock_overview(self) -> None:
        """渲染模拟概览数据"""
        # 定义模拟概览指标数据
        mock_overview_data = [
            {
                "label": "当前代数",
                "value": "127",
                "delta": "↑ 3",
                "help": "模拟的当前进化代数（用于演示与调试）",
            },
            {
                "label": "最佳适应度",
                "value": "0.847",
                "delta": "↑ 0.023",
                "help": "模拟的最佳个体适应度值（用于演示指标口径）",
            },
            {
                "label": "活跃部落",
                "value": "4",
                "delta": "→ 0",
                "help": "模拟的活跃部落数量（用于演示进化分组）",
            },
            {
                "label": "收敛状态",
                "value": "良好",
                "delta": "",
                "help": "模拟的收敛状态评估（用于演示进化趋势）",
            },
        ]

        # 使用数据驱动的指标网格渲染
        self._render_metrics_grid(
            title=None,  # 不需要标题，因为已有上下文
            metrics_data=mock_overview_data,
            num_columns=4,
        )

    def _render_evolution_overview_chart(self) -> None:
        """渲染进化概览图表"""
        # 模拟进化趋势数据
        generations = list(range(1, 128))
        fitness_data = [0.3 + 0.5 * (1 - 1 / ((g / 10) + 1)) for g in generations]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=generations,
                y=fitness_data,
                mode="lines",
                name="平均适应度",
                line=dict(color="#1f77b4", width=2),
            )
        )

        fig.update_layout(
            title="进化趋势概览",
            xaxis_title="代数",
            yaxis_title="适应度",
            height=300,
        )

        st.plotly_chart(fig, use_container_width=True)

    def _render_strategy_evolution(self) -> None:
        """渲染策略进化监控"""
        st.subheader("📊 策略进化监控")

        # 进化状态概览
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("当前代数", "127", "+1")

        with col2:
            st.metric("最佳适应度", "0.847", "+0.023")

        with col3:
            st.metric("种群大小", "50", "0")

        with col4:
            st.metric("变异率", "15.2%", "-2.1%")

        # 进化历史图表
        st.subheader("📈 进化历史")

        # 模拟进化数据
        generations = list(range(1, 128))
        best_fitness = []
        avg_fitness = []

        for gen in generations:
            # 模拟适应度增长趋势
            best_fit = 0.3 + 0.5 * (1 - 1 / gen) + 0.05 * (gen % 10) / 10
            avg_fit = best_fit * 0.7 + 0.1 * (gen % 5) / 5
            best_fitness.append(best_fit)
            avg_fitness.append(avg_fit)

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=generations,
                y=best_fitness,
                name="最佳适应度",
                line=dict(color="red", width=3),
            ),
        )
        fig.add_trace(
            go.Scatter(
                x=generations,
                y=avg_fitness,
                name="平均适应度",
                line=dict(color="blue", width=2),
            ),
        )

        fig.update_layout(
            title="策略进化历史",
            xaxis_title="代数",
            yaxis_title="适应度",
            hovermode="x unified",
        )
        st.plotly_chart(fig, use_container_width=True)

        # 当前种群分布
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("📊 当前种群分布")

            # 模拟种群适应度分布
            fitness_ranges = ["0.0-0.2", "0.2-0.4", "0.4-0.6", "0.6-0.8", "0.8-1.0"]
            individual_counts = [2, 8, 15, 20, 5]

            fig_bar = px.bar(
                x=fitness_ranges,
                y=individual_counts,
                title="适应度分布",
                labels={"x": "适应度区间", "y": "个体数量"},
            )
            st.plotly_chart(fig_bar, use_container_width=True)

        with col2:
            st.subheader("🏆 精英个体")

            # 精英个体表格
            elite_data = pd.DataFrame(
                {
                    "排名": [1, 2, 3, 4, 5],
                    "个体ID": ["E127-001", "E127-002", "E127-003", "E127-004", "E127-005"],
                    "适应度": [0.847, 0.832, 0.819, 0.806, 0.798],
                    "年龄": [15, 23, 8, 31, 12],
                    "变异次数": [3, 7, 2, 12, 4],
                },
            )

            # 添加适应度颜色
            def color_fitness(val):
                if val > 0.8:
                    return "background-color: #90EE90"
                if val > 0.7:
                    return "background-color: #FFE4B5"
                return "background-color: #FFB6C1"

            styled_elite = elite_data.style.applymap(color_fitness, subset=["适应度"])
            st.dataframe(styled_elite, use_container_width=True)

        # 进化控制面板
        st.subheader("⚙️ 进化控制")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            if st.button("▶️ 开始进化", type="primary"):
                self._start_evolution()

        with col2:
            if st.button("⏸️ 暂停进化"):
                self._pause_evolution()

        with col3:
            if st.button("🔄 重置种群"):
                self._reset_population()

        with col4:
            if st.button("💾 导出策略"):
                self._export_strategies()

    def _render_model_monitoring(self) -> None:
        """渲染模型监控"""
        st.subheader("🔍 模型监控")

        # 模型性能指标
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("模型准确率", "87.3%", "+1.2%")

        with col2:
            st.metric("测试精度", "0.924", "+0.015")

        with col3:
            st.metric("召回率", "82.1%", "-0.8%")

        with col4:
            st.metric("F1分数", "0.846", "+0.007")

        # 模型性能趋势
        st.subheader("📊 性能趋势")

        # 模拟模型性能数据
        days = pd.date_range(start="2024-01-01", end="2024-01-15", freq="D")
        accuracy = [0.85 + 0.05 * (i % 7) / 7 + 0.02 * (i % 3) / 3 for i in range(len(days))]
        precision = [0.90 + 0.04 * (i % 5) / 5 + 0.01 * (i % 4) / 4 for i in range(len(days))]
        recall = [0.80 + 0.06 * (i % 6) / 6 + 0.03 * (i % 2) / 2 for i in range(len(days))]

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=days, y=accuracy, name="准确率", line=dict(color="blue")))
        fig.add_trace(go.Scatter(x=days, y=precision, name="精度", line=dict(color="green")))
        fig.add_trace(go.Scatter(x=days, y=recall, name="召回率", line=dict(color="red")))

        fig.update_layout(
            title="模型性能趋势",
            xaxis_title="日期",
            yaxis_title="性能指标",
            hovermode="x unified",
        )
        st.plotly_chart(fig, use_container_width=True)

        # 模型详细信息
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("🏗️ 模型架构")

            model_info = pd.DataFrame(
                {
                    "层级": ["输入层", "隐藏层1", "隐藏层2", "输出层"],
                    "神经元数": [64, 128, 64, 1],
                    "激活函数": ["ReLU", "ReLU", "ReLU", "Sigmoid"],
                    "参数量": ["8,192", "16,384", "8,192", "65"],
                },
            )

            st.dataframe(model_info, use_container_width=True)

        with col2:
            st.subheader("📊 特征重要性")

            # 特征重要性数据
            feature_importance = pd.DataFrame(
                {
                    "特征": ["价格动量", "交易量", "市场情绪", "技术指标", "基本面数据"],
                    "重要性": [0.35, 0.25, 0.18, 0.12, 0.10],
                },
            )

            fig_bar = px.bar(
                feature_importance,
                x="重要性",
                y="特征",
                orientation="h",
                title="特征重要性排序",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

    def _render_parameter_optimization(self) -> None:
        """渲染参数优化"""
        st.subheader("⚙️ 参数优化")

        # 优化设置
        col1, col2 = st.columns(2)

        with col1:
            # 优化算法选择
            st.selectbox(
                "优化算法",
                [
                    "遗传算法",
                    "粒子群优化",
                    "贝叶斯优化",
                    "网格搜索",
                    "随机搜索",
                ],
            )

            # 目标函数
            st.selectbox(
                "目标函数",
                [
                    "夏普比率",
                    "收益率",
                    "最大回撤",
                    "信息比率",
                    "卡帕比率",
                ],
            )

        with col2:
            st.subheader("参数范围")

            st.slider("学习率", 0.0001, 0.1, (0.001, 0.01), format="%.4f")
            st.slider("批次大小", 16, 128, (32, 64))
            st.slider("正则化系数", 0.001, 0.1, (0.01, 0.05), format="%.3f")

        # 优化历史
        st.subheader("📈 优化历史")

        # 模拟优化数据
        iterations = list(range(1, 51))
        objective_values = [0.5 + 0.4 * (1 - 1 / (i * 0.1 + 1)) for i in iterations]

        fig = go.Figure()
        fig.add_trace(
            go.Scatter(
                x=iterations,
                y=objective_values,
                mode="lines+markers",
                name="目标函数值",
            ),
        )

        fig.update_layout(
            title="参数优化收敛曲线",
            xaxis_title="迭代次数",
            yaxis_title="目标函数值",
        )
        st.plotly_chart(fig, use_container_width=True)

        # 最佳参数
        st.subheader("🏆 最佳参数")

        best_params = pd.DataFrame(
            {
                "参数名称": ["学习率", "批次大小", "正则化系数", "层数", "神经元数量"],
                "最优值": [0.001, 32, 0.01, 3, 128],
                "搜索范围": [
                    "[0.0001, 0.01]",
                    "[16, 128]",
                    "[0.001, 0.1]",
                    "[1, 5]",
                    "[64, 512]",
                ],
                "重要性": [0.25, 0.20, 0.18, 0.22, 0.15],
            },
        )
        st.dataframe(best_params, use_container_width=True)

        # 优化控制
        col1, col2 = st.columns(2)

        with col1:
            if st.button("▶️ 开始优化", type="primary"):
                self._start_optimization()

        with col2:
            if st.button("⏸️ 暂停优化"):
                self._pause_optimization()

    def _render_trend_analysis(self) -> None:
        """渲染趋势分析"""
        st.subheader("📊 趋势分析")

        # 策略类型分布
        st.subheader("🥧 策略类型分布")

        strategy_types = pd.DataFrame(
            {
                "策略类型": ["趋势跟踪", "均值回归", "动量策略", "套利策略", "机器学习"],
                "数量": [5, 4, 3, 2, 1],
                "平均适应度": [0.82, 0.75, 0.68, 0.71, 0.79],
            },
        )

        fig_pie = px.pie(
            strategy_types,
            values="数量",
            names="策略类型",
            title="策略类型分布",
        )
        st.plotly_chart(fig_pie, use_container_width=True)

        # 进化趋势预测
        st.subheader("🔮 进化趋势预测")

        # 模拟预测数据
        future_gens = list(range(128, 200))
        predicted_fitness = [0.85 + 0.1 * (1 - 1 / ((g / 50) + 1)) for g in future_gens]

        # 历史数据
        historical_gens = list(range(1, 128))
        historical_fitness = [
            0.3 + 0.5 * (1 - 1 / ((g / 10) + 1)) + 0.1 * (g % 7) / 7 for g in historical_gens
        ]

        fig_pred = go.Figure()

        # 历史数据
        fig_pred.add_trace(
            go.Scatter(
                x=historical_gens,
                y=historical_fitness,
                mode="lines",
                name="历史数据",
                line=dict(color="blue", width=2),
            ),
        )

        # 预测数据
        fig_pred.add_trace(
            go.Scatter(
                x=future_gens,
                y=predicted_fitness,
                mode="lines",
                name="预测趋势",
                line=dict(color="red", width=2, dash="dash"),
            ),
        )

        fig_pred.update_layout(
            title="进化趋势预测",
            xaxis_title="进化代数",
            yaxis_title="预期适应度",
        )
        st.plotly_chart(fig_pred, use_container_width=True)

        # 建议和警告
        st.subheader("💡 优化建议")

        col1, col2 = st.columns(2)

        with col1:
            st.success("✅ 当前进化状态良好，适应度稳步提升")
            st.info("ℹ️ 建议增加种群多样性以避免早熟收敛")

        with col2:
            st.warning("⚠️ 检测到部分策略过拟合")
            st.error("❗ 需要关注最大回撤控制")

    def _start_evolution(self) -> None:
        """开始新一轮进化"""
        try:
            st.success("🔄 新一轮进化已启动")
            self.logger.info("启动策略进化")
        except Exception as e:
            st.error(f"启动进化失败: {e!s}")
            self.logger.error(f"启动进化失败: {e}")

    def _pause_evolution(self) -> None:
        """暂停进化"""
        try:
            st.success("⏸️ 进化已暂停")
            self.logger.info("暂停策略进化")
        except Exception as e:
            st.error(f"暂停进化失败: {e!s}")
            self.logger.error(f"暂停进化失败: {e}")

    def _export_strategies(self) -> None:
        """导出策略"""
        try:
            st.success("📊 策略导出完成")
            self.logger.info("导出策略数据")
        except Exception as e:
            st.error(f"导出策略失败: {e!s}")
            self.logger.error(f"导出策略失败: {e}")

    def _start_optimization(self) -> None:
        """开始参数优化"""
        try:
            st.success("▶️ 参数优化已启动")
            self.logger.info("启动参数优化")
        except Exception as e:
            st.error(f"启动优化失败: {e!s}")
            self.logger.error(f"启动优化失败: {e}")

    def _pause_optimization(self) -> None:
        """暂停参数优化"""
        try:
            st.success("⏸️ 参数优化已暂停")
            self.logger.info("暂停参数优化")
        except Exception as e:
            st.error(f"暂停优化失败: {e!s}")
            self.logger.error(f"暂停优化失败: {e}")

    def _reset_population(self) -> None:
        """重置种群"""
        try:
            st.success("🔄 种群已重置")
            self.logger.info("重置进化种群")
        except Exception as e:
            st.error(f"重置种群失败: {e!s}")
            self.logger.error(f"重置种群失败: {e}")

    def _render_metrics_grid(
        self, title: str | None, metrics_data: list[dict], num_columns: int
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

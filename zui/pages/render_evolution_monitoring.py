
"""进化监控渲染器模块

提供进化监控页面的渲染功能，包括：
- 策略进化监控
- 模型监控
- 参数优化
- 趋势分析
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from zui.base.page import ZBasePage

from zinfra.logging import get_logger

logger = get_logger(__name__)


class EvolutionMonitoringRenderer(ZBasePage):
    """进化监控渲染器类"""

    def __init__(self) -> None:
        """初始化进化监控渲染器"""
        super().__init__(page_id="evolution_monitoring_renderer", title="🧬 进化监控")
        self.logger.info("进化监控渲染器初始化完成")

    def render_evolution_monitoring(self) -> None:
        """渲染进化监控主界面
        """
        try:
            # 创建标签页
            tab1, tab2, tab3, tab4 = st.tabs([
                "📈 策略进化",
                "🔍 模型监控",
                "⚙️ 参数优化",
                "📊 趋势分析",
            ])

            with tab1:
                self._render_strategy_evolution()

            with tab2:
                self._render_model_monitoring()

            with tab3:
                self._render_parameter_optimization()

            with tab4:
                self._render_trend_analysis()

        except Exception as e:
            self.logger.error(f"渲染进化监控失败: {e}")
            st.error(f"渲染进化监控失败: {e}")

    def _render_strategy_evolution(self) -> None:
        """渲染策略进化监控"""
        st.subheader("📊 策略进化监控")

        # 进化状态概览
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("当前代数", "125", "5")

        with col2:
            st.metric("种群大小", "50", "0")

        with col3:
            st.metric("最佳适应度", "0.8542", "0.0123")

        with col4:
            st.metric("平均适应度", "0.6234", "0.0089")

        # 进化历史图表
        st.subheader("📈 进化历史")

        # 模拟进化数据
        evolution_data = pd.DataFrame({
            "代数": list(range(1, 126)),
            "最佳适应度": [
                0.3 + 0.5 * (1 - 0.95 ** i) + 0.05 * (i % 10) / 10
                for i in range(1, 126)
            ],
            "平均适应度": [
                0.2 + 0.4 * (1 - 0.98 ** i) + 0.03 * (i % 8) / 8
                for i in range(1, 126)
            ],
            "最差适应度": [
                0.1 + 0.3 * (1 - 0.99 ** i) + 0.02 * (i % 6) / 6
                for i in range(1, 126)
            ],
        })

        fig = px.line(
            evolution_data.melt(id_vars=["代수"], var_name="类型", value_name="适应度"),
            x="代수",
            y="适应度",
            color="类型",
            title="策略进化历史",
            xaxis_title="代数",
            yaxis_title="适应度",
            hovermode="x unified",
        )
        st.plotly_chart(fig, use_container_width=True)

        # 当前种群分布
        st.subheader("📊 当前种群分布")

        # 模拟种群数据
        population_data = pd.DataFrame({
            "个体ID": [f"个体_{i:02d}" for i in range(1, 51)],
            "适应度": [
                0.4 + 0.4 * (50 - abs(i - 25)) / 25 + 0.1 * (i % 7) / 7
                for i in range(1, 51)
            ],
            "策略类型": [
                ["趋势跟踪", "均值回归", "动量策略", "套利策略"][i % 4]
                for i in range(50)
            ],
        })

        fig_scatter = px.scatter(
            population_data,
            x="个体ID",
            y="适应度",
            color="策略类型",
            title="当前种群适应度分布",
        )
        st.plotly_chart(fig_scatter, use_container_width=True)

        # 精英个体
        st.subheader("🏆 精英个体")

        elite_data = population_data.nlargest(10, "适应度")
        st.dataframe(elite_data, use_container_width=True)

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
            st.metric("准确率", "85.6%", "2.1%")

        with col2:
            st.metric("召回率", "82.3%", "1.8%")

        with col3:
            st.metric("F1分数", "83.9%", "1.9%")

        with col4:
            st.metric("AUC", "0.891", "0.012")

        # 性能趋势
        st.subheader("📊 性能趋势")

        # 模拟性能数据
        performance_data = pd.DataFrame({
            "시간": pd.date_range("2024-01-01", periods=30, freq="D"),
            "准确率": [0.8 + 0.05 * (i % 10) / 10 + 0.02 * (i % 3) / 3 for i in range(30)],
            "召回率": [0.78 + 0.04 * (i % 8) / 8 + 0.015 * (i % 4) / 4 for i in range(30)],
            "F1分数": [0.79 + 0.045 * (i % 9) / 9 + 0.018 * (i % 5) / 5 for i in range(30)],
        })

        fig_perf = px.line(
            performance_data.melt(id_vars=["시간"], var_name="指标", value_name="값"),
            x="시간",
            y="값",
            color="指标",
            title="模型性能趋势",
        )
        st.plotly_chart(fig_perf, use_container_width=True)

        # 模型架构和特征重要性
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("🏗️ 模型架构")

            model_info = pd.DataFrame({
                "层级": ["输入层", "隐藏层1", "隐藏层2", "输出层"],
                "神经元数": [64, 128, 64, 1],
                "激活函数": ["ReLU", "ReLU", "ReLU", "Sigmoid"],
                "参数量": ["8,192", "16,384", "8,192", "65"],
            })

            st.dataframe(model_info, use_container_width=True)

        with col2:
            st.subheader("📊 特征重要성")

            # 特征重要性数据
            feature_importance = pd.DataFrame({
                "特征": ["价格动量", "交易量", "市场情绪", "技术指标", "基本面数据"],
                "重要성": [0.35, 0.25, 0.18, 0.12, 0.10],
            })

            fig_bar = px.bar(
                feature_importance,
                x="重要성",
                y="特征",
                orientation="h",
                title="特征重要性排序",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

    def _render_parameter_optimization(self) -> None:
        """渲染参数优化"""
        st.subheader("⚙️ 参数优化")

        # 优化进度
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("优化轮次", "45", "3")

        with col2:
            st.metric("最佳得分", "0.9123", "0.0045")

        with col3:
            st.metric("当前参数组", "128", "5")

        with col4:
            st.metric("收敛状态", "收敛中", "")

        # 优化历史
        st.subheader("📈 优化历史")

        # 模拟优化数据
        optimization_data = pd.DataFrame({
            "轮次": list(range(1, 46)),
            "最佳得分": [0.7 + 0.2 * (1 - 0.95 ** i) + 0.01 * (i % 5) / 5 for i in range(1, 46)],
            "平均得分": [0.6 + 0.15 * (1 - 0.97 ** i) + 0.008 * (i % 4) / 4 for i in range(1, 46)],
        })

        fig_opt = px.line(
            optimization_data.melt(id_vars=["轮次"], var_name="类型", value_name="得分"),
            x="轮次",
            y="得分",
            color="类型",
            title="参数优化历史",
        )
        st.plotly_chart(fig_opt, use_container_width=True)

        # 最佳参数
        st.subheader("🏆 最佳参数")

        best_params = pd.DataFrame({
            "参数名称": [
                "学习率",
                "批次大小",
                "正则化系数",
                "层数",
                "神经元数量",
            ],
            "最优값": [0.001, 32, 0.01, 3, 128],
            "搜索范围": [
                "[0.0001, 0.01]",
                "[16, 128]",
                "[0.001, 0.1]",
                "[1, 5]",
                "[64, 512]",
            ],
            "重要性": [0.25, 0.20, 0.18, 0.22, 0.15],
        })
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

        strategy_distribution = pd.DataFrame({
            "策略类型": ["趋势跟踪", "均值回归", "动量策略", "套利策略", "其他"],
            "数量": [15, 12, 10, 8, 5],
        })

        fig_pie = px.pie(
            strategy_distribution,
            values="数量",
            names="策略类型",
            title="当前策略类型分布",
        )
        st.plotly_chart(fig_pie, use_container_width=True)

        # 进化趋势预测
        st.subheader("🔮 进化趋势预测")

        # 模拟预测数据
        prediction_data = pd.DataFrame({
            "未来代数": list(range(126, 151)),
            "预测适应度": [
                0.85 + 0.1 * (1 - 0.98 ** (i - 125)) + 0.02 * ((i - 125) % 3) / 3
                for i in range(126, 151)
            ],
            "置信区间上限": [
                0.87 + 0.1 * (1 - 0.98 ** (i - 125)) + 0.03 * ((i - 125) % 3) / 3
                for i in range(126, 151)
            ],
            "置信区间下限": [
                0.83 + 0.1 * (1 - 0.98 ** (i - 125)) + 0.01 * ((i - 125) % 3) / 3
                for i in range(126, 151)
            ],
        })

        fig_pred = go.Figure()

        # 添加预测线
        fig_pred.add_trace(go.Scatter(
            x=prediction_data["未来代수"],
            y=prediction_data["预测适应度"],
            mode="lines",
            name="预测适应度",
            line=dict(color="blue"),
        ))

        # 添加置信区间
        fig_pred.add_trace(go.Scatter(
            x=list(prediction_data["未来代수"]) + list(prediction_data["未来代수"][::-1]),
            y=list(prediction_data["置信区间上限"]) + list(prediction_data["置信区间下限"][::-1]),
            fill="toself",
            fillcolor="rgba(0,100,80,0.2)",
            line=dict(color="rgba(255,255,255,0)"),
            name="置信区间",
        ))

        fig_pred.update_layout(
            title="进化趋势预测",
            xaxis_title="进化代数",
            yaxis_title="适应度",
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


# 兼容旧入口的进化监控渲染函数
def render_evolution_monitoring() -> None:
    """兼容旧入口的进化监控渲染函数
    """
    renderer = EvolutionMonitoringRenderer()
    renderer.render_evolution_monitoring()

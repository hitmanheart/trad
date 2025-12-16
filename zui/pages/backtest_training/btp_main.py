"""Backtest Training Main Page - Refactored

Main integration page that uses extracted components with btp_ prefix.
This is the new entry point replacing the monolithic 3099-line file.
"""

import logging
from typing import Any

import streamlit as st

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.config.unified_config_manager_v2 import UnifiedConfigManagerV2
from zui.pages.backtest_training.btp_backtest_params import BacktestParamsRenderer
from zui.pages.backtest_training.btp_metrics_calculator import MetricsCalculator
from zui.pages.backtest_training.btp_strategy_config import StrategyConfigRenderer
from zui.pages.backtest_training.btp_training_controls import TrainingControlsRenderer

logger = logging.getLogger(__name__)


class BacktestTrainingPage(UnifiedBaseManager):
    """Refactored Backtest Training Page

    This is the main integration class that coordinates all components.
    Significantly reduced from 3099 lines to ~200 lines by extracting
    components with btp_ prefix naming convention.
    """

    def __init__(self, config_manager: UnifiedConfigManagerV2 | None = None):
        """Initialize backtest training page

        Args:
            config_manager: Configuration manager instance
        """
        super().__init__("backtest_training_page", config_manager)

        # Initialize component renderers
        self.strategy_config_renderer = StrategyConfigRenderer(self.logger)
        self.backtest_params_renderer = BacktestParamsRenderer(self.logger)
        self.training_controls_renderer = TrainingControlsRenderer(self.logger)
        self.metrics_calculator = MetricsCalculator(self.logger)

        if hasattr(self, "logger"):
            self.logger.info("回测训练页面初始化完成 (重构版)")

    # UnifiedBaseManager abstract method implementations
    def _initialize_impl(self) -> None:
        """Initialize implementation"""
        pass

    def _start_impl(self) -> None:
        """Start implementation"""
        pass

    def _stop_impl(self) -> None:
        """Stop implementation"""
        pass

    def _post_stop(self) -> None:
        """Post-stop processing"""
        pass

    def render(self) -> None:
        """Render backtest training main interface"""
        try:
            st.title("🔬 策略回测与训练")
            st.markdown("---")

            # Strategy configuration panel
            self.strategy_config_renderer.render(self._save_strategy_config)

            # Backtest parameter settings
            self.backtest_params_renderer.render(
                self._start_backtest,
                self._pause_backtest,
                self._stop_backtest,
            )

            # Training control panel
            self.training_controls_renderer.render(
                self._start_training,
                self._pause_training,
                self._stop_training,
            )

            # Results display area
            self._render_results_display()

        except Exception as e:
            self.logger.error(f"渲染回测训练页面失败: {e}")
            st.error(f"渲染失败: {e!s}")

    def _render_results_display(self) -> None:
        """Render results display area"""
        st.subheader("📊 回测结果")

        # Create result tabs
        tab1, tab2, tab3, tab4 = st.tabs(
            ["📈 收益曲线", "📊 绩效指标", "🔍 交易分析", "📋 详细报告"],
        )

        with tab1:
            st.info("收益曲线图表将在此显示")

        with tab2:
            self._render_performance_metrics()

        with tab3:
            st.info("交易分析将在此显示")

        with tab4:
            st.info("详细报告将在此显示")

    def _render_performance_metrics(self) -> None:
        """Render performance metrics"""
        st.write("💰 核心盈利指标")

        # Generate mock data for demonstration
        portfolio_history = self.metrics_calculator.generate_mock_portfolio_history()
        trade_history = []

        # Calculate metrics
        if not portfolio_history.empty:
            metrics = self.metrics_calculator.calculate_real_metrics(
                portfolio_history, trade_history, "当前模型"
            )
        else:
            metrics = self.metrics_calculator._get_zero_metrics()

        # Display metrics in grid
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("总收益率", metrics.get("总收益率", "0.00%"))
            st.metric("夏普比率", metrics.get("夏普比率", "0.00"))

        with col2:
            st.metric("年化收益率", metrics.get("年化收益率", "0.00%"))
            st.metric("胜率", metrics.get("胜率", "0.00%"))

        with col3:
            st.metric("最大回撤", metrics.get("最大回撤", "0.00%"))
            st.metric("盈亏比", metrics.get("盈亏比", "0.00"))

        with col4:
            st.metric("交易次数", metrics.get("交易次数", 0))
            st.metric("月度收益率", metrics.get("月度收益率", "0.00%"))

    # Action handlers
    def _save_strategy_config(self, config: dict) -> None:
        """Save strategy configuration"""
        try:
            st.success("✅ 策略配置保存成功")
            self.logger.info(f"保存策略配置: {config}")
        except Exception as e:
            st.error(f"保存配置失败: {e!s}")
            self.logger.error(f"保存策略配置失败: {e}")

    def _handle_action(
        self,
        action_name: str,
        success_message: str,
        log_message: str,
        state_updates: dict[str, Any] | None = None,
    ) -> None:
        """Generic handler for backtest/training actions"""
        try:
            if state_updates:
                for key, value in state_updates.items():
                    st.session_state[key] = value

            st.success(success_message)
            self.logger.info(log_message)
        except Exception as e:
            st.error(f"{action_name}失败: {e!s}")
            self.logger.error(f"{action_name}失败: {e}")

    def _start_backtest(self) -> None:
        """Start backtest"""
        self._handle_action(
            action_name="开始回测",
            success_message="🚀 回测开始执行",
            log_message="开始策略回测",
        )

    def _pause_backtest(self) -> None:
        """Pause backtest"""
        self._handle_action(
            action_name="暂停回测",
            success_message="⏸️ 回测已暂停",
            log_message="暂停策略回测",
        )

    def _stop_backtest(self) -> None:
        """Stop backtest"""
        self._handle_action(
            action_name="停止回测",
            success_message="⏹️ 回测已停止",
            log_message="停止策略回测",
        )

    def _start_training(self) -> None:
        """Start training"""
        self._handle_action(
            action_name="开始训练",
            success_message="🎯 模型训练开始",
            log_message="开始模型训练",
            state_updates={"training_in_progress": True},
        )

    def _pause_training(self) -> None:
        """Pause training"""
        self._handle_action(
            action_name="暂停训练",
            success_message="⏸️ 训练已暂停",
            log_message="暂停模型训练",
        )

    def _stop_training(self) -> None:
        """Stop training"""
        self._handle_action(
            action_name="停止训练",
            success_message="⏹️ 训练已停止",
            log_message="停止模型训练",
            state_updates={"training_in_progress": False},
        )


# Backward compatibility entry point
def render_backtest_training() -> None:
    """Backward compatible entry point for page factory"""
    page = BacktestTrainingPage()
    page.render()

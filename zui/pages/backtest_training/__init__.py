"""Backtest Training Page Components

This package contains refactored components for the backtest training page.
All components use the 'btp_' prefix to avoid naming conflicts.

Component Structure:
- btp_strategy_config.py: Strategy configuration UI
- btp_backtest_params.py: Backtest parameters UI
- btp_training_controls.py: Training control panel
- btp_performance_charts.py: Performance visualization charts
- btp_metrics_calculator.py: Metrics calculation logic
- btp_model_comparison.py: Model comparison and data generation
- btp_advanced_metrics.py: Advanced metrics rendering
- btp_main.py: Main page integration

Usage:
    from zui.pages.backtest_training.btp_main import BacktestTrainingPage
"""

from zui.pages.backtest_training.btp_main import BacktestTrainingPage

__all__ = ["BacktestTrainingPage"]

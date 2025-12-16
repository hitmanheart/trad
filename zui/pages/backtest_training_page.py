"""回测训练页面模块 - 重定向到重构版本

⚠️ 注意：此文件已重构
原始的3,099行单体文件已拆分为模块化组件。
新组件位于 zui/pages/backtest_training/ 目录，使用 btp_ 前缀命名。

重构详情请参阅：zui/pages/backtest_training/REFACTORING_SUMMARY.md

此文件保留作为向后兼容的重定向入口。
"""

# 导入重构后的组件
from zui.pages.backtest_training.btp_main import (
    BacktestTrainingPage,
    render_backtest_training,
)

# 重新导出以保持向后兼容
__all__ = ["BacktestTrainingPage", "render_backtest_training"]

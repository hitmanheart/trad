"""
文件路径：zui/services/trading_plan_read_model.py
文件名：trading_plan_read_model.py
文件职责：为 Web UI 页面提供交易计划文件语义的只读读模型入口，避免页面直接依赖交易计划生成服务共享模块。
"""

from __future__ import annotations

from zservices.trading.trading_plan_generation_shared import (
    FORMAL_BASELINE_PLAN_FILE,
    FORMAL_FINAL_PLAN_FILE,
    describe_workflow_plan_file,
    resolve_current_formal_team_plan_path,
    resolve_workflow_visible_formal_team_plan_path,
)

__all__ = [
    "FORMAL_BASELINE_PLAN_FILE",
    "FORMAL_FINAL_PLAN_FILE",
    "describe_workflow_plan_file",
    "resolve_current_formal_team_plan_path",
    "resolve_workflow_visible_formal_team_plan_path",
]

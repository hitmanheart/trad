"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_fundamental_analysis.py
文件名：scheduler_training_mixin_fundamental_analysis.py
文件职责：从 scheduler_training_mixin.py 拆分基本面分析训练侧任务（facts-only）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

FUNDAMENTAL_ANALYSIS_TASK_EXCEPTIONS = (
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    RuntimeError,
)

if TYPE_CHECKING:
    pass

def _execute_fundamental_analysis(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    """执行基本面分析任务。

    当前版本：
    - 这是 scheduler 的历史退役任务 tombstone，不再执行真实基本面分析；
    - 不参与正式选股、正式 RL 训练、正式交易计划生成的默认输入闭环；
    - 若被手工触发，只写入明确的 retired metadata，避免再次被误接回生产链。
    """
    try:
        task.metadata["fundamental_summary"] = {
            "chain_boundary": "historical_task_retired",
            "mainline_affects_formal_selection": False,
            "mainline_affects_formal_rl_training": False,
            "mainline_affects_formal_trading_plan": False,
            "status": "retired_noop",
            "analysis_backend": "retired_tombstone",
            "fundamental_data_mode": "retired",
            "workflow_id": task.metadata.get("workflow_id"),
            "reason": (
                "fundamental_analysis_task_retired;"
                "use_daily_basic_mainlines_in_formal_selection_and_runtime_instead"
            ),
            "top_symbols": [],
            "ranked_symbols": [],
            "analyzed_count": 0,
        }
        logger.info(
            "[%s] fundamental_analysis 历史任务已退役：仅写入 tombstone metadata，不再执行真实分析",
            trace_id,
        )
        return True

    except FUNDAMENTAL_ANALYSIS_TASK_EXCEPTIONS as e:  # pragma: no cover
        logger.error("[%s] 基本面分析任务执行失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False

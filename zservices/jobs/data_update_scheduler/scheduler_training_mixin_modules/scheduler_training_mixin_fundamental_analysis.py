"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_fundamental_analysis.py
文件名：scheduler_training_mixin_fundamental_analysis.py
文件职责：从 scheduler_training_mixin.py 拆分：基本面分析/对手分析等训练侧任务（facts-only）。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ..state_store import DataUpdateTask

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..scheduler_config import DataUpdateSchedulerConfig

def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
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

    except Exception as e:  # pragma: no cover
        logger.error(f"[{trace_id}] 基本面分析任务执行失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False


def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行对手盘分析任务（监控任务，不阻断当日计划产出）。

    当前版本：
    - 通过 OpponentValidatorService 执行一次“周度汇总/验证”（若缺数据则 skipped）；
    - 结果写入 task.metadata["opponent_validation"]；
    - 导入失败/依赖缺失时不抛异常，改为可观测 skipped（避免红灯噪音）。
    """
    try:
        from zservices.jobs.opponent_validator_service import get_validator_service
    except Exception as exc:  # pragma: no cover
        summary = {
            "status": "skipped",
            "reason": "validator_service_import_failed",
            "error": str(exc),
        }
        task.metadata["opponent_validation"] = summary
        logger.warning(
            f"[{trace_id}] 对手盘验证服务不可用，跳过监控任务: {exc}",
            exc_info=True,
        )
        return True

    logger.info(f"[{trace_id}] 开始对手盘分析/验证任务(监控)...")

    try:
        service = get_validator_service(
            validation_window=int(task.metadata.get("validation_window", 3))
        )
        summary = service.run_weekly_validation(trace_id=trace_id)
    except Exception as exc:  # pragma: no cover
        summary = {
            "status": "skipped",
            "reason": "validator_service_runtime_error",
            "error": str(exc),
        }
        task.metadata["opponent_validation"] = summary
        logger.warning(
            f"[{trace_id}] 对手盘验证执行异常，跳过监控任务: {exc}",
            exc_info=True,
        )
        return True

    task.metadata["opponent_validation"] = summary

    status = str(summary.get("status") or "")
    if status in {"success", "skipped"}:
        if status == "success":
            total = summary.get("total_predictions")
            accuracy = summary.get("overall_accuracy")
            logger.info(
                f"[{trace_id}] 对手盘验证完成: total={total}, accuracy={accuracy}"
            )
        else:
            reason = summary.get("reason")
            logger.info(f"[{trace_id}] 对手盘验证跳过: reason={reason}")
        return True

    error_msg = str(summary.get("error") or "OpponentAnalyzer 验证失败")
    task.error_message = error_msg
    logger.error(f"[{trace_id}] 对手盘验证返回错误状态: {error_msg}")
    return False

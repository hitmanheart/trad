"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_position_sizing_mode_offline_compare.py
文件名：scheduler_training_mixin_position_sizing_mode_offline_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：PositionSizing 模式离线对照（facts-only）。
"""

from __future__ import annotations

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

SCHEDULER_EVIDENCE_TASK_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _metadata_int(value: object, default: int) -> int:
    candidate = value or default
    if not isinstance(candidate, (int, float, str)):
        raise TypeError("task metadata integer value must be int, float, or str")
    return int(candidate)


def _metadata_float(value: object, default: float) -> float:
    candidate = value or default
    if not isinstance(candidate, (int, float, str)):
        raise TypeError("task metadata float value must be int, float, or str")
    return float(candidate)


def _execute_position_sizing_mode_offline_compare(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """PositionSizing 模式离线对照证据任务（手工/治理入口；不改变交易行为）。"""
    try:
        from zservices.trading.position_sizing_mode_offline_compare_service import (
            OUT_BATCH_LAST,
            OUT_LAST,
            generate_position_sizing_mode_offline_compare_report,
        )

        report = generate_position_sizing_mode_offline_compare_report(
            window_end=str(task.metadata.get("window_end") or "").strip() or None,
            window_ends=str(task.metadata.get("window_ends") or "").strip() or None,
            window_ends_file=str(task.metadata.get("window_ends_file") or "").strip() or None,
            eval_horizon_trading_days=_metadata_int(task.metadata.get("eval_horizon_trading_days"), 60),
            snapshot_root=str(task.metadata.get("snapshot_root") or "runtime_data/stock_selection_history"),
            calibration_path=str(task.metadata.get("calibration_path") or "").strip() or None,
            posterior_path=str(task.metadata.get("posterior_path") or "").strip() or None,
            account_snapshot_root=str(task.metadata.get("account_snapshot_root") or "").strip() or None,
            plan_root_a=str(task.metadata.get("plan_root_a") or "reports/position_sizing_mode_compare/plans_a"),
            plan_root_b=str(task.metadata.get("plan_root_b") or "reports/position_sizing_mode_compare/plans_b"),
            mode_a=str(task.metadata.get("mode_a") or "kelly_cap_only"),
            mode_b=str(task.metadata.get("mode_b") or "bayes_kelly"),
            apply_mode=str(task.metadata.get("apply_mode") or "enforce"),
            overwrite_plans=bool(task.metadata.get("overwrite_plans", False)),
            skip_plan_generation=bool(task.metadata.get("skip_plan_generation", False)),
            allow_long_plan_rebuild=bool(task.metadata.get("allow_long_plan_rebuild", False)),
            max_plan_build_count=_metadata_int(task.metadata.get("max_plan_build_count"), 40),
            resume=bool(task.metadata.get("resume", False)),
            continue_on_error=bool(task.metadata.get("continue_on_error", False)),
            max_trade_fraction_per_day=_metadata_float(task.metadata.get("max_trade_fraction_per_day"), 0.5),
            require_evidence=bool(task.metadata.get("require_evidence", False)),
            print_json=False,
        )
        is_batch = isinstance(report, dict) and isinstance(report.get("batch_id"), str)
        output_path = str(OUT_BATCH_LAST if is_batch else OUT_LAST).replace("\\", "/")
        task.metadata["position_sizing_mode_offline_compare"] = {
            "generated": True,
            "output_path": output_path,
            "status": report.get("status") if isinstance(report, dict) else None,
            "window_end": report.get("window_end") if isinstance(report, dict) else None,
            "batch_id": report.get("batch_id") if isinstance(report, dict) else None,
            "generated_at": report.get("generated_at") if isinstance(report, dict) else None,
        }
        logger.info(
            "[%s] PositionSizing 模式离线对照生成完成: output=%s status=%s",
            trace_id,
            output_path,
            report.get("status") if isinstance(report, dict) else None,
        )
        return True
    except SCHEDULER_EVIDENCE_TASK_EXCEPTIONS as exc:  # pragma: no cover - 治理任务兜底
        task.metadata["position_sizing_mode_offline_compare"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.error(
            "[%s] PositionSizing 模式离线对照任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        raise

"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_max_position_size_offline_compare.py
文件名：scheduler_training_mixin_max_position_size_offline_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：单票仓位上限多档离线对照（facts-only）。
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


def _metadata_float(value: object, default: float) -> float:
    text = "" if value is None else str(value).strip()
    if text == "":
        return float(default)
    return float(text)


def _metadata_int(value: object, default: int) -> int:
    candidate = value or default
    if not isinstance(candidate, (int, float, str)):
        raise TypeError("task metadata integer value must be int, float, or str")
    return int(candidate)


def _metadata_position_sizes(
    value: object, default: list[float]
) -> list[float] | list[str]:
    if not isinstance(value, list):
        return list(default)
    return [str(item) for item in value]


def _execute_max_position_size_offline_compare(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """单票仓位上限多档离线对照证据任务（手工/治理入口；不改变交易行为）。"""
    try:
        from zservices.trading.max_position_size_offline_compare_service import (
            OUT_BATCH_LAST,
            OUT_LAST,
            generate_max_position_size_offline_compare_report,
        )

        report = generate_max_position_size_offline_compare_report(
            window_end=str(task.metadata.get("window_end") or "").strip() or None,
            window_ends=str(task.metadata.get("window_ends") or "").strip() or None,
            window_ends_file=str(task.metadata.get("window_ends_file") or "").strip() or None,
            eval_horizon_trading_days=_metadata_int(task.metadata.get("eval_horizon_trading_days"), 60),
            snapshot_root=str(task.metadata.get("snapshot_root") or "runtime_data/stock_selection_history"),
            calibration_path=str(task.metadata.get("calibration_path") or "").strip() or None,
            posterior_path=str(task.metadata.get("posterior_path") or "").strip() or None,
            account_snapshot_root=(
                str(task.metadata.get("account_snapshot_root") or "").strip()
                or None
            ),
            research_initial_cash=(
                _metadata_float(task.metadata.get("research_initial_cash"), 0.0)
                if task.metadata.get("research_initial_cash") is not None
                and str(task.metadata.get("research_initial_cash")).strip()
                else None
            ),
            plan_root_prefix=str(task.metadata.get("plan_root_prefix") or "reports/max_position_size_compare"),
            position_sizes=_metadata_position_sizes(
                task.metadata.get("position_sizes"), [0.10, 0.15, 0.20, 0.25, 0.30]
            ),
            position_sizing_mode_requested=str(task.metadata.get("position_sizing_mode_requested") or "auto"),
            apply_mode=str(task.metadata.get("apply_mode") or "enforce"),
            overwrite_plans=bool(task.metadata.get("overwrite_plans", False)),
            skip_plan_generation=bool(task.metadata.get("skip_plan_generation", False)),
            resume=bool(task.metadata.get("resume", False)),
            continue_on_error=bool(task.metadata.get("continue_on_error", False)),
            max_trade_fraction_per_day=_metadata_float(
                task.metadata.get("max_trade_fraction_per_day"), 0.5
            ),
            plan_generation_workers=_metadata_int(task.metadata.get("plan_generation_workers"), 1),
            require_evidence=bool(task.metadata.get("require_evidence", False)),
            print_json=False,
        )
        is_batch = isinstance(report, dict) and isinstance(report.get("batch_id"), str)
        output_path = str(OUT_BATCH_LAST if is_batch else OUT_LAST).replace("\\", "/")
        task.metadata["max_position_size_offline_compare"] = {
            "generated": True,
            "output_path": output_path,
            "status": report.get("status") if isinstance(report, dict) else None,
            "window_end": report.get("window_end") if isinstance(report, dict) else None,
            "batch_id": report.get("batch_id") if isinstance(report, dict) else None,
            "generated_at": report.get("generated_at") if isinstance(report, dict) else None,
        }
        logger.info(
            "[%s] 单票仓位上限离线对照生成完成: output=%s status=%s",
            trace_id,
            output_path,
            report.get("status") if isinstance(report, dict) else None,
        )
        return True
    except SCHEDULER_EVIDENCE_TASK_EXCEPTIONS as exc:  # pragma: no cover - 治理任务兜底
        task.metadata["max_position_size_offline_compare"] = {
            "generated": False,
            "error": str(exc),
        }
        logger.error(
            "[%s] 单票仓位上限离线对照任务失败: %s",
            trace_id,
            exc,
            exc_info=True,
        )
        return True

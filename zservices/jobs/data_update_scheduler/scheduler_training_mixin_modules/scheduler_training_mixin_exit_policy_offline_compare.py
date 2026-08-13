"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_exit_policy_offline_compare.py
文件名：scheduler_training_mixin_exit_policy_offline_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：ExitPolicy 离线对照（facts-only）。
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


def _execute_exit_policy_offline_compare(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    """ExitPolicy 离线对照证据任务（手工/治理入口；不改变交易行为）。"""
    try:
        from zservices.trading.exit_policy_offline_compare_service import (
            OUT_BATCH_LAST,
            OUT_LAST,
            generate_exit_policy_offline_compare_report,
        )

        report = generate_exit_policy_offline_compare_report(
            window_end=str(task.metadata.get('window_end') or '').strip() or None,
            window_ends=str(task.metadata.get('window_ends') or '').strip() or None,
            window_ends_file=str(task.metadata.get('window_ends_file') or '').strip() or None,
            eval_horizon_trading_days=_metadata_int(task.metadata.get('eval_horizon_trading_days'), 60),
            exit_policy_horizon_days=_metadata_int(task.metadata.get('exit_policy_horizon_days'), 5),
            calib_min_samples_per_bucket=_metadata_int(task.metadata.get('calib_min_samples_per_bucket'), 20),
            offline_eval_history_dir=str(
                task.metadata.get('offline_eval_history_dir') or ''
            ).strip(),
            snapshot_root=str(task.metadata.get('snapshot_root') or 'runtime_data/stock_selection_history'),
            account_snapshot_root=str(task.metadata.get('account_snapshot_root') or '').strip() or None,
            position_sizing_mode_requested=str(
                task.metadata.get('position_sizing_mode_requested') or 'kelly_cap_only'
            ).strip(),
            plan_root_off=str(task.metadata.get('plan_root_off') or 'reports/exit_policy_compare/plans_off'),
            plan_root_on=str(task.metadata.get('plan_root_on') or 'reports/exit_policy_compare/plans_on'),
            overwrite_plans=bool(task.metadata.get('overwrite_plans', False)),
            resume=bool(task.metadata.get('resume', False)),
            continue_on_error=bool(task.metadata.get('continue_on_error', False)),
            print_json=False,
        )
        is_batch = isinstance(report, dict) and isinstance(report.get('batch_id'), str)
        output_path = str(OUT_BATCH_LAST if is_batch else OUT_LAST).replace('\\', '/')
        task.metadata['exit_policy_offline_compare'] = {
            'generated': True,
            'output_path': output_path,
            'status': report.get('status') if isinstance(report, dict) else None,
            'window_end': report.get('window_end') if isinstance(report, dict) else None,
            'batch_id': report.get('batch_id') if isinstance(report, dict) else None,
            'generated_at': report.get('generated_at') if isinstance(report, dict) else None,
        }
        logger.info('[%s] ExitPolicy 离线对照生成完成: output=%s status=%s', trace_id, output_path, report.get('status') if isinstance(report, dict) else None)
        return True
    except SCHEDULER_EVIDENCE_TASK_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata['exit_policy_offline_compare'] = {
            'generated': False,
            'error': str(exc),
        }
        logger.error('[%s] ExitPolicy 离线对照任务失败: %s', trace_id, exc, exc_info=True)
        return True

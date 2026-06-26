"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_phase0_offline_compare.py
文件名：scheduler_training_mixin_phase0_offline_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：Phase0 离线对照（facts-only）。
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


def _execute_phase0_offline_compare(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    """Phase0 离线对照证据任务（手工/治理入口；不改变交易行为）。"""
    try:
        from zservices.trading.phase0_offline_compare_service import OUT_LAST, generate_phase0_offline_compare_report

        report = generate_phase0_offline_compare_report(
            window_end=str(task.metadata.get('window_end') or '').strip(),
            eval_horizon_trading_days=int(task.metadata.get('eval_horizon_trading_days', 60) or 60),
            snapshot_root=str(task.metadata.get('snapshot_root') or 'runtime_data/stock_selection_history'),
            account_snapshot_root=str(task.metadata.get('account_snapshot_root') or '').strip() or None,
            plan_root_off=str(task.metadata.get('plan_root_off') or 'reports/phase0_compare/plans_off'),
            plan_root_on=str(task.metadata.get('plan_root_on') or 'reports/phase0_compare/plans_on'),
            overwrite_plans=bool(task.metadata.get('overwrite_plans', False)),
            skip_plan_generation=bool(task.metadata.get('skip_plan_generation', False)),
            max_plan_build_count=int(task.metadata.get('max_plan_build_count', 40) or 40),
            allow_long_plan_rebuild=bool(task.metadata.get('allow_long_plan_rebuild', False)),
            max_trade_fraction_per_day=float(task.metadata.get('max_trade_fraction_per_day', 0.5) or 0.5),
            position_sizing_mode_off=task.metadata.get('position_sizing_mode_off'),
            position_sizing_mode_on=task.metadata.get('position_sizing_mode_on'),
            position_sizing_apply_mode_off=task.metadata.get('position_sizing_apply_mode_off'),
            position_sizing_apply_mode_on=task.metadata.get('position_sizing_apply_mode_on'),
            rebalance_scheduler_mode_off=task.metadata.get('rebalance_scheduler_mode_off'),
            rebalance_scheduler_mode_on=task.metadata.get('rebalance_scheduler_mode_on'),
            rebalance_scheduler_apply_mode_off=task.metadata.get('rebalance_scheduler_apply_mode_off'),
            rebalance_scheduler_apply_mode_on=task.metadata.get('rebalance_scheduler_apply_mode_on'),
            print_json=False,
        )
        task.metadata['phase0_offline_compare'] = {
            'generated': True,
            'output_path': str(OUT_LAST).replace('\\', '/'),
            'status': report.get('status') if isinstance(report, dict) else None,
            'window_end': report.get('inputs', {}).get('window_end') if isinstance(report, dict) else None,
            'generated_at': report.get('generated_at') if isinstance(report, dict) else None,
        }
        logger.info('[%s] Phase0 离线对照生成完成: output=%s status=%s', trace_id, str(OUT_LAST).replace('\\', '/'), report.get('status') if isinstance(report, dict) else None)
        return True
    except SCHEDULER_EVIDENCE_TASK_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata['phase0_offline_compare'] = {'generated': False, 'error': str(exc)}
        logger.error('[%s] Phase0 离线对照任务失败: %s', trace_id, exc, exc_info=True)
        return True

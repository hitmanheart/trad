"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_phase0_offline_compare.py
文件名：scheduler_training_mixin_phase0_offline_compare.py
文件职责：从 scheduler_training_mixin.py 拆分：Phase0 离线对照（facts-only）。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..state_store import DataUpdateTask

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from ..scheduler_config import DataUpdateSchedulerConfig


def _execute_phase0_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool:
    """Phase0 离线对照证据任务（手工/治理入口；不改变交易行为）。"""
    try:
        from zservices.trading.phase0_offline_compare_service import OUT_LAST, generate_phase0_offline_compare_report

        report = generate_phase0_offline_compare_report(
            window_end=str(task.metadata.get('window_end') or '').strip(),
            eval_horizon_trading_days=int(task.metadata.get('eval_horizon_trading_days', 60) or 60),
            snapshot_root=str(task.metadata.get('snapshot_root') or 'runtime_data/stock_selection_history'),
            plan_root_off=str(task.metadata.get('plan_root_off') or 'reports/phase0_compare/plans_off'),
            plan_root_on=str(task.metadata.get('plan_root_on') or 'reports/phase0_compare/plans_on'),
            overwrite_plans=bool(task.metadata.get('overwrite_plans', False)),
            max_trade_fraction_per_day=float(task.metadata.get('max_trade_fraction_per_day', 0.5) or 0.5),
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
    except Exception as exc:  # pragma: no cover
        task.metadata['phase0_offline_compare'] = {'generated': False, 'error': str(exc)}
        logger.error('[%s] Phase0 离线对照任务失败: %s', trace_id, exc, exc_info=True)
        return True

"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_policy_tuning_batch.py
文件名：scheduler_training_mixin_trading_policy_tuning_batch.py
文件职责：从 scheduler_training_mixin.py 拆分：TradingPolicy tuning batch（facts-only）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

if TYPE_CHECKING:
    pass

TRADING_POLICY_TUNING_BATCH_EXCEPTIONS = (
    ImportError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _int_metadata_or_default(value: object, default: int) -> int:
    """保留 scheduler metadata 的既有数值转换和失败语义。"""
    candidate = value or default
    if isinstance(candidate, (int, float, str, bytes, bytearray)):
        return int(candidate)
    raise TypeError(f"metadata value cannot be converted to int: {type(candidate).__name__}")


def _execute_trading_policy_tuning_batch(
    self: object, task: DataUpdateTask, trace_id: str
) -> bool:
    try:
        from zservices.trading.trading_policy_tuning_batch_service import OUT_LAST, generate_trading_policy_tuning_batch_report

        report = generate_trading_policy_tuning_batch_report(
            plan_root=str(task.metadata.get('plan_root') or 'reports/position_sizing_mode_compare/plans_b'),
            window_ends_file=str(task.metadata.get('window_ends_file') or ''),
            horizon_trading_days=_int_metadata_or_default(
                task.metadata.get('horizon_trading_days'), 60
            ),
            cash_shift_options=str(task.metadata.get('cash_shift_options') or '-0.05,0.0,0.05'),
            turnover_scale_options=str(task.metadata.get('turnover_scale_options') or '0.8,1.0,1.2'),
            entry_delta_shift_options=str(task.metadata.get('entry_delta_shift_options') or '-0.03,0.0,0.03'),
            max_candidates=_int_metadata_or_default(task.metadata.get('max_candidates'), 27),
            out_last=str(task.metadata.get('out_last') or str(OUT_LAST).replace('\\', '/')),
            out_hist_dir=str(task.metadata.get('out_hist_dir') or 'runtime_data/trading_policy_tuning_batch_history'),
            out_one_dir=str(task.metadata.get('out_one_dir') or 'runtime_data/trading_policy_tuning_one_history'),
            resume=bool(task.metadata.get('resume', False)),
            continue_on_error=bool(task.metadata.get('continue_on_error', False)),
            print_json=False,
        )
        output_path = str(task.metadata.get('out_last') or str(OUT_LAST).replace('\\', '/'))
        batch_metadata: dict[str, object] = {
            'generated': True,
            'output_path': output_path,
            'status': report.get('status') if isinstance(report, dict) else None,
            'batch_id': report.get('batch_id') if isinstance(report, dict) else None,
            'generated_at': report.get('generated_at') if isinstance(report, dict) else None,
        }
        task.metadata['trading_policy_tuning_batch'] = batch_metadata
        logger.info('[%s] TradingPolicy tuning batch 完成: output=%s', trace_id, output_path)
        return True
    except TRADING_POLICY_TUNING_BATCH_EXCEPTIONS as exc:  # pragma: no cover
        task.metadata['trading_policy_tuning_batch'] = {'generated': False, 'error': str(exc)}
        logger.error('[%s] TradingPolicy tuning batch 失败: %s', trace_id, exc, exc_info=True)
        return True

"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_policy_tuning_batch_task.py
文件名：test_scheduler_trading_policy_tuning_batch_task.py
文件职责：验证 scheduler 的 TradingPolicy tuning batch handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_trading_policy_tuning_batch import (
    _execute_trading_policy_tuning_batch,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host:
    pass


def test_scheduler_trading_policy_tuning_batch_task_writes_metadata(monkeypatch) -> None:
    import zservices.trading.trading_policy_tuning_batch_service as svc

    def _fake_report(**kwargs):
        assert kwargs['window_ends_file'] == 'runtime_data/window_ends_position_sizing_last12.txt'
        return {'status': 'ok', 'generated_at': '2026-03-10T12:00:00+00:00', 'batch_id': 'abc123'}

    monkeypatch.setattr(svc, 'generate_trading_policy_tuning_batch_report', _fake_report)

    task = DataUpdateTask(
        task_id='tpb1',
        task_type=DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH,
        priority=TaskPriority.LOW,
        metadata={'window_ends_file': 'runtime_data/window_ends_position_sizing_last12.txt'},
    )

    ok = _execute_trading_policy_tuning_batch(_Host(), task, trace_id='t1')
    assert ok is True
    meta = task.metadata.get('trading_policy_tuning_batch') or {}
    assert meta.get('generated') is True
    assert meta.get('output_path') == 'runtime_data/trading_policy_tuning_batch_last.json'
    assert meta.get('batch_id') == 'abc123'

"""
文件路径：tests/unit/zservices/jobs/test_scheduler_phase0_offline_compare_task.py
文件名：test_scheduler_phase0_offline_compare_task.py
文件职责：验证 scheduler 的 Phase0 离线对照 handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_phase0_offline_compare import (
    _execute_phase0_offline_compare,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host:
    pass


def test_scheduler_phase0_offline_compare_task_writes_metadata(monkeypatch) -> None:
    import zservices.trading.phase0_offline_compare_service as svc

    def _fake_report(**kwargs):
        assert kwargs['window_end'] == '2026-03-06'
        return {
            'status': 'ok',
            'generated_at': '2026-03-10T12:00:00+00:00',
            'inputs': {'window_end': '2026-03-06'},
        }

    monkeypatch.setattr(svc, 'generate_phase0_offline_compare_report', _fake_report)

    task = DataUpdateTask(
        task_id='p01',
        task_type=DataUpdateTaskType.PHASE0_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={'window_end': '2026-03-06', 'eval_horizon_trading_days': 60},
    )

    ok = _execute_phase0_offline_compare(_Host(), task, trace_id='t1')
    assert ok is True
    meta = task.metadata.get('phase0_offline_compare') or {}
    assert meta.get('generated') is True
    assert meta.get('output_path') == 'runtime_data/phase0_offline_compare_last.json'
    assert meta.get('window_end') == '2026-03-06'

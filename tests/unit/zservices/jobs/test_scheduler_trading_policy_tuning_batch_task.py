"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trading_policy_tuning_batch_task.py
文件名：test_scheduler_trading_policy_tuning_batch_task.py
文件职责：验证 scheduler 的 TradingPolicy tuning batch handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_trading_policy_tuning_batch_task_writes_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_policy_tuning_batch_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs['window_ends_file'] == 'runtime_data/window_ends_position_sizing_last12.txt'
        assert kwargs['horizon_trading_days'] == 60
        assert kwargs['max_candidates'] == 27
        return {'status': 'ok', 'generated_at': '2026-03-10T12:00:00+00:00', 'batch_id': 'abc123'}

    monkeypatch.setattr(svc, 'generate_trading_policy_tuning_batch_report', _fake_report)

    task = DataUpdateTask(
        task_id='tpb1',
        task_type=DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH,
        priority=TaskPriority.LOW,
        metadata={'window_ends_file': 'runtime_data/window_ends_position_sizing_last12.txt'},
    )

    ok = _Host()._execute_trading_policy_tuning_batch(task, trace_id='t1')
    assert ok is True
    meta = cast(dict[str, Any], task.metadata.get('trading_policy_tuning_batch') or {})
    assert meta.get('generated') is True
    assert meta.get('output_path') == 'runtime_data/trading_policy_tuning_batch_last.json'
    assert meta.get('batch_id') == 'abc123'


def test_scheduler_trading_policy_tuning_batch_keeps_invalid_number_failure() -> None:
    task = DataUpdateTask(
        task_id='tpb-invalid',
        task_type=DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH,
        priority=TaskPriority.LOW,
        metadata={'horizon_trading_days': 'not-a-number'},
    )

    assert _Host()._execute_trading_policy_tuning_batch(task, trace_id='t1') is True
    meta = cast(dict[str, Any], task.metadata.get('trading_policy_tuning_batch') or {})
    assert meta.get('generated') is False
    assert 'invalid literal' in str(meta.get('error'))

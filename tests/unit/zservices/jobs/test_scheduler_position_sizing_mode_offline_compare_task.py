"""
文件路径：tests/unit/zservices/jobs/test_scheduler_position_sizing_mode_offline_compare_task.py
文件名：test_scheduler_position_sizing_mode_offline_compare_task.py
文件职责：验证 scheduler 的 PositionSizing 模式离线对照 handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from typing import Any, TypeGuard

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_position_sizing_mode_offline_compare_task_writes_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.position_sizing_mode_offline_compare_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs['window_end'] == '2026-03-06'
        assert kwargs['account_snapshot_root'] == 'runtime_data/research_accounts/cash_200000'
        assert kwargs['skip_plan_generation'] is True
        assert kwargs['allow_long_plan_rebuild'] is True
        assert kwargs['max_plan_build_count'] == 180
        return {
            'status': 'ok',
            'generated_at': '2026-03-10T12:00:00+00:00',
            'window_end': '2026-03-06',
            'reason_metrics': {'delta_total_return': 0.002},
        }

    monkeypatch.setattr(svc, 'generate_position_sizing_mode_offline_compare_report', _fake_report)

    task = DataUpdateTask(
        task_id='ps1',
        task_type=DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={
            'window_end': '2026-03-06',
            'eval_horizon_trading_days': 60,
            'account_snapshot_root': 'runtime_data/research_accounts/cash_200000',
            'skip_plan_generation': True,
            'allow_long_plan_rebuild': True,
            'max_plan_build_count': 180,
        },
    )

    ok = _Host()._execute_position_sizing_mode_offline_compare(task, trace_id='t1')
    assert ok is True
    meta = task.metadata['position_sizing_mode_offline_compare']
    assert _is_json_dict(meta)
    assert meta.get('generated') is True
    assert meta.get('output_path') == 'runtime_data/position_sizing_mode_offline_compare_last.json'
    assert meta.get('window_end') == '2026-03-06'


def test_scheduler_position_sizing_mode_offline_compare_task_propagates_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.position_sizing_mode_offline_compare_service as svc

    def _failing_report(**_kwargs: Any) -> dict[str, Any]:
        raise RuntimeError('calendar_not_configured')

    monkeypatch.setattr(svc, 'generate_position_sizing_mode_offline_compare_report', _failing_report)
    task = DataUpdateTask(
        task_id='ps-fail',
        task_type=DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={'window_end': '2026-03-06'},
    )

    with pytest.raises(RuntimeError, match='calendar_not_configured'):
        _Host()._execute_position_sizing_mode_offline_compare(task, trace_id='t1')

    meta = task.metadata['position_sizing_mode_offline_compare']
    assert _is_json_dict(meta)
    assert meta == {'generated': False, 'error': 'calendar_not_configured'}

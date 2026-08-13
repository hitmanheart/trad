"""
文件路径：tests/unit/zservices/jobs/test_scheduler_exit_policy_offline_compare_task.py
文件名：test_scheduler_exit_policy_offline_compare_task.py
文件职责：验证 scheduler 的 ExitPolicy 离线对照 handler 会调用 canonical service 并回写 metadata。
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_exit_policy_offline_compare_task_writes_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.exit_policy_offline_compare_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs['window_end'] == '2026-03-06'
        assert kwargs['offline_eval_history_dir'] == 'runtime_data/research/replay/offline_eval_reports'
        return {
            'status': 'ok',
            'generated_at': '2026-03-10T12:00:00+00:00',
            'window_end': '2026-03-06',
            'reason_metrics': {'delta_total_return': 0.001},
        }

    monkeypatch.setattr(svc, 'generate_exit_policy_offline_compare_report', _fake_report)

    task = DataUpdateTask(
        task_id='ep1',
        task_type=DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={
            'window_end': '2026-03-06',
            'eval_horizon_trading_days': 60,
            'offline_eval_history_dir': 'runtime_data/research/replay/offline_eval_reports',
        },
    )

    ok = _Host()._execute_exit_policy_offline_compare(task, trace_id='t1')
    assert ok is True
    meta = cast(dict[str, Any], task.metadata.get('exit_policy_offline_compare') or {})
    assert meta.get('generated') is True
    assert meta.get('output_path') == 'runtime_data/exit_policy_offline_compare_last.json'
    assert meta.get('window_end') == '2026-03-06'

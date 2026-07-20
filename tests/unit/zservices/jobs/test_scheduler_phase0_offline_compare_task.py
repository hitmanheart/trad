"""
文件路径：tests/unit/zservices/jobs/test_scheduler_phase0_offline_compare_task.py
文件名：test_scheduler_phase0_offline_compare_task.py
文件职责：验证 scheduler 的 Phase0 离线对照 handler 会调用 canonical service 并回写 metadata。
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


def test_scheduler_phase0_offline_compare_task_writes_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.phase0_offline_compare_service as svc

    def _fake_report(**kwargs: Any) -> dict[str, Any]:
        assert kwargs['window_end'] == '2026-03-06'
        assert kwargs['account_snapshot_root'] == 'runtime_data/research_accounts'
        assert kwargs['position_sizing_mode_off'] == 'market_regime_position_overlay_v1'
        assert kwargs['position_sizing_mode_on'] == 'market_regime_position_overlay_v1'
        assert kwargs['rebalance_scheduler_mode_off'] == 'static_urgency_v1'
        assert kwargs['rebalance_scheduler_mode_on'] == 'learning_intent_successor_v1'
        assert kwargs['target_gross_exposure_off'] == 0.65
        assert kwargs['target_gross_exposure_on'] == 0.85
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
        metadata={
            'window_end': '2026-03-06',
            'eval_horizon_trading_days': 60,
            'account_snapshot_root': 'runtime_data/research_accounts',
            'position_sizing_mode_off': 'market_regime_position_overlay_v1',
            'position_sizing_mode_on': 'market_regime_position_overlay_v1',
            'rebalance_scheduler_mode_off': 'static_urgency_v1',
            'rebalance_scheduler_mode_on': 'learning_intent_successor_v1',
            'target_gross_exposure_off': '0.65',
            'target_gross_exposure_on': '0.85',
        },
    )

    ok = _Host()._execute_phase0_offline_compare(task, trace_id='t1')
    assert ok is True
    meta = task.metadata['phase0_offline_compare']
    assert _is_json_dict(meta)
    assert meta.get('generated') is True
    assert meta.get('output_path') == 'runtime_data/phase0_offline_compare_last.json'
    assert meta.get('window_end') == '2026-03-06'


def test_scheduler_phase0_offline_compare_task_normalizes_metadata_and_invalid_report_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.phase0_offline_compare_service as svc

    captured: dict[str, object] = {}

    def _fake_report(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {'status': 'ok', 'inputs': 'not-a-json-object'}

    monkeypatch.setattr(svc, 'generate_phase0_offline_compare_report', _fake_report)
    task = DataUpdateTask(
        task_id='p02',
        task_type=DataUpdateTaskType.PHASE0_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={
            'window_end': '2026-03-06',
            'eval_horizon_trading_days': '30',
            'max_plan_build_count': '20',
            'max_trade_fraction_per_day': '0.25',
            'position_sizing_mode_off': '  ',
        },
    )

    ok = _Host()._execute_phase0_offline_compare(task, trace_id='t2')

    assert ok is True
    assert captured['eval_horizon_trading_days'] == 30
    assert captured['max_plan_build_count'] == 20
    assert captured['max_trade_fraction_per_day'] == 0.25
    assert captured['position_sizing_mode_off'] is None
    meta = task.metadata['phase0_offline_compare']
    assert _is_json_dict(meta)
    assert meta.get('generated') is True
    assert meta.get('window_end') is None

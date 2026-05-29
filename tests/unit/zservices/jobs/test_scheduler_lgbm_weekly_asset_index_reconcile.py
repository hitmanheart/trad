"""
文件路径：tests/unit/zservices/jobs/test_scheduler_lgbm_weekly_asset_index_reconcile.py
文件名：test_scheduler_lgbm_weekly_asset_index_reconcile.py
文件职责：验证周度 stock_behavior prepare 成功后会 best-effort 校验 trad_data Mongo 资产索引。
"""

from __future__ import annotations

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _DummyScheduler(DataUpdateSchedulerTrainingMixin):
    pass


def test_stock_behavior_weekly_prepare_records_asset_index_reconcile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training._resolve_latest_snapshot_window",
        lambda *, lookback_trading_days: ("20260518", "20260519", ["20260518", "20260519"]),
    )
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_range_ready",
        lambda **kwargs: {"status": "ready", "success": True, "refreshed_days": 1, "missing_days": 0},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_lgbm_weekly_training._reconcile_trad_data_asset_index_best_effort",
        lambda: {"status": "ok", "file_asset_count": 2, "mongo_asset_count": 2},
    )
    task = DataUpdateTask(
        task_id="weekly_prepare",
        task_type=DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE,
        priority=TaskPriority.NORMAL,
        metadata={"lookback_trading_days": 2},
    )

    ok = _DummyScheduler()._execute_stock_behavior_weekly_prepare(task, "trace1")

    assert ok is True
    assert (task.metadata.get("stock_behavior_weekly_prepare") or {}).get("success") is True
    assert (task.metadata.get("trad_data_asset_index_reconcile") or {}).get("status") == "ok"

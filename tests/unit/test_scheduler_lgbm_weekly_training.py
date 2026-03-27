"""
文件路径：tests/unit/test_scheduler_lgbm_weekly_training.py
文件名：test_scheduler_lgbm_weekly_training.py
文件职责：
- 验证周度股性补缺与 LGBM 周训薄封装只复用既有 runtime，不额外发明新训练链路；
- 锁住“最近窗口补缺 + 最新交易日训练”这两个关键业务语义。
"""

from __future__ import annotations

from pathlib import Path

from zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules import (
    scheduler_training_mixin_lgbm_weekly_training as mod,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _PathManagerStub:
    def __init__(self, root: Path) -> None:
        self._root = root

    def get_trad_data_dir(self) -> Path:
        return self._root / "trad_data"

    def get_runtime_dir(self) -> Path:
        return self._root / "runtime_data"

    def get_model_dir(self) -> Path:
        return self._root / "models"


def test_execute_stock_behavior_weekly_prepare_uses_recent_snapshot_window(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260319", "20260320", "20260323", "20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    monkeypatch.setattr(mod, "get_path_manager", lambda: _PathManagerStub(tmp_path))

    captured: dict[str, object] = {}

    def _fake_ready(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "status": "ready",
            "expected_days": 5,
            "ready_days": 5,
            "missing_days": 0,
            "refreshed_days": 2,
        }

    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_range_ready",
        _fake_ready,
    )

    task = DataUpdateTask(
        task_id="task-1",
        task_type=DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE,
        priority=TaskPriority.NORMAL,
        metadata={"lookback_trading_days": 5},
    )

    assert mod._execute_stock_behavior_weekly_prepare(object(), task, "trace-1") is True
    assert captured["start_date"] == "20260319"
    assert captured["end_date"] == "20260325"
    prep = task.metadata["stock_behavior_weekly_prepare"]
    assert prep["latest_trade_date"] == "20260325"
    assert prep["selected_trade_days"] == 5
    assert prep["refreshed_days"] == 2


def test_execute_lgbm_weekly_training_uses_latest_trade_date_as_as_of(tmp_path, monkeypatch) -> None:
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for ymd in ("20260324", "20260325"):
        (daily_dir / f"{ymd}_stock_daily.csv").write_text("symbol,trade_date\n000001.SZ,20260325\n", encoding="utf-8")

    monkeypatch.setattr(mod, "get_path_manager", lambda: _PathManagerStub(tmp_path))
    monkeypatch.setattr(
        "zservices.training.moe_training_runtime._new_job_id",
        lambda: "job123",
    )

    captured: dict[str, object] = {}

    def _fake_train(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_v6",
            "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "models": [
                {"trader_type": "stable", "success": True},
                {"trader_type": "trend", "success": True},
                {"trader_type": "opportunistic", "success": False},
            ],
        }

    monkeypatch.setattr(
        "zservices.training.moe_training_runtime._train_lgbm_ranker_models_from_ssot_daily_snapshots",
        _fake_train,
    )

    task = DataUpdateTask(
        task_id="task-2",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
        priority=TaskPriority.NORMAL,
        metadata={"as_of_date": "2026-03-26"},
    )

    assert mod._execute_lgbm_weekly_training(object(), task, "trace-2") is True
    assert captured["as_of_date"] == "2026-03-25"
    meta = task.metadata["lgbm_weekly_training"]
    assert meta["as_of_date"] == "2026-03-25"
    assert meta["requested_as_of_date"] == "2026-03-26"
    assert meta["success_trader_count"] == 2
    assert meta["trader_count"] == 3

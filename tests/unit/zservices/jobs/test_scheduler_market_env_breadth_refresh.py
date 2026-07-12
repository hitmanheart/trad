"""文件路径：tests/unit/zservices/jobs/test_scheduler_market_env_breadth_refresh.py
文件名：test_scheduler_market_env_breadth_refresh.py
文件职责：验证调度器日级 facts 刷新会顺手刷新 market breadth facts-only 产物。
"""

from __future__ import annotations

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_market_env_facts_refresh_also_refreshes_market_breadth(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.market_env.daily_facts_runtime as daily_facts_runtime
    import zservices.market_env.market_breadth_service as market_breadth_service
    import zservices.sector.sector_resonance_daily_service as sector_resonance_daily_service

    calls: dict[str, object] = {}

    def _fake_ensure_active_market_env_daily_facts_ready(**kwargs: object) -> dict[str, object]:
        calls["daily_facts_kwargs"] = dict(kwargs)
        return {"success": True, "model_version_id": "daily_facts_test", "source": "unit_test"}

    def _fake_generate_market_breadth_daily_report(**kwargs: object) -> dict[str, object]:
        calls["breadth_kwargs"] = dict(kwargs)
        return {
            "status": "ready",
            "reason": "",
            "as_of_date": kwargs.get("as_of_date"),
            "source_trade_date": "2026-05-13",
            "artifacts": {
                "last_path": "runtime_data/market_breadth_daily_last.json",
                "history_path": "runtime_data/market_breadth_daily_history/2026-05-13_test_market_breadth_daily.json",
            },
            "facts_only": True,
            "no_behavior_change": True,
        }

    def _fake_generate_sector_resonance_daily_report(**kwargs: object) -> dict[str, object]:
        calls["sector_kwargs"] = dict(kwargs)
        return {
            "status": "ready",
            "reason": "",
            "as_of_date": kwargs.get("as_of_date"),
            "source_trade_date": "2026-05-13",
            "artifacts": {
                "last_path": "runtime_data/sector_resonance_daily_last.json",
                "history_path": "runtime_data/sector_resonance_daily_history/2026-05-13_sector_resonance_daily.json",
                "manifest_last": "runtime_data/sector_resonance_daily_manifest_last.json",
            },
            "facts_only": True,
            "no_behavior_change": True,
        }

    monkeypatch.setattr(
        daily_facts_runtime,
        "ensure_active_market_env_daily_facts_ready",
        _fake_ensure_active_market_env_daily_facts_ready,
    )
    monkeypatch.setattr(
        market_breadth_service,
        "generate_market_breadth_daily_report",
        _fake_generate_market_breadth_daily_report,
    )
    monkeypatch.setattr(
        sector_resonance_daily_service,
        "generate_sector_resonance_daily_report",
        _fake_generate_sector_resonance_daily_report,
    )

    task = DataUpdateTask(
        task_id="daily_workflow_test_market_env_daily_facts",
        task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
        metadata={
            "facts_refresh_only": True,
            "as_of_date": "2026-05-14",
            "market_env_lookback_days": 120,
            "index_universe": ["000001.SH"],
        },
    )

    ok = _Host()._execute_market_env_training_task(task, "trace-test")

    assert ok is True
    assert calls["breadth_kwargs"] == {"as_of_date": "2026-05-14", "write": True}
    assert calls["sector_kwargs"] == {"as_of_date": "2026-05-14", "write": True}
    training_handling = _require_mapping(task.metadata["market_env_training_handling"])
    breadth_refresh = _require_mapping(task.metadata["market_breadth_daily_refresh"])
    sector_refresh = _require_mapping(task.metadata["sector_resonance_daily_refresh"])
    assert training_handling["decision"] == "completed"
    assert breadth_refresh["generated"] is True
    assert breadth_refresh["source_trade_date"] == "2026-05-13"
    assert breadth_refresh["no_behavior_change"] is True
    assert sector_refresh["generated"] is True
    assert sector_refresh["source_trade_date"] == "2026-05-13"
    assert sector_refresh["no_behavior_change"] is True

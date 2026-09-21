"""
文件路径：tests/unit/zservices/jobs/test_scheduler_startup_plan_gap_reconcile.py
文件名：test_scheduler_startup_plan_gap_reconcile.py
文件职责：
- 保护 scheduler 启动补洞：关键交易日漏跑后，最近正式选股快照/交易计划链能被按正式 handler 自动补回；
- 防止后续把"启动补洞"改成空壳日志或第二套非正式补链逻辑。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypeGuard

import pytest

from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def _is_json_rows(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(_is_json_dict(item) for item in value)


def _json_string_list(parent: Mapping[str, object], key: str) -> list[str]:
    value = parent[key]
    assert isinstance(value, list) and all(isinstance(item, str) for item in value)
    return value


def _json_rows(parent: Mapping[str, object], key: str) -> list[dict[str, object]]:
    value = parent[key]
    assert _is_json_rows(value)
    return value


class _CalendarResult:
    def __init__(self, trading_days: list[str]) -> None:
        self.trading_days = trading_days
        self.error_message = None


class _RequiredDataReadyMixin:
    @staticmethod
    def _repair_required_open_day_snapshots_for_plan_gap(
        *,
        as_of_date: str,
        trace_id: str,
    ) -> dict[str, object]:
        _ = (as_of_date, trace_id)
        return {"status": "success", "missing_required_end_day_keys": []}


def _write_stock_selection_snapshot(tmp_path: Path, task: DataUpdateTask) -> None:
    as_of_date = str(task.metadata.get("as_of_date") or "")
    path = tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"as_of_date": as_of_date, "stock_selection_by_trader": {}}, ensure_ascii=False),
        encoding="utf-8",
    )
    task.metadata["stock_selection_snapshot_paths"] = {"runtime_history": str(path).replace("\\", "/")}


def _write_trader_plan_files(tmp_path: Path, as_of_date: str, *, include_baseline: bool) -> None:
    day_dir = tmp_path / "reports" / "trader_plans" / as_of_date
    day_dir.mkdir(parents=True, exist_ok=True)
    names = [
        "trading_plan_final.json",
        "trading_plan_stable.json",
        "trading_plan_trend.json",
        "trading_plan_opportunistic.json",
        "trading_plan_explorer.json",
    ]
    if include_baseline:
        names.append("trading_plan_baseline.json")
    for name in names:
        (day_dir / name).write_text(
            json.dumps({"trading_plan": {"status": "ok", "as_of_date": as_of_date}}, ensure_ascii=False),
            encoding="utf-8",
        )

def test_scheduler_startup_repairs_recent_plan_chain_gaps_and_refreshes_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            _ = (start_date, end_date)
            return _CalendarResult(["2026-04-03", "2026-04-07", "2026-04-08"])

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _Calendar(),
    )

    calls: dict[str, list[dict[str, Any]]] = {"brief": []}

    def _generate_brief(**kwargs: Any) -> dict[str, str]:
        calls["brief"].append(dict(kwargs))
        return {"status": "ok"}

    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        _generate_brief,
    )
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **_kwargs: {"status": "ready", "success": True},
    )
    class _Host(_RequiredDataReadyMixin, m.DataUpdateSchedulerCoreMixin):
        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = (task, trace_id)
            return True

        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = trace_id
            _write_stock_selection_snapshot(tmp_path, task)
            return True

        def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = trace_id
            as_of_date = str(task.metadata.get("as_of_date") or "")
            _write_trader_plan_files(tmp_path, as_of_date, include_baseline=True)
            return True

    existing_snapshot = tmp_path / "runtime_data" / "stock_selection_history" / "2026-04-03_stock_selection_by_trader.json"
    existing_snapshot.parent.mkdir(parents=True, exist_ok=True)
    existing_snapshot.write_text(json.dumps({"as_of_date": "2026-04-03"}, ensure_ascii=False), encoding="utf-8")
    _write_trader_plan_files(tmp_path, "2026-04-03", include_baseline=True)

    host = object.__new__(_Host)

    result = host._repair_recent_trading_plan_chain_gaps_on_startup(
        snapshot_reconcile={
            "snapshot": {"latest_common_trade_date": "2026-04-08"},
            "host": {"latest_common_trade_date": "2026-04-08"},
        }
    )

    assert result["status"] == "ok"
    assert result["repaired_days"] == ["2026-04-07", "2026-04-08"]
    assert calls["brief"][-1]["as_of_date"] == "2026-04-08"
    assert set(result["evidence_refresh"]) == {"trading_plan_briefing"}
    assert (tmp_path / "runtime_data" / "stock_selection_history" / "2026-04-07_stock_selection_by_trader.json").exists()
    assert (tmp_path / "reports" / "trader_plans" / "2026-04-08" / "trading_plan_final.json").exists()


def test_scheduler_startup_gap_scan_detects_existing_snapshot_with_missing_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            _ = (start_date, end_date)
            return _CalendarResult(["2026-07-02", "2026-07-03", "2026-07-06"])

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _Calendar(),
    )

    snapshot_path = tmp_path / "runtime_data" / "stock_selection_history" / "2026-07-06_stock_selection_by_trader.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps({"as_of_date": "2026-07-06", "stock_selection_by_trader": {}}, ensure_ascii=False),
        encoding="utf-8",
    )

    host = object.__new__(m.DataUpdateSchedulerCoreMixin)
    gaps = host._collect_recent_formal_plan_gap_days_on_startup(
        latest_common_trade_date="20260706",
    )

    gap = next(item for item in gaps if item["as_of_date"] == "2026-07-06")
    assert gap["missing_snapshot"] is False
    assert gap["snapshot_path"] == "runtime_data/stock_selection_history/2026-07-06_stock_selection_by_trader.json"
    assert "reports/trader_plans/2026-07-06/trading_plan_final.json" in _json_string_list(gap, "missing_plan_paths")


def test_scheduler_gap_scan_never_repairs_live_same_day_before_daily_workflow_finishes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            _ = (start_date, end_date)
            return _CalendarResult(["2026-09-17", "2026-09-18"])

    class _FixedDatetime(m.datetime):
        @classmethod
        def now(cls, tz: object = None) -> _FixedDatetime:
            return cls(2026, 9, 18, 19, 15, tzinfo=tz)

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _Calendar(),
    )
    monkeypatch.setattr(m, "datetime", _FixedDatetime)

    host = object.__new__(m.DataUpdateSchedulerCoreMixin)
    gaps = host._collect_recent_formal_plan_gap_days_on_startup(
        latest_common_trade_date="2026-09-18",
    )

    assert [item["as_of_date"] for item in gaps] == ["2026-09-17"]


def test_scheduler_startup_gap_repair_prefers_live_host_date_over_frozen_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    captured: list[str] = []
    host = object.__new__(m.DataUpdateSchedulerCoreMixin)

    def _collect(*, latest_common_trade_date: str, recent_trading_days: int) -> list[dict[str, object]]:
        captured.append(latest_common_trade_date)
        _ = recent_trading_days
        return []

    monkeypatch.setattr(host, "_collect_recent_formal_plan_gap_days_on_startup", _collect)
    result = host._repair_recent_trading_plan_chain_gaps_on_startup(
        snapshot_reconcile={
            "host": {"latest_common_trade_date": "2026-09-04"},
            "snapshot": {"latest_common_trade_date": "2026-09-01"},
        }
    )

    assert result["status"] == "skipped"
    assert result["reason"] == "no_recent_gaps"
    assert result["latest_common_trade_date_source"] == "host"
    assert captured == ["2026-09-04"]


def test_scheduler_startup_gap_repair_skips_days_before_account_epoch_reset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)

    epoch_path = tmp_path / "runtime_data" / "accounting" / "account_epoch.json"
    epoch_path.parent.mkdir(parents=True, exist_ok=True)
    epoch_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "unit_reset",
                "reset_at": "2026-04-08",
                "initial_capital": 100000.0,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str) -> _CalendarResult:
            _ = (start_date, end_date)
            return _CalendarResult(["2026-04-03", "2026-04-07", "2026-04-08"])

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _Calendar(),
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.promotion_evidence_service.generate_promotion_evidence_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **_kwargs: {"status": "ready", "success": True},
    )

    called_days: list[str] = []

    class _Host(_RequiredDataReadyMixin, m.DataUpdateSchedulerCoreMixin):
        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = (task, trace_id)
            return True

        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = trace_id
            called_days.append(str(task.metadata.get("as_of_date") or ""))
            _write_stock_selection_snapshot(tmp_path, task)
            return True

        def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = trace_id
            as_of_date = str(task.metadata.get("as_of_date") or "")
            _write_trader_plan_files(tmp_path, as_of_date, include_baseline=False)
            return True

    host = object.__new__(_Host)

    result = host._repair_recent_trading_plan_chain_gaps_on_startup(
        snapshot_reconcile={
            "snapshot": {"latest_common_trade_date": "2026-04-08"},
            "host": {"latest_common_trade_date": "2026-04-08"},
        }
    )

    assert result["status"] == "ok"
    assert result["account_epoch_reset_day"] == "2026-04-08"
    skipped_before_account_reset = _json_rows(result, "skipped_before_account_reset")
    assert [item["as_of_date"] for item in skipped_before_account_reset] == ["2026-04-03", "2026-04-07"]
    assert result["repaired_days"] == ["2026-04-08"]
    assert called_days == ["2026-04-08"]
    assert not (tmp_path / "reports" / "trader_plans" / "2026-04-07").exists()


def test_scheduler_startup_gap_repair_stops_before_selection_when_stock_behavior_is_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **_kwargs: {"status": "missing_stock_daily_snapshot", "success": False},
    )

    selection_called = False

    class _Host(_RequiredDataReadyMixin, m.DataUpdateSchedulerCoreMixin):
        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = (task, trace_id)
            return True

        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
            nonlocal selection_called
            _ = (task, trace_id)
            selection_called = True
            return True

    host = object.__new__(_Host)
    failed_days: list[dict[str, object]] = []

    repaired = host._repair_single_startup_plan_gap_day(
        gap={"as_of_date": "2026-07-31"},
        failed_days=failed_days,
    )

    assert repaired is None
    assert selection_called is False
    assert failed_days == [
        {
            "as_of_date": "2026-07-31",
            "stage": "stock_behavior_readiness",
            "error": "missing_stock_daily_snapshot",
        }
    ]


def test_scheduler_startup_gap_repair_stops_before_selection_when_market_env_is_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)
    selection_called = False

    class _Host(m.DataUpdateSchedulerCoreMixin):
        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
            _ = trace_id
            task.error_message = "selector_bound_market_env_daily_facts_refresh_failed"
            return False

        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
            nonlocal selection_called
            _ = (task, trace_id)
            selection_called = True
            return True

    host = object.__new__(_Host)
    failed_days: list[dict[str, object]] = []

    repaired = host._repair_single_startup_plan_gap_day(
        gap={"as_of_date": "2026-07-31"},
        failed_days=failed_days,
    )

    assert repaired is None
    assert selection_called is False
    assert failed_days == [
        {
            "as_of_date": "2026-07-31",
            "stage": "market_env_daily_facts_readiness",
            "error": "selector_bound_market_env_daily_facts_refresh_failed",
        }
    ]


def test_scheduler_startup_gap_repair_stops_before_market_env_when_required_data_is_not_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **_kwargs: {"status": "ready", "success": True},
    )
    market_env_called = False
    selection_called = False

    class _Host(m.DataUpdateSchedulerCoreMixin):
        @staticmethod
        def _repair_required_open_day_snapshots_for_plan_gap(
            *,
            as_of_date: str,
            trace_id: str,
        ) -> dict[str, object]:
            _ = (as_of_date, trace_id)
            return {
                "status": "partial",
                "missing_required_end_day_keys": ["ths_industry_moneyflow_snapshot"],
            }

        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
            nonlocal market_env_called
            _ = (task, trace_id)
            market_env_called = True
            return True

        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
            nonlocal selection_called
            _ = (task, trace_id)
            selection_called = True
            return True

    host = object.__new__(_Host)
    failed_days: list[dict[str, object]] = []

    repaired = host._repair_single_startup_plan_gap_day(
        gap={"as_of_date": "2026-08-05"},
        failed_days=failed_days,
    )

    assert repaired is None
    assert market_env_called is False
    assert selection_called is False
    assert failed_days == [
        {
            "as_of_date": "2026-08-05",
            "stage": "required_open_day_data_readiness",
            "error": (
                "status=partial; missing_required_end_day_keys="
                "['ths_industry_moneyflow_snapshot']"
            ),
        }
    ]


def test_create_scheduled_task_runs_periodic_trading_plan_gap_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    called: list[str] = []

    class _Host(m.DataUpdateSchedulerCoreMixin):
        def _run_trading_plan_gap_repair_cycle(self, *, trigger_source: str) -> dict[str, object]:
            called.append(str(trigger_source))
            return {"status": "ok"}

    host = object.__new__(_Host)

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_core_mixin.is_daily_scheduler_enabled",
        lambda: True,
    )

    host._create_scheduled_task("trading_plan_gap_repair")

    assert called == ["cron"]


def test_trading_plan_gap_repair_cycle_returns_error_when_repair_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    class _Host(m.DataUpdateSchedulerCoreMixin):
        def _reconcile_trad_data_snapshot_on_startup(self) -> dict[str, Any]:
            return {"status": "ready"}

        def _repair_recent_trading_plan_chain_gaps_on_startup(
            self,
            *,
            snapshot_reconcile: Mapping[str, object] | None = None,
        ) -> dict[str, object]:
            _ = snapshot_reconcile
            raise ImportError("broken context helper")

    logged: list[tuple[str, tuple[object, ...]]] = []

    class _Logger:
        def error(self, msg: str, *args: object) -> None:
            logged.append((msg, args))

        def info(self, msg: str, *args: object) -> None:
            logged.append((msg, args))

    monkeypatch.setattr(m, "logger", _Logger())

    host = object.__new__(_Host)
    result = host._run_trading_plan_gap_repair_cycle(trigger_source="cron")

    assert result["status"] == "error"
    assert result["reason"] == "repair_exception"
    assert result["repaired_days"] == []
    assert any("trading_plan_gap_repair 完成" in item[0] for item in logged)

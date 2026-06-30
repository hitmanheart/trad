"""
文件路径：tests/unit/zservices/jobs/test_scheduler_startup_plan_gap_reconcile.py
文件名：test_scheduler_startup_plan_gap_reconcile.py
文件职责：
- 保护 scheduler 启动补洞：关键交易日漏跑后，最近正式选股快照/交易计划链能被按正式 handler 自动补回；
- 防止后续把"启动补洞"改成空壳日志或第二套非正式补链逻辑。
"""

from __future__ import annotations

import json
import logging


def test_scheduler_startup_repairs_recent_plan_chain_gaps_and_refreshes_evidence(
    tmp_path,
    monkeypatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return type(
                "R",
                (),
                {
                    "trading_days": ["2026-04-03", "2026-04-07", "2026-04-08"],
                    "error_message": None,
                },
            )()

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _Calendar(),
    )

    calls: dict[str, list] = {"brief": [], "offline_eval": [], "promotion": [], "profit": []}

    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: calls["brief"].append(dict(kwargs)) or {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: calls["offline_eval"].append(dict(kwargs))
        or {"status": "ok", "window_end": kwargs.get("window_end")},
    )
    monkeypatch.setattr(
        "zservices.trading.promotion_evidence_service.generate_promotion_evidence_report",
        lambda **kwargs: calls["promotion"].append(dict(kwargs)) or {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **kwargs: calls["profit"].append(dict(kwargs))
        or {
            "status": "ok",
            "artifacts": {
                "scene_last_path": "runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json"
            },
        },
    )

    host = object.__new__(m.DataUpdateSchedulerCoreMixin)
    host.logger = logging.getLogger("test_scheduler_startup_gap_repair")

    existing_snapshot = tmp_path / "runtime_data" / "stock_selection_history" / "2026-04-03_stock_selection_by_trader.json"
    existing_snapshot.parent.mkdir(parents=True, exist_ok=True)
    existing_snapshot.write_text(json.dumps({"as_of_date": "2026-04-03"}, ensure_ascii=False), encoding="utf-8")
    existing_plan_dir = tmp_path / "reports" / "trader_plans" / "2026-04-03"
    existing_plan_dir.mkdir(parents=True, exist_ok=True)
    for name in [
        "trading_plan_default.json",
        "trading_plan_final.json",
        "trading_plan_baseline.json",
        "trading_plan_stable.json",
        "trading_plan_trend.json",
        "trading_plan_opportunistic.json",
        "trading_plan_explorer.json",
    ]:
        (existing_plan_dir / name).write_text(
            json.dumps({"trading_plan": {"status": "ok", "as_of_date": "2026-04-03"}}, ensure_ascii=False),
            encoding="utf-8",
        )

    def _fake_stock_selection(task, trace_id: str) -> bool:
        _ = trace_id
        as_of_date = str(task.metadata.get("as_of_date") or "")
        path = tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"as_of_date": as_of_date, "stock_selection_by_trader": {}}, ensure_ascii=False),
            encoding="utf-8",
        )
        task.metadata["stock_selection_snapshot_paths"] = {"runtime_history": str(path).replace("\\", "/")}
        return True

    def _fake_trader_plan_export(task, trace_id: str) -> bool:
        _ = trace_id
        as_of_date = str(task.metadata.get("as_of_date") or "")
        day_dir = tmp_path / "reports" / "trader_plans" / as_of_date
        day_dir.mkdir(parents=True, exist_ok=True)
        for name in [
            "trading_plan_default.json",
            "trading_plan_final.json",
            "trading_plan_baseline.json",
            "trading_plan_stable.json",
            "trading_plan_trend.json",
            "trading_plan_opportunistic.json",
            "trading_plan_explorer.json",
        ]:
            (day_dir / name).write_text(
                json.dumps({"trading_plan": {"status": "ok", "as_of_date": as_of_date}}, ensure_ascii=False),
                encoding="utf-8",
            )
        return True

    host._execute_stock_selection = _fake_stock_selection
    host._execute_trader_plan_export = _fake_trader_plan_export

    result = host._repair_recent_trading_plan_chain_gaps_on_startup(
        snapshot_reconcile={
            "snapshot": {"latest_common_trade_date": "2026-04-08"},
            "host": {"latest_common_trade_date": "2026-04-08"},
        }
    )

    assert result["status"] == "ok"
    assert result["repaired_days"] == ["2026-04-07", "2026-04-08"]
    assert calls["brief"][-1]["as_of_date"] == "2026-04-08"
    assert calls["offline_eval"][-1]["window_end"] == "2026-04-08"
    assert calls["profit"][-1]["scene_type"] == "official_offline_eval_latest"
    assert (tmp_path / "runtime_data" / "stock_selection_history" / "2026-04-07_stock_selection_by_trader.json").exists()
    assert (tmp_path / "reports" / "trader_plans" / "2026-04-08" / "trading_plan_default.json").exists()


def test_scheduler_startup_gap_repair_skips_days_before_account_epoch_reset(
    tmp_path,
    monkeypatch,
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
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return type(
                "R",
                (),
                {
                    "trading_days": ["2026-04-03", "2026-04-07", "2026-04-08"],
                    "error_message": None,
                },
            )()

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _Calendar(),
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "window_end": kwargs.get("window_end")},
    )
    monkeypatch.setattr(
        "zservices.trading.promotion_evidence_service.generate_promotion_evidence_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **kwargs: {"status": "ok"},
    )

    host = object.__new__(m.DataUpdateSchedulerCoreMixin)
    called_days: list[str] = []

    def _fake_stock_selection(task, trace_id: str) -> bool:
        _ = trace_id
        as_of_date = str(task.metadata.get("as_of_date") or "")
        called_days.append(as_of_date)
        path = tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"as_of_date": as_of_date, "stock_selection_by_trader": {}}, ensure_ascii=False),
            encoding="utf-8",
        )
        task.metadata["stock_selection_snapshot_paths"] = {"runtime_history": str(path).replace("\\", "/")}
        return True

    def _fake_trader_plan_export(task, trace_id: str) -> bool:
        _ = trace_id
        as_of_date = str(task.metadata.get("as_of_date") or "")
        day_dir = tmp_path / "reports" / "trader_plans" / as_of_date
        day_dir.mkdir(parents=True, exist_ok=True)
        for name in [
            "trading_plan_default.json",
            "trading_plan_stable.json",
            "trading_plan_trend.json",
            "trading_plan_opportunistic.json",
            "trading_plan_explorer.json",
        ]:
            (day_dir / name).write_text(
                json.dumps({"trading_plan": {"status": "ok", "as_of_date": as_of_date}}, ensure_ascii=False),
                encoding="utf-8",
            )
        return True

    host._execute_stock_selection = _fake_stock_selection
    host._execute_trader_plan_export = _fake_trader_plan_export

    result = host._repair_recent_trading_plan_chain_gaps_on_startup(
        snapshot_reconcile={
            "snapshot": {"latest_common_trade_date": "2026-04-08"},
            "host": {"latest_common_trade_date": "2026-04-08"},
        }
    )

    assert result["status"] == "ok"
    assert result["account_epoch_reset_day"] == "2026-04-08"
    assert [item["as_of_date"] for item in result["skipped_before_account_reset"]] == ["2026-04-03", "2026-04-07"]
    assert result["repaired_days"] == ["2026-04-08"]
    assert called_days == ["2026-04-08"]
    assert not (tmp_path / "reports" / "trader_plans" / "2026-04-07").exists()


def test_create_scheduled_task_runs_periodic_trading_plan_gap_repair(monkeypatch) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_core_mixin as m

    host = object.__new__(m.DataUpdateSchedulerCoreMixin)
    called: list[str] = []
    host._run_trading_plan_gap_repair_cycle = lambda *, trigger_source: called.append(str(trigger_source)) or {
        "status": "ok"
    }

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_core_mixin.is_daily_scheduler_enabled",
        lambda: True,
    )

    host._create_scheduled_task("trading_plan_gap_repair")

    assert called == ["cron"]

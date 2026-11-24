import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from share.types import DataType
from tools import run_ai_data_health_check as health
from zservices.data import data_download_web_service as web, gap_analysis_service
from zservices.data.core import unified_download_core as coremod
from zservices.jobs.data_update_scheduler import task_request_inbox as inbox
from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.task_defs import TaskPriority
from zservices.preflight import raw_snapshot_coverage_audit_service as coverage
from zservices.trading import paper_auto_evolution_service as paper, promotion_evidence_service as promotion
from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as plan

END = "20261118"
KEY = "stock_fundamental_snapshot"
LATEST = Path("runtime_data/required_open_day_snapshot_gap_repair_last.json")


@pytest.mark.parametrize(("first_fails", "retain_newer"), [(False, False), (True, False), (False, True)])
def test_health_to_scheduler_to_receipt(tmp_path, monkeypatch, first_fails, retain_newer):
    monkeypatch.chdir(tmp_path)
    history = tmp_path / "history"
    monkeypatch.setattr(inbox, "_resolve_task_history_dir", lambda: history)
    service = web.DataDownloadWebService.__new__(web.DataDownloadWebService)
    service.calendar = NS(is_trading_day=lambda day: day == "2026-11-18")
    calls = []
    divisions = []
    downloaded = set()

    def snapshot(data_type, *, trade_date, force, expected_symbols, check_cancelled):
        assert data_type == DataType.STOCK_FUNDAMENTAL
        assert trade_date == END and not force
        assert expected_symbols is None
        check_cancelled()
        calls.append(trade_date)
        if first_fails and len(calls) == 1:
            return NS(status=NS(value="failed"), metadata={}, error_message="temporary_empty")
        downloaded.add(trade_date)
        return NS(status=NS(value="completed"), metadata={}, error_message=None)

    def convert(data_type, *, trade_date, check_cancelled):
        assert data_type == DataType.STOCK_FUNDAMENTAL and trade_date in downloaded
        check_cancelled()
        divisions.append(trade_date)
        return {"status": "success"}

    def audit(*, end_day, **kwargs):
        assert end_day == END
        missing = end_day not in downloaded
        return {"status": "success", "summary": {"missing_required_total": int(missing), "missing_required_tail5_total": int(missing)},
                "datasets": [{"key": KEY, "required_each_open_day": True,
                              "missing_tail_sample": [end_day] if missing else []}]}

    monkeypatch.setattr(health, "_active_download_status", lambda _service: {"has_active_download": False})
    monkeypatch.setattr(health, "_deferred_margin_days", lambda **_: set())
    monkeypatch.setattr(health, "_shutdown_health_check_services", lambda: None)
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", lambda _container: None)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr(web, "get_web_service", lambda: service)
    monkeypatch.setattr(web, "is_offline_mode", lambda: False)
    monkeypatch.setattr(web, "write_alert_fact", lambda **_: None)
    monkeypatch.setattr(service, "_load_base_stock_pool_symbols", lambda: [])
    monkeypatch.setattr(coremod, "UnifiedDataDownloadCore", lambda **_: NS(
        download_date_snapshot=snapshot, convert_date_snapshot_to_symbol_store=convert))
    monkeypatch.setattr(gap_analysis_service, "get_gap_analysis_service", lambda: object())
    monkeypatch.setattr(coverage, "generate_raw_snapshot_coverage_audit_report", audit)
    monkeypatch.setattr(paper, "REQUIRED_OPEN_DAY_GAP_REPAIR_LAST", LATEST)

    def health_run():
        return health.run(mode="daily", end_day=END, max_repair_days=1, dry_run=False)

    first = health_run()
    assert first["status"] == "partial" and first["repair"]["status"] == "submitted"
    rid = first["repair"]["request_id"]
    assert not calls and not LATEST.exists()
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history)))
    try:
        accepted = inbox.process_task_request_inbox(scheduler=scheduler)
        assert accepted["accepted"] == 1, accepted
        receipt = inbox.try_read_task_request_receipt(request_id=rid)
        assert receipt["payload"]["date"] == "2026-11-18"
        ticket = inbox.get_task_request_execution_status(request_id=rid)
        assert ticket["receipt_status"] == "accepted" and not ticket["terminal"]
        waiting = health_run()
        assert waiting["status"] == "partial" and waiting["repair"]["status"] == "already_pending"
        assert not calls and not LATEST.exists()
        if retain_newer:
            # A newer daily task finished after this repair was queued.
            LATEST.parent.mkdir(parents=True, exist_ok=True)
            LATEST.write_text('{"end_day":"20261119","status":"success","missing_required_end_day_keys":[]}')
        scheduler._process_task_queues()
        scheduler._stock_price_worker.result(timeout=4)
        done = inbox.get_task_request_execution_status(request_id=rid)
        assert done["terminal"]
        if first_fails:
            assert done["tasks"][0]["status"] == "failed"
            earlier = json.loads(LATEST.read_text())
            assert earlier["status"] == "partial" and earlier["end_day"] == END
            retry = health_run()
            assert retry["status"] == "partial" and retry["repair"]["request_id"] == rid + "-retry2"
            assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
            rid = retry["repair"]["request_id"]
            scheduler._process_task_queues()
            scheduler._stock_price_worker.result(timeout=4)
            done = inbox.get_task_request_execution_status(request_id=rid)
        assert done["terminal"] and [x["status"] for x in done["tasks"]] == ["completed"]
        if retain_newer:
            latest = json.loads(LATEST.read_text())
            assert latest["end_day"] == "20261119"
            task = json.loads((history / f"{done['tasks'][0]['task_id']}.json").read_text())
            backfill = task["metadata"]["required_open_day_snapshot_gap_repair"]
            assert backfill["end_day"] == END
            assert backfill["ssot_write"]["status"] == "skipped_older_as_of"
            assert backfill["attempted_repairs"][0]["day"] == END
        else:
            assert json.loads(LATEST.read_text())["trace_id"] == rid
        assert health_run()["status"] == "success"
        assert divisions == [END] and calls == [END] * (2 if first_fails else 1)
        reader_day = "20261119" if retain_newer else END
        assert promotion._read_required_open_day_gap_repair_gate(
            path=LATEST, offline_eval_window_end=reader_day
        )["window_end_matches"]
        assert paper._read_required_open_day_gap_repair_gate(window_end=reader_day)["window_end_matches"]
        alignment = plan._summarize_required_open_day_repair_alignment(observation_preflight={
            "auto_repair_hints": {"required_open_day_repair": {
                "eligible": True, "target_trade_date": END, "dataset_keys": [KEY]
            }}
        })
        if retain_newer:
            assert alignment["status"] == "repair_not_for_target_day"
        else:
            assert alignment["status"] == "covered" and alignment["relevant_attempted_dataset_keys"] == [KEY]
    finally:
        scheduler.executor.shutdown(wait=True)


@pytest.mark.parametrize("extra", [{"max_repair_days": 6}, {"date": "2026-02-30"}, {"extra_metadata": {"force": True}}])
def test_invalid_scope_rejected(tmp_path, monkeypatch, extra):
    monkeypatch.chdir(tmp_path)
    request = inbox.submit_task_request(
        request_type="data_download",
        payload={"download_mode": "required_snapshot_repair", "date": "2026-11-18",
                 "max_repair_days": 1, "health_request_attempt": 1, **extra})
    scheduler = NS()
    result = inbox.process_task_request_inbox(scheduler=scheduler)
    assert result["rejected"] == 1, result
    assert inbox.try_read_task_request_receipt(request_id=request["request_id"])["status"] == "rejected"



def test_bounded_repair_queues_behind_an_active_optional_download(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(inbox, "_list_active_downloads_for_scheduler", lambda *_args, **_kwargs: [
        {"task_id": "optional", "status": "running",
         "metadata": {"download_mode": "quarterly_repair", "data_types": ["fina_indicator"]}}
    ])
    result = health._submit_required_snapshot_repair(end_day=END, max_repair_days=1)
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(tmp_path / "history")))
    try:
        assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
        receipt = inbox.try_read_task_request_receipt(request_id=result["request_id"])
        assert receipt["status"] == "accepted"
        pending = list(scheduler.task_queues[TaskPriority.NORMAL])
        assert len(pending) == 1 and pending[0].metadata["request_id"] == result["request_id"]
    finally:
        scheduler.executor.shutdown(wait=True)


@pytest.mark.parametrize("missing,requests", [("20261112",0), ("20261120",1), (None,0)])
def test_real_audit_bounds_request(tmp_path, monkeypatch, missing, requests):
    monkeypatch.chdir(tmp_path)
    days = ["20261112", "20261113", "20261116", "20261117", "20261118", "20261119", "20261120"]
    calendar = Path("trad_data/unified/trading_calendar.csv")
    calendar.parent.mkdir(parents=True)
    calendar.write_text("trade_date,is_open\n" + "".join(f"{d},1\n" for d in days))
    dataset = next(s for s in coverage.DATASETS_DEFAULT if s.key == "stock_daily_snapshot")
    root = Path(dataset.rel_dir)
    root.mkdir(parents=True)
    for d in days:
        if d != missing:
            (root / f"{d}_stock_daily.csv").write_text(f"ts_code,trade_date,open\n000001.SZ,{d},10\n")
    generate = coverage.generate_raw_snapshot_coverage_audit_report
    audits = []
    def audit_stock_only(**kwargs):
        result = generate(**kwargs, datasets=[dataset])
        audits.append(result)
        return result
    service = NS(get_active_data_download_runtime_status=lambda: {"has_active_download": False})
    monkeypatch.setattr(coverage, "generate_raw_snapshot_coverage_audit_report", audit_stock_only)
    monkeypatch.setattr(web, "get_web_service", lambda: service)
    monkeypatch.setattr(health, "_margin_coverage_issues", lambda *a, **k: [])
    monkeypatch.setattr(health, "_fina_indicator_repair_period", lambda *a: None)
    monkeypatch.setattr(health, "_shutdown_health_check_services", lambda: None)
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", lambda *a: None)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    result = health.run(mode="daily", end_day="20261121", max_repair_days=1, dry_run=False)
    assert result["status"] == ("partial" if missing else "success"), result
    summary = audits[0]["summary"]
    assert summary["latest_expected_open_day"] == "20261120"
    assert summary["missing_required_total"] == int(missing is not None)
    assert summary["missing_required_tail5_total"] == int(missing == "20261120")
    paths = inbox.TaskRequestPaths.default()
    files = list(paths.inbox_dir.glob("*.json"))
    assert len(files) == requests, result["repair"]
    if requests:
        payload = json.loads(files[0].read_bytes())["payload"]
        assert payload["date"] == "2026-11-20" and payload["max_repair_days"] == 1


def test_required_repair_accepted_before_scheduler_restart_can_retry(tmp_path, monkeypatch):
    from zservices.jobs.data_update_scheduler.__main__ import _recover_interrupted_task_histories

    monkeypatch.chdir(tmp_path)
    history = tmp_path / "history"
    monkeypatch.setattr(inbox, "_resolve_task_history_dir", lambda: history)
    config = DataUpdateSchedulerConfig(history_dir=str(history))

    def submit():
        return health._submit_required_snapshot_repair(end_day=END, max_repair_days=1)

    first = DataUpdateScheduler(config=config)
    try:
        inbox.submit_task_request(
            request_type="data_download",
            payload={"download_mode": "quarterly_repair", "period": "20260930", "data_types": ["fina_indicator"]},
            source="ai:data_health",
            request_id="quarterly-control",
        )
        assert inbox.process_task_request_inbox(scheduler=first)["accepted"] == 1
        rid = submit()["request_id"]
        assert inbox.process_task_request_inbox(scheduler=first)["accepted"] == 1
        state = inbox.get_task_request_execution_status(request_id=rid)
        assert state["tasks"][0]["status"] == "pending" and state["terminal"] is False
        receipt_path = inbox.TaskRequestPaths.default().receipts_dir / f"{rid}.json"
        accepted_receipt = receipt_path.read_bytes()
    finally:
        first.executor.shutdown(wait=True)

    assert _recover_interrupted_task_histories(
        history_dir=history, recovered_at_utc="2026-11-20T13:00:00Z",
    ) == 1
    state = inbox.get_task_request_execution_status(request_id=rid)
    assert state["terminal"] is True
    assert state["tasks"][0]["error_message"] == "scheduler_interrupted_before_required_snapshot_repair_dispatch"
    assert receipt_path.read_bytes() == accepted_receipt
    quarterly = inbox.get_task_request_execution_status(request_id="quarterly-control")
    assert quarterly["tasks"][0]["status"] == "pending" and quarterly["terminal"] is False

    restarted = DataUpdateScheduler(config=config)
    try:
        retry = submit()
        assert retry["request_id"] == f"{rid}-retry2"
        assert inbox.process_task_request_inbox(scheduler=restarted)["accepted"] == 1
        task = restarted.task_queues[TaskPriority.NORMAL][0]
        assert task.metadata["request_id"] == f"{rid}-retry2"
        assert task.metadata["date"] == "2026-11-18" and task.metadata["max_repair_days"] == 1
        assert submit()["status"] == "already_pending"
        assert inbox.process_task_request_inbox(scheduler=restarted)["accepted"] == 0
    finally:
        restarted.executor.shutdown(wait=True)

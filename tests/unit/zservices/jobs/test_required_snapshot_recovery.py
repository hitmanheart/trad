"""文件路径：tests/unit/zservices/jobs/test_required_snapshot_recovery.py
文件名：test_required_snapshot_recovery.py
文件职责：验证有界补缺的逐股派生跨日续跑、失败留痕及原读口。

Exercise health repair recovery through the scheduler and the stock reader."""

import json
from datetime import datetime
from functools import partial
from pathlib import Path
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from share.types import DataType
from tools import run_ai_data_health_check as health
from trad_data.sources.local.local_loader import LocalLoader
from zservices.data import data_download_web_service as web, gap_analysis_service
from zservices.data.core import unified_download_core as coremod
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.download_status_manager import DownloadStatusManager
from zservices.jobs.data_update_scheduler import task_request_inbox as inbox
from zservices.jobs.data_update_scheduler.__main__ import (
    _recover_interrupted_task_histories,
    _recover_missed_daily_workflow,
)
from zservices.jobs.data_update_scheduler.runner import _are_dependencies_met
from zservices.jobs.data_update_scheduler.scheduler import DataUpdateScheduler
from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.preflight import raw_snapshot_coverage_audit_service as audit

DAY = "2026-11-18"
COMPACT = DAY.replace("-", "")
NEXT = "20261119"
NEXT_ISO = "2026-11-19"
SYMS = ("000001.SZ", "000002.SZ")


class SimulatedRestart(BaseException):
    pass


@pytest.mark.parametrize(
    "failure", ["write", "restart", "plan", "exhausted", "rejected", "workflow", "checkpoint", "daily_restart"],
)
def test_health_retries_frozen_symbol_derivation_after_failure_or_restart(tmp_path, monkeypatch, failure):
    interrupted = failure in {"restart", "daily_restart"}
    monkeypatch.chdir(tmp_path)
    data = Path("trad_data/unified")
    data.mkdir(parents=True)
    (data / "trading_calendar.csv").write_text("trade_date,is_open\n2026-11-18,1\n2026-11-19,1\n")
    days = [DAY, NEXT_ISO]
    calendar = NS(
        is_trading_day=lambda day: day in days,
        get_trading_dates=lambda start, end: [day for day in days if start <= day <= end],
    )
    core = coremod.UnifiedDataDownloadCore.__new__(coremod.UnifiedDataDownloadCore)
    core.data_root = data / "raw"
    core.metadata_manager = MetadataManager(metadata_root=str(data / "metadata"))
    provider_calls = []

    def rows_for_day(trade_date):
        return pd.DataFrame({
            "ts_code": list(SYMS), "trade_date": [trade_date] * 2,
            "open": [10.0, 20.0], "high": [11.0, 22.0], "low": [9.0, 18.0],
            "close": [10.5, 21.0], "vol": [1000, 2000], "amount": [10000, 40000],
        })

    def download(*, data_type, trade_date):
        assert data_type == DataType.STOCK
        assert trade_date == COMPACT or (failure in {"workflow", "checkpoint"} and trade_date == NEXT)
        provider_calls.append(trade_date)
        return rows_for_day(trade_date)

    core.tushare_handler = NS(download=download)
    svc = web.DataDownloadWebService.__new__(web.DataDownloadWebService)
    svc.calendar = calendar
    monkeypatch.setattr(web, "get_web_service", lambda: svc)
    monkeypatch.setattr(web, "is_offline_mode", lambda: False)
    monkeypatch.setattr(svc, "_load_base_stock_pool_symbols", lambda: [])
    def init_core(instance, **_):
        instance.data_root = core.data_root
        instance.metadata_manager = core.metadata_manager
        instance.tushare_handler = core.tushare_handler

    monkeypatch.setattr(coremod.UnifiedDataDownloadCore, "__init__", init_core)
    monkeypatch.setattr(gap_analysis_service, "get_gap_analysis_service", lambda: object())
    generate = audit.generate_raw_snapshot_coverage_audit_report
    specs = [spec for spec in audit.DATASETS_DEFAULT if spec.key == "stock_daily_snapshot"]

    def real_stock_audit(**kwargs):
        return generate(**kwargs, datasets=specs)

    monkeypatch.setattr(audit, "generate_raw_snapshot_coverage_audit_report", real_stock_audit)
    monkeypatch.setattr(health, "_active_download_status", lambda _: {"has_active_download": False})
    monkeypatch.setattr(health, "_deferred_margin_days", lambda **_: set())
    monkeypatch.setattr(health, "_margin_coverage_issues", lambda *args, **kwargs: [])
    monkeypatch.setattr(health, "_fina_indicator_repair_period", lambda _: None)
    monkeypatch.setattr(health, "_shutdown_health_check_services", lambda: None)
    monkeypatch.setattr("bootstrap_app_services.register_di_lifecycle_services", lambda _: None)
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())

    to_csv = pd.DataFrame.to_csv

    def fail_second_symbol(frame, path_or_buf=None, *args, **kwargs):
        target_name = f"{SYMS[1]}_stock_daily.csv"
        output_name = Path(str(getattr(path_or_buf, "name", ""))).name
        if output_name == target_name or output_name.startswith(f".{target_name}."):
            if interrupted:
                raise SimulatedRestart("isolated scheduler process interruption")
            raise OSError("isolated symbol store failure")
        return to_csv(frame, path_or_buf, *args, **kwargs)

    history = tmp_path / "history"
    monkeypatch.setattr(inbox, "_resolve_task_history_dir", lambda: history)
    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history)))
    loader = LocalLoader(core.data_root)

    def run_health(cutoff=COMPACT, cap=1):
        return health.run(mode="daily", end_day=cutoff, max_repair_days=cap, dry_run=False)


    try:
        if failure == "daily_restart":
            from config import data_download_config
            from zservices.jobs.data_update_scheduler import scheduler_handlers_mixin as handlers

            monkeypatch.setattr(data_download_config, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK])
            svc.facade = NS(service=NS(core=core))
            svc.status_manager = DownloadStatusManager(db_path=str(tmp_path / "downloads.db"))
            monkeypatch.setattr(
                svc, "download_single_day", partial(svc.download_single_day, post_process_daily=False),
            )
            monkeypatch.setattr(handlers, "_get_data_download_web_service", lambda: svc)
            monkeypatch.setattr(DataUpdateScheduler, "_refresh_quarterly_snapshot_best_effort", lambda self, **_: None)
            monkeypatch.setattr(
                DataUpdateScheduler, "_refresh_stock_behavior_after_stock_price_update", lambda self, **_: None,
            )
            monkeypatch.setattr(
                DataUpdateScheduler, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update",
                lambda self, **_: None,
            )
            monkeypatch.setattr(
                DataUpdateScheduler, "_refresh_trad_data_asset_index_after_stock_price_update", lambda self, **_: None,
            )
            workflow = scheduler.create_daily_workflow(as_of_date=DAY, workflow_id=f"daily_workflow_{COMPACT}")
            with monkeypatch.context() as fail:
                fail.setattr(pd.DataFrame, "to_csv", fail_second_symbol)
                scheduler._process_task_queues()
                with pytest.raises(SimulatedRestart):
                    scheduler._stock_price_worker.result(timeout=6)
            scheduler.executor.shutdown(wait=True)
            assert provider_calls == [COMPACT]
            assert loader.load_stock_daily(SYMS[0], DAY, DAY)["open"].tolist() == [10.0]
            assert loader.load_stock_daily(SYMS[1], DAY, DAY).empty
            raw = core.data_root / core._get_snapshot_rel_path(data_type=DataType.STOCK, trade_date=COMPACT)
            before = raw.read_bytes(), raw.stat().st_mtime_ns

            assert _recover_interrupted_task_histories(
                history_dir=history, recovered_at_utc="2026-11-18T11:30:00Z",
            ) == 1
            scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history)))
            now = datetime(2026, 11, 18, 19, 30, tzinfo=ZoneInfo("Asia/Shanghai"))
            recovery = _recover_missed_daily_workflow(scheduler=scheduler, history_dir=history, now=now)
            assert recovery == f"{workflow}_startup_recovery"
            facts = scheduler.pending_workflow_tasks[f"{recovery}_market_env_daily_facts"]
            assert not _are_dependencies_met(scheduler, facts)
            scheduler._process_task_queues()
            scheduler._stock_price_worker.result(timeout=6)
            complete = json.loads((history / f"{recovery}_data_collection.json").read_bytes())
            assert complete["status"] == "completed", complete
            assert _are_dependencies_met(scheduler, facts)
            assert provider_calls == [COMPACT]
            assert (raw.read_bytes(), raw.stat().st_mtime_ns) == before
            assert loader.load_stock_daily(SYMS[1], DAY, DAY)["open"].tolist() == [20.0]
            return
        if failure == "checkpoint":
            calls = []
            convert = coremod.UnifiedDataDownloadCore.convert_date_snapshot_to_symbol_store

            def track_conversion(self, data_type, *, trade_date, check_cancelled=None):
                calls.append(trade_date)
                if trade_date == NEXT and calls.count(NEXT) == 1:
                    raise SimulatedRestart("stopped after downloading later day")
                return convert(self, data_type, trade_date=trade_date, check_cancelled=check_cancelled)

            monkeypatch.setattr(coremod.UnifiedDataDownloadCore, "convert_date_snapshot_to_symbol_store", track_conversion)

            first = run_health(NEXT, 2)
            assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
            scheduler._process_task_queues()
            with pytest.raises(SimulatedRestart):
                scheduler._stock_price_worker.result(timeout=6)
            assert calls == [COMPACT, NEXT]
            assert provider_calls == [COMPACT, NEXT]
            assert loader.load_stock_daily(SYMS[1], DAY, DAY)["open"].tolist() == [20.0]
            assert loader.load_stock_daily(SYMS[1], NEXT_ISO, NEXT_ISO).empty
            scheduler.executor.shutdown(wait=True)
            assert _recover_interrupted_task_histories(history_dir=history, recovered_at_utc="2026-11-20T13:00:00Z") == 1
            scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history)))
            retry = run_health(NEXT, 2)
            assert retry["repair"]["request_id"] == first["repair"]["request_id"] + "-retry2", retry
            assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
            scheduler._process_task_queues()
            scheduler._stock_price_worker.result(timeout=6)
            assert provider_calls == [COMPACT, NEXT], provider_calls
            assert loader.load_stock_daily(SYMS[1], NEXT_ISO, NEXT_ISO)["open"].tolist() == [20.0]
            assert calls == [COMPACT, NEXT, NEXT], "retry reprocessed a completed older date"
            return
        if failure == "workflow":
            from zservices.jobs.data_update_scheduler import scheduler_handlers_mixin as handlers

            def download_single_day(*, date, force, check_cancelled, **_):
                assert date == NEXT_ISO and force is False
                check_cancelled()
                core.download_date_snapshot(DataType.STOCK, trade_date=NEXT, force=False)
                core.convert_date_snapshot_to_symbol_store(DataType.STOCK, trade_date=NEXT)
                return {"failed": []}

            def no_history(*_args, **_kwargs):
                pytest.fail("daily workflow reached the historical download branch")

            monkeypatch.setattr(svc, "download_single_day", download_single_day)
            monkeypatch.setattr(handlers, "_get_data_download_web_service", lambda: svc)
            monkeypatch.setattr(scheduler, "_resolve_previous_trading_days", no_history)
            monkeypatch.setattr(scheduler, "_refresh_quarterly_snapshot_best_effort", lambda **_: None)
            monkeypatch.setattr(scheduler, "_refresh_stock_behavior_after_stock_price_update", lambda **_: None)
            monkeypatch.setattr(scheduler, "_schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update",
                                lambda **_: None)
            monkeypatch.setattr(scheduler, "_refresh_trad_data_asset_index_after_stock_price_update", lambda **_: None)
            workflow = scheduler.create_daily_workflow(as_of_date=NEXT_ISO, workflow_id="daily_workflow_20261119")
            collection_id = f"{workflow}_data_collection"
            facts_id = f"{workflow}_market_env_daily_facts"
            facts = scheduler.pending_workflow_tasks[facts_id]
            assert not _are_dependencies_met(scheduler, facts)
            scheduler._process_task_queues()
            scheduler._stock_price_worker.result(timeout=6)
            assert _are_dependencies_met(scheduler, facts)
            assert any(task.task_id == facts_id for queue in scheduler.task_queues.values() for task in queue)
            collection = json.loads((history / f"{collection_id}.json").read_text(encoding="utf-8"))
            assert collection["status"] == "completed", collection
            scope = collection["metadata"]["required_open_day_snapshot_gap_repair"]
            assert scope["planned_repairs"] == [] and scope["missing_required_total_after"] == 1, scope
            assert provider_calls == [NEXT]
            assert loader.load_stock_daily(SYMS[1], NEXT_ISO, NEXT_ISO)["open"].tolist() == [20.0]
            assert loader.load_stock_daily(SYMS[1], DAY, DAY).empty
            latest = Path("runtime_data/required_open_day_snapshot_gap_repair_last.json")
            original_receipt = latest.read_bytes()
            # A fresh scheduler shares the persisted history but has no daily
            # workflow downstream queued. Run the historical continuation.
            scheduler.executor.shutdown(wait=True)
            scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history)))
            queued = run_health(NEXT, 1)
            assert queued["status"] == "partial" and queued["repair"]["status"] == "submitted", queued
            assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
            scheduler._process_task_queues()
            scheduler._stock_price_worker.result(timeout=6)
            status = inbox.get_task_request_execution_status(request_id=queued["repair"]["request_id"])
            assert status["tasks"][0]["status"] == "completed", status
            assert provider_calls == [NEXT, COMPACT]
            assert loader.load_stock_daily(SYMS[1], DAY, DAY)["open"].tolist() == [20.0]
            assert loader.load_stock_daily(SYMS[1], NEXT_ISO, NEXT_ISO)["open"].tolist() == [20.0]
            assert run_health(NEXT, 1)["status"] == "success"
            # Same-window publication follows full repair, so it retains the
            # current date and reflects the repaired historical gap.
            assert json.loads(original_receipt)["end_day"] == NEXT
            repaired_receipt = json.loads(latest.read_bytes())
            assert repaired_receipt["end_day"] == NEXT and repaired_receipt["missing_required_total_after"] == 0
            return
        first = run_health()
        assert first["status"] == "partial" and first["repair"]["status"] == "submitted", first
        rid = first["repair"]["request_id"]
        assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
        with monkeypatch.context() as fail:
            fail.setattr(pd.DataFrame, "to_csv", fail_second_symbol)
            if failure == "plan":
                persist = scheduler.persist_task_history

                def fail_plan_save(task, *, strict=False):
                    if strict:
                        raise OSError("task history unavailable")
                    return persist(task)

                fail.setattr(scheduler, "persist_task_history", fail_plan_save)
            scheduler._process_task_queues()
            if interrupted:
                with pytest.raises(SimulatedRestart):
                    scheduler._stock_price_worker.result(timeout=6)
            else:
                scheduler._stock_price_worker.result(timeout=6)
        if interrupted:
            scheduler.executor.shutdown(wait=True)
            recovered = _recover_interrupted_task_histories(
                history_dir=history, recovered_at_utc="2026-11-20T11:30:00Z"
            )
            assert recovered == 1
            scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig(history_dir=str(history)))
        terminal = inbox.get_task_request_execution_status(request_id=rid)
        assert terminal["tasks"][0]["status"] == "failed", terminal
        if failure == "plan":
            assert provider_calls == []
            assert loader.load_stock_daily(SYMS[0], DAY, DAY).empty
            return
        assert loader.load_stock_daily(SYMS[0], DAY, DAY)["open"].tolist() == [10.0]
        assert loader.load_stock_daily(SYMS[1], DAY, DAY).empty
        if not interrupted:
            receipt_path = Path("runtime_data/required_open_day_snapshot_gap_repair_last.json")
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            assert receipt["end_day"] == COMPACT and receipt["status"] == "partial", receipt
        coverage = real_stock_audit(end_day=COMPACT, write=False)
        assert coverage["summary"]["missing_required_total"] == 0
        raw = core.data_root / core._get_snapshot_rel_path(data_type=DataType.STOCK, trade_date=COMPACT)
        original = raw.read_bytes()
        first_hash = raw.stat().st_mtime_ns
        # On restart the next health invocation sees a new cutoff and cap.
        # It still continues the earlier request with its original identity.
        if interrupted:
            def seed_next_day(*, data_type, trade_date):
                assert data_type == DataType.STOCK and trade_date == NEXT
                return rows_for_day(trade_date)

            with monkeypatch.context() as seed:
                seed.setattr(core.tushare_handler, "download", seed_next_day)
                core.download_date_snapshot(DataType.STOCK, trade_date=NEXT, force=False)
            assert real_stock_audit(end_day=NEXT, write=False)["summary"]["missing_required_total"] == 0

        cutoff, cap = (NEXT, 5) if interrupted else (COMPACT, 1)
        rerun = run_health(cutoff, cap)
        assert rerun["status"] == "partial" and rerun["repair"]["status"] == "submitted", rerun
        retry_id = rerun["repair"]["request_id"]
        assert retry_id == rid + "-retry2"
        if failure == "rejected":
            with monkeypatch.context() as reject:
                reject.setattr(inbox, "_resolve_task_history_dir", lambda: history / "unavailable")
                assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 0
            result = run_health(cutoff, cap)
            assert result["status"] == "partial" and result["repair"]["status"] == "blocked", result
            assert loader.load_stock_daily(SYMS[1], DAY, DAY).empty
            return
        assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
        still_working = run_health(cutoff, cap)
        assert still_working["status"] == "partial" and still_working["repair"]["status"] == "already_pending"
        if failure == "exhausted":
            with monkeypatch.context() as fail:
                fail.setattr(pd.DataFrame, "to_csv", fail_second_symbol)
                for attempt in (2, 3):
                    if attempt == 3:
                        retry = run_health(cutoff, cap)
                        assert retry["repair"]["request_id"] == rid + "-retry3"
                        assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 1
                    scheduler._process_task_queues()
                    scheduler._stock_price_worker.result(timeout=6)
            exhausted = run_health(cutoff, cap)
            assert exhausted["status"] == "partial" and exhausted["repair"]["status"] == "retry_limit_reached"
            assert loader.load_stock_daily(SYMS[1], DAY, DAY).empty and provider_calls == [COMPACT]
            return
        scheduler._process_task_queues()
        scheduler._stock_price_worker.result(timeout=6)
        status = inbox.get_task_request_execution_status(request_id=retry_id)
        assert status["tasks"][0]["status"] == "completed", status
        assert raw.read_bytes() == original and raw.stat().st_mtime_ns == first_hash
        assert loader.load_stock_daily(SYMS[0], DAY, DAY)["open"].tolist() == [10.0]
        assert loader.load_stock_daily(SYMS[1], DAY, DAY)["open"].tolist() == [20.0]
        again = run_health(cutoff, cap)
        assert again["status"] == "success" and again["repair"]["status"] == "not_needed", again
        assert inbox.process_task_request_inbox(scheduler=scheduler)["accepted"] == 0
        assert provider_calls == [COMPACT]
    finally:
        scheduler.executor.shutdown(wait=True)

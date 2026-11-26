"""
文件路径：tests/unit/zservices/jobs/test_daily_workflow_stock_price_gap_repair_hook.py
文件名：test_daily_workflow_stock_price_gap_repair_hook.py
文件职责：验证 daily_workflow 的 STOCK_PRICE(data_collection) handler 会触发近期 stock_daily 快照缺口检测/补齐，并把事实诊断写入 task.metadata。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from share.tasks.task_scheduler import TaskContext


@pytest.mark.parametrize("phase", ["stock", "required"])
def test_daily_snapshot_repair_stops_on_task_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str,
) -> None:
    from zservices.data.data_download_web_service import DataDownloadWebService
    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)
    monkeypatch.setattr("zservices.data.gap_analysis_service.get_gap_analysis_service", object)
    task = DataUpdateTask(task_id="repair-timeout", task_type=DataUpdateTaskType.STOCK_PRICE)
    calls: list[str] = []
    audit_calls: list[str] = []

    def audit_stub(*, end_day: str, **_: object) -> dict[str, object]:
        audit_calls.append(end_day)
        return {
            "status": "success",
            "summary": {"missing_required_total": 2},
            "datasets": [
                {"key": key, "required_each_open_day": True, "missing_tail_sample": [end_day]}
                for key in ("stock_fundamental_snapshot", "share_capital_snapshot")
            ],
        }

    class Core:
        data_root = tmp_path / "raw"

        def download_date_snapshot(self, data_type, *, trade_date: str, **_: object):
            calls.append(f"{data_type.value}:{trade_date}")
            task.metadata["scheduler_timeout"] = {"timed_out": True}
            return _DummyDownloadResult(status=_DummyStatus("failed"))

    core = Core()
    monkeypatch.setattr("zservices.data.core.unified_download_core.UnifiedDataDownloadCore", lambda **_: core)
    monkeypatch.setattr(DataDownloadWebService, "_load_base_stock_pool_symbols", lambda self: [])
    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        audit_stub,
    )
    service = DataDownloadWebService.__new__(DataDownloadWebService)
    service.calendar = _DummyCalendar(["2026-02-11", "2026-02-12"])
    service.facade = SimpleNamespace(service=SimpleNamespace(core=core))
    if phase == "required":
        stock_root = core.data_root / "stock" / "stock_daily" / "daily"
        stock_root.mkdir(parents=True)
        for day in ("20260211", "20260212"):
            (stock_root / f"{day}_stock_daily.csv").touch()
    receipt_path = tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json"
    receipt_path.parent.mkdir()
    receipt_path.write_text("previous verified receipt", encoding="utf-8")

    with pytest.raises(TimeoutError, match="scheduler_task_timeout:repair-timeout"):
        DataUpdateSchedulerHandlersMixin()._run_daily_snapshot_repairs(
            task=task, svc=service, today="2026-02-12", trace_id=None,
            targeted_daily_retry=False, selected_daily_type_values=set(),
        )

    assert calls == (["stock:20260211"] if phase == "stock" else ["stock_fundamental:20260212"])
    assert audit_calls == ([] if phase == "stock" else ["20260212"])
    assert receipt_path.read_text(encoding="utf-8") == "previous verified receipt"


@pytest.fixture(autouse=True)
def _stub_post_stock_price_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.data.stock_behavior_runtime.ensure_stock_behavior_ready",
        lambda **kwargs: {"status": "ready", "success": True},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin.DataUpdateSchedulerHandlersMixin._refresh_trad_data_asset_index_after_stock_price_update",
        lambda self, task, today: task.metadata.update(
            {"trad_data_asset_index_refresh": {"status": "ok", "upserted_count": 0}}
        ),
    )


@dataclass
class _DummyStatus:
    value: str


@dataclass
class _DummyDownloadResult:
    status: _DummyStatus
    error_message: str | None = None
    metadata: dict | None = None


class _DummyCalendar:
    def __init__(self, days: list[str]):
        self._days = list(days)

    def is_trading_day(self, day: str) -> bool:
        return day in set(self._days)

    def get_trading_dates(self, start: str, end: str):  # noqa: ARG002 - stub
        return list(self._days)


class _DummyCore:
    def download_period_snapshot(self, *, data_type, period: str, force: bool):  # noqa: ARG002 - stub
        return _DummyDownloadResult(status=_DummyStatus("success"))


class _DummyService:
    def __init__(self):
        self.core = _DummyCore()


class _DummyFacade:
    def __init__(self):
        self.service = _DummyService()


class _DummyWebSvc:
    def __init__(self):
        self.calendar = _DummyCalendar(["2026-02-11", "2026-02-12", "2026-02-13"])
        self.facade = _DummyFacade()
        self.calls: list[tuple[str, dict]] = []

    def download_single_day(self, *, date: str, data_types, force: bool, post_process_symbol: bool, check_cancelled: object = None):  # noqa: ARG002 - stub
        self.calls.append(("download_single_day", {"date": date, "force": bool(force)}))
        return {
            "date": date,
            "status": "completed",
            "results": [{"data_type": "stock", "status": "success"}],
        }

    def repair_recent_stock_daily_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_trading_days: int,
        max_repair_days: int,
        force: bool,
        trace_id: str | None,
        write_alerts: bool,
        check_cancelled: Callable[[], None] | None = None,
    ):
        if check_cancelled is not None:
            check_cancelled()
        self.calls.append(
            (
                "repair_recent_stock_daily_snapshot_gaps",
                {
                    "end_date": end_date,
                    "lookback_trading_days": int(lookback_trading_days),
                    "max_repair_days": int(max_repair_days),
                    "force": bool(force),
                    "trace_id": trace_id,
                    "write_alerts": bool(write_alerts),
                },
            )
        )
        # Facts-only diag (shape compatible with the real implementation).
        return {
            "status": "success",
            "end_date": end_date,
            "lookback_trading_days": int(lookback_trading_days),
            "max_repair_days": int(max_repair_days),
            "missing_before": [],
            "repaired_days": [],
            "still_missing_after": [],
            "facts_only": True,
        }

    def repair_recent_required_open_day_snapshot_gaps(
        self,
        *,
        end_date: str,
        lookback_years: float,
        max_repair_days: int,
        force: bool,
        trace_id: str | None,
        write_alerts: bool,
        check_cancelled: Callable[[], None] | None = None,
        end_day_only: bool = False,
    ):
        if check_cancelled is not None:
            check_cancelled()
        self.calls.append(
            (
                "repair_recent_required_open_day_snapshot_gaps",
                {
                    "end_date": end_date,
                    "lookback_years": float(lookback_years),
                    "max_repair_days": int(max_repair_days),
                    "force": bool(force),
                    "trace_id": trace_id,
                    "write_alerts": bool(write_alerts),
                },
            )
        )
        return {
            "status": "success",
            "end_date": end_date,
            "end_day": str(end_date).replace("-", "")[:8],
            "lookback_years": float(lookback_years),
            "max_repair_days": int(max_repair_days),
            "missing_required_end_day_keys": [],
            "facts_only": True,
        }


class _DummyStatusMgr:
    def get_today_status(self, day: str):  # noqa: ARG002 - stub
        return {"failed_types": 0}


@pytest.mark.parametrize("repair_status", ["success", "partial", "failed", "exception"])
def test_stock_price_handler_records_gap_repair_diagnostics(
    monkeypatch: pytest.MonkeyPatch, repair_status: str
) -> None:
    service = _DummyWebSvc()
    original_repair = service.repair_recent_required_open_day_snapshot_gaps

    def repair_required_snapshots(
        *,
        end_date: str,
        lookback_years: float,
        max_repair_days: int,
        force: bool,
        trace_id: str | None,
        write_alerts: bool,
        check_cancelled: Callable[[], None] | None = None,
        end_day_only: bool = False,
    ) -> dict[str, object]:
        assert end_day_only is True
        if repair_status == "exception":
            raise OSError("coverage audit unavailable")
        result: dict[str, object] = original_repair(
            end_date=end_date,
            lookback_years=lookback_years,
            max_repair_days=max_repair_days,
            force=force,
            trace_id=trace_id,
            write_alerts=write_alerts,
            check_cancelled=check_cancelled,
        )
        result["status"] = repair_status
        if repair_status == "partial":
            result["missing_required_end_day_keys"] = ["stock_daily_snapshot"]
        elif repair_status == "failed":
            result["error"] = "audit_after_unavailable:calendar SSOT unavailable"
        return result

    monkeypatch.setattr(service, "repair_recent_required_open_day_snapshot_gaps", repair_required_snapshots)
    # Patch the explicit scheduler provider rather than a concrete constructor.
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        lambda: service,
    )
    monkeypatch.setattr(
        "zservices.data.download_status_manager.DownloadStatusManager",
        _DummyStatusMgr,
        raising=False,
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    task = DataUpdateTask(
        task_id="t",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        metadata={"download_mode": "daily", "date": "2026-02-13", "workflow_id": "daily_workflow_20260213"},
    )
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": "t_gap_repair_hook"})
    handler = DataUpdateSchedulerHandlersMixin()
    if repair_status == "success":
        handler._handle_stock_price_update(task, context)
    else:
        with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
            handler._handle_stock_price_update(task, context)

    stock_daily_snapshot_gap_repair = task.metadata.get("stock_daily_snapshot_gap_repair")
    assert service.calls[0] == ("download_single_day", {"date": "2026-02-13", "force": False})
    assert service.calls[1][1]["lookback_trading_days"] == 1
    assert isinstance(stock_daily_snapshot_gap_repair, dict)
    assert stock_daily_snapshot_gap_repair.get("status") in {"success", "partial", "detected", "skipped"}
    required_open_day_snapshot_gap_repair = task.metadata.get("required_open_day_snapshot_gap_repair")
    assert isinstance(required_open_day_snapshot_gap_repair, dict)
    expected_status = "failed" if repair_status == "exception" else repair_status
    assert required_open_day_snapshot_gap_repair.get("status") == expected_status
    data_collection = task.metadata.get("data_collection")
    assert isinstance(data_collection, dict)
    assert data_collection.get("success") is (repair_status == "success")
    assert ("stock_behavior_refresh" in task.metadata) is (repair_status == "success")
    if repair_status == "partial":
        assert required_open_day_snapshot_gap_repair.get("missing_required_end_day_keys") == ["stock_daily_snapshot"]
    if repair_status == "failed":
        assert required_open_day_snapshot_gap_repair.get("error") == "audit_after_unavailable:calendar SSOT unavailable"


@pytest.mark.parametrize(
    ("scenario", "remaining"),
    [
        ("ready", []),
        ("partial", ["cyq_perf"]),
        ("projection_failed", ["cyq_perf"]),
        ("wrong_day", ["cyq_perf"]),
        ("audit_failed", ["ths_daily", "cyq_perf"]),
        ("permission_error", ["cyq_perf"]),
    ],
)
def test_workflow_reconciles_only_verified_same_attempt_repairs(
    monkeypatch: pytest.MonkeyPatch, scenario: str, remaining: list[str],
) -> None:
    from zservices.jobs.data_update_scheduler import scheduler_handlers_mixin as handlers
    from zservices.jobs.data_update_scheduler.runner import _prepare_reliable_daily_retry_scope
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    day = "2026-02-13"
    compact_day = day.replace("-", "")
    types = ["ths_daily", "cyq_perf"]
    rows = [
        {"data_type": kind, "status": "failed", "error": "empty provider result"}
        for kind in types
    ]
    if scenario == "permission_error":
        rows[1]["error"] = "provider permission denied"
    service = _DummyWebSvc()
    monkeypatch.setattr(service, "download_single_day", lambda **_: {"results": rows})
    monkeypatch.setattr(handlers, "_get_data_download_web_service", lambda: service)
    audit_ok = scenario != "audit_failed"
    cyq_missing = scenario == "partial"
    monkeypatch.setattr(
        service, "repair_recent_required_open_day_snapshot_gaps",
        lambda **_: {
            "status": "failed" if not audit_ok else ("partial" if cyq_missing else "success"),
            "end_day": compact_day,
            "audit_after": {"status": "success" if audit_ok else "failed"},
            "missing_required_end_day_keys": ["cyq_perf_snapshot"] if cyq_missing else [],
            "attempted_repairs": [
                {
                    "dataset_key": "ths_daily_snapshot", "data_type": "ths_daily",
                    "day": compact_day, "status": "completed",
                    "symbol_store_update": {"status": "skipped", "reason": "not_dual_storage"},
                },
                {
                    "dataset_key": "cyq_perf_snapshot", "data_type": "cyq_perf",
                    "day": "20260212" if scenario == "wrong_day" else compact_day,
                    "status": "failed" if cyq_missing else "completed",
                    "symbol_store_update": {
                        "status": "failed" if scenario == "projection_failed" else "success",
                        "trade_date": compact_day, "updated_symbols": 1,
                    },
                },
            ],
        },
    )
    task = DataUpdateTask(
        task_id="daily_workflow_20260213_data_collection", task_type=DataUpdateTaskType.STOCK_PRICE,
        metadata={"download_mode": "daily", "date": day, "workflow_id": "daily_workflow_20260213",
                  "data_types": types},
    )
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": task.task_id})
    handler = handlers.DataUpdateSchedulerHandlersMixin()
    if remaining:
        with pytest.raises(RuntimeError, match="daily_data_collection_incomplete"):
            handler._handle_stock_price_update(task, context)
        assert _prepare_reliable_daily_retry_scope(task) == remaining
    else:
        handler._handle_stock_price_update(task, context)
    collection = task.metadata["data_collection"]
    assert isinstance(collection, dict)
    assert collection["blocking_failed_types"] == remaining
    assert collection["success"] is (not remaining)
    assert ("stock_price_post_success" in context.metadata) is (not remaining)
    assert all(row["status"] == "failed" for row in rows)


def test_stock_price_handler_detect_only_when_disabled(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_handlers_mixin._get_data_download_web_service",
        lambda: _DummyWebSvc(),
    )
    monkeypatch.setattr(
        "zservices.data.download_status_manager.DownloadStatusManager",
        _DummyStatusMgr,
        raising=False,
    )
    monkeypatch.setattr(
        "zservices.data.trad_data_snapshot_runtime.ensure_snapshot_ready",
        lambda **kwargs: {"status": "ready"},
    )

    from zservices.jobs.data_update_scheduler.scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    task = DataUpdateTask(
        task_id="t2",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        metadata={
            "download_mode": "daily",
            "date": "2026-02-13",
            "auto_repair_stock_daily_enabled": False,
            "auto_repair_required_open_day_enabled": False,
        },
    )
    context = TaskContext(task_id=task.task_id, metadata={"trace_id": "t_gap_repair_hook"})
    DataUpdateSchedulerHandlersMixin()._handle_stock_price_update(task, context)

    d = task.metadata.get("stock_daily_snapshot_gap_repair")
    assert isinstance(d, dict)
    max_repair_days = d.get("max_repair_days")
    assert isinstance(max_repair_days, int)
    assert max_repair_days == 0
    d2 = task.metadata.get("required_open_day_snapshot_gap_repair")
    assert isinstance(d2, dict)
    required_open_day_max_repair_days = d2.get("max_repair_days")
    assert isinstance(required_open_day_max_repair_days, int)
    assert required_open_day_max_repair_days == 0

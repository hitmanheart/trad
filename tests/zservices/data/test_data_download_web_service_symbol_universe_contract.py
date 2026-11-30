from __future__ import annotations

import ast
import pathlib
import types
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast
from unittest.mock import Mock

import pandas as pd
import pytest

import trad_data.stock_pool_factory as stock_pool_factory_mod
from trad_data.stock_pool_manager import StockPoolManager
import zservices.preflight.raw_snapshot_coverage_audit_service as raw_cov_service
from config.data_download_config import INDEX_MINUTE_30M_SYMBOLS
from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.data_download_web_service import DataDownloadWebService
from zservices.data.data_download_web_service_helpers import load_technical_refresh_symbols
from zservices.data.download_status_manager import DownloadStatusManager


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(row) for row in value]


def test_data_download_web_service_helpers_import_surface_stays_allowlisted() -> None:
    root = Path(__file__).resolve().parents[3]
    allowed_paths = {
        Path("zservices/data/data_download_web_service.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if "data_download_web_service_helpers" not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "zservices.data.data_download_web_service_helpers":
                            violations.append(
                                f"{relative_path.as_posix()}: import "
                                "zservices.data.data_download_web_service_helpers"
                            )
                elif isinstance(node, ast.ImportFrom):
                    if node.module == "zservices.data.data_download_web_service_helpers":
                        violations.append(
                            f"{relative_path.as_posix()}: from "
                            "zservices.data.data_download_web_service_helpers import ..."
                        )
                    if node.module == "zservices.data":
                        for alias in node.names:
                            if alias.name == "data_download_web_service_helpers":
                                violations.append(
                                    f"{relative_path.as_posix()}: from zservices.data import "
                                    "data_download_web_service_helpers"
                                )

    assert not violations, (
        "data_download_web_service_helpers 只允许作为 DataDownloadWebService 内部 web adapter helper；"
        "新消费者应通过 DataDownloadWebService、DataDownloadFacade 或正式 download service 入口接入。\n"
        + "\n".join(violations)
    )


def _empty_glob(self: pathlib.Path, _pattern: str):
    return []


def test_resolve_symbols_failfast_when_universe_unavailable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(pathlib.Path, "glob", _empty_glob, raising=True)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    snapshot_first = {DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL}

    # A symbol_based type that is not snapshot-first and not global/date based.
    out = svc.resolve_symbols_for_data_type(
        DataType.STOCK_TECHNICAL,
        snapshot_first_types=snapshot_first,
    )
    assert out is None


def test_resolve_symbols_still_failfast_even_if_placeholder_env_is_set(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS", "1")
    monkeypatch.setattr(pathlib.Path, "glob", _empty_glob, raising=True)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    snapshot_first = {DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL}

    out = svc.resolve_symbols_for_data_type(
        DataType.STOCK_TECHNICAL,
        snapshot_first_types=snapshot_first,
    )
    assert out is None


def test_technical_refresh_scope_reuses_candidate_signal_and_watchlist_ssot(tmp_path: Path) -> None:
    (tmp_path / "runtime_data").mkdir()
    (tmp_path / "runtime_data" / "candidate_symbols_by_trader.json").write_text(
        '{"candidate_symbols_by_trader":{"stable":["000001.SZ","bad"]}}', encoding="utf-8"
    )
    (tmp_path / "ai_trading" / "runtime" / "watchlist").mkdir(parents=True)
    (tmp_path / "ai_trading" / "runtime" / "watchlist" / "watchlist.json").write_text(
        '{"entries":[{"symbol":"600000.SH"}]}', encoding="utf-8"
    )
    assert load_technical_refresh_symbols(project_root=tmp_path) == ["000001.SZ", "600000.SH"]


def test_resolve_symbols_for_cyq_perf_uses_base_stock_pool(monkeypatch) -> None:
    monkeypatch.setattr(
        DataDownloadWebService,
        "_load_base_stock_pool_symbols",
        staticmethod(lambda: ["000001.SZ", "000002.SZ"]),
    )

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = None
    snapshot_first = {DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL}

    out = svc.resolve_symbols_for_data_type(
        DataType.CYQ_PERF,
        snapshot_first_types=snapshot_first,
    )
    assert out == ["000001.SZ", "000002.SZ"]


def test_resolve_symbols_for_index_minute_30m_uses_fixed_index_universe(tmp_path: Path, monkeypatch) -> None:
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    snapshot_first = {DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL}

    out = svc.resolve_symbols_for_data_type(
        DataType.INDEX_MINUTE_30M,
        snapshot_first_types=snapshot_first,
    )
    assert out == INDEX_MINUTE_30M_SYMBOLS


def test_plan_cyq_history_bootstrap_symbols_skips_existing_local_files_even_when_metadata_file_path_missing(
    tmp_path: Path,
) -> None:
    raw_root = tmp_path / "trad_data" / "unified" / "raw"
    symbol_dir = raw_root / "stock" / "cyq_perf" / "symbol"
    symbol_dir.mkdir(parents=True, exist_ok=True)
    (symbol_dir / "000001.SZ_cyq_perf.csv").write_text(
        "ts_code,trade_date\n000001.SZ,20260615\n",
        encoding="utf-8",
    )

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.facade = types.SimpleNamespace(service=types.SimpleNamespace(core=types.SimpleNamespace(data_root=raw_root)))
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    svc.metadata_manager.update_metadata(
        data_type=DataType.CYQ_PERF,
        key="000001.SZ",
        file_path=None,
        start_date="20260615",
        end_date="20260615",
        record_count=0,
        file_size_kb=0,
        downloaded=False,
        note="no_data_or_not_downloaded",
    )
    svc.metadata_manager.save(DataType.CYQ_PERF)

    planned = DataDownloadWebService._plan_cyq_history_bootstrap_symbols(
        svc,
        ["000001.SZ", "000002.SZ"],
    )

    assert planned == ["000002.SZ"]


class _DummyCalendar:
    def is_trading_day(self, day: str) -> bool:  # noqa: ARG002 - stub
        return True

    def get_trading_dates(self, start_date: str, end_date: str) -> list[str]:  # noqa: ARG002 - stub
        end = datetime.strptime(end_date, "%Y-%m-%d")
        return [(end - timedelta(days=1)).strftime("%Y-%m-%d"), end_date]


class _DummyStatusManager:
    def start_daily_update(self, *, date: str, trigger_type: str, data_types):  # noqa: ARG002 - stub
        return "task-1"

    def record_download_attempt(self, **kwargs):  # noqa: D401, ANN003 - stub
        return None

    def update_daily_progress(self, *args, **kwargs):  # noqa: ANN002, ANN003 - stub
        return None

    def complete_daily_update(self, *args, **kwargs):  # noqa: ANN002, ANN003 - stub
        return None


class _RecordingStatusManager:
    def __init__(self) -> None:
        self.attempts: list[dict[str, object]] = []
        self.progress: list[dict[str, object]] = []
        self.completed: list[dict[str, object]] = []

    def start_daily_update(self, *, date: str, trigger_type: str, data_types):  # noqa: ARG002 - stub
        return "task-1"

    def record_download_attempt(self, **kwargs):  # noqa: ANN003 - stub
        self.attempts.append(dict(kwargs))

    def update_daily_progress(self, update_id, data_type: DataType, status: str, **kwargs):  # noqa: ANN001, ANN003
        self.progress.append({"update_id": update_id, "data_type": data_type.value, "status": status, **kwargs})

    def complete_daily_update(self, update_id, status: str = "completed"):  # noqa: ANN001
        self.completed.append({"update_id": update_id, "status": status})


class _DummyStatus:
    def __init__(self, value: str):
        self.value = value


class _DummyResult:
    def __init__(self):
        self.status = _DummyStatus("completed")
        self.metadata = {"record_count": 3}


class _FailedDummyResult:
    def __init__(self, error_message: str):
        self.status = _DummyStatus("failed")
        self.error_message = error_message
        self.metadata = {"record_count": 0}


class _DummyCore:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool, expected_symbols=None):  # noqa: ARG002 - stub
        self.calls.append((data_type.value, trade_date))
        return _DummyResult()

    def download_data(self, *, data_type: DataType, symbols: list[str], date_range):  # noqa: ANN003 - stub
        self.calls.append((f"{data_type.value}_symbol", ",".join(symbols)))
        return _DummyResult()

    def convert_date_snapshot_to_symbol_store(self, data_type: DataType, *, trade_date: str):
        self.calls.append((f"{data_type.value}_snapshot_to_symbol", trade_date))
        return {"status": "success"}


class _DummyCoreForCyqDailySnapshot:
    def __init__(self, data_root: Path):
        self.data_root = data_root
        self.calls: list[tuple[str, str]] = []
        self.range_calls: list[tuple[str, list[str], tuple[str, str]]] = []

    def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool, expected_symbols=None):  # noqa: ARG002 - stub
        self.calls.append((f"{data_type.value}_daily_snapshot", trade_date))
        return _DummyResult()

    def convert_date_snapshot_to_symbol_store(self, data_type: DataType, *, trade_date: str):
        self.calls.append((f"{data_type.value}_snapshot_to_symbol", trade_date))
        return {"status": "success"}

    def download_data(self, *, data_type: DataType, symbols: list[str], date_range=None, force: bool = False, **kwargs):  # noqa: ANN003
        start_s = date_range[0].strftime("%Y-%m-%d") if date_range else ""
        end_s = date_range[1].strftime("%Y-%m-%d") if date_range else ""
        self.range_calls.append((data_type.value, list(symbols), (start_s, end_s)))
        return types.SimpleNamespace(
            status=_DummyStatus("completed"),
            completed_symbols=len(symbols),
            failed_symbols=[],
            duration_seconds=1.0,
            error_message=None,
            metadata={"record_count": len(symbols)},
        )


class _DummyService:
    def __init__(self, core: object):
        self.core = core


class _DummyFacade:
    def __init__(self, core: object):
        self.service = _DummyService(core)


def _stub_asset_index_refresh(monkeypatch) -> list[str]:
    calls: list[str] = []

    def _record_asset_index_refresh(*, date: object) -> dict[str, object]:
        date_s = str(date)
        calls.append(date_s)
        return {"status": "ok", "trade_date": date_s.replace("-", ""), "upserted_count": 0}

    monkeypatch.setattr(
        DataDownloadWebService,
        "_refresh_trad_data_asset_index_for_trade_date",
        staticmethod(_record_asset_index_refresh),
    )
    monkeypatch.setattr(
        DataDownloadWebService,
        "_run_unified_metadata_recent_consistency_check",
        staticmethod(
            lambda **kwargs: {  # noqa: ARG005 - stub
                "generated": True,
                "status": "ok",
                "summary": {"types_with_findings": 0, "findings_total": 0},
                "hard_gate": False,
            }
        ),
    )
    return calls


def _stub_raw_snapshot_coverage_success(monkeypatch) -> None:
    monkeypatch.setattr(
        raw_cov_service,
        "OUT_LAST_DEFAULT",
        Path("runtime_data/raw_snapshot_coverage_last.json"),
    )
    monkeypatch.setattr(
        raw_cov_service,
        "generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {  # noqa: ARG005 - stub
            "status": "success",
            "summary": {"missing_required_total": 0},
        },
    )


def test_refresh_trad_data_asset_index_for_trade_date_upserts_existing_day(monkeypatch) -> None:
    import zservices.data.trad_data_asset_index.index_service as index_service

    class _Client:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    client = _Client()
    collection = object()
    calls: list[dict[str, object]] = []

    def _record_get_collection(**kwargs) -> tuple[_Client, object]:  # noqa: ANN003
        calls.append({"get": kwargs})
        return client, collection

    def _record_upsert(**kwargs) -> dict[str, object]:  # noqa: ANN003
        calls.append({"upsert": kwargs})
        return {"status": "ok", "trade_date": "20260529", "upserted_count": 3}

    monkeypatch.setattr(
        index_service,
        "get_trad_data_asset_index_collection",
        _record_get_collection,
    )
    monkeypatch.setattr(
        index_service,
        "upsert_trad_data_asset_index_for_trade_date",
        _record_upsert,
    )

    out = DataDownloadWebService._refresh_trad_data_asset_index_for_trade_date(date="2026-05-29")

    assert out["status"] == "ok"
    assert out["trade_date"] == "20260529"
    assert client.closed is True
    upsert_call = calls[1].get("upsert")
    assert isinstance(upsert_call, dict)
    assert upsert_call["trade_date"] == "20260529"
    assert upsert_call["unified_root"] == "trad_data/unified"


def test_download_single_day_base_exception_boundary_must_reraise() -> None:
    path = Path("zservices/data/data_download_web_service.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    service = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "DataDownloadWebService"
    )
    method = next(
        node
        for node in service.body
        if isinstance(node, ast.FunctionDef) and node.name == "download_single_day"
    )
    handlers = [
        node
        for node in ast.walk(method)
        if isinstance(node, ast.ExceptHandler)
        and isinstance(node.type, ast.Name)
        and node.type.id == "BaseException"
    ]

    assert len(handlers) == 1
    final_statement = handlers[0].body[-1]
    assert isinstance(final_statement, ast.Raise)
    assert final_statement.exc is None


def test_download_single_day_marks_daily_update_failed_when_interrupted(monkeypatch) -> None:
    class _AbortDownload(BaseException):
        pass

    class _InterruptCore:
        def download_date_snapshot(self, **kwargs):  # noqa: ANN003
            _ = kwargs
            raise _AbortDownload("streamlit_rerun")

    status = _RecordingStatusManager()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(_InterruptCore())
    svc.metadata_manager = None

    monkeypatch.setattr(
        DataDownloadWebService,
        "_load_base_stock_pool_symbols",
        staticmethod(lambda: ["000001.SZ"]),
    )
    monkeypatch.setattr(
        DataDownloadWebService,
        "_bootstrap_cyq_history_for_new_pool_symbols",
        lambda self, **kwargs: {"status": "skipped"},
    )

    try:
        DataDownloadWebService.download_single_day(
            svc,
            date="2026-05-29",
            data_types=[DataType.CYQ_PERF],
            force=False,
            post_process_symbol=False,
        )
    except _AbortDownload:
        pass
    else:  # pragma: no cover - defensive
        raise AssertionError("expected interruption")

    assert status.progress
    assert status.progress[-1]["data_type"] == "cyq_perf"
    assert status.progress[-1]["status"] == "failed"
    assert "interrupted:_AbortDownload:streamlit_rerun" in str(status.progress[-1]["error"])
    assert status.completed == [{"update_id": "task-1", "status": "failed"}]


@pytest.mark.parametrize("expiry", ["provider", "serialization"])
def test_scheduler_daily_download_rejects_late_symbol_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, expiry: str,
) -> None:
    from share.tasks.task_scheduler import TaskContext
    from share.types import TaskStatus
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.jobs.data_update_scheduler import scheduler_handlers_mixin
    from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
    from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

    reason = "scheduler_task_timeout:61s>60s"
    task = DataUpdateTask(
        task_id="daily-download",
        task_type=DataUpdateTaskType.STOCK_PRICE,
        metadata={"date": "2026-05-29", "data_types": ["stock_technical", "stock"], "request_id": "test"},
    )
    started: list[str] = []

    def expire_task() -> None:
        task.error_message = reason
        task.status = TaskStatus.FAILED
        task.metadata["scheduler_timeout"] = {"timed_out": True}

    def download_first(*, symbol: str, **_params: object) -> pd.DataFrame:
        started.append(symbol)
        if expiry == "provider":
            expire_task()
        return pd.DataFrame({"ts_code": [symbol], "trade_date": ["20260529"]})

    if expiry == "serialization":
        original_to_csv = pd.DataFrame.to_csv

        def write_then_expire(frame: pd.DataFrame, *args, **kwargs):
            result = original_to_csv(frame, *args, **kwargs)
            expire_task()
            return result

        monkeypatch.setattr(pd.DataFrame, "to_csv", write_then_expire)

    status = _RecordingStatusManager()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.logger = Mock()
    core.fail_fast = False
    metadata_manager = Mock()
    metadata_manager._get_storage_mode.return_value = "symbol_based"
    monkeypatch.setattr(core, "metadata_manager", metadata_manager, raising=False)
    monkeypatch.setattr(core, "tushare_handler", types.SimpleNamespace(download=download_first), raising=False)
    relative_path = core._resolve_storage_rel_path(
        data_type=DataType.STOCK_TECHNICAL, storage_mode="symbol_based", symbol="000001.SZ", trade_date=None,
    )
    target = tmp_path / relative_path
    target.parent.mkdir(parents=True)
    before = b"trade_date,ts_code\n20260528,000001.SZ\n"
    target.write_bytes(before)
    update_metadata = Mock()
    monkeypatch.setattr(core, "_update_metadata_with_data", update_metadata)
    next_type = Mock()
    monkeypatch.setattr(core, "download_date_snapshot", next_type)
    svc.facade = _DummyFacade(core)
    monkeypatch.setattr(svc, "resolve_symbols_for_data_type", lambda *_args, **_kwargs: ["000001.SZ", "000002.SZ"])
    monkeypatch.setattr(scheduler_handlers_mixin, "_get_data_download_web_service", lambda: svc)

    handler = scheduler_handlers_mixin.DataUpdateSchedulerHandlersMixin()
    with pytest.raises(TimeoutError, match=reason):
        handler._handle_stock_price_update(task, TaskContext(task_id=task.task_id, metadata={}))

    assert started == ["000001.SZ"]
    assert target.read_bytes() == before
    assert list(target.parent.iterdir()) == [target]
    update_metadata.assert_not_called()
    next_type.assert_not_called()
    assert task.error_message == reason
    assert status.completed == []
    assert status.attempts[0]["status"] == "failed"
    assert reason in str(status.attempts[0]["error_msg"])


def test_download_single_day_records_status_write_failure_during_interruption(monkeypatch) -> None:
    class _AbortDownload(BaseException):
        pass

    class _InterruptCore:
        def download_date_snapshot(self, **kwargs):  # noqa: ANN003
            _ = kwargs
            raise _AbortDownload("streamlit_rerun")

    class _CompletionFailingStatusManager(_RecordingStatusManager):
        def complete_daily_update(self, update_id: int, status: str = "completed") -> None:
            _ = (update_id, status)
            raise OSError("status_db_locked")

    fallback_counters: list[str] = []
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _CompletionFailingStatusManager()
    svc.facade = _DummyFacade(_InterruptCore())
    svc.metadata_manager = None

    monkeypatch.setattr(
        DataDownloadWebService,
        "_load_base_stock_pool_symbols",
        staticmethod(lambda: ["000001.SZ"]),
    )
    monkeypatch.setattr(
        DataDownloadWebService,
        "_bootstrap_cyq_history_for_new_pool_symbols",
        lambda self, **kwargs: {"status": "skipped"},
    )
    monkeypatch.setattr(
        "zservices.data.data_download_web_service._record_fallback",
        fallback_counters.append,
    )

    with pytest.raises(_AbortDownload):
        DataDownloadWebService.download_single_day(
            svc,
            date="2026-05-29",
            data_types=[DataType.CYQ_PERF],
            force=False,
            post_process_symbol=False,
        )

    assert fallback_counters == [
        "daily_update_interruption_completion_status_write_failed"
    ]


def test_download_single_day_rejects_research_iofast_before_status_write(monkeypatch) -> None:
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    status = _RecordingStatusManager()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.status_manager = status

    with pytest.raises(RuntimeError, match="data_download_write_requires_scheduler_lane"):
        DataDownloadWebService.download_single_day(
            svc,
            date="2026-11-03",
            data_types=[DataType.CYQ_PERF],
            force=True,
            post_process_symbol=False,
        )

    assert status.progress == []
    assert status.completed == []


def test_download_single_day_treats_d_stage_sector_moneyflow_as_snapshot_first(monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)

    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacade(core)

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-03-12",
        data_types=[DataType.MONEYFLOW_IND_THS, DataType.MONEYFLOW_CNT_THS],
        force=True,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert asset_index_calls == ["2026-03-12"]
    assert core.calls == [
        ("moneyflow_ind_ths", "20260312"),
        ("moneyflow_cnt_ths", "20260312"),
    ]
    results = _require_mapping_rows(out["results"])
    assert all(item.get("status") == "success" for item in results)
    assert out["unified_metadata_recent_consistency"] == {"generated": False, "skipped": True}


@pytest.mark.parametrize("outcome", ["success", "failed", "interrupted"])
def test_targeted_margin_retry_preserves_daily_summary(tmp_path: Path, outcome: str) -> None:
    day = "2026-03-12"
    manager = DownloadStatusManager(db_path=str(tmp_path / "status.db"), retention_days=None)
    update_id = manager.start_daily_update(day, "auto", [DataType.STOCK, DataType.MARGIN])
    manager.record_download_attempt(date=day, data_type=DataType.STOCK, status="success")
    manager.update_daily_progress(update_id, DataType.STOCK, "success")
    manager.update_daily_progress(update_id, DataType.MARGIN, "failed", error="provider not ready")
    manager.complete_daily_update(update_id)
    before = manager.get_today_status(day)
    assert before["status"] == "completed"
    assert before["total_types"] == 2

    expired = False

    def download_margin(**kwargs: object) -> _DummyResult | _FailedDummyResult:
        nonlocal expired
        assert kwargs["data_type"] == DataType.MARGIN
        assert kwargs["trade_date"] == "20260312"
        expired = outcome == "interrupted"
        if outcome == "failed":
            return _FailedDummyResult("incomplete exchange coverage: missing=SZ")
        return _DummyResult()

    def check_timeout() -> None:
        if expired:
            raise TimeoutError("scheduler_task_timeout:isolated")

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = manager
    svc.facade = _DummyFacade(types.SimpleNamespace(download_date_snapshot=download_margin))

    if outcome == "interrupted":
        with pytest.raises(TimeoutError, match="scheduler_task_timeout:isolated"):
            svc.download_single_day(day, [DataType.MARGIN], post_process_daily=False, check_cancelled=check_timeout)
    else:
        result = svc.download_single_day(day, [DataType.MARGIN], post_process_daily=False)
        assert result["status"] == ("completed" if outcome == "success" else "failed")
        row, = _require_mapping_rows(result["results"])
        assert row["status"] == outcome
        assert row["effective_trade_date"] == "20260312"

    assert manager.get_download_status(DataType.MARGIN, day) == ("success" if outcome == "success" else "failed")
    assert manager.get_download_status(DataType.STOCK, day) == "success"
    assert manager.get_today_status(day) == before
    assert manager.get_download_history() == [before]


@pytest.mark.parametrize("has_daily_summary", [False, True])
def test_daily_retry_restores_original_summary_from_exact_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, has_daily_summary: bool,
) -> None:
    day = "2026-03-12"
    original_types = [DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.CYQ_PERF, DataType.MARGIN]
    manager = DownloadStatusManager(db_path=str(tmp_path / "status.db"), retention_days=None)
    if has_daily_summary:
        prior_id = manager.start_daily_update(day, "manual", [DataType.CYQ_PERF])
        manager.update_daily_progress(prior_id, DataType.CYQ_PERF, "failed")
        manager.complete_daily_update(prior_id, status="failed")
    manager.record_download_attempt(day, DataType.STOCK, "success", record_count=10)
    manager.record_download_attempt(day, DataType.CYQ_PERF, "failed")
    manager.record_download_attempt(day, DataType.MARGIN, "failed", error_msg="provider not ready")
    manager.record_download_attempt("2026-03-11", DataType.STOCK_FUNDAMENTAL, "success")
    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = manager
    svc.facade = _DummyFacade(core)
    monkeypatch.setattr(svc, "_load_base_stock_pool_symbols", lambda: ["600000.SH"])
    monkeypatch.setattr(svc, "_bootstrap_cyq_history_for_new_pool_symbols", lambda **_: {"status": "ok"})
    _stub_raw_snapshot_coverage_success(monkeypatch)
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)

    for _ in range(2):
        result = svc.download_single_day(day, [DataType.CYQ_PERF], retry_original_data_types=original_types)
        assert result["status"] == "completed"
        status = manager.get_today_status(day)
        assert (status["success_types"], status["failed_types"], status["total_types"]) == (2, 1, 4)
        details = _require_mapping_rows(status["details"])
        assert {row["type"]: row["status"] for row in details} == {
            "stock": "success",
            "cyq_perf": "success",
            "margin": "failed",
        }
        assert len(details) == 3
    assert core.calls == [
        ("cyq_perf", "20260312"), ("cyq_perf_snapshot_to_symbol", "20260312"),
    ] * 2
    assert asset_index_calls == [day, day]


@pytest.mark.parametrize("expiry", ["none", "provider", "serialization"])
def test_download_single_day_publishes_only_while_task_is_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, expiry: str,
) -> None:
    from types import SimpleNamespace

    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore
    from zservices.preflight.distribution_t_track_plan_adjustment_service import _resolve_dragon_tiger_snapshot_status

    expired = False
    date = "2026-03-12"
    trade_date = "20260312"
    data_type = DataType.DRAGON_TIGER_LIST

    def provider(*, data_type: DataType, trade_date: str) -> pd.DataFrame:
        nonlocal expired
        assert data_type == DataType.DRAGON_TIGER_LIST
        expired = expiry == "provider"
        return pd.DataFrame({"trade_date": [trade_date], "ts_code": ["000001.SZ"]})

    if expiry == "serialization":
        original_to_csv = pd.DataFrame.to_csv

        def write_then_expire(frame: pd.DataFrame, *args, **kwargs):
            nonlocal expired
            result = original_to_csv(frame, *args, **kwargs)
            expired = True
            return result

        monkeypatch.setattr(pd.DataFrame, "to_csv", write_then_expire)

    def check_timeout() -> None:
        if expired:
            raise TimeoutError("scheduler_task_timeout:isolated")

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path / "trad_data" / "unified" / "raw"
    monkeypatch.setattr(core, "tushare_handler", SimpleNamespace(download=provider), raising=False)
    update_metadata = Mock()
    monkeypatch.setattr(core, "_update_snapshot_metadata", update_metadata)
    path = core.data_root / "dragon_tiger" / f"{trade_date}_dragon_tiger.csv"
    path.parent.mkdir(parents=True)
    before = b"trade_date,ts_code\n20260312,600036.SH\n"
    path.write_bytes(before)
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    status = _RecordingStatusManager()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)

    def run_daily() -> dict[str, object]:
        return svc.download_single_day(
            date=date, data_types=[data_type], force=True, post_process_symbol=False,
            post_process_daily=False, check_cancelled=check_timeout,
        )

    if expiry != "none":
        with pytest.raises(TimeoutError, match="scheduler_task_timeout:isolated"):
            run_daily()
        assert expired
        assert path.read_bytes() == before
        assert list(path.parent.iterdir()) == [path]
        update_metadata.assert_not_called()
        assert status.attempts[0]["status"] == "failed"
        assert "interrupted:TimeoutError:scheduler_task_timeout:isolated" in str(status.attempts[0]["error_msg"])
    else:
        assert run_daily()["status"] == "completed"
        assert pd.read_csv(path)["ts_code"].tolist() == ["000001.SZ"]
        update_metadata.assert_called_once()
    consumer = _resolve_dragon_tiger_snapshot_status(repo_root=tmp_path, trade_date=date)
    assert consumer["ready"] is True
    assert consumer["row_count"] == 1


@pytest.mark.parametrize("case", ["retry_after_empty", "reuse_existing", "retry_after_wrong_date"])
def test_stock_daily_derives_symbol_history_only_after_successful_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    trade_date = "20260312"
    raw = tmp_path / "raw"
    snapshot = raw / f"stock/stock_daily/daily/{trade_date}_stock_daily.csv"
    symbol = raw / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv"
    for path in (snapshot, symbol):
        path.parent.mkdir(parents=True)
    before_snapshot = b"trade_date,symbol,open,high,low,close,volume\n2026-03-12,000001.SZ,9,9,9,9,100\n"
    before_symbol = before_snapshot.replace(b",9,9,9,9,", b",10,10,10,10,")
    if case == "retry_after_wrong_date":
        before_snapshot = before_snapshot.replace(b"2026-03-12", b"2026-03-11")
    snapshot.write_bytes(before_snapshot)
    symbol.write_bytes(before_symbol)

    frame = pd.DataFrame({
        "trade_date": [trade_date], "ts_code": ["000001.SZ"],
        "open": [11], "high": [11], "low": [11], "close": [11], "vol": [100],
    })
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = raw
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    invalid = frame.assign(trade_date="20260311") if case == "retry_after_wrong_date" else frame.iloc[:0]
    provider = Mock(side_effect=[invalid, frame])
    monkeypatch.setattr(core, "tushare_handler", types.SimpleNamespace(download=provider), raising=False)
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    status = _RecordingStatusManager()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)

    def run_daily() -> dict[str, object]:
        return svc.download_single_day(
            date="2026-03-12", data_types=[DataType.STOCK], force=case == "retry_after_empty",
            post_process_symbol=True, post_process_daily=False,
        )

    if case != "reuse_existing":
        failure = run_daily()
        provider.assert_called_once_with(data_type=DataType.STOCK, trade_date=trade_date)
        assert failure["status"] == "failed"
        assert failure["blocking_failed_types"] == [DataType.STOCK.value]
        reason = "ohlcv_snapshot_trade_date_mismatch" if case == "retry_after_wrong_date" else "empty provider result"
        assert reason in str(status.attempts)
        assert snapshot.read_bytes() == before_snapshot
        assert symbol.read_bytes() == before_symbol

    assert run_daily()["status"] == "completed"
    if case != "reuse_existing":
        assert provider.call_count == 2
        provider.assert_called_with(data_type=DataType.STOCK, trade_date=trade_date)
        expected_open = 11
    else:
        provider.assert_not_called()
        assert snapshot.read_bytes() == before_snapshot
        expected_open = 9
    assert pd.read_csv(snapshot)["open"].tolist() == [expected_open]
    assert pd.read_csv(symbol)["open"].tolist() == [expected_open]


@pytest.mark.parametrize("has_trading_day", [False, True], ids=["empty_calendar", "exact_download_dates"])
def test_initial_stock_download_derives_only_dates_completed_in_this_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, has_trading_day: bool,
) -> None:
    from zservices.data import data_download_web_service as download_web
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 3, 14, tzinfo=tz)

    stock_root = tmp_path / "stock/stock_daily"
    unrequested = stock_root / "daily/20260314_stock_daily.csv"
    symbol = stock_root / "symbol/000001.SZ_stock_daily.csv"
    for path in (unrequested, symbol):
        path.parent.mkdir(parents=True)
    old_snapshot = b"trade_date,symbol,open,high,low,close,volume\n2026-03-14,000001.SZ,9,9,9,9,100\n"
    old_history = old_snapshot.replace(b",9,9,9,9,", b",10,10,10,10,")
    unrequested.write_bytes(old_snapshot)
    symbol.write_bytes(old_history)

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    provider = Mock(return_value=pd.DataFrame({
        "trade_date": ["20260313"], "ts_code": ["000001.SZ"],
        "open": [11], "high": [11], "low": [11], "close": [11], "vol": [100],
    }))
    monkeypatch.setattr(core, "tushare_handler", types.SimpleNamespace(download=provider), raising=False)
    monkeypatch.setattr(download_web, "datetime", _FixedDateTime)
    monkeypatch.setattr(download_web, "write_alert_fact", Mock())
    _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = types.SimpleNamespace(
        get_trading_dates=lambda *_: ["2026-03-13"] if has_trading_day else [],
        is_trading_day=lambda day: day == "2026-03-13" and has_trading_day,
    )
    svc.status_manager = _RecordingStatusManager()
    svc.facade = _DummyFacade(core)

    result = svc.download_initial_data(years=0.01, data_types=[DataType.STOCK])

    assert unrequested.read_bytes() == old_snapshot
    if has_trading_day:
        provider.assert_called_once_with(data_type=DataType.STOCK, trade_date="20260313")
        assert result["status"] == "success"
        assert pd.read_csv(symbol).set_index("trade_date")["open"].to_dict() == {"2026-03-13": 11, "2026-03-14": 10}
    else:
        provider.assert_not_called()
        assert symbol.read_bytes() == old_history
        assert result["status"] == "failed"
        assert "no_trading_days" in str(result["error"])


def test_share_capital_snapshot_keeps_previous_file_on_serialization_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    trade_date = "20260312"
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    source = tmp_path / core._get_snapshot_rel_path(data_type=DataType.STOCK_FUNDAMENTAL, trade_date=trade_date)
    target = tmp_path / core._get_snapshot_rel_path(data_type=DataType.SHARE_CAPITAL, trade_date=trade_date)
    source.parent.mkdir(parents=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("ts_code,trade_date,total_share\n000001.SZ,20260312,200\n", encoding="utf-8")
    before = b"symbol,date,total_shares\n000001.SZ,20260312,100\n"
    target.write_bytes(before)

    expired = False
    original_to_csv = pd.DataFrame.to_csv

    def write_then_expire(frame: pd.DataFrame, *args, **kwargs):
        nonlocal expired
        result = original_to_csv(frame, *args, **kwargs)
        expired = True
        return result

    def check_timeout() -> None:
        if expired:
            raise TimeoutError("scheduler_task_timeout:isolated")

    with monkeypatch.context() as patch:
        patch.setattr(pd.DataFrame, "to_csv", write_then_expire)
        failed = core.download_date_snapshot(
            DataType.SHARE_CAPITAL, trade_date=trade_date, force=True, check_cancelled=check_timeout,
        )
    assert expired
    assert failed.status.value == "failed"
    assert failed.error_message == "scheduler_task_timeout:isolated"
    assert target.read_bytes() == before
    assert list(target.parent.iterdir()) == [target]
    result = core.download_date_snapshot(DataType.SHARE_CAPITAL, trade_date=trade_date, force=True)
    assert result.status.value == "completed"
    assert pd.read_csv(target)["total_shares"].tolist() == [200]


@pytest.mark.parametrize("expire_during_csv_write", [False, True])
def test_download_single_day_preserves_global_version_after_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, expire_during_csv_write: bool,
) -> None:
    from zinfra.persistence.unified_data_manager_load_fund_index_mixin import resolve_global_versioned_file
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    expired = False
    provider_frame = pd.DataFrame({"ts_code": ["885002.TI"]})

    def provider(*, data_type: DataType) -> pd.DataFrame:
        nonlocal expired
        assert data_type == DataType.THS_INDEX
        expired = not expire_during_csv_write
        return provider_frame

    if expire_during_csv_write:
        original_to_csv = pd.DataFrame.to_csv

        def write_then_expire(frame: pd.DataFrame, *args, **kwargs):
            nonlocal expired
            result = original_to_csv(frame, *args, **kwargs)
            if frame is provider_frame:
                expired = True
            return result

        monkeypatch.setattr(pd.DataFrame, "to_csv", write_then_expire)

    def check_timeout() -> None:
        if expired:
            raise TimeoutError("scheduler_task_timeout:isolated")

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    metadata = Mock()
    monkeypatch.setattr(core, "metadata_manager", metadata, raising=False)
    monkeypatch.setattr(core, "tushare_handler", types.SimpleNamespace(download=provider), raising=False)
    target = tmp_path / core._get_global_versioned_rel_path(data_type=DataType.THS_INDEX)
    target.parent.mkdir(parents=True)
    before = b"ts_code\n885001.TI\n"
    target.write_bytes(before)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    status = _RecordingStatusManager()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)

    with pytest.raises(TimeoutError, match="scheduler_task_timeout:isolated"):
        svc.download_single_day(
            date="2026-03-12", data_types=[DataType.THS_INDEX], force=True,
            post_process_symbol=False, post_process_daily=False, check_cancelled=check_timeout,
        )

    assert expired
    assert target.read_bytes() == before
    assert list(target.parent.iterdir()) == [target]
    consumer_path = resolve_global_versioned_file(target.parent, prefix=DataType.THS_INDEX.value)
    assert consumer_path is not None
    assert pd.read_csv(consumer_path)["ts_code"].tolist() == ["885001.TI"]
    metadata.update_metadata.assert_not_called()
    metadata.save.assert_not_called()
    assert status.attempts[0]["status"] == "failed"
    assert "interrupted:TimeoutError:scheduler_task_timeout:isolated" in str(status.attempts[0]["error_msg"])


def test_download_single_day_preserves_symbol_history_on_projection_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    day = "2026-03-12"
    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core.data_root = tmp_path
    core.metadata_manager = Mock()
    spec = core._get_dual_storage_spec(DataType.STOCK)
    assert spec is not None
    snapshot = tmp_path / spec["snapshot_rel_path"]("20260312")
    first = tmp_path / spec["symbol_rel_path"]("000001.SZ")
    second = tmp_path / spec["symbol_rel_path"]("000002.SZ")
    snapshot.parent.mkdir(parents=True)
    first.parent.mkdir(parents=True, exist_ok=True)
    snapshot_bytes = b"symbol,trade_date,open\n000001.SZ,2026-03-12,12\n000002.SZ,2026-03-12,22\n"
    snapshot.write_bytes(snapshot_bytes)
    old = b"symbol,trade_date,open\n000001.SZ,2026-03-11,10\n"
    first.write_bytes(old)
    monkeypatch.setattr(core, "download_date_snapshot", lambda **_: _DummyResult())

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    status = _RecordingStatusManager()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)

    expired = False
    original_to_csv = pd.DataFrame.to_csv

    def write_then_expire(frame: pd.DataFrame, *args, **kwargs):
        nonlocal expired
        result = original_to_csv(frame, *args, **kwargs)
        expired = True
        return result

    def check_timeout() -> None:
        if expired:
            raise TimeoutError("scheduler_task_timeout:isolated")

    def update():
        return svc.download_single_day(
            date=day, data_types=[DataType.STOCK], force=True,
            post_process_daily=False, check_cancelled=check_timeout,
        )

    with monkeypatch.context() as patch:
        patch.setattr(pd.DataFrame, "to_csv", write_then_expire)
        with pytest.raises(TimeoutError, match="scheduler_task_timeout:isolated"):
            update()

    assert expired
    assert snapshot.read_bytes() == snapshot_bytes
    assert first.read_bytes() == old
    assert not second.exists()
    assert list(first.parent.iterdir()) == [first]
    core.metadata_manager.update_metadata.assert_not_called()
    core.metadata_manager.save.assert_not_called()
    assert status.attempts[0]["status"] == "failed"
    assert "interrupted:TimeoutError:scheduler_task_timeout:isolated" in str(status.attempts[0]["error_msg"])

    expired = False
    assert update()["status"] == "completed"
    assert pd.read_csv(first)["open"].tolist() == [10, 12]
    assert pd.read_csv(second)["open"].tolist() == [22]
    assert update()["status"] == "completed"
    assert pd.read_csv(first)["open"].tolist() == [10, 12]
    assert snapshot.read_bytes() == snapshot_bytes


def test_download_single_day_historical_repair_does_not_publish_global_coverage(monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    audit_calls: list[dict[str, object]] = []

    def _audit(**kwargs):  # noqa: ANN003
        audit_calls.append(dict(kwargs))
        return {
            "status": "success",
            "summary": {"missing_required_total": 0},
            "datasets": [
                {
                    "key": "stock_daily_snapshot",
                    "latest_present_day": "20260821",
                }
            ],
        }

    monkeypatch.setattr(raw_cov_service, "generate_raw_snapshot_coverage_audit_report", _audit)
    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacade(core)

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2023-09-14",
        data_types=[DataType.MONEYFLOW_IND_THS],
        force=True,
        post_process_symbol=False,
    )

    assert asset_index_calls == ["2023-09-14"]
    assert len(audit_calls) == 1
    assert audit_calls[0]["write"] is False
    raw_cov = _require_mapping(out["raw_snapshot_coverage_audit"])
    assert raw_cov["global_published"] is False
    assert raw_cov["output_path"] is None
    assert raw_cov["latest_present_day"] == "20260821"


def test_download_single_day_current_repair_publishes_global_coverage(monkeypatch) -> None:
    _stub_asset_index_refresh(monkeypatch)
    audit_calls: list[dict[str, object]] = []

    def _audit(**kwargs):  # noqa: ANN003
        audit_calls.append(dict(kwargs))
        return {
            "status": "success",
            "summary": {"missing_required_total": 0},
            "datasets": [
                {
                    "key": "stock_daily_snapshot",
                    "latest_present_day": "20260821",
                }
            ],
        }

    monkeypatch.setattr(raw_cov_service, "generate_raw_snapshot_coverage_audit_report", _audit)
    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacade(core)

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-08-21",
        data_types=[DataType.MONEYFLOW_IND_THS],
        force=True,
        post_process_symbol=False,
    )

    assert [bool(call["write"]) for call in audit_calls] == [False, True]
    raw_cov = _require_mapping(out["raw_snapshot_coverage_audit"])
    assert raw_cov["global_published"] is True
    assert raw_cov["output_path"] == "runtime_data/raw_snapshot_coverage_last.json"


def test_download_single_day_metadata_consistency_is_soft_diagnostic(monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(
        DataDownloadWebService,
        "_run_unified_metadata_recent_consistency_check",
        staticmethod(
            lambda **kwargs: {  # noqa: ARG005 - stub
                "generated": True,
                "status": "findings",
                "summary": {"types_with_findings": 1, "findings_total": 1},
                "hard_gate": False,
            }
        ),
    )

    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacade(core)

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-03-12",
        data_types=[DataType.MONEYFLOW_IND_THS],
        force=True,
        post_process_symbol=True,
    )

    assert out["status"] == "completed"
    assert out["results"] == [{"data_type": "moneyflow_ind_ths", "status": "success"}]
    metadata_consistency = _require_mapping(out["unified_metadata_recent_consistency"])
    assert metadata_consistency["status"] == "findings"
    assert metadata_consistency["hard_gate"] is False
    assert asset_index_calls == ["2026-03-12"]


def test_download_single_day_converts_index_daily_snapshot_to_symbol_store(monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(
        DataDownloadWebService,
        "resolve_symbols_for_data_type",
        lambda self, current_type, *, snapshot_first_types: ["000300.SH", "000905.SH"],
    )

    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacade(core)

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-04-30",
        data_types=[DataType.INDEX_DAILY],
        force=True,
    )

    assert out["status"] == "completed"
    assert asset_index_calls == ["2026-04-30"]
    assert core.calls == [
        ("index_daily_symbol", "000300.SH,000905.SH"),
        ("index_daily", "20260430"),
        ("index_daily_snapshot_to_symbol", "20260430"),
    ]


def test_download_single_day_skips_retired_index_minute_30m_without_core_call(monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)

    core = _DummyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacade(core)

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-05-22",
        data_types=[DataType.INDEX_MINUTE_30M],
        force=True,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert asset_index_calls == ["2026-05-22"]
    assert out["results"] == [
        {
            "data_type": "index_minute_30m",
            "status": "skipped",
            "reason": "idx_mins_permission_unavailable_retired",
        }
    ]
    assert core.calls == []


def test_download_single_day_continues_after_single_type_exception(monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)

    class _RecordingCore(_DummyCore):
        def download_data(self, *, data_type: DataType, symbols: list[str], date_range):  # noqa: ANN003
            self.calls.append((f"{data_type.value}_symbol", ",".join(symbols)))
            return _DummyResult()

    status = _RecordingStatusManager()
    core = _RecordingCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-06-10",
        data_types=[
            DataType.STOCK,
            DataType.INDEX_MINUTE_30M,
            DataType.STK_LIMIT,
            DataType.SUSPEND,
        ],
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert status.completed == [{"update_id": "task-1", "status": "completed"}]
    results = _require_mapping_rows(out["results"])
    assert [row["data_type"] for row in results] == [
        "stock",
        "index_minute_30m",
        "stk_limit",
        "suspend",
    ]
    assert results[1]["status"] == "skipped"
    assert results[1]["reason"] == "idx_mins_permission_unavailable_retired"
    assert core.calls == [
        ("stock", "20260610"),
        ("stk_limit", "20260610"),
        ("suspend", "20260610"),
    ]
    assert asset_index_calls == ["2026-06-10"]


@pytest.mark.parametrize("old_explicit_scope", [False, True])
@pytest.mark.parametrize(
    ("kind", "error"),
    [
        (DataType.MARGIN, "empty provider result for trade_date snapshot: margin/20260615"),
        (DataType.DRAGON_TIGER_LIST, "provider unavailable"),
    ],
)
def test_download_single_day_keeps_optional_failure_in_default_daily(
    monkeypatch, old_explicit_scope: bool, kind: DataType, error: str,
) -> None:
    import zservices.data.data_download_web_service as web_mod

    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, kind])

    class _FailedSnapshotCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            if data_type == kind:
                return _FailedDummyResult(error)
            return _DummyResult()

    status = _RecordingStatusManager()
    core = _FailedSnapshotCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None
    monkeypatch.setattr(svc, "resolve_symbols_for_data_type", lambda *_args, **_kwargs: ["000001.SZ"])

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-06-15",
        data_types=[DataType.STOCK, kind, DataType.STOCK_TECHNICAL] if old_explicit_scope else None,
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert status.completed == [{"update_id": "task-1", "status": "completed"}]
    assert out["non_blocking_failed_types"] == [kind.value]
    assert out["blocking_failed_types"] == []
    results = _require_mapping_rows(out["results"])
    assert results[1]["data_type"] == kind.value
    assert results[1]["status"] == "failed"
    assert (("stock_technical_symbol", "000001.SZ") in core.calls) is old_explicit_scope
    assert asset_index_calls == ["2026-06-15"]


@pytest.mark.parametrize(
    ("kind", "error", "non_blocking"),
    [
        (DataType.MARGIN, "empty provider result for trade_date snapshot: margin/20260615", True),
        (DataType.DRAGON_TIGER_LIST, "provider unavailable", False),
    ],
)
def test_download_single_day_keeps_targeted_snapshot_failure_visible(monkeypatch, kind, error, non_blocking) -> None:
    import zservices.data.data_download_web_service as web_mod

    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, kind])

    class _FailedSnapshotCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            return _FailedDummyResult(error)

    status = _RecordingStatusManager()
    core = _FailedSnapshotCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-06-15",
        data_types=[kind],
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "failed"
    assert status.completed == [{"update_id": "task-1", "status": "failed"}]
    assert out["non_blocking_failed_types"] == ([kind.value] if non_blocking else [])
    assert out["blocking_failed_types"] == ([] if non_blocking else [kind.value])
    assert asset_index_calls == []
    asset_index_refresh = _require_mapping(out["trad_data_asset_index_refresh"])
    assert asset_index_refresh["status"] == "skipped"
    assert asset_index_refresh["reason"] == "download_failed"


@pytest.mark.parametrize("margin_error", [
    "incomplete exchange coverage for trade_date snapshot: missing=SZ",
    "margin_snapshot_trade_date_mismatch:20260615",
])
def test_download_single_day_marks_default_margin_snapshot_failure_as_non_blocking(monkeypatch, margin_error: str) -> None:
    import zservices.data.data_download_web_service as web_mod

    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, DataType.MARGIN])
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_NON_BLOCKING_DATA_TYPES", [DataType.MARGIN])

    class _MarginPartialCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            if data_type == DataType.MARGIN:
                return _FailedDummyResult(margin_error)
            return _DummyResult()

    status = _RecordingStatusManager()
    core = _MarginPartialCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-06-15",
        data_types=None,
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert status.completed == [{"update_id": "task-1", "status": "completed"}]
    assert out["non_blocking_failed_types"] == ["margin"]
    assert out["blocking_failed_types"] == []
    assert asset_index_calls == ["2026-06-15"]


def test_download_single_day_daily_margin_keeps_requested_trade_date(monkeypatch) -> None:
    import zservices.data.data_download_web_service as web_mod

    _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.MARGIN])
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_NON_BLOCKING_DATA_TYPES", [DataType.MARGIN])

    class _MarginCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            return _DummyResult()

    status = _RecordingStatusManager()
    core = _MarginCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None

    out = DataDownloadWebService.download_single_day(
        svc,
        date=datetime.now().strftime("%Y-%m-%d"),
        data_types=None,
        force=False,
        post_process_symbol=False,
    )

    expected_date = datetime.now().strftime("%Y%m%d")
    assert out["status"] == "completed"
    result_rows = _require_mapping_rows(out["results"])
    assert result_rows[0]["requested_trade_date"] == datetime.now().strftime("%Y-%m-%d")
    assert result_rows[0]["effective_trade_date"] == expected_date
    assert core.calls == [(DataType.MARGIN.value, expected_date)]


def test_download_single_day_current_margin_empty_is_recorded_as_failure_for_requested_date(
    monkeypatch,
) -> None:
    import zservices.data.data_download_web_service as web_mod

    _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.MARGIN])
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_NON_BLOCKING_DATA_TYPES", [DataType.MARGIN])

    class _CurrentMarginEmptyCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            return _FailedDummyResult(
                f"empty provider result for trade_date snapshot: margin/{trade_date}"
            )

    status = _RecordingStatusManager()
    core = _CurrentMarginEmptyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None

    requested_date = datetime.now().strftime("%Y-%m-%d")
    out = DataDownloadWebService.download_single_day(
        svc,
        date=requested_date,
        data_types=None,
        force=False,
        post_process_symbol=False,
    )

    expected_date = requested_date.replace("-", "")
    assert out["status"] == "completed"
    assert out["non_blocking_failed_types"] == ["margin"]
    assert core.calls == [(DataType.MARGIN.value, expected_date)]
    assert status.attempts == [
        {
            "date": requested_date,
            "data_type": DataType.MARGIN,
            "status": "failed",
            "error_msg": (
                "download_result.failed: data_type=margin "
                f"date={requested_date} error=empty provider result for trade_date snapshot: "
                f"margin/{expected_date}"
            ),
        }
    ]


class _DummyCalendarForInitial:
    def get_trading_dates(self, start: str, end: str):  # noqa: ARG002 - stub
        return []


class _DummyStatusManagerForInitial:
    def record_download_attempt(self, **kwargs):  # noqa: ANN003 - stub
        return None


class _DummyCoreForInitial:
    def __init__(self):
        self.range_calls: list[tuple[str, list[str], object]] = []

    def download_data(self, *, data_type: DataType, symbols: list[str], date_range=None, **kwargs):  # noqa: ANN003
        self.range_calls.append((data_type.value, list(symbols), date_range))
        return types.SimpleNamespace(
            status=_DummyStatus("completed"),
            completed_symbols=len(symbols),
            failed_symbols=[],
            duration_seconds=1.0,
            error_message=None,
        )


class _DummyFacadeForInitial:
    def __init__(self, core: object):
        self.service = types.SimpleNamespace(core=core)


def test_download_initial_data_routes_cyq_perf_to_base_stock_pool(monkeypatch) -> None:
    class _DummySpm:
        is_initialized = True

        def get_stock_pool(self):
            return pd.DataFrame({"symbol": ["000001.SZ", "000002.SZ"]})

    class _DummyFactory:
        def get_stock_pool_manager(self, config_manager=None):  # noqa: ARG002 - stub
            return _DummySpm()

    monkeypatch.setattr(
        stock_pool_factory_mod,
        "resolve_stock_pool_manager_factory",
        lambda stock_pool_factory=None: _DummyFactory(),
    )

    core = _DummyCoreForInitial()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendarForInitial()
    svc.status_manager = _DummyStatusManagerForInitial()
    svc.facade = _DummyFacadeForInitial(core)

    out = DataDownloadWebService.download_initial_data(
        svc,
        years=0.08,
        data_types=[DataType.CYQ_PERF],
    )

    assert out["status"] == "success"
    assert out["total_days"] == 0
    assert len(core.range_calls) == 1
    call_type, symbols, date_range = core.range_calls[0]
    assert call_type == "cyq_perf"
    assert symbols == ["000001.SZ", "000002.SZ"]
    assert isinstance(date_range, tuple)
    assert len(date_range) == 2
    assert date_range[0] <= date_range[1]
    assert out["symbol_range_results"] == [
        {
            "data_type": "cyq_perf",
            "status": "success",
            "scope": "stock_pool",
            "symbol_count": 2,
            "completed_symbols": 2,
            "failed_symbols": 0,
            "error": None,
        }
    ]


def test_load_base_stock_pool_symbols_uses_injected_factory(monkeypatch) -> None:
    from zservices.data import data_download_web_service_helpers as helpers

    class _DummySpm:
        is_initialized = False

        def __init__(self) -> None:
            self.initialize_called = False

        def initialize(self) -> None:
            self.initialize_called = True

        def get_stock_pool(self) -> pd.DataFrame:
            return pd.DataFrame({"symbol": ["000001.SZ", "600000.SH", "000001.SZ"]})

    class _DummyFactory:
        def __init__(self, spm: _DummySpm) -> None:
            self.spm = spm

        def get_stock_pool_manager(
            self,
            config_manager: object | None = None,
            force_recreate: bool = False,
        ) -> StockPoolManager:
            _ = config_manager, force_recreate
            return cast(StockPoolManager, self.spm)

    spm = _DummySpm()
    factory = _DummyFactory(spm)
    global_getter = Mock()
    monkeypatch.setattr(
        stock_pool_factory_mod,
        "get_stock_pool_manager_factory",
        global_getter,
    )

    symbols = helpers.load_base_stock_pool_symbols(stock_pool_factory=factory)

    assert symbols == ["000001.SZ", "600000.SH"]
    assert spm.initialize_called is True
    global_getter.assert_not_called()


class _DummyCoreForCyqDaily:
    def __init__(self, data_root: Path):
        self.data_root = data_root
        self.calls: list[tuple[str, str]] = []
        self.range_calls: list[tuple[str, list[str], tuple[str, str]]] = []

    def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool, expected_symbols=None):  # noqa: ARG002 - stub
        self.calls.append((f"{data_type.value}_daily_snapshot", trade_date))
        return _DummyResult()

    def convert_date_snapshot_to_symbol_store(self, data_type: DataType, *, trade_date: str):
        self.calls.append((f"{data_type.value}_snapshot_to_symbol", trade_date))
        return {"status": "success"}

    def download_data(self, *, data_type: DataType, symbols: list[str], date_range=None, force: bool = False, **kwargs):  # noqa: ANN003
        start_s = date_range[0].strftime("%Y-%m-%d") if date_range else ""
        end_s = date_range[1].strftime("%Y-%m-%d") if date_range else ""
        self.range_calls.append((data_type.value, list(symbols), (start_s, end_s)))
        return types.SimpleNamespace(
            status=_DummyStatus("completed"),
            completed_symbols=len(symbols),
            failed_symbols=[],
            duration_seconds=1.0,
            error_message=None,
            metadata={"record_count": len(symbols)},
        )


def test_download_single_day_bootstraps_cyq_history_for_new_base_pool_symbols(tmp_path: Path, monkeypatch) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)

    core = _DummyCoreForCyqDaily(tmp_path / "trad_data" / "unified" / "raw")
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacadeForInitial(core)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    existing_rel = "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv"
    existing_fp = core.data_root / existing_rel
    existing_fp.parent.mkdir(parents=True, exist_ok=True)
    existing_fp.write_text("trade_date,ts_code\n2026-03-12,000001.SZ\n", encoding="utf-8")
    svc.metadata_manager.update_metadata(
        data_type=DataType.CYQ_PERF,
        key="000001.SZ",
        file_path=existing_rel,
        start_date="20250313",
        end_date="20260312",
        record_count=1,
        file_size_kb=1,
        downloaded=True,
    )
    svc.metadata_manager.save(DataType.CYQ_PERF)

    monkeypatch.setattr(
        DataDownloadWebService,
        "_load_base_stock_pool_symbols",
        staticmethod(lambda: ["000001.SZ", "000002.SZ"]),
    )

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-03-13",
        data_types=[DataType.CYQ_PERF],
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert asset_index_calls == ["2026-03-13"]
    assert len(core.range_calls) == 1
    assert core.range_calls[0][0] == "cyq_perf"
    assert core.range_calls[0][1] == ["000002.SZ"]
    assert core.range_calls[0][2][1] == "2026-03-13"
    assert ("cyq_perf_daily_snapshot", "20260313") in core.calls
    assert ("cyq_perf_snapshot_to_symbol", "20260313") not in core.calls
    result = _require_mapping_rows(out["results"])[0]
    history_bootstrap = _require_mapping(result["history_bootstrap"])
    assert history_bootstrap["planned_symbol_count"] == 1
    assert history_bootstrap["status"] == "success"


def test_daily_cyq_bootstrap_stops_before_second_symbol_on_scheduler_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)
    core._logger = Mock()
    core.data_root = tmp_path / "raw"
    core.fail_fast = True
    history_calls: list[str] = []

    def start_history(_kind: DataType, symbol: str, *_args: object, **_kwargs: object) -> None:
        history_calls.append(symbol)

    def check_timeout() -> None:
        if history_calls:
            raise TimeoutError("scheduler_task_timeout")

    monkeypatch.setattr(core, "_download_single_symbol", start_history)
    monkeypatch.setattr(core, "download_date_snapshot", Mock(side_effect=AssertionError("late snapshot")))
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    status = _RecordingStatusManager()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    monkeypatch.setattr(svc, "_load_base_stock_pool_symbols", lambda: ["000001.SZ", "000002.SZ"])

    with pytest.raises(TimeoutError, match="scheduler_task_timeout"):
        svc.download_single_day("2026-03-13", [DataType.CYQ_PERF], check_cancelled=check_timeout)

    assert history_calls == ["000001.SZ"]
    assert status.completed == [{"update_id": "task-1", "status": "failed"}]


def test_download_single_day_cyq_perf_uses_trade_date_snapshot_for_daily_incremental(
    tmp_path: Path,
    monkeypatch,
) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)

    core = _DummyCoreForCyqDailySnapshot(tmp_path / "trad_data" / "unified" / "raw")
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacadeForInitial(core)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    monkeypatch.setattr(
        DataDownloadWebService,
        "_load_base_stock_pool_symbols",
        staticmethod(lambda: ["000001.SZ", "000002.SZ"]),
    )

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-03-13",
        data_types=[DataType.CYQ_PERF],
        force=False,
        post_process_symbol=True,
    )

    assert out["status"] == "completed"
    assert asset_index_calls == ["2026-03-13"]
    assert ("cyq_perf_daily_snapshot", "20260313") in core.calls
    assert ("cyq_perf_snapshot_to_symbol", "20260313") in core.calls
    assert len(core.range_calls) == 1
    assert core.range_calls[0][0] == "cyq_perf"
    assert core.range_calls[0][1] == ["000001.SZ", "000002.SZ"]
    assert core.range_calls[0][2][1] == "2026-03-13"


def test_download_single_day_skips_cyq_history_bootstrap_when_raw_file_exists_but_metadata_file_path_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)

    core = _DummyCoreForCyqDaily(tmp_path / "trad_data" / "unified" / "raw")
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = _DummyStatusManager()
    svc.facade = _DummyFacadeForInitial(core)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))

    existing_rel = "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv"
    existing_fp = core.data_root / existing_rel
    existing_fp.parent.mkdir(parents=True, exist_ok=True)
    existing_fp.write_text("trade_date,ts_code\n2026-03-12,000001.SZ\n", encoding="utf-8")
    svc.metadata_manager.update_metadata(
        data_type=DataType.CYQ_PERF,
        key="000001.SZ",
        file_path=None,
        start_date="20260313",
        end_date="20260313",
        record_count=0,
        file_size_kb=0,
        downloaded=False,
        note="no_data_or_not_downloaded",
    )
    svc.metadata_manager.save(DataType.CYQ_PERF)

    monkeypatch.setattr(
        DataDownloadWebService,
        "_load_base_stock_pool_symbols",
        staticmethod(lambda: ["000001.SZ", "000002.SZ"]),
    )

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-03-13",
        data_types=[DataType.CYQ_PERF],
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "completed"
    assert asset_index_calls == ["2026-03-13"]
    assert len(core.range_calls) == 1
    assert core.range_calls[0][0] == "cyq_perf"
    assert core.range_calls[0][1] == ["000002.SZ"]
    assert core.range_calls[0][2] == ("2024-03-13", "2026-03-13")
    assert ("cyq_perf_daily_snapshot", "20260313") in core.calls
    assert ("cyq_perf_snapshot_to_symbol", "20260313") not in core.calls
    result = _require_mapping_rows(out["results"])[0]
    history_bootstrap = _require_mapping(result["history_bootstrap"])
    assert history_bootstrap["planned_symbol_count"] == 1
    assert history_bootstrap["status"] == "success"


def test_get_active_data_download_runtime_status_reads_scheduler_activity(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.task_request_inbox.list_active_data_download_tasks",
        lambda **_: [
            {
                "task_id": "task_1",
                "status": "running",
                "created_at": "2026-03-13T10:00:00+00:00",
                "started_at": "2026-03-13T10:00:05+00:00",
                "metadata": {
                    "download_mode": "initial_download",
                    "data_types": ["cyq_perf", "moneyflow_cnt_ths"],
                    "request_id": "req_1",
                },
            }
        ],
    )

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    out = DataDownloadWebService.get_active_data_download_runtime_status(svc)

    assert out["status"] == "running"
    assert out["has_active_download"] is True
    assert out["task_count"] == 1
    assert out["modes"] == ["initial_download"]
    assert out["data_types"] == ["cyq_perf", "moneyflow_cnt_ths"]
    task = _require_mapping_rows(out["tasks"])[0]
    assert task["task_id"] == "task_1"

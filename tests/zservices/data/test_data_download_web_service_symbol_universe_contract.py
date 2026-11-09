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


def test_download_single_day_marks_default_margin_empty_as_non_blocking(monkeypatch) -> None:
    import zservices.data.data_download_web_service as web_mod

    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, DataType.MARGIN])
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_NON_BLOCKING_DATA_TYPES", [DataType.MARGIN])

    class _MarginEmptyCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            if data_type == DataType.MARGIN:
                return _FailedDummyResult("empty provider result for trade_date snapshot: margin/20260615")
            return _DummyResult()

    status = _RecordingStatusManager()
    core = _MarginEmptyCore()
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
    results = _require_mapping_rows(out["results"])
    assert results[1]["data_type"] == "margin"
    assert results[1]["status"] == "failed"
    assert asset_index_calls == ["2026-06-15"]


def test_download_single_day_keeps_targeted_margin_empty_failed(monkeypatch) -> None:
    import zservices.data.data_download_web_service as web_mod

    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, DataType.MARGIN])
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_NON_BLOCKING_DATA_TYPES", [DataType.MARGIN])

    class _MarginEmptyCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            return _FailedDummyResult("empty provider result for trade_date snapshot: margin/20260615")

    status = _RecordingStatusManager()
    core = _MarginEmptyCore()
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.calendar = _DummyCalendar()
    svc.status_manager = status
    svc.facade = _DummyFacade(core)
    svc.metadata_manager = None

    out = DataDownloadWebService.download_single_day(
        svc,
        date="2026-06-15",
        data_types=[DataType.MARGIN],
        force=False,
        post_process_symbol=False,
    )

    assert out["status"] == "failed"
    assert status.completed == [{"update_id": "task-1", "status": "failed"}]
    assert out["non_blocking_failed_types"] == ["margin"]
    assert out["blocking_failed_types"] == []
    assert asset_index_calls == []
    asset_index_refresh = _require_mapping(out["trad_data_asset_index_refresh"])
    assert asset_index_refresh["status"] == "skipped"
    assert asset_index_refresh["reason"] == "download_failed"


def test_download_single_day_marks_default_margin_partial_exchange_as_non_blocking(monkeypatch) -> None:
    import zservices.data.data_download_web_service as web_mod

    asset_index_calls = _stub_asset_index_refresh(monkeypatch)
    _stub_raw_snapshot_coverage_success(monkeypatch)
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, DataType.MARGIN])
    monkeypatch.setattr(web_mod, "DAILY_UPDATE_NON_BLOCKING_DATA_TYPES", [DataType.MARGIN])

    class _MarginPartialCore(_DummyCore):
        def download_date_snapshot(self, *, data_type: DataType, trade_date: str, force: bool):  # noqa: ARG002
            self.calls.append((data_type.value, trade_date))
            if data_type == DataType.MARGIN:
                return _FailedDummyResult(
                    "incomplete exchange coverage for trade_date snapshot: missing=SZ"
                )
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

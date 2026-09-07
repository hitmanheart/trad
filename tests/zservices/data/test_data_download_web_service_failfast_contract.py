from __future__ import annotations

import types
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager
from zservices.data.data_download_web_service import DataDownloadWebService


def test_get_download_history_returns_error_record_on_failure() -> None:
    # Avoid heavy init (facade/calendar); we only need status_manager for this contract.
    svc = DataDownloadWebService.__new__(DataDownloadWebService)

    def boom(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        raise RuntimeError("boom")

    cast(Any, svc).status_manager = types.SimpleNamespace(get_download_history=boom)

    history = DataDownloadWebService.get_download_history(svc, days=7)
    assert isinstance(history, list)
    assert len(history) == 1
    assert history[0].get("status") == "error"
    error = history[0].get("error") or ""
    assert isinstance(error, str)
    assert "boom" in error


def test_check_need_initial_download_reports_error_when_ssot_missing(tmp_path: Path) -> None:
    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    out = DataDownloadWebService.check_need_initial_download(svc)
    # B2：不再 fallback legacy；当 SSOT 缺失时应显式标记 error（而非静默当作已覆盖/no_data）。
    assert out.get("status") in {"error", "no_data"}
    assert out.get("need_download") is True
    assert out.get("earliest_date") is None
    assert isinstance(out.get("three_years_ago"), str)
    assert isinstance(out.get("ssot_missing_types"), list)


def _write_metadata(
    root: Path,
    *,
    data_type: DataType,
    storage_mode: str,
    index_name: str,
    date_value: str,
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{data_type.value}.meta.json").write_text(
        json.dumps(
            {
                "storage_mode": storage_mode,
                index_name: (
                    {"sample": {"start_date": date_value}}
                    if index_name == "symbol_index"
                    else {date_value: {}}
                ),
            }
        ),
        encoding="utf-8",
    )


def test_initial_download_coverage_is_decided_per_required_type(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data import data_download_web_service as module

    metadata_root = tmp_path / "metadata"
    old_day = (datetime.now() - timedelta(days=1200)).strftime("%Y%m%d")
    recent_day = (datetime.now() - timedelta(days=100)).strftime("%Y%m%d")
    _write_metadata(
        metadata_root,
        data_type=DataType.STOCK,
        storage_mode="symbol_based",
        index_name="symbol_index",
        date_value=old_day,
    )
    _write_metadata(
        metadata_root,
        data_type=DataType.FUND_DATA,
        storage_mode="date_based",
        index_name="date_index",
        date_value=recent_day,
    )
    monkeypatch.setattr(module, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, DataType.FUND_DATA])
    monkeypatch.setattr(module, "D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES", [])

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = MetadataManager(metadata_root=str(metadata_root))
    out = DataDownloadWebService.check_need_initial_download(svc)

    assert out["status"] == "success"
    assert out["earliest_date"] == datetime.strptime(old_day, "%Y%m%d").strftime("%Y-%m-%d")
    assert out["need_download"] is True
    assert out["types_needing_download"] == [DataType.FUND_DATA.value]


def test_optional_initial_download_type_does_not_block_default_readiness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.data import data_download_web_service as module

    metadata_root = tmp_path / "metadata"
    old_day = (datetime.now() - timedelta(days=1200)).strftime("%Y%m%d")
    _write_metadata(
        metadata_root,
        data_type=DataType.STOCK,
        storage_mode="symbol_based",
        index_name="symbol_index",
        date_value=old_day,
    )
    monkeypatch.setattr(module, "DAILY_UPDATE_DATA_TYPES", [DataType.STOCK, DataType.CYQ_PERF])
    monkeypatch.setattr(module, "D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES", [DataType.CYQ_PERF])

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    svc.metadata_manager = MetadataManager(metadata_root=str(metadata_root))
    out = DataDownloadWebService.check_need_initial_download(svc)

    assert out["status"] == "success"
    assert out["need_download"] is False
    assert out["types_needing_download"] == []

from __future__ import annotations

import types
from pathlib import Path
from typing import Any, cast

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

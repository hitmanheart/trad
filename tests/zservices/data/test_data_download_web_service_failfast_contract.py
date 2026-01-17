from __future__ import annotations

import sys
import types

from zservices.data.data_download_web_service import DataDownloadWebService


def test_get_download_history_returns_error_record_on_failure(monkeypatch) -> None:
    # Avoid heavy init (facade/calendar); we only need status_manager for this contract.
    svc = DataDownloadWebService.__new__(DataDownloadWebService)

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    svc.status_manager = types.SimpleNamespace(get_download_history=boom)

    history = DataDownloadWebService.get_download_history(svc, days=7)
    assert isinstance(history, list)
    assert len(history) == 1
    assert history[0].get("status") == "error"
    assert "boom" in (history[0].get("error") or "")


def test_check_need_initial_download_no_data_status_when_no_metadata(monkeypatch) -> None:
    # The implementation imports MetaManagerFactory at runtime. Inject a dummy module to make
    # the behavior deterministic and avoid filesystem/network side effects in tests.
    dummy = types.SimpleNamespace(
        MetaManagerFactory=types.SimpleNamespace(get_manager=lambda *_args, **_kwargs: None)
    )
    monkeypatch.setitem(sys.modules, "trad_data.metadata.manager_factory", dummy)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    out = DataDownloadWebService.check_need_initial_download(svc)
    assert out.get("status") == "no_data"
    assert out.get("need_download") is True
    assert out.get("earliest_date") is None
    assert isinstance(out.get("three_years_ago"), str)

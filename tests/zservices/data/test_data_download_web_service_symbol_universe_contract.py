from __future__ import annotations

import sys
import types

import pathlib

from share.types import DataType
from zservices.data.data_download_web_service import DataDownloadWebService


def _empty_glob(self: pathlib.Path, _pattern: str):
    return []


def test_resolve_symbols_failfast_when_universe_unavailable(monkeypatch) -> None:
    monkeypatch.delenv("ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS", raising=False)
    monkeypatch.setattr(pathlib.Path, "glob", _empty_glob, raising=True)

    dummy_factory_mod = types.SimpleNamespace(
        MetaManagerFactory=types.SimpleNamespace(get_manager=lambda *_a, **_k: None)
    )
    monkeypatch.setitem(sys.modules, "trad_data.metadata.manager_factory", dummy_factory_mod)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    snapshot_first = {DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL}

    # A symbol_based type that is not snapshot-first and not global/date based.
    out = svc._resolve_symbols_for_data_type(
        DataType.STOCK_TECHNICAL,
        snapshot_first_types=snapshot_first,
    )
    assert out is None


def test_resolve_symbols_allows_placeholder_when_enabled(monkeypatch) -> None:
    monkeypatch.setenv("ZSERVICES_ALLOW_PLACEHOLDER_SYMBOLS", "1")
    monkeypatch.setattr(pathlib.Path, "glob", _empty_glob, raising=True)

    dummy_factory_mod = types.SimpleNamespace(
        MetaManagerFactory=types.SimpleNamespace(get_manager=lambda *_a, **_k: None)
    )
    monkeypatch.setitem(sys.modules, "trad_data.metadata.manager_factory", dummy_factory_mod)

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    snapshot_first = {DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL}

    out = svc._resolve_symbols_for_data_type(
        DataType.STOCK_TECHNICAL,
        snapshot_first_types=snapshot_first,
    )
    assert out == ["000001.SZ"]

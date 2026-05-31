"""
文件路径：tests/unit/test_query_trad_data_asset_index_cli.py
文件名：test_query_trad_data_asset_index_cli.py
文件职责：保护 trad_data 资产索引查询 CLI 的 Mongo 优先与文件 SSOT 回退行为。
"""

from __future__ import annotations

import importlib.util
import types
from pathlib import Path
from typing import Any

import pytest


def _load_module() -> types.ModuleType:
    path = Path("tools/diagnostics/query_trad_data_asset_index.py")
    spec = importlib.util.spec_from_file_location("query_trad_data_asset_index", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_query_trad_data_asset_index_cli_uses_mongo_when_rows_exist(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: dict[str, Any] = {}

    class _FakeClient:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    client = _FakeClient()
    collection = object()

    def _fake_get_collection(**kwargs: object) -> tuple[_FakeClient, object]:
        calls["get_collection"] = kwargs
        return client, collection

    def _fake_query(**kwargs: object) -> list[dict[str, object]]:
        calls["query"] = kwargs
        return [
            {
                "storage_layer": "derived",
                "dataset": "stock_behavior",
                "partition": "daily",
                "trade_date": "20260519",
                "symbol": "",
                "relative_path": "derived/stock_behavior/daily/20260519_stock_behavior.csv",
            }
        ]

    def _fake_file_query(**_kwargs: object) -> list[dict[str, object]]:
        raise AssertionError("file fallback should not run when Mongo returns rows")

    monkeypatch.setattr(module, "get_trad_data_asset_index_collection", _fake_get_collection)
    monkeypatch.setattr(module, "query_trad_data_asset_index", _fake_query)
    monkeypatch.setattr(module, "query_trad_data_asset_index_from_files", _fake_file_query)

    code = module.main(["--dataset", "stock_behavior", "--trade-date", "2026-05-19", "--limit", "5"])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls["query"]["collection"] is collection
    assert calls["query"]["dataset"] == "stock_behavior"
    assert calls["query"]["trade_date"] == "2026-05-19"
    assert calls["query"]["limit"] == 5
    assert client.closed is True
    assert "source mongo" in captured
    assert "derived stock_behavior daily date=20260519" in captured


def test_query_trad_data_asset_index_cli_falls_back_to_file_when_mongo_empty(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: dict[str, Any] = {}

    class _FakeClient:
        def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr(module, "get_trad_data_asset_index_collection", lambda **_kwargs: (_FakeClient(), object()))
    monkeypatch.setattr(module, "query_trad_data_asset_index", lambda **_kwargs: [])

    def _fake_file_query(**kwargs: object) -> list[dict[str, object]]:
        calls["file_query"] = kwargs
        return [
            {
                "storage_layer": "raw",
                "dataset": "stock_daily",
                "partition": "daily",
                "trade_date": "20260519",
                "symbol": "",
                "relative_path": "raw/stock/stock_daily/daily/20260519_stock_daily.csv",
            }
        ]

    monkeypatch.setattr(module, "query_trad_data_asset_index_from_files", _fake_file_query)

    code = module.main(["--dataset", "stock_daily", "--raw-only"])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls["closed"] is True
    assert calls["file_query"]["include_raw"] is True
    assert calls["file_query"]["include_derived"] is False
    assert "source file" in captured
    assert "raw stock_daily daily date=20260519" in captured


def test_query_trad_data_asset_index_cli_file_only_skips_mongo(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()

    def _fake_get_collection(**_kwargs: object) -> None:
        raise AssertionError("Mongo should be skipped in file-only mode")

    monkeypatch.setattr(module, "get_trad_data_asset_index_collection", _fake_get_collection)
    monkeypatch.setattr(
        module,
        "query_trad_data_asset_index_from_files",
        lambda **_kwargs: [
            {
                "storage_layer": "derived",
                "dataset": "stock_behavior_manifest",
                "partition": "manifest",
                "trade_date": "20260519",
                "symbol": "",
                "relative_path": "derived/stock_behavior/manifest/20260519_stock_behavior_manifest.json",
            }
        ],
    )

    code = module.main(["--file-only", "--derived-only", "--dataset", "stock_behavior_manifest"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "source file" in captured
    assert "derived stock_behavior_manifest manifest date=20260519" in captured

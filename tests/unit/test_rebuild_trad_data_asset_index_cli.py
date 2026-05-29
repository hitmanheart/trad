"""
文件路径：tests/unit/test_rebuild_trad_data_asset_index_cli.py
文件名：test_rebuild_trad_data_asset_index_cli.py
文件职责：保护 trad_data 资产索引 CLI 默认 dry-run 与 reconcile 口径。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/rebuild_trad_data_asset_index.py")
    spec = importlib.util.spec_from_file_location("rebuild_trad_data_asset_index", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_rebuild_trad_data_asset_index_cli_defaults_to_dry_run(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    calls: dict[str, Any] = {}

    def _fake_rebuild(**kwargs: Any) -> dict[str, Any]:
        calls["rebuild"] = kwargs
        return {
            "source_root": "trad_data/unified",
            "collection": "trad_data_asset_index",
            "dry_run": bool(kwargs["dry_run"]),
            "scanned_files": 3,
            "indexed_files": 3,
            "upserted_count": 0,
        }

    monkeypatch.setattr(module, "rebuild_trad_data_asset_index", _fake_rebuild)

    code = module.main(["--limit", "3"])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls["rebuild"]["collection"] is None
    assert calls["rebuild"]["dry_run"] is True
    assert calls["rebuild"]["limit"] == 3
    assert "dry_run True" in captured
    assert "upserted_count 0" in captured


def test_rebuild_trad_data_asset_index_cli_write_mongo_opens_collection(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    calls: dict[str, Any] = {}

    class _FakeClient:
        def close(self) -> None:
            calls["closed"] = True

    collection = object()

    def _fake_get_collection(**kwargs: Any) -> tuple[_FakeClient, object]:
        calls["get_collection"] = kwargs
        return _FakeClient(), collection

    def _fake_rebuild(**kwargs: Any) -> dict[str, Any]:
        calls["rebuild"] = kwargs
        return {
            "source_root": "trad_data/unified",
            "collection": kwargs["collection_name"],
            "dry_run": bool(kwargs["dry_run"]),
            "scanned_files": 2,
            "indexed_files": 2,
            "upserted_count": 2,
        }

    monkeypatch.setattr(module, "get_trad_data_asset_index_collection", _fake_get_collection)
    monkeypatch.setattr(module, "rebuild_trad_data_asset_index", _fake_rebuild)

    code = module.main(["--write-mongo", "--collection", "demo_assets"])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls["get_collection"]["collection_name"] == "demo_assets"
    assert calls["rebuild"]["collection"] is collection
    assert calls["rebuild"]["dry_run"] is False
    assert calls["closed"] is True
    assert "collection demo_assets" in captured
    assert "upserted_count 2" in captured


def test_rebuild_trad_data_asset_index_cli_reconcile_returns_nonzero_on_mismatch(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())

    class _FakeClient:
        def close(self) -> None:
            pass

    monkeypatch.setattr(module, "get_trad_data_asset_index_collection", lambda **_kwargs: (_FakeClient(), object()))
    monkeypatch.setattr(
        module,
        "reconcile_trad_data_asset_index",
        lambda **_kwargs: {
            "status": "mismatch",
            "file_asset_count": 10,
            "mongo_asset_count": 8,
            "missing_in_mongo_count": 2,
            "stale_in_mongo_count": 0,
        },
    )

    code = module.main(["--reconcile"])
    captured = capsys.readouterr().out

    assert code == 1
    assert "reconcile_trad_data_asset_index mismatch" in captured
    assert "missing_in_mongo_count 2" in captured

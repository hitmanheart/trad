"""
文件路径：tests/unit/test_query_context_hub_index_cli.py
文件名：test_query_context_hub_index_cli.py
文件职责：保护 context_hub 查询 CLI 的 Mongo 优先与文件 SSOT 回退行为。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/query_context_hub_index.py")
    spec = importlib.util.spec_from_file_location("query_context_hub_index", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_query_context_hub_index_cli_uses_mongo_when_rows_exist(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(object, _load_module())
    calls: dict[str, object] = {}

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
                "topic": "review",
                "key": "review_case_pack",
                "exists": True,
                "required": True,
                "as_of_date": "2026-05-19",
                "snapshot_path": "runtime_data/review/review_case_pack_last.json",
            }
        ]

    def _fake_generate(**_kwargs: object) -> None:
        raise AssertionError("file fallback should not run when Mongo returns rows")

    monkeypatch.setattr(module, "get_context_hub_mongo_collection", _fake_get_collection)
    monkeypatch.setattr(module, "query_context_hub_mongo_index", _fake_query)
    monkeypatch.setattr(module, "generate_context_hub_manifest", _fake_generate)

    code = module.main(["--topic", "review", "--limit", "5"])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls["query"]["collection"] is collection
    assert calls["query"]["topic"] == "review"
    assert calls["query"]["limit"] == 5
    assert client.closed is True
    assert "source mongo" in captured
    assert "review review_case_pack exists required" in captured


def test_query_context_hub_index_cli_falls_back_to_file_when_mongo_empty(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(object, _load_module())
    calls: dict[str, object] = {}

    class _FakeClient:
        def close(self) -> None:
            calls["closed"] = True

    def _fake_get_collection(**_kwargs: object) -> tuple[_FakeClient, object]:
        return _FakeClient(), object()

    def _fake_query(**_kwargs: object) -> list[dict[str, object]]:
        return []

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        calls["generate"] = kwargs
        return {
            "assets": [
                {
                    "topic": "evaluation",
                    "key": "promotion_evidence",
                    "exists": False,
                    "required": True,
                    "as_of_date": "",
                    "snapshot_path": "runtime_data/promotion_evidence_last.json",
                    "summary": "正式晋级证据快照。",
                }
            ]
        }

    monkeypatch.setattr(module, "get_context_hub_mongo_collection", _fake_get_collection)
    monkeypatch.setattr(module, "query_context_hub_mongo_index", _fake_query)
    monkeypatch.setattr(module, "generate_context_hub_manifest", _fake_generate)

    code = module.main(["--missing-only"])
    captured = capsys.readouterr().out

    assert code == 0
    assert calls["generate"]["write"] is False
    assert calls["closed"] is True
    assert "source file" in captured
    assert "evaluation promotion_evidence missing required" in captured


def test_query_context_hub_index_cli_file_only_skips_mongo(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(object, _load_module())

    def _fake_get_collection(**_kwargs: object) -> None:
        raise AssertionError("Mongo should be skipped in file-only mode")

    def _fake_generate(**_kwargs: object) -> dict[str, object]:
        return {
            "assets": [
                {
                    "topic": "review",
                    "key": "review_memory",
                    "exists": True,
                    "required": True,
                    "as_of_date": "2026-05-19",
                    "snapshot_path": "runtime_data/review/review_memory_last.json",
                }
            ]
        }

    monkeypatch.setattr(module, "get_context_hub_mongo_collection", _fake_get_collection)
    monkeypatch.setattr(module, "generate_context_hub_manifest", _fake_generate)

    code = module.main(["--file-only", "--topic", "review"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "source file" in captured
    assert "review review_memory exists required" in captured

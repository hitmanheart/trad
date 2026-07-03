"""
文件路径：tests/unit/test_mirror_context_hub_to_mongo_cli.py
文件名：test_mirror_context_hub_to_mongo_cli.py
文件职责：保护 context_hub Mongo 镜像 CLI 的 dry-run 默认口径与显式写入开关。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Protocol, cast

import pytest


class _MirrorContextHubModule(Protocol):
    def main(self, argv: list[str] | None = None) -> int: ...

    def generate_context_hub_manifest(self, **kwargs: object) -> dict[str, object]: ...

    def get_context_hub_mongo_collection(self, **kwargs: object) -> tuple[object, object]: ...

    def mirror_context_hub_manifest_to_mongo(self, **kwargs: object) -> dict[str, object]: ...


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _load_module() -> _MirrorContextHubModule:
    path = Path("tools/diagnostics/mirror_context_hub_to_mongo.py")
    spec = importlib.util.spec_from_file_location("mirror_context_hub_to_mongo", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(_MirrorContextHubModule, module)


def test_mirror_context_hub_to_mongo_cli_defaults_to_dry_run(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: dict[str, object] = {}

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        calls["generate"] = kwargs
        return {"assets": [{"key": "review_case_pack"}], "topic_indexes": []}

    def _fake_mirror(**kwargs: object) -> dict[str, object]:
        calls["mirror"] = kwargs
        return {
            "collection": "context_hub_asset_index",
            "dry_run": bool(kwargs["dry_run"]),
            "asset_count": 1,
            "topic_count": 0,
            "upserted_count": 0,
        }

    monkeypatch.setattr(module, "generate_context_hub_manifest", _fake_generate)
    monkeypatch.setattr(module, "mirror_context_hub_manifest_to_mongo", _fake_mirror)

    code = module.main([])
    captured = capsys.readouterr().out

    assert code == 0
    assert _as_dict(calls["generate"])["write"] is False
    assert _as_dict(calls["mirror"])["dry_run"] is True
    assert "dry_run True" in captured
    assert "upserted_count 0" in captured
    assert "Mongo 只保存可重建索引元数据" in captured


def test_mirror_context_hub_to_mongo_cli_write_mongo_uses_collection(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    calls: dict[str, object] = {}

    class _FakeClient:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    collection = object()
    client = _FakeClient()

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        calls["generate"] = kwargs
        return {"assets": [], "topic_indexes": []}

    def _fake_get_collection(**kwargs: object) -> tuple[_FakeClient, object]:
        calls["get_collection"] = kwargs
        return client, collection

    def _fake_mirror(**kwargs: object) -> dict[str, object]:
        calls["mirror"] = kwargs
        return {
            "collection": kwargs["collection_name"],
            "dry_run": bool(kwargs["dry_run"]),
            "asset_count": 0,
            "topic_count": 0,
            "upserted_count": 0,
        }

    monkeypatch.setattr(module, "generate_context_hub_manifest", _fake_generate)
    monkeypatch.setattr(module, "get_context_hub_mongo_collection", _fake_get_collection)
    monkeypatch.setattr(module, "mirror_context_hub_manifest_to_mongo", _fake_mirror)

    code = module.main(["--write-mongo", "--collection", "demo_index", "--write-context-hub"])
    captured = capsys.readouterr().out

    assert code == 0
    assert _as_dict(calls["generate"])["write"] is True
    assert _as_dict(calls["get_collection"])["collection_name"] == "demo_index"
    assert _as_dict(calls["mirror"])["collection"] is collection
    assert _as_dict(calls["mirror"])["dry_run"] is False
    assert client.closed is True
    assert "collection demo_index" in captured
    assert "dry_run False" in captured

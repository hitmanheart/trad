"""
文件路径：tests/unit/test_context_hub_mongo_index_service.py
文件名：test_context_hub_mongo_index_service.py
文件职责：保护 context_hub Mongo 镜像索引只保存可重建元数据，不复制正式 JSON 正文。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import get_type_hints

from zservices.preflight.context_hub_mongo.index_service import (
    ContextHubMongoDocument,
    ContextHubMongoMirrorPayload,
    ContextHubMongoQueryRow,
    IndexKeys,
    build_context_hub_mongo_documents,
    mirror_context_hub_manifest_to_mongo,
    query_context_hub_mongo_index,
)


class _FakeCollection:
    def __init__(self) -> None:
        self.indexes: list[tuple[IndexKeys, dict[str, object]]] = []
        self.docs: dict[str, dict[str, object]] = {}

    def create_index(self, keys: IndexKeys, **kwargs: object) -> None:
        self.indexes.append((keys, kwargs))

    def replace_one(
        self, filter: Mapping[str, object], replacement: Mapping[str, object], *, upsert: bool = False
    ) -> None:
        assert upsert is True
        self.docs[str(filter["_id"])] = dict(replacement)

    def find(
        self, filter: Mapping[str, object], projection: Mapping[str, object] | None = None
    ) -> list[Mapping[str, object]]:
        return []


def _manifest() -> dict[str, object]:
    return {
        "generated_at": "2026-05-20T01:00:00+00:00",
        "status": "ok",
        "input_root": "runtime_data",
        "as_of_date": "2026-05-19",
        "assets": [
            {
                "key": "review_case_pack",
                "topic": "review",
                "priority": 10,
                "required": True,
                "exists": True,
                "snapshot_path": "runtime_data/review/review_case_pack_last.json",
                "history_dir": "runtime_data/review/review_case_pack_history",
                "summary": "统一复盘案卷正式快照。",
                "as_of_date": "2026-05-19",
                "window_end": "2026-05-19",
                "updated_at": "2026-05-20T01:00:00+00:00",
                "payload_kind": "object",
                "file_size_bytes": 128,
                "tags": ["review", "formal"],
                "upstream_ssot": ["review_case_pack"],
                "rootcause_layers": ["cognitive_review"],
                "payload": {"must_not_copy": True},
            }
        ],
        "topic_indexes": [
            {
                "topic": "review",
                "summary": "复盘资产",
                "index_path": "runtime_data/context_hub/review/review_index_last.json",
                "asset_count": 1,
                "available_asset_count": 1,
                "latest_asset_updated_at": "2026-05-20T01:00:00+00:00",
            }
        ],
    }


def test_build_context_hub_mongo_documents_keeps_metadata_only() -> None:
    docs = build_context_hub_mongo_documents(_manifest())

    assert len(docs) == 2
    asset_doc = next(item for item in docs if item["kind"] == "asset")
    assert asset_doc["_id"] == "runtime_data:review_case_pack"
    assert asset_doc["snapshot_path"] == "runtime_data/review/review_case_pack_last.json"
    assert asset_doc["source_of_truth"] == "runtime_data_context_hub_files"
    assert asset_doc["mongo_role"] == "rebuildable_query_index"
    assert asset_doc["behavior_changed"] is False
    assert asset_doc["formal_consumer_changed"] is False
    assert "payload" not in asset_doc
    assert "must_not_copy" not in str(asset_doc)


def test_context_hub_mongo_public_functions_expose_typed_payload_contracts() -> None:
    assert get_type_hints(build_context_hub_mongo_documents)["return"] == list[ContextHubMongoDocument]
    assert get_type_hints(query_context_hub_mongo_index)["return"] == list[ContextHubMongoQueryRow]
    assert get_type_hints(mirror_context_hub_manifest_to_mongo)["return"] is ContextHubMongoMirrorPayload


def test_mirror_context_hub_manifest_to_mongo_supports_dry_run() -> None:
    collection = _FakeCollection()

    result = mirror_context_hub_manifest_to_mongo(
        manifest=_manifest(),
        collection=collection,
        dry_run=True,
    )

    assert result["dry_run"] is True
    assert result["asset_count"] == 1
    assert result["topic_count"] == 1
    assert result["upserted_count"] == 0
    assert collection.docs == {}
    assert collection.indexes == []


def test_mirror_context_hub_manifest_to_mongo_upserts_rebuildable_index_docs() -> None:
    collection = _FakeCollection()

    result = mirror_context_hub_manifest_to_mongo(
        manifest=_manifest(),
        collection=collection,
        collection_name="demo_context_hub_asset_index",
        dry_run=False,
    )

    assert result["collection"] == "demo_context_hub_asset_index"
    assert result["upserted_count"] == 2
    assert len(collection.indexes) == 3
    assert sorted(collection.docs) == ["runtime_data:review_case_pack", "runtime_data:topic:review"]
    assert collection.docs["runtime_data:topic:review"]["asset_count"] == 1

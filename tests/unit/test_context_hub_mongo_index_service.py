"""
文件路径：tests/unit/test_context_hub_mongo_index_service.py
文件名：test_context_hub_mongo_index_service.py
文件职责：保护 context_hub Mongo 镜像索引只保存可重建元数据，不复制正式 JSON 正文。
"""

from __future__ import annotations

from typing import Any

import zservices.preflight.context_hub_mongo.index_service as index_service
import zservices.preflight.context_hub_mongo_index_service as top_level_shim
from zservices.preflight.context_hub_mongo.index_service import (
    build_context_hub_mongo_documents,
    mirror_context_hub_manifest_to_mongo,
)


class _FakeCollection:
    def __init__(self) -> None:
        self.indexes: list[Any] = []
        self.docs: dict[str, dict[str, Any]] = {}

    def create_index(self, keys: Any, **kwargs: Any) -> None:
        self.indexes.append((keys, kwargs))

    def replace_one(self, filter: dict[str, Any], replacement: dict[str, Any], *, upsert: bool = False) -> None:
        assert upsert is True
        self.docs[str(filter["_id"])] = replacement

    def find(self, filter: dict[str, Any], projection: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        return []


def _manifest() -> dict[str, Any]:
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


def test_context_hub_mongo_shim_preserves_canonical_import_surface() -> None:
    assert top_level_shim.build_context_hub_mongo_documents is index_service.build_context_hub_mongo_documents
    assert top_level_shim.mirror_context_hub_manifest_to_mongo is index_service.mirror_context_hub_manifest_to_mongo
    assert top_level_shim.query_context_hub_mongo_index is index_service.query_context_hub_mongo_index

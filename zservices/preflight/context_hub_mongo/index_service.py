"""
文件路径：zservices/preflight/context_hub_mongo/index_service.py
文件名：index_service.py
文件职责：
- 将 context_hub 文件索引镜像到 MongoDB，作为可重建查询索引；
- 只保存资产描述与原始文件路径，不复制正式 JSON 正文；
- 不改变 runtime_data/reports 的 SSOT、latest/history/manifest 或正式消费者。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict, cast

DEFAULT_CONTEXT_HUB_MONGO_COLLECTION = "context_hub_asset_index"
SCHEMA_VERSION = "context_hub_mongo_asset_index_v1"
IndexKeys = str | list[tuple[str, int]]
MongoResult = object


class ContextHubMongoAssetDocument(TypedDict):
    _id: str
    schema_version: str
    kind: Literal["asset"]
    key: str
    topic: str
    priority: int
    required: bool
    exists: bool
    snapshot_path: str
    history_dir: str
    summary: str
    as_of_date: str
    window_end: str
    updated_at: str
    payload_kind: str
    file_size_bytes: int
    tags: list[str]
    upstream_ssot: list[str]
    rootcause_layers: list[str]
    input_root: str
    manifest_as_of_date: str
    manifest_generated_at: str
    manifest_status: str
    source_of_truth: str
    mongo_role: str
    behavior_changed: bool
    formal_consumer_changed: bool


class ContextHubMongoTopicDocument(TypedDict):
    _id: str
    schema_version: str
    kind: Literal["topic"]
    topic: str
    summary: str
    index_path: str
    asset_count: int
    available_asset_count: int
    latest_asset_updated_at: str
    input_root: str
    manifest_as_of_date: str
    manifest_generated_at: str
    manifest_status: str
    source_of_truth: str
    mongo_role: str
    behavior_changed: bool
    formal_consumer_changed: bool


ContextHubMongoDocument = ContextHubMongoAssetDocument | ContextHubMongoTopicDocument


class ContextHubMongoQueryRow(TypedDict, total=False):
    kind: str
    key: str
    topic: str
    exists: bool
    required: bool
    as_of_date: str
    window_end: str
    updated_at: str
    snapshot_path: str
    history_dir: str
    summary: str
    tags: list[str]
    upstream_ssot: list[str]
    rootcause_layers: list[str]
    manifest_as_of_date: str
    manifest_status: str
    source_of_truth: str
    mongo_role: str
    formal_consumer_changed: bool


class ContextHubMongoMirrorPayload(TypedDict):
    schema_version: str
    collection: str
    dry_run: bool
    asset_count: int
    topic_count: int
    upserted_count: int
    mongo_role: str
    source_of_truth: str
    behavior_changed: bool
    formal_consumer_changed: bool


class _MongoCollection(Protocol):
    def create_index(self, keys: IndexKeys, **kwargs: object) -> MongoResult: ...

    def replace_one(
        self, filter: Mapping[str, object], replacement: Mapping[str, object], *, upsert: bool = False
    ) -> MongoResult: ...

    def find(
        self, filter: Mapping[str, object], projection: Mapping[str, object] | None = None
    ) -> Iterable[Mapping[str, object]]: ...


class _MongoDatabase(Protocol):
    def __getitem__(self, collection_name: str) -> _MongoCollection: ...


class _MongoClient(Protocol):
    def __getitem__(self, db_name: str) -> _MongoDatabase: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class ContextHubMongoMirrorResult:
    schema_version: str
    collection: str
    dry_run: bool
    asset_count: int
    topic_count: int
    upserted_count: int
    mongo_role: str = "rebuildable_query_index"
    source_of_truth: str = "runtime_data_context_hub_files"

    def to_dict(self) -> ContextHubMongoMirrorPayload:
        return {
            "schema_version": self.schema_version,
            "collection": self.collection,
            "dry_run": self.dry_run,
            "asset_count": self.asset_count,
            "topic_count": self.topic_count,
            "upserted_count": self.upserted_count,
            "mongo_role": self.mongo_role,
            "source_of_truth": self.source_of_truth,
            "behavior_changed": False,
            "formal_consumer_changed": False,
        }


def _str_list(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _asset_document(*, manifest: Mapping[str, object], asset: Mapping[str, object]) -> ContextHubMongoAssetDocument:
    key = str(asset.get("key") or "")
    input_root = str(manifest.get("input_root") or "")
    snapshot_path = str(asset.get("snapshot_path") or "")
    topic = str(asset.get("topic") or "")
    document_id = f"{input_root}:{key}"
    return {
        "_id": document_id,
        "schema_version": SCHEMA_VERSION,
        "kind": "asset",
        "key": key,
        "topic": topic,
        "priority": _int_or_zero(asset.get("priority")),
        "required": bool(asset.get("required")),
        "exists": bool(asset.get("exists")),
        "snapshot_path": snapshot_path,
        "history_dir": str(asset.get("history_dir") or ""),
        "summary": str(asset.get("summary") or ""),
        "as_of_date": str(asset.get("as_of_date") or ""),
        "window_end": str(asset.get("window_end") or ""),
        "updated_at": str(asset.get("updated_at") or ""),
        "payload_kind": str(asset.get("payload_kind") or ""),
        "file_size_bytes": _int_or_zero(asset.get("file_size_bytes")),
        "tags": _str_list(asset.get("tags")),
        "upstream_ssot": _str_list(asset.get("upstream_ssot")),
        "rootcause_layers": _str_list(asset.get("rootcause_layers")),
        "input_root": input_root,
        "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
        "manifest_generated_at": str(manifest.get("generated_at") or ""),
        "manifest_status": str(manifest.get("status") or ""),
        "source_of_truth": "runtime_data_context_hub_files",
        "mongo_role": "rebuildable_query_index",
        "behavior_changed": False,
        "formal_consumer_changed": False,
    }


def _dict_items(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        return int(value or "0")
    return 0


def _topic_document(
    *, manifest: Mapping[str, object], topic_index: Mapping[str, object]
) -> ContextHubMongoTopicDocument:
    topic = str(topic_index.get("topic") or "")
    input_root = str(manifest.get("input_root") or "")
    document_id = f"{input_root}:topic:{topic}"
    return {
        "_id": document_id,
        "schema_version": SCHEMA_VERSION,
        "kind": "topic",
        "topic": topic,
        "summary": str(topic_index.get("summary") or ""),
        "index_path": str(topic_index.get("index_path") or ""),
        "asset_count": _int_or_zero(topic_index.get("asset_count")),
        "available_asset_count": _int_or_zero(topic_index.get("available_asset_count")),
        "latest_asset_updated_at": str(topic_index.get("latest_asset_updated_at") or ""),
        "input_root": input_root,
        "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
        "manifest_generated_at": str(manifest.get("generated_at") or ""),
        "manifest_status": str(manifest.get("status") or ""),
        "source_of_truth": "runtime_data_context_hub_files",
        "mongo_role": "rebuildable_query_index",
        "behavior_changed": False,
        "formal_consumer_changed": False,
    }


def build_context_hub_mongo_documents(manifest: Mapping[str, object]) -> list[ContextHubMongoDocument]:
    """Build Mongo index documents from an existing context_hub manifest."""
    assets = _dict_items(manifest.get("assets"))
    topic_indexes = _dict_items(manifest.get("topic_indexes"))

    documents: list[ContextHubMongoDocument] = []
    for asset in assets:
        documents.append(_asset_document(manifest=manifest, asset=asset))
    for topic_index in topic_indexes:
        documents.append(_topic_document(manifest=manifest, topic_index=topic_index))
    return documents


def query_context_hub_mongo_index(
    *,
    collection: _MongoCollection,
    topic: str | None = None,
    key: str | None = None,
    exists: bool | None = None,
    kind: str = "asset",
    limit: int = 50,
) -> list[ContextHubMongoQueryRow]:
    """Query context_hub Mongo index documents without reading source JSON payloads."""
    query: dict[str, object] = {"kind": str(kind or "asset")}
    if topic:
        query["topic"] = str(topic)
    if key:
        query["key"] = str(key)
    if exists is not None:
        query["exists"] = bool(exists)

    projection = {
        "_id": 0,
        "kind": 1,
        "key": 1,
        "topic": 1,
        "exists": 1,
        "required": 1,
        "as_of_date": 1,
        "window_end": 1,
        "updated_at": 1,
        "snapshot_path": 1,
        "history_dir": 1,
        "summary": 1,
        "tags": 1,
        "upstream_ssot": 1,
        "rootcause_layers": 1,
        "manifest_as_of_date": 1,
        "manifest_status": 1,
        "source_of_truth": 1,
        "mongo_role": 1,
        "formal_consumer_changed": 1,
    }
    cursor = collection.find(query, projection)
    rows = [cast(ContextHubMongoQueryRow, dict(item)) for item in cursor]
    rows.sort(
        key=lambda item: (
            str(item.get("topic") or ""),
            _int_or_zero(item.get("priority")),
            str(item.get("key") or ""),
        )
    )
    return rows[: max(0, int(limit))]


def mirror_context_hub_manifest_to_mongo(
    *,
    manifest: Mapping[str, object],
    collection: _MongoCollection,
    collection_name: str = DEFAULT_CONTEXT_HUB_MONGO_COLLECTION,
    dry_run: bool = False,
) -> ContextHubMongoMirrorPayload:
    """Mirror context_hub metadata into Mongo as a rebuildable query index."""
    documents = build_context_hub_mongo_documents(manifest)
    asset_count = sum(1 for item in documents if item.get("kind") == "asset")
    topic_count = sum(1 for item in documents if item.get("kind") == "topic")

    upserted_count = 0
    if not dry_run:
        collection.create_index([("kind", 1), ("topic", 1), ("exists", 1)])
        collection.create_index([("kind", 1), ("key", 1)], unique=False)
        collection.create_index([("manifest_as_of_date", -1), ("updated_at", -1)])
        for document in documents:
            collection.replace_one({"_id": document["_id"]}, document, upsert=True)
            upserted_count += 1

    return ContextHubMongoMirrorResult(
        schema_version=SCHEMA_VERSION,
        collection=collection_name,
        dry_run=dry_run,
        asset_count=asset_count,
        topic_count=topic_count,
        upserted_count=upserted_count,
    ).to_dict()


def get_context_hub_mongo_collection(
    *,
    mongo_uri: str | None = None,
    db_name: str | None = None,
    collection_name: str = DEFAULT_CONTEXT_HUB_MONGO_COLLECTION,
) -> tuple[_MongoClient, _MongoCollection]:
    """Create a Mongo client and return the target collection."""
    from pymongo import MongoClient

    from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, resolve_mongo_db_name, resolve_mongo_uri

    resolved_uri = mongo_uri or resolve_mongo_uri(default=DEFAULT_MONGO_URI)
    resolved_db_name = db_name or resolve_mongo_db_name(default="trading_system")
    client = cast(_MongoClient, MongoClient(resolved_uri))
    collection = client[resolved_db_name][collection_name]
    return client, collection


__all__ = [
    "DEFAULT_CONTEXT_HUB_MONGO_COLLECTION",
    "SCHEMA_VERSION",
    "ContextHubMongoAssetDocument",
    "ContextHubMongoDocument",
    "ContextHubMongoMirrorPayload",
    "ContextHubMongoQueryRow",
    "ContextHubMongoTopicDocument",
    "build_context_hub_mongo_documents",
    "get_context_hub_mongo_collection",
    "mirror_context_hub_manifest_to_mongo",
    "query_context_hub_mongo_index",
]

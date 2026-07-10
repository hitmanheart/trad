"""
文件路径：zservices/data/trad_data_asset_index/index_service.py
文件名：index_service.py
文件职责：
- 作为 trad_data 文件资产可重建查询索引的 canonical 子域入口；
- 为 trad_data/unified/raw 与派生层生成 Mongo 可重建资产索引；
- 只保存路径、日期、symbol、大小、更新时间等元数据，不复制行情/特征正文；
- 文件系统仍是数据 SSOT，Mongo 只作为查询加速与缺口诊断索引。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, cast

DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION = "trad_data_asset_index"
SCHEMA_VERSION = "trad_data_asset_index_v1"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _MongoCollection(Protocol):
    def create_index(self, keys: object, **kwargs: object) -> object: ...

    def replace_one(self, filter: Mapping[str, object], replacement: Mapping[str, object], *, upsert: bool = False) -> object: ...

    def count_documents(self, filter: Mapping[str, object]) -> int: ...

    def find(self, filter: Mapping[str, object], projection: Mapping[str, object] | None = None) -> Iterable[object]: ...

    def delete_many(self, filter: Mapping[str, object]) -> object: ...


class _MongoDatabase(Protocol):
    def __getitem__(self, name: str) -> _MongoCollection: ...


class _MongoClientLike(Protocol):
    def __getitem__(self, name: str) -> _MongoDatabase: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class TradDataAssetIndexResult:
    schema_version: str
    collection: str
    dry_run: bool
    scanned_files: int
    indexed_files: int
    upserted_count: int
    source_root: str

    def to_dict(self) -> JsonDict:
        return {
            "schema_version": self.schema_version,
            "collection": self.collection,
            "dry_run": self.dry_run,
            "scanned_files": self.scanned_files,
            "indexed_files": self.indexed_files,
            "upserted_count": self.upserted_count,
            "source_root": self.source_root,
            "source_of_truth": "trad_data_unified_files",
            "mongo_role": "rebuildable_query_index",
            "formal_consumer_changed": False,
        }


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _mtime_iso(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
    except (OSError, ValueError, OverflowError):
        return ""


def _normalize_path(path: Path) -> str:
    return path.as_posix()


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _date_from_name(name: str) -> str:
    prefix = str(name).split("_", 1)[0]
    return prefix if len(prefix) == 8 and prefix.isdigit() else ""


def _normalize_trade_date(value: str) -> str:
    s = str(value or "").strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    raise ValueError(f"invalid_trade_date:{value!r}")


def _symbol_from_name(name: str, suffix: str) -> str:
    if not name.endswith(suffix):
        return ""
    symbol = name[: -len(suffix)]
    return symbol if "." in symbol else ""


def _classify_asset(path: Path, *, unified_root: Path) -> dict[str, str]:
    rel = path.relative_to(unified_root)
    parts = rel.parts
    rel_posix = rel.as_posix()
    name = path.name
    base = {
        "relative_path": rel_posix,
        "storage_layer": parts[0] if parts else "",
        "domain": parts[1] if len(parts) > 1 else "",
        "dataset": parts[2] if len(parts) > 2 else "",
        "partition": parts[3] if len(parts) > 3 else "",
        "trade_date": "",
        "symbol": "",
    }
    if rel_posix.startswith("derived/stock_behavior/daily/"):
        base.update(
            {
                "domain": "derived",
                "dataset": "stock_behavior",
                "partition": "daily",
                "trade_date": _date_from_name(name),
            }
        )
    elif rel_posix.startswith("derived/stock_behavior/manifest/"):
        base.update(
            {
                "domain": "derived",
                "dataset": "stock_behavior_manifest",
                "partition": "manifest",
                "trade_date": _date_from_name(name),
            }
        )
    elif "/daily/" in rel_posix or "\\daily\\" in str(rel):
        base["trade_date"] = _date_from_name(name)
    elif "/symbol/" in rel_posix or "\\symbol\\" in str(rel):
        stem_suffix = "_" + base["dataset"] + path.suffix
        base["symbol"] = _symbol_from_name(name, stem_suffix)
    elif base["dataset"] == "basic":
        base["trade_date"] = _date_from_name(name.replace("stock_basic_", ""))
    return base


def build_trad_data_asset_documents(
    *,
    unified_root: str | Path = Path("trad_data") / "unified",
    include_raw: bool = True,
    include_derived: bool = True,
    limit: int | None = None,
) -> JsonRows:
    root = Path(unified_root)
    scan_roots: list[Path] = []
    if include_raw:
        scan_roots.append(root / "raw")
    if include_derived:
        scan_roots.append(root / "derived")

    documents: JsonRows = []
    generated_at = _utc_now_iso()
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in scan_root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".csv", ".json"}:
                continue
            info = _classify_asset(path, unified_root=root)
            rel_path = str(info["relative_path"])
            try:
                size = int(path.stat().st_size)
            except OSError:
                size = 0
            document: JsonDict = {
                "_id": rel_path,
                "schema_version": SCHEMA_VERSION,
                "kind": "trad_data_asset",
                "path": _normalize_path(path),
                "relative_path": rel_path,
                "storage_layer": str(info["storage_layer"]),
                "domain": str(info["domain"]),
                "dataset": str(info["dataset"]),
                "partition": str(info["partition"]),
                "trade_date": str(info["trade_date"]),
                "symbol": str(info["symbol"]),
                "extension": path.suffix.lower(),
                "file_size_bytes": size,
                "updated_at": _mtime_iso(path),
                "indexed_at": generated_at,
                "source_of_truth": "trad_data_unified_files",
                "mongo_role": "rebuildable_query_index",
                "formal_consumer_changed": False,
            }
            documents.append(document)
            if limit is not None and len(documents) >= int(limit):
                return documents
    return documents


def list_trad_data_asset_paths_for_trade_date(
    *,
    trade_date: str,
    unified_root: str | Path = Path("trad_data") / "unified",
    include_raw: bool = True,
    include_derived: bool = True,
) -> list[Path]:
    root = Path(unified_root)
    ymd = _normalize_trade_date(trade_date)
    scan_roots: list[Path] = []
    if include_raw:
        scan_roots.append(root / "raw")
    if include_derived:
        scan_roots.append(root / "derived")
    paths: list[Path] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in scan_root.rglob(f"{ymd}*.csv"):
            if path.is_file():
                paths.append(path)
        for path in scan_root.rglob(f"{ymd}*.json"):
            if path.is_file():
                paths.append(path)
        for path in scan_root.rglob(f"*_{ymd}.csv"):
            if path.is_file():
                paths.append(path)
        for path in scan_root.rglob(f"*_{ymd}.json"):
            if path.is_file():
                paths.append(path)
    return sorted(set(paths), key=lambda p: p.as_posix())


def build_trad_data_asset_document_for_path(
    *,
    path: str | Path,
    unified_root: str | Path = Path("trad_data") / "unified",
    indexed_at: str | None = None,
) -> JsonDict:
    root = Path(unified_root)
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        raise FileNotFoundError(str(file_path))
    if file_path.suffix.lower() not in {".csv", ".json"}:
        raise ValueError(f"unsupported_trad_data_asset_extension:{file_path.suffix}")
    info = _classify_asset(file_path, unified_root=root)
    rel_path = str(info["relative_path"])
    try:
        size = int(file_path.stat().st_size)
    except OSError:
        size = 0
    return {
        "_id": rel_path,
        "schema_version": SCHEMA_VERSION,
        "kind": "trad_data_asset",
        "path": _normalize_path(file_path),
        "relative_path": rel_path,
        "storage_layer": str(info["storage_layer"]),
        "domain": str(info["domain"]),
        "dataset": str(info["dataset"]),
        "partition": str(info["partition"]),
        "trade_date": str(info["trade_date"]),
        "symbol": str(info["symbol"]),
        "extension": file_path.suffix.lower(),
        "file_size_bytes": size,
        "updated_at": _mtime_iso(file_path),
        "indexed_at": str(indexed_at or _utc_now_iso()),
        "source_of_truth": "trad_data_unified_files",
        "mongo_role": "rebuildable_query_index",
        "formal_consumer_changed": False,
    }


def ensure_trad_data_asset_index_indexes(collection: _MongoCollection) -> None:
    collection.create_index([("storage_layer", 1), ("domain", 1), ("dataset", 1), ("partition", 1)])
    collection.create_index([("trade_date", -1), ("dataset", 1)])
    collection.create_index([("symbol", 1), ("dataset", 1)])
    collection.create_index([("updated_at", -1)])


def upsert_trad_data_asset_index_for_paths(
    *,
    collection: _MongoCollection,
    paths: list[str | Path],
    unified_root: str | Path = Path("trad_data") / "unified",
    collection_name: str = DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
) -> JsonDict:
    ensure_trad_data_asset_index_indexes(collection)
    indexed_at = _utc_now_iso()
    documents: JsonRows = []
    skipped_paths: list[str] = []
    for item in paths:
        try:
            documents.append(
                build_trad_data_asset_document_for_path(
                    path=item,
                    unified_root=unified_root,
                    indexed_at=indexed_at,
                )
            )
        except (FileNotFoundError, ValueError, OSError) as exc:
            skipped_paths.append(f"{Path(item).as_posix()}:{type(exc).__name__}")
    upserted_count = 0
    for document in documents:
        collection.replace_one({"_id": document["_id"]}, document, upsert=True)
        upserted_count += 1
    return {
        "schema_version": SCHEMA_VERSION,
        "collection": str(collection_name),
        "status": "ok" if not skipped_paths else "partial",
        "source_root": Path(unified_root).as_posix(),
        "requested_paths": int(len(paths)),
        "indexed_files": int(len(documents)),
        "upserted_count": int(upserted_count),
        "skipped_paths": skipped_paths[:20],
        "source_of_truth": "trad_data_unified_files",
        "mongo_role": "rebuildable_query_index",
        "formal_consumer_changed": False,
    }


def upsert_trad_data_asset_index_for_trade_date(
    *,
    collection: _MongoCollection,
    trade_date: str,
    unified_root: str | Path = Path("trad_data") / "unified",
    collection_name: str = DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
    include_raw: bool = True,
    include_derived: bool = True,
) -> JsonDict:
    paths = list_trad_data_asset_paths_for_trade_date(
        trade_date=trade_date,
        unified_root=unified_root,
        include_raw=include_raw,
        include_derived=include_derived,
    )
    result = upsert_trad_data_asset_index_for_paths(
        collection=collection,
        paths=list(cast(list[str | Path], paths)),
        unified_root=unified_root,
        collection_name=collection_name,
    )
    result.update(
        {
            "trade_date": _normalize_trade_date(trade_date),
            "include_raw": bool(include_raw),
            "include_derived": bool(include_derived),
        }
    )
    return result


def rebuild_trad_data_asset_index(
    *,
    collection: _MongoCollection | None,
    unified_root: str | Path = Path("trad_data") / "unified",
    collection_name: str = DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
    include_raw: bool = True,
    include_derived: bool = True,
    dry_run: bool = True,
    limit: int | None = None,
) -> JsonDict:
    documents = build_trad_data_asset_documents(
        unified_root=unified_root,
        include_raw=include_raw,
        include_derived=include_derived,
        limit=limit,
    )
    upserted_count = 0
    if not dry_run:
        if collection is None:
            raise ValueError("collection is required when dry_run=False")
        ensure_trad_data_asset_index_indexes(collection)
        for document in documents:
            collection.replace_one({"_id": document["_id"]}, document, upsert=True)
            upserted_count += 1
    return TradDataAssetIndexResult(
        schema_version=SCHEMA_VERSION,
        collection=collection_name,
        dry_run=dry_run,
        scanned_files=len(documents),
        indexed_files=len(documents),
        upserted_count=upserted_count,
        source_root=Path(unified_root).as_posix(),
    ).to_dict()


def reconcile_trad_data_asset_index(
    *,
    collection: _MongoCollection,
    unified_root: str | Path = Path("trad_data") / "unified",
    include_raw: bool = True,
    include_derived: bool = True,
    limit: int | None = None,
) -> JsonDict:
    docs = build_trad_data_asset_documents(
        unified_root=unified_root,
        include_raw=include_raw,
        include_derived=include_derived,
        limit=limit,
    )
    expected_ids = {str(doc["_id"]) for doc in docs}
    existing_rows = [_json_dict(row) for row in collection.find({"kind": "trad_data_asset"}, {"_id": 1})]
    existing_ids = {str(row.get("_id") or "") for row in existing_rows if str(row.get("_id") or "")}
    missing_in_mongo = sorted(expected_ids - existing_ids)
    stale_in_mongo = sorted(existing_ids - expected_ids)
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "ok" if not missing_in_mongo and not stale_in_mongo else "mismatch",
        "file_asset_count": len(expected_ids),
        "mongo_asset_count": len(existing_ids),
        "missing_in_mongo_count": len(missing_in_mongo),
        "stale_in_mongo_count": len(stale_in_mongo),
        "missing_in_mongo_samples": missing_in_mongo[:20],
        "stale_in_mongo_samples": stale_in_mongo[:20],
        "source_of_truth": "trad_data_unified_files",
        "formal_consumer_changed": False,
    }


def _query_filter(
    *,
    storage_layer: str | None = None,
    domain: str | None = None,
    dataset: str | None = None,
    partition: str | None = None,
    trade_date: str | None = None,
    symbol: str | None = None,
) -> JsonDict:
    query: JsonDict = {"kind": "trad_data_asset"}
    for key, value in {
        "storage_layer": storage_layer,
        "domain": domain,
        "dataset": dataset,
        "partition": partition,
        "symbol": symbol,
    }.items():
        text = str(value or "").strip()
        if text:
            query[key] = text
    if trade_date:
        query["trade_date"] = _normalize_trade_date(trade_date)
    return query


def _filter_documents(
    docs: JsonRows,
    *,
    storage_layer: str | None = None,
    domain: str | None = None,
    dataset: str | None = None,
    partition: str | None = None,
    trade_date: str | None = None,
    symbol: str | None = None,
) -> JsonRows:
    query = _query_filter(
        storage_layer=storage_layer,
        domain=domain,
        dataset=dataset,
        partition=partition,
        trade_date=trade_date,
        symbol=symbol,
    )
    return [doc for doc in docs if all(doc.get(key) == value for key, value in query.items())]


def query_trad_data_asset_index(
    *,
    collection: _MongoCollection,
    storage_layer: str | None = None,
    domain: str | None = None,
    dataset: str | None = None,
    partition: str | None = None,
    trade_date: str | None = None,
    symbol: str | None = None,
    limit: int = 20,
) -> JsonRows:
    query = _query_filter(
        storage_layer=storage_layer,
        domain=domain,
        dataset=dataset,
        partition=partition,
        trade_date=trade_date,
        symbol=symbol,
    )
    projection = {
        "_id": 1,
        "relative_path": 1,
        "storage_layer": 1,
        "domain": 1,
        "dataset": 1,
        "partition": 1,
        "trade_date": 1,
        "symbol": 1,
        "file_size_bytes": 1,
        "updated_at": 1,
        "indexed_at": 1,
        "source_of_truth": 1,
        "formal_consumer_changed": 1,
    }
    rows = [_json_dict(row) for row in collection.find(query, projection)]
    rows.sort(
        key=lambda row: (
            str(row.get("trade_date") or ""),
            str(row.get("dataset") or ""),
            str(row.get("relative_path") or row.get("_id") or ""),
        ),
        reverse=True,
    )
    return [dict(row) for row in rows[: max(0, int(limit))]]


def query_trad_data_asset_index_from_files(
    *,
    unified_root: str | Path = Path("trad_data") / "unified",
    storage_layer: str | None = None,
    domain: str | None = None,
    dataset: str | None = None,
    partition: str | None = None,
    trade_date: str | None = None,
    symbol: str | None = None,
    include_raw: bool = True,
    include_derived: bool = True,
    limit: int = 20,
) -> JsonRows:
    docs = build_trad_data_asset_documents(
        unified_root=unified_root,
        include_raw=include_raw,
        include_derived=include_derived,
    )
    rows = _filter_documents(
        docs,
        storage_layer=storage_layer,
        domain=domain,
        dataset=dataset,
        partition=partition,
        trade_date=trade_date,
        symbol=symbol,
    )
    rows.sort(
        key=lambda row: (
            str(row.get("trade_date") or ""),
            str(row.get("dataset") or ""),
            str(row.get("relative_path") or row.get("_id") or ""),
        ),
        reverse=True,
    )
    return rows[: max(0, int(limit))]


def summarize_trad_data_asset_index(
    *,
    collection: _MongoCollection,
    limit: int = 5000,
) -> JsonDict:
    rows = [
        _json_dict(row)
        for row in
        collection.find(
            {"kind": "trad_data_asset"},
            {
                "_id": 1,
                "storage_layer": 1,
                "dataset": 1,
                "trade_date": 1,
                "updated_at": 1,
            },
        )
    ]
    rows = rows[: max(0, int(limit))]
    trade_dates = sorted({str(row.get("trade_date") or "") for row in rows if str(row.get("trade_date") or "")})
    datasets = sorted({str(row.get("dataset") or "") for row in rows if str(row.get("dataset") or "")})
    layers = sorted({str(row.get("storage_layer") or "") for row in rows if str(row.get("storage_layer") or "")})
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "ok",
        "asset_count": int(collection.count_documents({"kind": "trad_data_asset"})),
        "sampled_count": int(len(rows)),
        "dataset_count": int(len(datasets)),
        "storage_layers": layers,
        "latest_trade_date": trade_dates[-1] if trade_dates else "",
        "source_of_truth": "trad_data_unified_files",
        "mongo_role": "rebuildable_query_index",
        "formal_consumer_changed": False,
    }


def get_trad_data_asset_index_collection(
    *,
    mongo_uri: str | None = None,
    db_name: str | None = None,
    collection_name: str = DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
    server_selection_timeout_ms: int = 3000,
) -> tuple[_MongoClientLike, _MongoCollection]:
    from pymongo import MongoClient

    from zinfra.config.mongo_settings import DEFAULT_MONGO_URI, resolve_mongo_db_name, resolve_mongo_uri

    resolved_uri = mongo_uri or resolve_mongo_uri(default=DEFAULT_MONGO_URI)
    resolved_db_name = db_name or resolve_mongo_db_name(default="trading_system")
    client = cast(_MongoClientLike, MongoClient(resolved_uri, serverSelectionTimeoutMS=int(server_selection_timeout_ms)))
    return client, client[resolved_db_name][collection_name]


__all__ = [
    "DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION",
    "SCHEMA_VERSION",
    "build_trad_data_asset_documents",
    "build_trad_data_asset_document_for_path",
    "get_trad_data_asset_index_collection",
    "list_trad_data_asset_paths_for_trade_date",
    "query_trad_data_asset_index",
    "query_trad_data_asset_index_from_files",
    "rebuild_trad_data_asset_index",
    "reconcile_trad_data_asset_index",
    "summarize_trad_data_asset_index",
    "upsert_trad_data_asset_index_for_paths",
    "upsert_trad_data_asset_index_for_trade_date",
]

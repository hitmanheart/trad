"""
文件路径：tests/unit/zservices/data/test_trad_data_asset_index_service.py
文件名：test_trad_data_asset_index_service.py
文件职责：保护 trad_data 文件资产 Mongo 索引只保存可重建元数据，不复制正文。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pandas as pd

from zservices.data.trad_data_asset_index.index_service import (
    build_trad_data_asset_document_for_path,
    build_trad_data_asset_documents,
    list_trad_data_asset_paths_for_trade_date,
    query_trad_data_asset_index,
    query_trad_data_asset_index_from_files,
    rebuild_trad_data_asset_index,
    reconcile_trad_data_asset_index,
    summarize_trad_data_asset_index,
    upsert_trad_data_asset_index_for_paths,
    upsert_trad_data_asset_index_for_trade_date,
)
import zservices.data.trad_data_asset_index.index_service as canonical_index
import zservices.data.trad_data_asset_index_service as legacy_service


class _FakeCollection:
    def __init__(self) -> None:
        self.indexes: list[Any] = []
        self.docs: dict[str, dict[str, Any]] = {}

    def create_index(self, keys: Any, **kwargs: Any) -> None:
        self.indexes.append((keys, kwargs))

    def replace_one(self, filter: dict[str, Any], replacement: dict[str, Any], *, upsert: bool = False) -> None:
        assert upsert is True
        self.docs[str(filter["_id"])] = replacement

    def count_documents(self, filter: dict[str, Any]) -> int:
        return len([doc for doc in self.docs.values() if all(doc.get(k) == v for k, v in filter.items())])

    def find(self, filter: dict[str, Any], projection: dict[str, Any] | None = None):
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in filter.items()):
                if projection:
                    yield {k: doc.get(k) for k, enabled in projection.items() if enabled}
                else:
                    yield dict(doc)

    def delete_many(self, filter: dict[str, Any]) -> None:
        for key, doc in list(self.docs.items()):
            if all(doc.get(k) == v for k, v in filter.items()):
                self.docs.pop(key, None)


def test_trad_data_asset_index_canonical_entry_reuses_legacy_service_surface() -> None:
    assert canonical_index.build_trad_data_asset_documents is legacy_service.build_trad_data_asset_documents
    assert canonical_index.query_trad_data_asset_index is legacy_service.query_trad_data_asset_index
    assert canonical_index.query_trad_data_asset_index_from_files is legacy_service.query_trad_data_asset_index_from_files
    assert canonical_index.rebuild_trad_data_asset_index is legacy_service.rebuild_trad_data_asset_index
    assert canonical_index.DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION == (
        legacy_service.DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION
    )


def test_diagnostics_cli_consumes_canonical_trad_data_asset_index_entry() -> None:
    cli_paths = [
        Path("tools/diagnostics/rebuild_trad_data_asset_index.py"),
        Path("tools/diagnostics/query_trad_data_asset_index.py"),
    ]
    canonical_module = "zservices.data.trad_data_asset_index.index_service"

    for cli_path in cli_paths:
        tree = ast.parse(cli_path.read_text(encoding="utf-8"))
        imported_modules = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }

        assert canonical_module in imported_modules
        assert "zservices.data.trad_data_asset_index_service" not in imported_modules


def test_data_download_web_service_consumes_canonical_trad_data_asset_index_entry() -> None:
    path = Path("zservices/data/data_download_web_service.py")
    canonical_module = "zservices.data.trad_data_asset_index.index_service"

    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert canonical_module in imported_modules
    assert "zservices.data.trad_data_asset_index_service" not in imported_modules


def test_stock_behavior_runtime_consumes_canonical_trad_data_asset_index_entry() -> None:
    path = Path("zservices/data/stock_behavior_runtime.py")
    canonical_module = "zservices.data.trad_data_asset_index.index_service"

    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }

    assert canonical_module in imported_modules
    assert "zservices.data.trad_data_asset_index_service" not in imported_modules


def test_scheduler_runtime_consumes_canonical_trad_data_asset_index_entry() -> None:
    paths = [
        Path("zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py"),
        Path(
            "zservices/jobs/data_update_scheduler/"
            "scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py"
        ),
    ]
    canonical_module = "zservices.data.trad_data_asset_index.index_service"

    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported_modules = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }

        assert canonical_module in imported_modules
        assert "zservices.data.trad_data_asset_index_service" not in imported_modules


def test_stock_behavior_asset_index_refresh_uses_canonical_runtime(monkeypatch, tmp_path) -> None:
    import zservices.data.stock_behavior_runtime as runtime

    calls: dict[str, Any] = {}

    class _FakeClient:
        def close(self) -> None:
            calls["closed"] = True

    class _FakeCollection:
        pass

    collection = _FakeCollection()
    daily_path = tmp_path / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv"
    manifest_path = tmp_path / "derived" / "stock_behavior" / "manifest" / "20260519_stock_behavior_manifest.json"

    def _fake_get_collection():
        calls["get_collection"] = True
        return _FakeClient(), collection

    def _fake_upsert(*, collection: object, paths: list[Path], unified_root: Path) -> dict[str, Any]:
        calls["collection"] = collection
        calls["paths"] = paths
        calls["unified_root"] = unified_root
        return {
            "status": "ok",
            "upserted_count": 2,
            "indexed_files": 2,
            "collection": "trad_data_asset_index",
        }

    monkeypatch.setattr(canonical_index, "get_trad_data_asset_index_collection", _fake_get_collection)
    monkeypatch.setattr(canonical_index, "upsert_trad_data_asset_index_for_paths", _fake_upsert)
    monkeypatch.setattr(runtime, "_unified_root", lambda: tmp_path)

    out = runtime._refresh_stock_behavior_asset_index_best_effort(
        daily_path=daily_path,
        manifest_path=manifest_path,
    )

    assert out == {
        "status": "ok",
        "upserted_count": 2,
        "indexed_files": 2,
        "collection": "trad_data_asset_index",
        "formal_consumer_changed": False,
    }
    assert calls["get_collection"] is True
    assert calls["collection"] is collection
    assert calls["paths"] == [daily_path, manifest_path]
    assert calls["unified_root"] == tmp_path
    assert calls["closed"] is True


def test_legacy_trad_data_asset_index_import_surface_stays_allowlisted() -> None:
    root = Path(__file__).resolve().parents[4]
    legacy_module = "zservices.data.trad_data_asset_index_service"
    allowed_paths = {
        Path("zservices/data/trad_data_asset_index/index_service.py"),
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            if relative_path in allowed_paths:
                continue

            src = path.read_text(encoding="utf-8", errors="ignore")
            if legacy_module not in src:
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == legacy_module:
                            violations.append(f"{relative_path.as_posix()}: import {legacy_module}")
                elif isinstance(node, ast.ImportFrom) and node.module == legacy_module:
                    violations.append(f"{relative_path.as_posix()}: from {legacy_module} import ...")

    assert not violations, (
        "trad_data_asset_index_service 旧入口只允许保留给已评估的生产运行时消费者；"
        "readout/diagnostics/UI 应直接导入 zservices.data.trad_data_asset_index.index_service。\n"
        + "\n".join(violations)
    )


def _write_csv(path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def test_build_trad_data_asset_documents_classifies_raw_and_derived(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    _write_csv(
        root / "raw" / "stock" / "stock_daily" / "daily" / "20260519_stock_daily.csv",
        [{"trade_date": 20260519, "symbol": "000001.SZ", "close": 1.0}],
    )
    _write_csv(
        root / "raw" / "stock" / "stock_daily" / "symbol" / "000001.SZ_stock_daily.csv",
        [{"trade_date": 20260519, "symbol": "000001.SZ", "close": 1.0}],
    )
    _write_csv(
        root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv",
        [{"trade_date": 20260519, "symbol": "000001.SZ", "volume_ratio_10d": 1.2}],
    )

    docs = build_trad_data_asset_documents(unified_root=root)

    assert len(docs) == 3
    daily = next(doc for doc in docs if doc["relative_path"].endswith("20260519_stock_daily.csv"))
    symbol = next(doc for doc in docs if doc["relative_path"].endswith("000001.SZ_stock_daily.csv"))
    behavior = next(doc for doc in docs if doc["relative_path"].endswith("20260519_stock_behavior.csv"))
    assert daily["dataset"] == "stock_daily"
    assert daily["trade_date"] == "20260519"
    assert symbol["symbol"] == "000001.SZ"
    assert behavior["domain"] == "derived"
    assert behavior["dataset"] == "stock_behavior"
    assert behavior["source_of_truth"] == "trad_data_unified_files"
    assert "close" not in behavior


def test_build_trad_data_asset_document_for_path_classifies_manifest(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    manifest_path = root / "derived" / "stock_behavior" / "manifest" / "20260519_stock_behavior_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text('{"trade_date":"20260519"}\n', encoding="utf-8")

    doc = build_trad_data_asset_document_for_path(path=manifest_path, unified_root=root)

    assert doc["_id"] == "derived/stock_behavior/manifest/20260519_stock_behavior_manifest.json"
    assert doc["dataset"] == "stock_behavior_manifest"
    assert doc["partition"] == "manifest"
    assert doc["trade_date"] == "20260519"
    assert doc["source_of_truth"] == "trad_data_unified_files"


def test_upsert_trad_data_asset_index_for_paths_only_touches_requested_files(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    daily_path = root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv"
    manifest_path = root / "derived" / "stock_behavior" / "manifest" / "20260519_stock_behavior_manifest.json"
    _write_csv(daily_path, [{"symbol": "S1"}])
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text('{"trade_date":"20260519"}\n', encoding="utf-8")
    collection = _FakeCollection()

    result = upsert_trad_data_asset_index_for_paths(
        collection=collection,
        paths=[daily_path, manifest_path],
        unified_root=root,
    )

    assert result["status"] == "ok"
    assert result["upserted_count"] == 2
    assert len(collection.docs) == 2
    assert len(collection.indexes) == 4
    assert "derived/stock_behavior/daily/20260519_stock_behavior.csv" in collection.docs
    assert "derived/stock_behavior/manifest/20260519_stock_behavior_manifest.json" in collection.docs


def test_upsert_trad_data_asset_index_for_trade_date_indexes_daily_assets(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    _write_csv(
        root / "raw" / "stock" / "stock_daily" / "daily" / "20260519_stock_daily.csv",
        [{"trade_date": 20260519, "symbol": "000001.SZ"}],
    )
    _write_csv(
        root / "raw" / "stock" / "stock_daily" / "daily" / "20260518_stock_daily.csv",
        [{"trade_date": 20260518, "symbol": "000001.SZ"}],
    )
    _write_csv(
        root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv",
        [{"symbol": "S1"}],
    )
    collection = _FakeCollection()

    paths = list_trad_data_asset_paths_for_trade_date(trade_date="2026-05-19", unified_root=root)
    result = upsert_trad_data_asset_index_for_trade_date(
        collection=collection,
        trade_date="2026-05-19",
        unified_root=root,
    )

    assert [path.name for path in paths] == ["20260519_stock_behavior.csv", "20260519_stock_daily.csv"]
    assert result["trade_date"] == "20260519"
    assert result["upserted_count"] == 2
    assert all("20260518" not in key for key in collection.docs)


def test_query_trad_data_asset_index_filters_and_summarizes(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    _write_csv(root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv", [{"symbol": "S1"}])
    _write_csv(root / "derived" / "stock_behavior" / "daily" / "20260518_stock_behavior.csv", [{"symbol": "S1"}])
    collection = _FakeCollection()
    upsert_trad_data_asset_index_for_trade_date(
        collection=collection,
        trade_date="20260519",
        unified_root=root,
        include_raw=False,
        include_derived=True,
    )
    upsert_trad_data_asset_index_for_trade_date(
        collection=collection,
        trade_date="20260518",
        unified_root=root,
        include_raw=False,
        include_derived=True,
    )

    rows = query_trad_data_asset_index(collection=collection, dataset="stock_behavior", trade_date="2026-05-19")
    summary = summarize_trad_data_asset_index(collection=collection)

    assert len(rows) == 1
    assert rows[0]["trade_date"] == "20260519"
    assert rows[0]["dataset"] == "stock_behavior"
    assert summary["asset_count"] == 2
    assert summary["dataset_count"] == 1
    assert summary["latest_trade_date"] == "20260519"


def test_query_trad_data_asset_index_from_files_filters_without_mongo(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    _write_csv(root / "raw" / "stock" / "stock_daily" / "daily" / "20260519_stock_daily.csv", [{"symbol": "S1"}])
    _write_csv(root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv", [{"symbol": "S1"}])

    rows = query_trad_data_asset_index_from_files(
        unified_root=root,
        storage_layer="derived",
        trade_date="2026-05-19",
    )

    assert len(rows) == 1
    assert rows[0]["relative_path"] == "derived/stock_behavior/daily/20260519_stock_behavior.csv"


def test_rebuild_trad_data_asset_index_dry_run_does_not_write(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    _write_csv(root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv", [{"symbol": "S1"}])
    collection = _FakeCollection()

    result = rebuild_trad_data_asset_index(
        collection=collection,
        unified_root=root,
        dry_run=True,
    )

    assert result["dry_run"] is True
    assert result["indexed_files"] == 1
    assert result["upserted_count"] == 0
    assert collection.docs == {}


def test_rebuild_and_reconcile_trad_data_asset_index(tmp_path) -> None:
    root = tmp_path / "trad_data" / "unified"
    _write_csv(root / "derived" / "stock_behavior" / "daily" / "20260519_stock_behavior.csv", [{"symbol": "S1"}])
    collection = _FakeCollection()

    rebuild = rebuild_trad_data_asset_index(
        collection=collection,
        unified_root=root,
        dry_run=False,
    )
    reconcile = reconcile_trad_data_asset_index(collection=collection, unified_root=root)

    assert rebuild["upserted_count"] == 1
    assert len(collection.indexes) == 4
    assert reconcile["status"] == "ok"
    assert reconcile["file_asset_count"] == 1
    assert reconcile["mongo_asset_count"] == 1

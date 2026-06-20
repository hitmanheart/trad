#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/rebuild_trad_data_asset_index.py
文件名：rebuild_trad_data_asset_index.py
文件职责：
- 重建或校验 trad_data/unified 文件资产的 Mongo 可重建索引；
- 默认 dry-run，不写 Mongo；显式 `--write-mongo` 才 upsert 索引；
- 文件系统仍是 SSOT，Mongo 只做查询加速与缺口诊断。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.data.trad_data_asset_index.index_service import (
    DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
    get_trad_data_asset_index_collection,
    rebuild_trad_data_asset_index,
    reconcile_trad_data_asset_index,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="重建 trad_data/unified Mongo 可重建资产索引（默认 dry-run）")
    parser.add_argument("--unified-root", default="trad_data/unified", help="统一数据根目录")
    parser.add_argument("--mongo-uri", default=None, help="Mongo URI；默认读取 TRAD_MONGO_URI 或项目默认值")
    parser.add_argument("--mongo-db", default=None, help="Mongo DB；默认读取 TRAD_MONGO_DB_NAME 或 trading_system")
    parser.add_argument(
        "--collection",
        default=DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
        help=f"Mongo 集合名（默认：{DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION}）",
    )
    parser.add_argument("--derived-only", action="store_true", help="只索引 derived 层")
    parser.add_argument("--raw-only", action="store_true", help="只索引 raw 层")
    parser.add_argument("--limit", type=int, default=None, help="最多扫描/写入多少个文件，便于 smoke")
    parser.add_argument("--write-mongo", action="store_true", help="显式写入 Mongo")
    parser.add_argument("--reconcile", action="store_true", help="只读校验 Mongo 索引与文件目录是否一致")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    include_raw = not bool(args.derived_only)
    include_derived = not bool(args.raw_only)
    client = None
    try:
        collection = None
        if bool(args.write_mongo) or bool(args.reconcile):
            client, collection = get_trad_data_asset_index_collection(
                mongo_uri=args.mongo_uri,
                db_name=args.mongo_db,
                collection_name=str(args.collection),
            )
        if bool(args.reconcile):
            if collection is None:
                raise RuntimeError("collection is required when --reconcile is set")
            result = reconcile_trad_data_asset_index(
                collection=collection,
                unified_root=Path(args.unified_root),
                include_raw=include_raw,
                include_derived=include_derived,
                limit=args.limit,
            )
            print("reconcile_trad_data_asset_index ok" if result["status"] == "ok" else "reconcile_trad_data_asset_index mismatch")
            print(f"status {result['status']}")
            print(f"file_asset_count {result['file_asset_count']}")
            print(f"mongo_asset_count {result['mongo_asset_count']}")
            print(f"missing_in_mongo_count {result['missing_in_mongo_count']}")
            print(f"stale_in_mongo_count {result['stale_in_mongo_count']}")
            return 0 if result["status"] == "ok" else 1

        result = rebuild_trad_data_asset_index(
            collection=collection,
            unified_root=Path(args.unified_root),
            collection_name=str(args.collection),
            include_raw=include_raw,
            include_derived=include_derived,
            dry_run=not bool(args.write_mongo),
            limit=args.limit,
        )
    finally:
        if client is not None:
            client.close()

    print("rebuild_trad_data_asset_index ok")
    print(f"source_root {result['source_root']}")
    print(f"collection {result['collection']}")
    print(f"dry_run {result['dry_run']}")
    print(f"scanned_files {result['scanned_files']}")
    print(f"indexed_files {result['indexed_files']}")
    print(f"upserted_count {result['upserted_count']}")
    print("说明 mongo_role=rebuildable_query_index source_of_truth=trad_data_unified_files")
    print("note Mongo 只保存可重建文件资产索引，不复制行情或派生数据正文")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

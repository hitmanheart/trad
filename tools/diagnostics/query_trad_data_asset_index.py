#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/query_trad_data_asset_index.py
文件名：query_trad_data_asset_index.py
文件职责：
- 只读查询 trad_data/unified 文件资产索引；
- 默认优先读 Mongo 可重建索引，Mongo 不可用或无数据时回退文件 SSOT；
- 不刷新文件、不写 Mongo、不改变正式消费者。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from pymongo.errors import PyMongoError

from zservices.data.trad_data_asset_index.index_service import (
    DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
    get_trad_data_asset_index_collection,
    query_trad_data_asset_index,
    query_trad_data_asset_index_from_files,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读查询 trad_data 文件资产索引，默认 Mongo 优先、文件回退")
    parser.add_argument("--unified-root", default="trad_data/unified", help="统一数据根目录")
    parser.add_argument("--mongo-uri", default=None, help="Mongo URI；默认读取 TRAD_MONGO_URI 或项目默认值")
    parser.add_argument("--mongo-db", default=None, help="Mongo DB；默认读取 TRAD_MONGO_DB_NAME 或 trading_system")
    parser.add_argument(
        "--collection",
        default=DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION,
        help=f"Mongo 集合名（默认：{DEFAULT_TRAD_DATA_ASSET_INDEX_COLLECTION}）",
    )
    parser.add_argument("--storage-layer", default=None, help="按 storage_layer 过滤，例如 raw/derived")
    parser.add_argument("--domain", default=None, help="按 domain 过滤，例如 stock/derived")
    parser.add_argument("--dataset", default=None, help="按 dataset 过滤，例如 stock_daily/stock_behavior")
    parser.add_argument("--partition", default=None, help="按 partition 过滤，例如 daily/symbol/manifest")
    parser.add_argument("--trade-date", default=None, help="按交易日过滤，支持 YYYYMMDD 或 YYYY-MM-DD")
    parser.add_argument("--symbol", default=None, help="按 symbol 过滤，例如 000001.SZ")
    parser.add_argument("--derived-only", action="store_true", help="文件回退时只扫描 derived 层")
    parser.add_argument("--raw-only", action="store_true", help="文件回退时只扫描 raw 层")
    parser.add_argument("--limit", type=int, default=20, help="最大返回行数")
    parser.add_argument("--file-only", action="store_true", help="跳过 Mongo，直接从文件 SSOT 生成只读结果")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    include_raw = not bool(args.derived_only)
    include_derived = not bool(args.raw_only)
    source = "file"
    rows: list[dict[str, Any]] = []
    mongo_error = ""

    if not args.file_only:
        client = None
        try:
            client, collection = get_trad_data_asset_index_collection(
                mongo_uri=args.mongo_uri,
                db_name=args.mongo_db,
                collection_name=str(args.collection),
            )
            rows = query_trad_data_asset_index(
                collection=collection,
                storage_layer=args.storage_layer,
                domain=args.domain,
                dataset=args.dataset,
                partition=args.partition,
                trade_date=args.trade_date,
                symbol=args.symbol,
                limit=args.limit,
            )
            source = "mongo" if rows else "file"
        except (PyMongoError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
            mongo_error = str(exc)
            source = "file"
        finally:
            if client is not None:
                client.close()

    if source == "file":
        rows = query_trad_data_asset_index_from_files(
            unified_root=Path(args.unified_root),
            storage_layer=args.storage_layer,
            domain=args.domain,
            dataset=args.dataset,
            partition=args.partition,
            trade_date=args.trade_date,
            symbol=args.symbol,
            include_raw=include_raw,
            include_derived=include_derived,
            limit=args.limit,
        )

    print("query_trad_data_asset_index ok")
    print(f"source {source}")
    print(f"collection {args.collection}")
    print(f"row_count {len(rows)}")
    if mongo_error:
        print(f"mongo_error {mongo_error}")
    print("说明 read_only=true source_of_truth=trad_data_unified_files")
    for row in rows:
        print(
            f"{row.get('storage_layer') or '-'} {row.get('dataset') or '-'} "
            f"{row.get('partition') or '-'} date={row.get('trade_date') or '-'} "
            f"symbol={row.get('symbol') or '-'} path={row.get('relative_path') or row.get('_id') or '-'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

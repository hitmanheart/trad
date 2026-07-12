#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/query_context_hub_index.py
文件名：query_context_hub_index.py
文件职责：
- 只读查询 context_hub 资产索引；
- 默认优先读 Mongo 可重建索引，Mongo 不可用或无数据时回退到文件 SSOT；
- 不刷新文件、不写 Mongo、不改变正式消费者。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from pymongo.errors import PyMongoError

from zservices.preflight.asset_manifest.index_service import (
    CONTEXT_HUB_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    CONTEXT_HUB_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    generate_context_hub_manifest,
)
from zservices.preflight.context_hub_mongo.index_service import (
    DEFAULT_CONTEXT_HUB_MONGO_COLLECTION,
    get_context_hub_mongo_collection,
    query_context_hub_mongo_index,
)

JsonDict = dict[str, object]


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读查询 context_hub 索引，默认 Mongo 优先、文件回退")
    parser.add_argument("--topic", default=None, help="按主题过滤，例如 review/evaluation/training")
    parser.add_argument("--key", default=None, help="按资产 key 过滤，例如 review_case_pack")
    parser.add_argument("--missing-only", action="store_true", help="只显示缺失资产")
    parser.add_argument("--limit", type=int, default=20, help="最大返回行数")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="文件 SSOT 输入根目录")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="context_hub 输出根目录")
    parser.add_argument("--mongo-uri", default=None, help="Mongo URI；默认读取 TRAD_MONGO_URI 或项目默认值")
    parser.add_argument("--mongo-db", default=None, help="Mongo DB；默认读取 TRAD_MONGO_DB_NAME 或 trading_system")
    parser.add_argument(
        "--collection",
        default=DEFAULT_CONTEXT_HUB_MONGO_COLLECTION,
        help=f"Mongo 集合名（默认：{DEFAULT_CONTEXT_HUB_MONGO_COLLECTION}）",
    )
    parser.add_argument("--file-only", action="store_true", help="跳过 Mongo，直接从文件 SSOT 生成只读结果")
    return parser.parse_args(argv)


def _query_file_manifest(
    *,
    input_root: str,
    output_root: str,
    topic: str | None,
    key: str | None,
    exists: bool | None,
    limit: int,
) -> list[JsonDict]:
    manifest = generate_context_hub_manifest(
        input_root=Path(input_root),
        output_root=Path(output_root),
        write=False,
    )
    assets_raw = manifest.get("assets")
    assets = assets_raw if isinstance(assets_raw, list) else []
    rows: list[JsonDict] = []
    for item in assets:
        if not isinstance(item, dict):
            continue
        if topic and str(item.get("topic") or "") != str(topic):
            continue
        if key and str(item.get("key") or "") != str(key):
            continue
        if exists is not None and bool(item.get("exists")) is not bool(exists):
            continue
        rows.append(
            {
                "kind": "asset",
                "key": str(item.get("key") or ""),
                "topic": str(item.get("topic") or ""),
                "exists": bool(item.get("exists")),
                "required": bool(item.get("required")),
                "as_of_date": str(item.get("as_of_date") or ""),
                "updated_at": str(item.get("updated_at") or ""),
                "snapshot_path": str(item.get("snapshot_path") or ""),
                "summary": str(item.get("summary") or ""),
                "source_of_truth": "runtime_data_context_hub_files",
                "mongo_role": "not_used_file_fallback",
                "formal_consumer_changed": False,
            }
        )
    return rows[: max(0, int(limit))]


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    exists_filter = False if args.missing_only else None
    source = "file"
    rows: list[JsonDict] = []
    mongo_error = ""

    if not args.file_only:
        client = None
        try:
            client, collection = get_context_hub_mongo_collection(
                mongo_uri=args.mongo_uri,
                db_name=args.mongo_db,
                collection_name=str(args.collection),
            )
            rows = [
                dict(row)
                for row in query_context_hub_mongo_index(
                    collection=collection,
                    topic=args.topic,
                    key=args.key,
                    exists=exists_filter,
                    limit=args.limit,
                )
            ]
            source = "mongo" if rows else "file"
        except (PyMongoError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
            mongo_error = str(exc)
            source = "file"
        finally:
            if client is not None:
                client.close()

    if source == "file":
        rows = _query_file_manifest(
            input_root=str(args.input_root),
            output_root=str(args.output_root),
            topic=args.topic,
            key=args.key,
            exists=exists_filter,
            limit=args.limit,
        )

    print("query_context_hub_index ok")
    print(f"source {source}")
    print(f"collection {args.collection}")
    print(f"row_count {len(rows)}")
    if mongo_error:
        print(f"mongo_error {mongo_error}")
    print("说明 read_only=true source_of_truth=runtime_data_context_hub_files")
    for row in rows:
        status = "exists" if bool(row.get("exists")) else "missing"
        required = "required" if bool(row.get("required")) else "optional"
        print(
            f"{row.get('topic')} {row.get('key')} {status} {required} "
            f"as_of={row.get('as_of_date') or ''} path={row.get('snapshot_path') or ''}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

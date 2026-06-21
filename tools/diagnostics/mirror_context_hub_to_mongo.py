#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/mirror_context_hub_to_mongo.py
文件名：mirror_context_hub_to_mongo.py
文件职责：
- 将 context_hub 资料目录镜像到 MongoDB 可重建索引集合；
- 默认 dry-run，不写 Mongo；显式 `--write-mongo` 才写入；
- 不改变 runtime_data/reports 的正式 SSOT、latest/history/manifest 或正式消费者。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, cast

from zservices.preflight.asset_manifest.index_service import (
    CONTEXT_HUB_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    CONTEXT_HUB_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    generate_context_hub_manifest,
)
from zservices.preflight.context_hub_mongo.index_service import (
    DEFAULT_CONTEXT_HUB_MONGO_COLLECTION,
    get_context_hub_mongo_collection,
    mirror_context_hub_manifest_to_mongo,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="将 context_hub 文件索引镜像到 MongoDB 查询索引集合（默认 dry-run）"
    )
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="context_hub 输出根目录（默认：runtime_data/context_hub）")
    parser.add_argument("--mongo-uri", default=None, help="Mongo URI；默认读取 TRAD_MONGO_URI 或项目默认值")
    parser.add_argument("--mongo-db", default=None, help="Mongo DB；默认读取 TRAD_MONGO_DB_NAME 或 trading_system")
    parser.add_argument(
        "--collection",
        default=DEFAULT_CONTEXT_HUB_MONGO_COLLECTION,
        help=f"Mongo 集合名（默认：{DEFAULT_CONTEXT_HUB_MONGO_COLLECTION}）",
    )
    parser.add_argument(
        "--write-mongo",
        action="store_true",
        help="显式写入 Mongo；未提供时只 dry-run 统计将写入的索引文档数",
    )
    parser.add_argument(
        "--write-context-hub",
        action="store_true",
        help="同时刷新 runtime_data/context_hub 文件索引；默认只内存生成 manifest",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    manifest = generate_context_hub_manifest(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=bool(args.write_context_hub),
    )
    client = None
    try:
        if args.write_mongo:
            client, collection = get_context_hub_mongo_collection(
                mongo_uri=args.mongo_uri,
                db_name=args.mongo_db,
                collection_name=str(args.collection),
            )
            dry_run = False
        else:
            collection = None
            dry_run = True

        result = mirror_context_hub_manifest_to_mongo(
            manifest=manifest,
            collection=cast(Any, collection),
            collection_name=str(args.collection),
            dry_run=dry_run,
        )
    finally:
        if client is not None:
            client.close()

    print("mirror_context_hub_to_mongo ok")
    print(f"input_root {Path(args.input_root).as_posix()}")
    print(f"output_root {Path(args.output_root).as_posix()}")
    print(f"collection {result['collection']}")
    print(f"dry_run {result['dry_run']}")
    print(f"asset_count {result['asset_count']}")
    print(f"topic_count {result['topic_count']}")
    print(f"upserted_count {result['upserted_count']}")
    print("说明 mongo_role=rebuildable_query_index source_of_truth=runtime_data_context_hub_files")
    print("note Mongo 只保存可重建索引元数据，不复制正文，不改变正式消费者")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

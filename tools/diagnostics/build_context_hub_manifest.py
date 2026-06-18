#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_context_hub_manifest.py
文件名：build_context_hub_manifest.py
文件职责：生成统一资料总目录与各主题子索引；
默认读取正式 `runtime_data/*`，默认写到 `runtime_data/context_hub/*`，帮助后续云端 AI 或人工统一取数。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.asset_manifest.index_service import (
    CONTEXT_HUB_DEFAULT_INPUT_ROOT,
    CONTEXT_HUB_DEFAULT_OUTPUT_ROOT,
    generate_context_hub_manifest,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="构造统一资料总目录（默认读正式 runtime_data，写 runtime_data/context_hub）"
    )
    parser.add_argument(
        "--input-root",
        default=str(CONTEXT_HUB_DEFAULT_INPUT_ROOT),
        help="输入根目录（默认：runtime_data）",
    )
    parser.add_argument(
        "--output-root",
        default=str(CONTEXT_HUB_DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/context_hub）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    input_root = Path(args.input_root)
    output_root = Path(args.output_root)
    manifest = generate_context_hub_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )
    out_path = output_root / "manifest" / "context_hub_last.json"
    status = str(manifest.get("status") or "unknown")
    print("build_context_hub_manifest ok" if status == "ok" else "build_context_hub_manifest missing_required_assets")
    print(f"input_root {input_root.as_posix()}")
    print(f"output_root {output_root.as_posix()}")
    print(f"as_of_date {str(manifest.get('as_of_date') or 'unknown')}")
    print(f"wrote {out_path.as_posix()}")
    print("说明 reads=formal_ssot writes=runtime_data/context_hub local_only=true")
    print("note 该目录只做统一索引与元数据汇总，不复制正文，不重算任何指标")
    for item in manifest.get("topic_indexes") or []:
        if not isinstance(item, dict):
            continue
        print(
            f"{item.get('topic')} assets={item.get('asset_count')} available={item.get('available_asset_count')} "
            f"index={item.get('index_path')}"
        )
    missing_required = manifest.get("missing_required_assets")
    if isinstance(missing_required, list) and missing_required:
        print(f"missing_required={missing_required}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

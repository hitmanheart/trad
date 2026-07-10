#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_cognitive_asset_manifest.py
文件名：build_cognitive_asset_manifest.py
文件职责：生成给人和 AI 使用的认知资产固定清单；
默认读取正式 `runtime_data/*`，默认写到 `runtime_data/test/*`，帮助新窗口快速知道先读哪些财富。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.asset_manifest.index_service import (
    COGNITIVE_DEFAULT_INPUT_ROOT,
    COGNITIVE_DEFAULT_OUTPUT_ROOT,
    generate_cognitive_asset_manifest,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="构造认知资产固定清单（默认读正式 runtime_data，写 runtime_data/test）"
    )
    parser.add_argument(
        "--input-root",
        default=str(COGNITIVE_DEFAULT_INPUT_ROOT),
        help="输入根目录（默认：runtime_data）",
    )
    parser.add_argument(
        "--output-root",
        default=str(COGNITIVE_DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/test）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    input_root = Path(args.input_root)
    output_root = Path(args.output_root)
    manifest = generate_cognitive_asset_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )
    out_path = output_root / "review" / "cognitive_asset_manifest_last.json"
    status = str(manifest.get("status") or "unknown")
    print(
        "build_cognitive_asset_manifest ok"
        if status == "ok"
        else "build_cognitive_asset_manifest missing_required_assets"
    )
    print(f"input_root {input_root.as_posix()}")
    print(f"output_root {output_root.as_posix()}")
    print(f"as_of_date {str(manifest.get('as_of_date') or 'unknown')}")
    print(f"wrote {out_path.as_posix()}")
    print("说明 reads=formal_ssot writes=runtime_data/test local_only=true")
    if input_root.as_posix() == "runtime_data":
        print("note 当前读取正式财富，只生成索引清单，不新增第二套事实")
    else:
        print("note 当前输入不是正式 runtime_data，仅适合临时验证或新窗口试分析")
    print("note 清单本身不是正式交易事实，不得冒充正式财富")
    assets = manifest.get("assets")
    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            print(
                f"{asset.get('key')} required={asset.get('required')} exists={asset.get('exists')} "
                f"snapshot={asset.get('snapshot_path')}"
            )
    missing_required = manifest.get("missing_required_assets")
    if isinstance(missing_required, list) and missing_required:
        print(f"missing_required={missing_required}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_evaluation_asset_manifest.py
文件名：build_evaluation_asset_manifest.py
文件职责：生成统一评价 / 训练解释 / 长期记忆入口地图；
默认读取正式 `runtime_data/*`，默认写到 `runtime_data/test/*`，帮助新人或 AI 先读对入口。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.asset_manifest.index_service import (
    EVALUATION_DEFAULT_INPUT_ROOT,
    EVALUATION_DEFAULT_OUTPUT_ROOT,
    generate_evaluation_asset_manifest,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="构造统一评价 / 训练解释 / 长期记忆入口地图（默认读正式 runtime_data，写 runtime_data/test）"
    )
    parser.add_argument(
        "--input-root",
        default=str(EVALUATION_DEFAULT_INPUT_ROOT),
        help="输入根目录（默认：runtime_data）",
    )
    parser.add_argument(
        "--output-root",
        default=str(EVALUATION_DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/test）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    input_root = Path(args.input_root)
    output_root = Path(args.output_root)
    manifest = generate_evaluation_asset_manifest(
        input_root=input_root,
        output_root=output_root,
        write=True,
    )
    out_path = output_root / "evaluation" / "evaluation_asset_manifest_last.json"
    status = str(manifest.get("status") or "unknown")
    print(
        "build_evaluation_asset_manifest ok"
        if status == "ok"
        else "build_evaluation_asset_manifest missing_required_assets"
    )
    print(f"input_root {input_root.as_posix()}")
    print(f"output_root {output_root.as_posix()}")
    print(f"as_of_date {str(manifest.get('as_of_date') or 'unknown')}")
    print(f"wrote {out_path.as_posix()}")
    print("说明 reads=formal_ssot writes=runtime_data/test local_only=true")
    print("note 该清单只做入口索引，不重算任何指标，不新增第二套评估事实")
    assets = manifest.get("assets")
    if isinstance(assets, list):
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            print(
                f"{asset.get('key')} category={asset.get('category')} required={asset.get('required')} "
                f"exists={asset.get('exists')} snapshot={asset.get('snapshot_path')}"
            )
    missing_required = manifest.get("missing_required_assets")
    if isinstance(missing_required, list) and missing_required:
        print(f"missing_required={missing_required}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

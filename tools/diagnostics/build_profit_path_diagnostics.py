#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_profit_path_diagnostics.py
文件名：build_profit_path_diagnostics.py
文件职责：生成赚钱链条诊断只读快照，帮助判断 team 是否真增益、哪层在吃利润、seat 是否挤占 trader 机会。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.offline_eval_compare.index_service import (
    PROFIT_PATH_DEFAULT_INPUT_ROOT,
    PROFIT_PATH_DEFAULT_OUTPUT_ROOT,
    PROFIT_PATH_DEFAULT_REPORTS_ROOT,
    generate_profit_path_diagnostics,
)


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构造赚钱链条诊断只读快照")
    parser.add_argument(
        "--scene-type",
        default="official_offline_eval_latest",
        choices=["official_offline_eval_latest", "production_aligned_replay"],
        help="诊断场景类型",
    )
    parser.add_argument("--scene-path", default="", help="可选：显式指定场景文件路径")
    parser.add_argument("--input-root", default=str(PROFIT_PATH_DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument(
        "--output-root",
        default=str(PROFIT_PATH_DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data；手工指定研究输入时须使用独立目录）",
    )
    parser.add_argument(
        "--reports-root",
        default=str(PROFIT_PATH_DEFAULT_REPORTS_ROOT),
        help="trader plans 根目录（默认：reports/trader_plans）",
    )
    args = parser.parse_args(argv)
    uses_official_inputs = (
        args.scene_type == "official_offline_eval_latest"
        and not args.scene_path.strip()
        and Path(args.input_root).resolve() == PROFIT_PATH_DEFAULT_INPUT_ROOT.resolve()
        and Path(args.reports_root).resolve() == PROFIT_PATH_DEFAULT_REPORTS_ROOT.resolve()
    )
    if not uses_official_inputs and Path(args.output_root).resolve() == PROFIT_PATH_DEFAULT_OUTPUT_ROOT.resolve():
        parser.error("手工指定场景或非正式输入时，必须用 --output-root 指定独立输出目录")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_profit_path_diagnostics(
        scene_type=str(args.scene_type),
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        reports_root=Path(args.reports_root),
        scene_path=Path(args.scene_path) if str(args.scene_path).strip() else None,
        write=True,
    )
    print("build_profit_path_diagnostics ok" if str(payload.get("status") or "") == "ok" else "build_profit_path_diagnostics partial")
    print(f"scene_type {str(payload.get('scene_type') or '')}")
    print(f"window_end {str(payload.get('window_end') or '')}")
    summary = _dict_or_empty(payload.get("summary"))
    print(f"headline {str(summary.get('headline') or '')}")
    artifacts = _dict_or_empty(payload.get("artifacts"))
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    diagnostics = _dict_or_empty(payload.get("diagnostics"))
    missing_inputs = diagnostics.get("missing_inputs")
    if isinstance(missing_inputs, list) and missing_inputs:
        print(f"missing_inputs={missing_inputs}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

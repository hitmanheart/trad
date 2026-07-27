#!/usr/bin/env python3
"""
文件路径：tools/run_light_formal_vs_raw_compare_standard.py
文件名：run_light_formal_vs_raw_compare_standard.py
文件职责：fair25d 同源 RAW/formal 下游归因的标准 temp-only 包装入口。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.run_raw_intent_vs_formal_long_window_compare import (
    FORMAL_TRADERS,
    _parse_traders,
    bootstrap_fair25d_attribution_services,
    generate_fair25d_raw_formal_attribution,
)


def _build_sandbox_root(*, sandbox_parent: str, label: str) -> Path:
    parent = Path(sandbox_parent)
    root = (Path.cwd() / "temp").resolve(strict=False)
    candidate = parent.resolve(strict=False)
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise ValueError("sandbox-parent 只能写到 temp/ 下") from exc
    safe_label = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in label).strip("_")
    return parent / (safe_label or "fair25d_reference")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="标准入口：fair25d 同源 RAW/formal 下游归因")
    parser.add_argument("--fair25d-replay-report", required=True, help="已完成 fair25d replay 报告路径")
    parser.add_argument("--sandbox-parent", default="temp/light_formal_vs_raw_compare", help="temp/ 下产物父目录")
    parser.add_argument("--label", default="fair25d_reference", help="本次研究标签")
    parser.add_argument("--trader-types", default=",".join(FORMAL_TRADERS), help="逗号分隔 trader 列表")
    parser.add_argument(
        "--raw-capital-scope",
        choices=("shared", "seat_cap"),
        default="shared",
        help="本地意图影子资金语义；仅 research-only。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        sandbox_root = _build_sandbox_root(
            sandbox_parent=str(args.sandbox_parent),
            label=str(args.label),
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    bootstrap_fair25d_attribution_services()
    output = generate_fair25d_raw_formal_attribution(
        fair25d_replay_report=str(args.fair25d_replay_report),
        sandbox_root=sandbox_root,
        traders=_parse_traders(str(args.trader_types)),
        raw_capital_scope=str(args.raw_capital_scope),
        write=True,
    )
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

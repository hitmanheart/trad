#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_buy_path_compression_trace.py
文件名：build_buy_path_compression_trace.py
文件职责：构造 buy path compression 只读追踪结果，默认读取正式计划，输出到 runtime_data/test/review。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.review.buy_path_compression_trace_service import (
    DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT,
    generate_buy_path_compression_trace,
)


def _dict_or_empty(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构造 buy path compression 只读追踪")
    parser.add_argument("--as-of-date", required=True, help="计划日期，格式 YYYY-MM-DD")
    parser.add_argument(
        "--input-root",
        default=str(DEFAULT_INPUT_ROOT),
        help="输入计划根目录（默认：reports/trader_plans）",
    )
    parser.add_argument(
        "--output-root",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/test）",
    )
    parser.add_argument(
        "--symbols",
        nargs="*",
        default=[],
        help="可选：只追踪指定 symbol；默认追踪计划中全部 symbol",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_buy_path_compression_trace(
        as_of_date=str(args.as_of_date),
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        symbols=[str(x) for x in (args.symbols or []) if str(x).strip()],
        write=True,
    )
    print("build_buy_path_compression_trace ok" if str(payload.get("status") or "") == "ok" else "build_buy_path_compression_trace missing_plan")
    inputs = _dict_or_empty(payload.get("inputs"))
    summary = _dict_or_empty(payload.get("summary"))
    artifacts = _dict_or_empty(payload.get("artifacts"))
    print(f"as_of_date {str(inputs.get('as_of_date') or '')}")
    print(f"input_root {str(inputs.get('input_root') or '')}")
    print(f"output_root {str(inputs.get('output_root') or '')}")
    print(f"headline {str(summary.get('headline') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0 if str(payload.get("status") or "") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

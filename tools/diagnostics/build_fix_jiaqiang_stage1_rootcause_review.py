#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_fix_jiaqiang_stage1_rootcause_review.py
文件名：build_fix_jiaqiang_stage1_rootcause_review.py
文件职责：生成 RL 职责迁移阶段 1 根因前置复核只读报告。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.readout.index_service import (
    FIX_JIAQIANG_STAGE1_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    FIX_JIAQIANG_STAGE1_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    FIX_JIAQIANG_STAGE1_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    FIX_JIAQIANG_STAGE1_DEFAULT_REPORTS_ROOT as DEFAULT_REPORTS_ROOT,
    generate_fix_jiaqiang_stage1_rootcause_report,
)


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 RL 职责迁移阶段 1 根因前置复核只读报告")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--reports-root", default=str(DEFAULT_REPORTS_ROOT), help="trader plans 根目录（默认：reports/trader_plans）")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_fix_jiaqiang_stage1_rootcause_report(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        reports_root=Path(args.reports_root),
        write=True,
        history_keep=int(args.history_keep),
    )
    summary = _dict_or_empty(payload.get("summary"))
    stage2 = _dict_or_empty(payload.get("stage2_split"))
    artifacts = _dict_or_empty(payload.get("artifacts"))
    print("build_fix_jiaqiang_stage1_rootcause_review ok" if str(payload.get("status") or "") == "ok" else "build_fix_jiaqiang_stage1_rootcause_review partial")
    print(f"headline {str(summary.get('headline') or '')}")
    print(f"stage2_split_decision {str(stage2.get('decision') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

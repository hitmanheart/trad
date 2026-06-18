#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_held_action_score_report.py
文件名：build_held_action_score_report.py
文件职责：从正式交易计划生成 held_action_score 影子读板报告。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.readout.index_service import (
    HELD_SCORE_DEFAULT_HISTORY_KEEP,
    HELD_SCORE_DEFAULT_OUTPUT_ROOT,
    HELD_SCORE_DEFAULT_REPORTS_ROOT,
    generate_review_readout_artifact,
)

# 兼容现有 CLI 测试与 monkeypatch 导入面。
generate_held_action_score_report = generate_review_readout_artifact


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 held_action_score 影子读板报告")
    parser.add_argument("--output-root", default=str(HELD_SCORE_DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--reports-root", default=str(HELD_SCORE_DEFAULT_REPORTS_ROOT), help="正式交易计划目录（默认：reports/trader_plans）")
    parser.add_argument("--as-of-date", default="", help="指定交易日；为空时自动取最新计划目录")
    parser.add_argument("--history-keep", type=int, default=HELD_SCORE_DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_held_action_score_report(
        artifact_kind="held_action_score_report",
        output_root=Path(args.output_root),
        reports_root=Path(args.reports_root),
        as_of_date=(str(args.as_of_date).strip() or None),
        write=True,
        history_keep=int(args.history_keep),
    )
    summary = _dict_or_empty(payload.get("summary"))
    artifacts = _dict_or_empty(payload.get("artifacts"))
    print(
        "build_held_action_score_report ok"
        if str(payload.get("status") or "") == "ok"
        else "build_held_action_score_report partial"
    )
    print(f"headline {str(summary.get('headline') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

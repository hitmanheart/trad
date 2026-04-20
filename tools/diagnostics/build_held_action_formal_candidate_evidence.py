#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_held_action_formal_candidate_evidence.py
文件名：build_held_action_formal_candidate_evidence.py
文件职责：生成 held_action_score formal_candidate 历史证据汇总。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.held_action_formal_candidate_evidence_service import (
    DEFAULT_HISTORY_KEEP,
    DEFAULT_MAX_DATES_PER_ROOT,
    DEFAULT_OUTPUT_ROOT,
    generate_held_action_formal_candidate_evidence,
)
from zservices.training.held_action_shadow_training_service import discover_default_reports_roots


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 held_action_score formal_candidate 历史证据汇总")
    parser.add_argument("--runtime-dir", default="runtime_data", help="runtime 根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument(
        "--reports-root",
        action="append",
        default=[],
        help="可重复指定计划样本根目录；为空时自动发现 official + reset_archives + replay last/history",
    )
    parser.add_argument("--max-dates-per-root", type=int, default=DEFAULT_MAX_DATES_PER_ROOT)
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP)
    parser.add_argument("--example-limit", type=int, default=20)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    repo_root = Path.cwd()
    runtime_dir = Path(args.runtime_dir)
    roots = [Path(item) for item in list(args.reports_root or []) if str(item).strip()]
    if not roots:
        roots = discover_default_reports_roots(repo_root=repo_root, runtime_dir=runtime_dir)
    payload = generate_held_action_formal_candidate_evidence(
        input_root=runtime_dir,
        output_root=Path(args.output_root),
        reports_roots=roots,
        max_dates_per_root=int(args.max_dates_per_root),
        write=True,
        history_keep=int(args.history_keep),
        example_limit=int(args.example_limit),
    )
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), dict) else {}
    print(
        "build_held_action_formal_candidate_evidence ok"
        if str(payload.get("status") or "") == "ok"
        else "build_held_action_formal_candidate_evidence partial"
    )
    print(f"headline {str(summary.get('headline') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

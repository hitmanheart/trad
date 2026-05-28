#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_held_action_formal_candidate_evidence.py
文件名：build_held_action_formal_candidate_evidence.py
文件职责：生成 held_action_score formal_candidate 历史证据汇总。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.held_action_formal_candidate_evidence_service import (
    DEFAULT_HISTORY_KEEP,
    DEFAULT_INCLUDE_REPLAY_ROOTS,
    DEFAULT_MAX_DATES_PER_ROOT,
    DEFAULT_OUTPUT_ROOT,
    discover_formal_candidate_reports_roots,
    generate_held_action_formal_candidate_evidence,
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 held_action_score formal_candidate 历史证据汇总")
    parser.add_argument("--runtime-dir", default="runtime_data", help="runtime 根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument(
        "--reports-root",
        action="append",
        default=[],
        help="可重复指定计划样本根目录；为空时自动发现 official + reset_archives，replay 需显式开启",
    )
    parser.add_argument(
        "--include-replay",
        action="store_true",
        default=DEFAULT_INCLUDE_REPLAY_ROOTS,
        help="额外纳入带历史账户快照上下文的 replay/alignment 计划根（研究用途）",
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
        roots = discover_formal_candidate_reports_roots(
            repo_root=repo_root,
            runtime_dir=runtime_dir,
            include_replay=bool(args.include_replay),
        )
    payload = generate_held_action_formal_candidate_evidence(
        input_root=runtime_dir,
        output_root=Path(args.output_root),
        reports_roots=roots,
        max_dates_per_root=int(args.max_dates_per_root),
        write=True,
        history_keep=int(args.history_keep),
        example_limit=int(args.example_limit),
    )
    summary = _as_dict(payload.get("summary"))
    artifacts = _as_dict(payload.get("artifacts"))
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

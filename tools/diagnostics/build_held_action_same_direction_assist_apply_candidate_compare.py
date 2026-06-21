#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_held_action_same_direction_assist_apply_candidate_compare.py
文件名：build_held_action_same_direction_assist_apply_candidate_compare.py
文件职责：生成 held_action_score H2 same_direction_assist apply_candidate compare 最小审批读板。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.offline_eval_compare.index_service import (
    HELD_ACTION_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    HELD_ACTION_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    HELD_ACTION_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    build_minimal_same_direction_assist_apply_candidate_compare_evidence,
    generate_held_action_same_direction_assist_apply_candidate_compare,
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 held_action_score H2 apply_candidate compare 审批读板")
    parser.add_argument("--runtime-dir", default=str(DEFAULT_INPUT_ROOT), help="runtime 根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument(
        "--compare-evidence-path",
        default="",
        help="候选审批专用 compare 证据路径；为空时仅产默认 pending 审批卡",
    )
    parser.add_argument(
        "--build-minimal-evidence",
        action="store_true",
        help="先生成最小隔离 compare evidence，再产审批卡；不修改正式持仓动作",
    )
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    compare_evidence_path = args.compare_evidence_path or None
    if bool(args.build_minimal_evidence) and not compare_evidence_path:
        evidence = build_minimal_same_direction_assist_apply_candidate_compare_evidence(
            input_root=Path(args.runtime_dir),
            output_root=Path(args.output_root),
            write=True,
            history_keep=int(args.history_keep),
        )
        artifacts = _as_dict(evidence.get("artifacts"))
        compare_evidence_path = str(artifacts.get("last_path") or "")
    payload = generate_held_action_same_direction_assist_apply_candidate_compare(
        input_root=Path(args.runtime_dir),
        output_root=Path(args.output_root),
        compare_evidence_path=compare_evidence_path,
        write=True,
        history_keep=int(args.history_keep),
    )
    artifacts = _as_dict(payload.get("artifacts"))
    print("build_held_action_same_direction_assist_apply_candidate_compare ok")
    print(f"system_review_status {str(payload.get('system_review_status') or '')}")
    print(f"blocking_reason {str(payload.get('blocking_reason') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

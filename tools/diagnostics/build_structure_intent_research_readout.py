#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_structure_intent_research_readout.py
文件名：build_structure_intent_research_readout.py
文件职责：生成结构意图 research-only 摘要，评估当前读法是否值得进入更深 stock_selection/LGBM 候选研究。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.research_replay_sandbox.index_service import (
    STRUCTURE_INTENT_READOUT_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    STRUCTURE_INTENT_READOUT_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    STRUCTURE_INTENT_READOUT_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    generate_structure_intent_research_readout,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成结构意图 research-only 当前读法与历史分层摘要")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    write_group = parser.add_mutually_exclusive_group()
    write_group.add_argument("--write", action="store_true", help="显式写出 research-only latest/history")
    write_group.add_argument("--no-write", action="store_false", dest="write", help="只打印摘要，不写 latest/history")
    parser.set_defaults(write=False)
    return parser.parse_args(argv)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_structure_intent_research_readout(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=bool(args.write),
        history_keep=int(args.history_keep),
    )
    current = _as_dict(payload.get("current_candidate_readout"))
    recommendation = _as_dict(payload.get("deeper_candidate_recommendation"))
    artifacts = _as_dict(payload.get("artifacts"))
    print(f"status {str(payload.get('status') or '')}")
    print(f"candidate_count {int(current.get('candidate_count') or 0)}")
    print(f"readout_counts {dict(current.get('readout_counts') or {})}")
    print(f"recommendation {str(recommendation.get('status') or '')}")
    if artifacts:
        print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

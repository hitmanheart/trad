#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_structure_intent_research_readout.py
文件名：build_structure_intent_research_readout.py
文件职责：生成结构意图 research-only 摘要，评估当前读法是否值得进入更深 stock_selection/LGBM 候选研究。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.structure_intent_research_readout_service import (
    DEFAULT_HISTORY_KEEP,
    DEFAULT_INPUT_ROOT,
    DEFAULT_OUTPUT_ROOT,
    generate_structure_intent_research_readout,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成结构意图 research-only 当前读法与历史分层摘要")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    parser.add_argument("--no-write", action="store_true", help="只打印摘要，不写 latest/history")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_structure_intent_research_readout(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=not bool(args.no_write),
        history_keep=int(args.history_keep),
    )
    current = payload.get("current_candidate_readout") if isinstance(payload.get("current_candidate_readout"), dict) else {}
    recommendation = (
        payload.get("deeper_candidate_recommendation")
        if isinstance(payload.get("deeper_candidate_recommendation"), dict)
        else {}
    )
    artifacts = payload.get("artifacts") if isinstance(payload.get("artifacts"), dict) else {}
    print(f"status {str(payload.get('status') or '')}")
    print(f"candidate_count {int(current.get('candidate_count') or 0)}")
    print(f"readout_counts {dict(current.get('readout_counts') or {})}")
    print(f"recommendation {str(recommendation.get('status') or '')}")
    if artifacts:
        print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

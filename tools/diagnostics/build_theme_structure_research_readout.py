#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_theme_structure_research_readout.py
文件名：build_theme_structure_research_readout.py
文件职责：生成主线结构 research-only 当前读板，供人工复盘和后续 default briefing 原型只读参考。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.research_replay_sandbox.index_service import (
    THEME_STRUCTURE_READOUT_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    THEME_STRUCTURE_READOUT_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    THEME_STRUCTURE_READOUT_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    THEME_STRUCTURE_READOUT_DEFAULT_RAW_ROOT as DEFAULT_RAW_ROOT,
    generate_theme_structure_research_readout,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成主线结构 research-only 当前读板")
    parser.add_argument("--as-of-date", default="", help="读取不晚于该日期的输入，支持 YYYY-MM-DD 或 YYYYMMDD")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="runtime 输入根目录")
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT), help="sector 原始数据根目录")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    parser.add_argument("--no-write", action="store_true", help="只打印摘要，不写 latest/history")
    return parser.parse_args(argv)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_theme_structure_research_readout(
        as_of_date=str(args.as_of_date or "").strip() or None,
        input_root=Path(args.input_root),
        raw_root=Path(args.raw_root),
        output_root=Path(args.output_root),
        write=not bool(args.no_write),
        history_keep=int(args.history_keep),
    )
    preview = _as_dict(payload.get("theme_structure_brief_preview"))
    print(f"status {str(payload.get('status') or '')}")
    print(f"theme_structure_status {str(payload.get('theme_structure_status') or preview.get('theme_structure_status') or '')}")
    print(f"theme_count {len(list(preview.get('themes') or []))}")
    print(f"member_window_segment {str(payload.get('member_window_segment') or '')}")
    artifacts = _as_dict(payload.get("artifacts"))
    if artifacts:
        print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

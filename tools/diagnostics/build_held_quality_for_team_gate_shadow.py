#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_held_quality_for_team_gate_shadow.py
文件名：build_held_quality_for_team_gate_shadow.py
文件职责：生成 H3 Step 3 的 Team Gate held 聚合 shadow 读板。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.readout.index_service import (
    HELD_QUALITY_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    HELD_QUALITY_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    HELD_QUALITY_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    generate_held_quality_for_team_gate_shadow,
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 Team Gate held 聚合 shadow 读板")
    parser.add_argument("--runtime-dir", default=str(DEFAULT_INPUT_ROOT), help="runtime 根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_held_quality_for_team_gate_shadow(
        input_root=Path(args.runtime_dir),
        output_root=Path(args.output_root),
        write=True,
        history_keep=int(args.history_keep),
    )
    summary = _as_dict(payload.get("summary"))
    artifacts = _as_dict(payload.get("artifacts"))
    print("build_held_quality_for_team_gate_shadow ok")
    print(f"status {str(payload.get('status') or '')}")
    print(f"team_gate_formal_weight_allowed {bool(payload.get('team_gate_formal_weight_allowed'))}")
    print(f"headline {str(summary.get('headline') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_style_fit_shadow_report.py
文件名：build_style_fit_shadow_report.py
文件职责：从正式选股历史快照 + 当前监督式 `style_fit shadow` 模型生成只读风格影子报告。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.preflight.readout.index_service import (
    STYLE_FIT_DEFAULT_HISTORY_KEEP as DEFAULT_HISTORY_KEEP,
    STYLE_FIT_DEFAULT_INPUT_ROOT as DEFAULT_INPUT_ROOT,
    STYLE_FIT_DEFAULT_OUTPUT_ROOT as DEFAULT_OUTPUT_ROOT,
    STYLE_FIT_DEFAULT_SCAN_LIMIT as DEFAULT_SCAN_LIMIT,
    generate_style_fit_shadow_report,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成监督式 style_fit 影子读板报告（只读，不改正式排序）")
    parser.add_argument("--input-root", default=str(DEFAULT_INPUT_ROOT), help="输入根目录（默认：runtime_data）")
    parser.add_argument("--output-root", default=str(DEFAULT_OUTPUT_ROOT), help="输出根目录（默认：runtime_data）")
    parser.add_argument("--history-keep", type=int, default=DEFAULT_HISTORY_KEEP, help="历史最多保留多少份")
    parser.add_argument("--scan-limit", type=int, default=DEFAULT_SCAN_LIMIT, help="最多扫描多少份正式选股快照")
    return parser.parse_args(argv)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    payload = generate_style_fit_shadow_report(
        input_root=Path(args.input_root),
        output_root=Path(args.output_root),
        write=True,
        history_keep=int(args.history_keep),
        scan_limit=int(args.scan_limit),
    )
    summary = _as_dict(payload.get("summary"))
    artifacts = _as_dict(payload.get("artifacts"))
    print("build_style_fit_shadow_report ok" if str(payload.get("status") or "") == "ok" else "build_style_fit_shadow_report partial")
    print(f"headline {str(summary.get('headline') or '')}")
    print(f"wrote {str(artifacts.get('last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

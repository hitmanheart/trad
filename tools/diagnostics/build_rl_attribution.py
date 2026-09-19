#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_rl_attribution.py
文件名：build_rl_attribution.py
文件职责：生成 RL 归因只读摘要；
默认读取正式 `runtime_data/*`，默认写回 `runtime_data/*`，帮助新人和 AI 先定位 RL 当前更像哪一层在拖累赚钱结果。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.readout.index_service import (
    RL_ATTRIBUTION_DEFAULT_INPUT_ROOT,
    RL_ATTRIBUTION_DEFAULT_OUTPUT_ROOT,
    generate_review_readout_artifact,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="构造 RL 归因只读摘要（默认读正式 runtime_data，写 runtime_data）"
    )
    parser.add_argument(
        "--input-root",
        default=str(RL_ATTRIBUTION_DEFAULT_INPUT_ROOT),
        help="输入根目录（默认：runtime_data）",
    )
    parser.add_argument(
        "--output-root",
        default=str(RL_ATTRIBUTION_DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data）",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    input_root = Path(args.input_root)
    output_root = Path(args.output_root)
    payload = generate_review_readout_artifact(
        artifact_kind="rl_attribution",
        input_root=input_root,
        output_root=output_root,
        write=True,
    )
    out_path = output_root / "rl_attribution_last.json"
    status = str(payload.get("status") or "unknown")
    print("build_rl_attribution ok" if status == "ok" else "build_rl_attribution partial_missing_inputs")
    print(f"input_root {input_root.as_posix()}")
    print(f"output_root {output_root.as_posix()}")
    print(f"as_of_date {str(payload.get('as_of_date') or 'unknown')}")
    print(f"wrote {out_path.as_posix()}")
    print("说明 reads=formal_current_plus_explicit_research_channel writes=runtime_data local_only=true")
    print("note 研究 fair25d 只用于 RL 根因导航，不冒充 formal-current 晋级证据，不重算收益/回撤/胜率/换手，不自动改训练参数或晋级结论")
    missing_inputs = payload.get("missing_inputs")
    if isinstance(missing_inputs, list) and missing_inputs:
        print(f"missing_inputs={missing_inputs}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

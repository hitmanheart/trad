#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_cloud_review_payload.py
文件名：build_cloud_review_payload.py
文件职责：生成供云端 AI / 新窗口复盘分析使用的本地只读输入载荷；
默认读取正式 `runtime_data/*`，但默认写到 `runtime_data/test/*`，不触网、不依赖 API Key。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.preflight.readout.index_service import (
    CLOUD_DEFAULT_INPUT_ROOT,
    CLOUD_DEFAULT_OUTPUT_ROOT,
    CLOUD_DEFAULT_PROMPT_PATH,
    generate_review_readout_artifact,
)

# 兼容现有 CLI 测试与 monkeypatch 导入面。
generate_cloud_review_payload = generate_review_readout_artifact


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="构造云端 AI 只读复盘输入载荷（默认读正式 runtime_data，写 runtime_data/test）"
    )
    parser.add_argument(
        "--input-root",
        default=str(CLOUD_DEFAULT_INPUT_ROOT),
        help="输入根目录（默认：runtime_data；可改成 runtime_data/test 做临时链路验证）",
    )
    parser.add_argument(
        "--output-root",
        default=str(CLOUD_DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/test）",
    )
    parser.add_argument(
        "--prompt-path",
        default=str(CLOUD_DEFAULT_PROMPT_PATH),
        help="提示词契约配置路径（默认：config/prompts/cloud_review_reasoning_v1.json）",
    )
    parser.add_argument(
        "--review-scene",
        default="",
        help="可选：显式指定归因场景（如 governance_case / training_post_eval / paper_trading_window）",
    )
    parser.add_argument(
        "--producer-task-type",
        default="",
        help="可选：写入触发该归因的任务类型，方便未来 AI 按来源过滤",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    input_root = Path(args.input_root)
    output_root = Path(args.output_root)
    prompt_path = Path(args.prompt_path)
    payload = generate_cloud_review_payload(
        artifact_kind="cloud_review_payload",
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        review_scene=str(args.review_scene or "").strip() or None,
        producer_task_type=str(args.producer_task_type or "").strip() or None,
        write=True,
    )
    out_path = output_root / "review" / "cloud_review_payload_last.json"
    status = str(payload.get("status") or "unknown")
    print("build_cloud_review_payload ok" if status == "ok" else "build_cloud_review_payload missing_required_inputs")
    print(f"input_root {input_root.as_posix()}")
    print(f"output_root {output_root.as_posix()}")
    print(f"prompt_path {prompt_path.as_posix()}")
    print(f"as_of_date {str(payload.get('as_of_date') or 'unknown')}")
    print(f"review_scene {str(payload.get('review_scene') or 'unknown')}")
    print(f"producer_task_type {str(payload.get('producer_task_type') or 'unknown')}")
    print(f"wrote {out_path.as_posix()}")
    print("说明 local_only=true read_only=true no_api_key_required=true")
    if input_root.as_posix() == "runtime_data":
        print("note 当前读取正式事实 SSOT，但只做本地打包，不直接触发云端调用")
    else:
        print("note 当前输入不是正式 runtime_data，仅适合临时验证或新窗口试分析")
    print("note 输出落在 runtime_data/test/*，不得冒充正式财富")
    missing_required = payload.get("missing_required_inputs") if isinstance(payload.get("missing_required_inputs"), list) else []
    if missing_required:
        print(f"missing_required={missing_required}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

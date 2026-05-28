#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/materialize_cloud_review_result.py
文件名：materialize_cloud_review_result.py
文件职责：接收外部系统返回的云端只读复盘结果 JSON，做最小契约校验并落盘到 `runtime_data/test/review/cloud_review_last.json`。
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from zservices.review.cloud_review_reasoning_service import (
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_PAYLOAD_PATH,
    materialize_cloud_review_reasoning,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="校验并落盘云端只读复盘结果（默认写 runtime_data/test）"
    )
    parser.add_argument(
        "--response-json",
        required=True,
        help="外部系统返回的云端复盘结果 JSON 路径",
    )
    parser.add_argument(
        "--payload-json",
        default=str(DEFAULT_PAYLOAD_PATH),
        help="对应的本地输入载荷 JSON 路径（默认：runtime_data/test/review/cloud_review_payload_last.json）",
    )
    parser.add_argument(
        "--output-root",
        default=str(DEFAULT_OUTPUT_ROOT),
        help="输出根目录（默认：runtime_data/test）",
    )
    return parser.parse_args(argv)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    response_json = Path(args.response_json)
    payload_json = Path(args.payload_json)
    output_root = Path(args.output_root)
    result = materialize_cloud_review_reasoning(
        response_json_path=response_json,
        payload_json_path=payload_json,
        output_root=output_root,
        write=True,
    )
    out_path = output_root / "review" / "cloud_review_last.json"
    status = str(result.get("status") or "unknown")
    print("materialize_cloud_review_result ok" if status == "ok" else "materialize_cloud_review_result invalid")
    print(f"response_json {response_json.as_posix()}")
    print(f"payload_json {payload_json.as_posix()}")
    print(f"output_root {output_root.as_posix()}")
    print(f"as_of_date {str(result.get('as_of_date') or 'unknown')}")
    print(f"wrote {out_path.as_posix()}")
    print("说明 read_only=true formal_publish=false")
    print("note 当前结果只落测试态 runtime_data/test/*，不能直接冒充正式云端结论")
    validation = _as_dict(result.get("validation"))
    issues = validation.get("issues") if isinstance(validation.get("issues"), list) else []
    if issues:
        print(f"validation_issues={issues}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

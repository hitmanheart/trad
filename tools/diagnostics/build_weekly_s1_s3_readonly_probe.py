#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_weekly_s1_s3_readonly_probe.py
文件名：build_weekly_s1_s3_readonly_probe.py
文件职责：生成 weekly S1/S3 只读探针，不触发完整 weekly_governance_review 写入链。
"""

from __future__ import annotations

import argparse
import json


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime-root", default="runtime_data")
    ap.add_argument("--output-root", default=None)
    ap.add_argument("--no-write", action="store_true", help="只打印 JSON，不写 runtime_data/tmp 探针产物")
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    from zservices.preflight.weekly_s1_s3_readonly_probe_service import (
        generate_weekly_s1_s3_readonly_probe_report,
    )

    report = generate_weekly_s1_s3_readonly_probe_report(
        runtime_root=str(args.runtime_root),
        output_root=(str(args.output_root) if args.output_root else None),
        write=(not bool(args.no_write)),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

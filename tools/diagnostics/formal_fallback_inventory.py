#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/formal_fallback_inventory.py
文件名：formal_fallback_inventory.py
文件职责：
- 生成正式生产链 fallback / 降级面只读清单；
- 输出当前 runtime 是否实际触发、退役优先级和推荐治理方向；
- 只写诊断报告，不改变交易计划、账户、订单、仓位或模型产物。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.preflight.governance_inventory.index_service import (
    FALLBACK_DEFAULT_SCAN_ROOTS,
    generate_formal_fallback_inventory,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读生成正式链 fallback 清单")
    parser.add_argument("--repo-root", default=".", help="项目根目录")
    parser.add_argument("--scan-root", action="append", default=None, help="源码扫描根，可重复传入")
    parser.add_argument("--no-write", action="store_true", help="只打印，不写 runtime_data 报告")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    return parser.parse_args(argv)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    scan_roots = tuple(args.scan_root) if args.scan_root else FALLBACK_DEFAULT_SCAN_ROOTS
    report = _as_dict(
        generate_formal_fallback_inventory(
            project_root=Path(args.repo_root),
            scan_roots=scan_roots,
            write=not bool(args.no_write),
        )
    )
    if bool(args.json):
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    summary = _as_dict(report.get("summary"))
    print("formal_fallback_inventory ok")
    print(f"surface_count {summary.get('surface_count')}")
    print(f"active_triggered_surface_count {summary.get('active_triggered_surface_count')}")
    print(f"active_triggered_surface_ids {','.join(summary.get('active_triggered_surface_ids') or []) or '-'}")
    print(f"priority_counts {summary.get('priority_counts') or {}}")
    print(f"policy_counts {summary.get('policy_counts') or {}}")
    print(f"retire_first_surface_ids {','.join(summary.get('retire_first_surface_ids') or []) or '-'}")
    artifacts = _as_dict(report.get("artifacts"))
    if artifacts.get("last"):
        print(f"wrote {artifacts.get('last')}")
    print("active_surfaces")
    for row in list(report.get("surfaces") or []):
        if not isinstance(row, dict) or not bool(row.get("current_runtime_triggered")):
            continue
        print(
            f"{row.get('retirement_priority')} {row.get('surface_id')} "
            f"impact={row.get('formal_behavior_impact')} evidence={row.get('current_runtime_evidence_count')} "
            f"recommendation={row.get('recommendation')}"
        )
    print("retire_first")
    retire_first = set(summary.get("retire_first_surface_ids") or [])
    for row in list(report.get("surfaces") or []):
        if not isinstance(row, dict) or str(row.get("surface_id") or "") not in retire_first:
            continue
        print(
            f"{row.get('retirement_priority')} {row.get('surface_id')} "
            f"triggered={bool(row.get('current_runtime_triggered'))} "
            f"condition={row.get('retirement_condition')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

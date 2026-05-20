#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/cache_governance_inventory.py
文件名：cache_governance_inventory.py
文件职责：
- 输出项目缓存使用治理清单；
- 只读扫描源码与依赖可用性；
- 不连接 Redis/Mongo，不改变任何缓存状态。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from zservices.preflight.cache_governance_inventory_service import (
    DEFAULT_SCAN_ROOTS,
    generate_cache_governance_inventory,
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读生成缓存治理清单")
    parser.add_argument("--project-root", default=".", help="项目根目录")
    parser.add_argument("--scan-root", action="append", default=None, help="要扫描的源码根目录，可重复传入")
    parser.add_argument("--limit", type=int, default=500, help="最多输出多少个命中入口")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    scan_roots = tuple(args.scan_root) if args.scan_root else DEFAULT_SCAN_ROOTS
    report = generate_cache_governance_inventory(
        project_root=Path(args.project_root),
        scan_roots=scan_roots,
        limit=int(args.limit),
    )
    if bool(args.json):
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print("cache_governance_inventory ok")
    print(f"source {report['source']}")
    print(f"entry_count {report['entry_count']}")
    print(f"mechanism_counts {report['mechanism_counts']}")
    print(f"risk_counts {report['risk_counts']}")
    print(f"redis_fit_counts {report['redis_fit_counts']}")
    print(f"governance_bucket_counts {report.get('governance_bucket_counts') or {}}")
    deps = report.get("dependency_status") if isinstance(report.get("dependency_status"), dict) else {}
    for name in ("redis", "redis_cache", "cacheout", "mongo_cache"):
        node = deps.get(name) if isinstance(deps.get(name), dict) else {}
        print(f"dependency {name} available={bool(node.get('available'))} role={node.get('role') or '-'}")
    missing = report.get("legacy_optional_backend_missing") or []
    print(f"legacy_optional_backend_missing {','.join(missing) if missing else '-'}")
    policy = report.get("recommended_policy") if isinstance(report.get("recommended_policy"), dict) else {}
    print(f"redis_default_policy {policy.get('redis_default') or '-'}")
    print(f"redis_forbidden_policy {policy.get('do_not_cache_as_redis') or '-'}")
    bucket_policy = report.get("governance_bucket_policy") if isinstance(report.get("governance_bucket_policy"), dict) else {}
    print("governance_bucket_policy")
    for name in ("keep_local", "connect_redis", "forbid_redis", "watch"):
        print(f"{name} {bucket_policy.get(name) or '-'}")
    print("redis_candidates")
    for row in list(report.get("redis_candidate_entries") or [])[:10]:
        if not isinstance(row, dict):
            continue
        print(
            f"{row.get('mechanism')} {row.get('path')}:{row.get('line')} "
            f"{row.get('recommendation')}"
        )
    print("top_entries")
    for row in list(report.get("entries") or [])[:20]:
        if not isinstance(row, dict):
            continue
        print(
            f"{row.get('risk_level')} {row.get('redis_fit')} {row.get('governance_bucket')} {row.get('mechanism')} "
            f"{row.get('path')}:{row.get('line')} {row.get('recommendation')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

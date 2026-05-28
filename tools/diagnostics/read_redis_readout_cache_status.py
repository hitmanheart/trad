#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/read_redis_readout_cache_status.py
文件名：read_redis_readout_cache_status.py
文件职责：
- 只读输出 Redis readout cache 试点 key 的 hit/miss/TTL/JSON 状态；
- 用于开发验收 Redis 试点是否真的被页面使用；
- 不写 Redis，不改变缓存状态。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from zservices.preflight.redis_readout_cache_service import probe_readout_cache_keys


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="只读查看 Redis readout cache 试点状态")
    parser.add_argument("--catalog-limit", type=int, default=20, help="最多扫描多少个 Catalog UI Redis key")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    return parser.parse_args(argv)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    report = _as_dict(probe_readout_cache_keys(catalog_limit=int(args.catalog_limit)))
    if bool(args.json):
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    summary = _as_dict(report.get("summary"))
    print("redis_readout_cache_status", report.get("status") or "unknown")
    print(f"source {report.get('source') or '-'}")
    print(f"catalog_pattern {report.get('catalog_pattern') or '-'}")
    print(
        "summary "
        f"entries={int(summary.get('entry_count') or 0)} "
        f"hits={int(summary.get('hit_count') or 0)} "
        f"misses={int(summary.get('miss_count') or 0)} "
        f"invalid_json={int(summary.get('invalid_json_count') or 0)}"
    )
    print("entries")
    for row in report.get("entries") or []:
        if not isinstance(row, dict):
            continue
        print(
            f"{row.get('key')} "
            f"exists={bool(row.get('exists'))} "
            f"ttl={row.get('ttl_seconds')} "
            f"json_ok={bool(row.get('json_ok'))} "
            f"payload_type={row.get('payload_type') or '-'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

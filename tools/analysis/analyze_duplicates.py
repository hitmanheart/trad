#!/usr/bin/env python3
"""
文件路径: tools/analysis/analyze_duplicates.py
文件名: analyze_duplicates.py
主要功能/职责:
- 从复杂度报告（reports/complexity/complexity_report_*.json）中提取重复代码统计
- 输出重复模式 Top-N 与分区汇总（用于“清债选点”，不改变生产语义）

约束:
- 若找不到报告文件，应 fail-fast 并返回非 0 退出码（避免“看起来跑通但无结果”）。
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _find_latest_report(repo_root: Path) -> Path | None:
    # Prefer the current default output location (temp/), but keep legacy fallbacks.
    roots = [
        repo_root / "temp" / "reports" / "governance",
        repo_root / "reports" / "governance",
        repo_root / "reports" / "complexity",  # legacy
    ]
    candidates: list[Path] = []
    for root in roots:
        candidates.extend(sorted(root.glob("complexity_report_*.json")))
    if not candidates:
        return None
    return max(candidates, key=lambda p: (p.stat().st_mtime, str(p)))


def _bucket_for_file(filepath: str) -> str:
    if "metadata" in filepath:
        return "Metadata Managers"
    if "zui" in filepath:
        return "UI Pages"
    if "zservices" in filepath:
        return "Services"
    if "zcore" in filepath:
        return "Core"
    if "zinfra" in filepath:
        return "Infrastructure"
    return "Other"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--report",
        type=str,
        default="",
        help="复杂度报告路径；为空则自动选择 temp/reports/governance（其次 reports/governance / reports/complexity）下最新的 complexity_report_*.json",
    )
    parser.add_argument("--top", type=int, default=10, help="输出 top-N 重复模式组")
    parser.add_argument("--examples", type=int, default=5, help="每组输出示例位置数量")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出（便于脚本消费）")
    args = parser.parse_args(argv)

    repo_root = Path(".").resolve()
    report_path = Path(args.report) if args.report else _find_latest_report(repo_root)
    if report_path is None or not report_path.exists():
        logger.error("未找到复杂度报告文件；请先生成或用 --report 指定路径。")
        return 2

    data: dict[str, Any] = json.loads(report_path.read_text(encoding="utf-8"))
    dup = data.get("duplicate_code", {}) or {}
    dups: dict[str, list[dict[str, Any]]] = dup.get("duplicates", {}) or {}

    groups = sorted(dups.items(), key=lambda kv: len(kv[1] or []), reverse=True)
    top_groups: list[dict[str, Any]] = []
    categories: dict[str, int] = {}

    for hash_key, occurrences in groups[: max(args.top, 0)]:
        occ = occurrences or []
        content = ""
        if occ and isinstance(occ[0], dict):
            content = str(occ[0].get("content") or "")
        examples: list[str] = []
        for o in occ[: max(args.examples, 0)]:
            if not isinstance(o, dict):
                continue
            examples.append(f"{o.get('file')}:{o.get('line_no')}")
            cat = _bucket_for_file(str(o.get("file") or ""))
            categories[cat] = categories.get(cat, 0) + 1

        top_groups.append(
            {
                "hash": hash_key,
                "count": len(occ),
                "content_preview": content.strip().replace("\n", " ")[:200],
                "examples": examples,
            }
        )

    payload = {
        "report_path": str(report_path),
        "total_duplicate_groups": len(dups),
        "total_duplicates": dup.get("total_duplicates"),
        "duplicate_ratio": dup.get("duplicate_ratio"),
        "top_groups": top_groups,
        "by_category": dict(sorted(categories.items(), key=lambda kv: (-kv[1], kv[0]))),
    }

    if args.json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return 0

    logger.info("复杂度报告: %s", report_path)
    logger.info("重复组数: %s; duplicates=%s; ratio=%s%%", payload["total_duplicate_groups"], payload["total_duplicates"], payload["duplicate_ratio"])
    for i, g in enumerate(top_groups, start=1):
        logger.info("%s. duplicated=%s examples=%s preview=%s", i, g["count"], ", ".join(g["examples"]), g["content_preview"])
    for cat, count in payload["by_category"].items():
        logger.info("by_category %s: %s duplicates", cat, count)

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())

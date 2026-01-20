#!/usr/bin/env python3
"""
文件路径: tools/analysis/analyze_complexity.py
文件名: analyze_complexity.py
主要功能/职责:
- 从复杂度报告（reports/complexity/complexity_report_*.json）中提取圈复杂度统计
- 输出高复杂度函数清单与分区汇总（用于“清债选点”，不改变生产语义）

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
    # Prefer mtime; break ties by path.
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
    if "strategies" in filepath:
        return "Strategies"
    return "Other"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--report",
        type=str,
        default="",
        help="复杂度报告路径；为空则自动选择 temp/reports/governance（其次 reports/governance / reports/complexity）下最新的 complexity_report_*.json",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=15,
        help="复杂度阈值（>threshold 视为高复杂度）",
    )
    parser.add_argument("--top", type=int, default=20, help="输出 top-N 高复杂度函数")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出（便于脚本消费）")
    args = parser.parse_args(argv)

    repo_root = Path(".").resolve()
    report_path = Path(args.report) if args.report else _find_latest_report(repo_root)
    if report_path is None or not report_path.exists():
        logger.error("未找到复杂度报告文件；请先生成或用 --report 指定路径。")
        return 2

    data: dict[str, Any] = json.loads(report_path.read_text(encoding="utf-8"))
    cc_data = (data.get("cyclomatic_complexity", {}) or {}).get("data", {}) or {}

    functions: list[dict[str, Any]] = []
    for filepath, items in cc_data.items():
        for func in items or []:
            functions.append(
                {
                    "file": filepath,
                    "name": func.get("name"),
                    "line": func.get("lineno"),
                    "complexity": func.get("complexity"),
                    "type": func.get("type"),
                }
            )

    high = [
        f
        for f in functions
        if isinstance(f.get("complexity"), int) and int(f["complexity"]) > args.threshold
    ]
    high_sorted = sorted(high, key=lambda x: int(x["complexity"]), reverse=True)

    categories: dict[str, int] = {}
    for f in high:
        cat = _bucket_for_file(str(f.get("file") or ""))
        categories[cat] = categories.get(cat, 0) + 1

    payload = {
        "report_path": str(report_path),
        "threshold": args.threshold,
        "total_high_complexity": len(high),
        "top": high_sorted[: args.top],
        "by_category": dict(sorted(categories.items(), key=lambda kv: (-kv[1], kv[0]))),
    }

    if args.json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return 0

    logger.info("复杂度报告: %s", report_path)
    logger.info("高复杂度函数数: %s (threshold>%s)", len(high), args.threshold)
    for i, f in enumerate(payload["top"], start=1):
        logger.info(
            "%s. %s (CC=%s) %s:%s",
            i,
            f.get("name"),
            f.get("complexity"),
            f.get("file"),
            f.get("line"),
        )
    for cat, count in payload["by_category"].items():
        logger.info("by_category %s: %s", cat, count)

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())

"""
文件路径：tools/run_ai_stock_watch_maintenance.py
文件名：run_ai_stock_watch_maintenance.py
文件职责：按正式交易日历批量维护 research-only 关注池并封存幂等日回执。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from zservices.preflight.ai_stock_watch_service import (
    MIN_ANALOG_SAMPLES,
    run_ai_stock_watch_maintenance,
    run_latest_ai_stock_watch_maintenance,
)


def _load_additions(path: str | Path) -> list[dict[str, object]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, list) or any(not isinstance(value, Mapping) for value in payload):
        raise ValueError("ai_stock_watch_additions_invalid")
    return [dict(value) for value in payload]


def run(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run research-only stock watch maintenance")
    parser.add_argument("--project-root", default=".")
    parser.add_argument("--as-of-date")
    parser.add_argument("--account-path")
    parser.add_argument("--additions-json")
    parser.add_argument("--min-samples", type=int, default=MIN_ANALOG_SAMPLES)
    args = parser.parse_args(argv)
    additions = _load_additions(args.additions_json) if args.additions_json else []
    if args.as_of_date:
        receipt = run_ai_stock_watch_maintenance(
            project_root=args.project_root,
            as_of_date=args.as_of_date,
            additions=additions,
            account_path=args.account_path,
            min_samples=args.min_samples,
        )
    else:
        if args.account_path:
            raise ValueError("ai_stock_watch_account_path_requires_as_of_date")
        receipt = run_latest_ai_stock_watch_maintenance(
            project_root=args.project_root,
            additions=additions,
            min_samples=args.min_samples,
        )
    sys.stdout.write(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


def main() -> int:
    return run()


if __name__ == "__main__":
    raise SystemExit(main())

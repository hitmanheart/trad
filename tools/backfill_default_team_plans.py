"""
文件路径：tools/backfill_default_team_plans.py
文件名：backfill_default_team_plans.py
主要功能/职责：批量回填缺失的 trading_plan_default.json（team/default plan）。

使用场景（与你现在遇到的问题直接相关）：
- 历史目录存在 per-trader 计划（trading_plan_{stable,trend,...}.json）
- 但缺少 trading_plan_default.json，导致 PaperTrading 回放/监控口径出现“计划覆盖偏低”

运行建议：
- 为避免生成 __pycache__，请使用：PYTHONDONTWRITEBYTECODE=1 python tools/backfill_default_team_plans.py ...
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from zservices.trading.trading_plan_default_backfill_service import (
    backfill_missing_default_team_plans,
)


def _safe_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--end-date", default=None, help="YYYY-MM-DD (default: latest day under plan_root)")
    parser.add_argument("--horizon-trading-days", type=int, default=260)
    parser.add_argument(
        "--traders",
        default="stable,trend,opportunistic,explorer",
        help="comma-separated trader types used as input (per-trader plans)",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--write-audit",
        action="store_true",
        help="write runtime_data/backfills/default_team_plan_backfill_{last,history}.json",
    )
    parser.add_argument(
        "--rewrite-backfilled",
        action="store_true",
        help="rewrite existing default plans only when generator_id==backfill_default_team_plan_v1",
    )
    args = parser.parse_args()

    traders = [x.strip() for x in str(args.traders).split(",") if x.strip()]
    payload = backfill_missing_default_team_plans(
        plan_root=str(args.plan_root),
        end_date=str(args.end_date) if args.end_date else None,
        horizon_trading_days=int(args.horizon_trading_days),
        trader_types=list(traders),
        dry_run=bool(args.dry_run),
        rewrite_backfilled=bool(args.rewrite_backfilled),
    )

    # Human-friendly summary
    counts = payload.get("counts") if isinstance(payload.get("counts"), dict) else {}
    print(
        "[backfill_default_team_plans] "
        f"days={counts.get('days_considered')} "
        f"written={counts.get('written')} skipped={counts.get('skipped')} errors={counts.get('errors')}"
    )

    if args.write_audit:
        rt = Path("runtime_data") / "backfills"
        last = rt / "default_team_plan_backfill_last.json"
        run_id = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        hist = rt / "default_team_plan_backfill_history" / f"{run_id}.json"
        _safe_write_json(last, payload)
        _safe_write_json(hist, payload)
        print(f"[audit] last={last.as_posix()}")
        print(f"[audit] history={hist.as_posix()}")


if __name__ == "__main__":
    main()

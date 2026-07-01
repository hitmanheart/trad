#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/analyze_raw_vs_formal_research.py
文件名：analyze_raw_vs_formal_research.py
文件职责：基于隔离 research formal 计划与 raw trader 适配计划，生成 raw vs formal 只读对照分析。
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.diagnostics.build_raw_trader_plan_adapter_smoke import build_raw_trader_plan_sandbox
from zservices.trading.trading_plan_offline_evaluation_service import generate_paper_trading_last_report


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _extract_metrics(report: dict[str, Any]) -> dict[str, Any]:
    result = _dict_or_empty(report.get("result"))
    metrics = _dict_or_empty(result.get("metrics_basic"))
    diag = _dict_or_empty(result.get("execution_diagnostics"))
    cash_util = _dict_or_empty(diag.get("cash_utilization"))
    plan_cov = _dict_or_empty(diag.get("plan_coverage"))
    return {
        "status": str(report.get("status") or ""),
        "total_return": metrics.get("total_return"),
        "max_drawdown": metrics.get("max_drawdown"),
        "trade_count": metrics.get("trade_count"),
        "sharpe_ratio": metrics.get("sharpe_ratio"),
        "final_value": metrics.get("final_value"),
        "avg_invested_ratio": cash_util.get("avg_invested_ratio"),
        "avg_cash_ratio": cash_util.get("avg_cash_ratio"),
        "plan_coverage_ratio": plan_cov.get("plan_coverage_ratio"),
    }


def _to_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _delta(a: Any, b: Any) -> float | None:
    fa = _to_float(a)
    fb = _to_float(b)
    if fa is None or fb is None:
        return None
    return float(fa - fb)


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "window_count": 0,
            "raw_better_return_count": 0,
            "formal_better_return_count": 0,
            "same_return_count": 0,
            "avg_return_delta_raw_minus_formal": None,
            "avg_drawdown_delta_raw_minus_formal": None,
            "avg_invested_ratio_delta_raw_minus_formal": None,
            "avg_trade_count_delta_raw_minus_formal": None,
        }

    def _avg(key: str) -> float | None:
        vals: list[float] = []
        for row in rows:
            value = _to_float(row.get(key))
            if value is not None:
                vals.append(value)
        if not vals:
            return None
        return float(sum(vals) / len(vals))

    raw_better = 0
    formal_better = 0
    same = 0
    for row in rows:
        d = _to_float(row.get("total_return_delta_raw_minus_formal"))
        if d is None:
            continue
        if d > 0:
            raw_better += 1
        elif d < 0:
            formal_better += 1
        else:
            same += 1

    return {
        "window_count": int(len(rows)),
        "raw_better_return_count": int(raw_better),
        "formal_better_return_count": int(formal_better),
        "same_return_count": int(same),
        "avg_return_delta_raw_minus_formal": _avg("total_return_delta_raw_minus_formal"),
        "avg_drawdown_delta_raw_minus_formal": _avg("max_drawdown_delta_raw_minus_formal"),
        "avg_invested_ratio_delta_raw_minus_formal": _avg("avg_invested_ratio_delta_raw_minus_formal"),
        "avg_trade_count_delta_raw_minus_formal": _avg("trade_count_delta_raw_minus_formal"),
    }


def _iter_window_ends(plan_root: Path, *, start_date: str, end_date: str) -> list[str]:
    from zservices.trading.trading_plan_generation_shared import (
        resolve_current_formal_team_plan_path,
    )

    days = []
    for day_dir in sorted((p for p in plan_root.iterdir() if p.is_dir()), key=lambda p: p.name):
        path = resolve_current_formal_team_plan_path(day_dir) or (day_dir / "trading_plan_final.json")
        if not path.exists():
            continue
        day = day_dir.name
        if day < str(start_date) or day > str(end_date):
            continue
        days.append(day)
    return days


def _market_bucket(day: str) -> str:
    if str(day).startswith("2024-"):
        return "2024_mixed"
    if str(day).startswith("2025-"):
        return "2025_bull"
    if str(day).startswith("2026-"):
        return "2026_bull"
    return "other"


def main() -> int:
    parser = argparse.ArgumentParser(description="raw vs formal research compare (readonly)")
    parser.add_argument("--formal-plan-root", required=True)
    parser.add_argument("--sandbox-root", default="temp/raw_vs_formal_research")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--horizon", type=int, default=20)
    parser.add_argument("--sample-limit", type=int, default=0, help="0 means all windows")
    args = parser.parse_args()

    formal_plan_root = Path(str(args.formal_plan_root))
    sandbox_root = Path(str(args.sandbox_root))
    raw_plan_root = sandbox_root / "reports" / "trader_plans_raw"

    adapter_summary = build_raw_trader_plan_sandbox(
        source_plan_root=str(formal_plan_root),
        sandbox_plan_root=str(raw_plan_root),
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )

    window_ends = _iter_window_ends(
        formal_plan_root,
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )
    if int(args.sample_limit or 0) > 0:
        window_ends = window_ends[: int(args.sample_limit)]

    rows: list[dict[str, Any]] = []
    by_bucket: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for window_end in window_ends:
        formal_report = generate_paper_trading_last_report(
            plan_root=str(formal_plan_root).replace("\\", "/"),
            trader_type="default",
            window_end=str(window_end),
            horizon=int(args.horizon),
            retention_days=9999,
            write=False,
            apply_epoch_reset=False,
        )
        raw_report = generate_paper_trading_last_report(
            plan_root=str(raw_plan_root).replace("\\", "/"),
            trader_type="default",
            window_end=str(window_end),
            horizon=int(args.horizon),
            retention_days=9999,
            write=False,
            apply_epoch_reset=False,
        )
        formal_metrics = _extract_metrics(formal_report if isinstance(formal_report, dict) else {})
        raw_metrics = _extract_metrics(raw_report if isinstance(raw_report, dict) else {})
        row = {
            "window_end": str(window_end),
            "market_bucket": _market_bucket(str(window_end)),
            "formal": formal_metrics,
            "raw": raw_metrics,
            "total_return_delta_raw_minus_formal": _delta(raw_metrics.get("total_return"), formal_metrics.get("total_return")),
            "max_drawdown_delta_raw_minus_formal": _delta(raw_metrics.get("max_drawdown"), formal_metrics.get("max_drawdown")),
            "avg_invested_ratio_delta_raw_minus_formal": _delta(raw_metrics.get("avg_invested_ratio"), formal_metrics.get("avg_invested_ratio")),
            "trade_count_delta_raw_minus_formal": _delta(raw_metrics.get("trade_count"), formal_metrics.get("trade_count")),
        }
        rows.append(row)
        by_bucket[str(row["market_bucket"])].append(row)

    out = {
        "status": "ok",
        "inputs": {
            "formal_plan_root": str(formal_plan_root).replace("\\", "/"),
            "raw_plan_root": str(raw_plan_root).replace("\\", "/"),
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "horizon": int(args.horizon),
            "sample_limit": int(args.sample_limit),
        },
        "adapter_summary": adapter_summary,
        "coverage": {
            "window_count": int(len(window_ends)),
            "first_window_end": window_ends[0] if window_ends else None,
            "last_window_end": window_ends[-1] if window_ends else None,
        },
        "summary_all": _summarize_rows(rows),
        "summary_by_market_bucket": {bucket: _summarize_rows(bucket_rows) for bucket, bucket_rows in sorted(by_bucket.items())},
        "window_rows": rows,
        "facts_only": True,
    }
    _safe_write_json(sandbox_root / "raw_vs_formal_research_last.json", out)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

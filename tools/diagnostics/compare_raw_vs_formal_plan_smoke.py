"""
文件路径：tools/diagnostics/compare_raw_vs_formal_plan_smoke.py
文件名：compare_raw_vs_formal_plan_smoke.py
文件职责：
- 对同一历史窗口同时执行正式层与原始层 paper replay；
- 生成最小对照摘要，服务于原始层 vs 正式层代表窗口 smoke。
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from zservices.trading.trading_plan_offline_evaluation_service import generate_paper_trading_last_report

from tools.diagnostics.build_raw_trader_plan_adapter_smoke import build_raw_trader_plan_sandbox


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _extract_core_metrics(report: dict[str, Any]) -> dict[str, Any]:
    result = report.get("result") if isinstance(report.get("result"), dict) else {}
    metrics = result.get("metrics_basic") if isinstance(result.get("metrics_basic"), dict) else {}
    diag = result.get("execution_diagnostics") if isinstance(result.get("execution_diagnostics"), dict) else {}
    cash_util = diag.get("cash_utilization") if isinstance(diag.get("cash_utilization"), dict) else {}
    return {
        "status": report.get("status"),
        "total_return": metrics.get("total_return"),
        "max_drawdown": metrics.get("max_drawdown"),
        "sharpe_ratio": metrics.get("sharpe_ratio"),
        "trade_count": metrics.get("trade_count"),
        "final_value": metrics.get("final_value"),
        "avg_invested_ratio": cash_util.get("avg_invested_ratio"),
        "avg_cash_ratio": cash_util.get("avg_cash_ratio"),
        "plan_coverage_ratio": ((diag.get("plan_coverage") or {}).get("plan_coverage_ratio") if isinstance(diag.get("plan_coverage"), dict) else None),
    }


def _run_one_report(*, plan_root: str, window_end: str, horizon: int) -> tuple[dict[str, Any], float]:
    t0 = time.perf_counter()
    report = generate_paper_trading_last_report(
        plan_root=str(plan_root).replace("\\", "/"),
        trader_type="default",
        window_end=str(window_end),
        horizon=int(horizon),
        retention_days=9999,
        write=False,
        apply_epoch_reset=False,
    )
    elapsed = time.perf_counter() - t0
    return (report if isinstance(report, dict) else {"status": "error", "reason": "invalid_report"}), elapsed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-plan-root", default="reports/trader_plans")
    parser.add_argument("--sandbox-root", default="temp/raw_vs_formal_compare_smoke")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--window-end", required=True)
    parser.add_argument("--horizon", type=int, default=20)
    args = parser.parse_args()

    sandbox_root = Path(str(args.sandbox_root))
    raw_plan_root = sandbox_root / "reports" / "trader_plans_raw"

    adapter_summary = build_raw_trader_plan_sandbox(
        source_plan_root=str(args.source_plan_root),
        sandbox_plan_root=str(raw_plan_root),
        start_date=str(args.start_date),
        end_date=str(args.end_date),
    )

    formal_report, formal_seconds = _run_one_report(
        plan_root=str(args.source_plan_root),
        window_end=str(args.window_end),
        horizon=int(args.horizon),
    )
    raw_report, raw_seconds = _run_one_report(
        plan_root=str(raw_plan_root),
        window_end=str(args.window_end),
        horizon=int(args.horizon),
    )

    formal_metrics = _extract_core_metrics(formal_report)
    raw_metrics = _extract_core_metrics(raw_report)
    compare = {
        "total_return_delta_raw_minus_formal": (
            None
            if raw_metrics.get("total_return") is None or formal_metrics.get("total_return") is None
            else float(raw_metrics.get("total_return") or 0.0) - float(formal_metrics.get("total_return") or 0.0)
        ),
        "max_drawdown_delta_raw_minus_formal": (
            None
            if raw_metrics.get("max_drawdown") is None or formal_metrics.get("max_drawdown") is None
            else float(raw_metrics.get("max_drawdown") or 0.0) - float(formal_metrics.get("max_drawdown") or 0.0)
        ),
        "avg_invested_ratio_delta_raw_minus_formal": (
            None
            if raw_metrics.get("avg_invested_ratio") is None or formal_metrics.get("avg_invested_ratio") is None
            else float(raw_metrics.get("avg_invested_ratio") or 0.0) - float(formal_metrics.get("avg_invested_ratio") or 0.0)
        ),
        "trade_count_delta_raw_minus_formal": (
            None
            if raw_metrics.get("trade_count") is None or formal_metrics.get("trade_count") is None
            else float(raw_metrics.get("trade_count") or 0.0) - float(formal_metrics.get("trade_count") or 0.0)
        ),
    }

    out = {
        "status": "ok",
        "inputs": {
            "source_plan_root": str(args.source_plan_root),
            "sandbox_root": str(sandbox_root).replace("\\", "/"),
            "start_date": str(args.start_date),
            "end_date": str(args.end_date),
            "window_end": str(args.window_end),
            "horizon": int(args.horizon),
        },
        "adapter_summary": adapter_summary,
        "formal": {
            "elapsed_seconds": round(formal_seconds, 3),
            "metrics": formal_metrics,
        },
        "raw": {
            "elapsed_seconds": round(raw_seconds, 3),
            "metrics": raw_metrics,
        },
        "compare": compare,
    }
    _safe_write_json(sandbox_root / "raw_vs_formal_compare_smoke_last.json", out)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

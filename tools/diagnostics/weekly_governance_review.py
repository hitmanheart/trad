#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/weekly_governance_review.py
文件名：weekly_governance_review.py
文件职责：
- "周评审"一键产物：把本周需要的 governance 证据产物一次性生成并落盘（facts-only）。

本脚本会做（均为 monitoring-only，不自动修改生产语义/生产配置）：
- MarketEnv->Trader 校准策略默认刷新已退役；显式研究入口保留
- Walk-forward 治理汇总（基于 offline_eval_history 的事实统计）
- TradingPolicy tuning（facts-only 网格扫描，输出 best candidate；不自动写入 production config）
- PositionSizing Bayes/Kelly 周度自动复评默认已退役；显式研究入口保留
- 生成"周评审一键治理回执"SSOT：runtime_data/weekly_governance_review_last.json（+ history；facts-only）

运行位置：
- 推荐容器内执行（与 README 的生产路径一致）：
  docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py"
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _short(obj: Any) -> Any:
    """Keep stdout concise (avoid dumping huge reports)."""
    if isinstance(obj, dict):
        keep = {}
        for k in ("status", "summary", "reason", "reason_metrics", "window_end", "generated_at", "run_id", "artifacts", "best", "usage_contract"):
            if k in obj:
                keep[k] = obj.get(k)
        # Make "best" easy to scan for tuning reports.
        if "best" in keep and isinstance(keep.get("best"), dict):
            cand = (keep["best"] or {}).get("candidate")
            if isinstance(cand, dict):
                keep["best_candidate"] = dict(cand)
        return keep or {"keys": list(obj.keys())[:20]}
    return obj


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-market-env", action="store_true")
    ap.add_argument("--skip-walk-forward", action="store_true")
    ap.add_argument("--skip-policy-tuning", action="store_true")
    ap.add_argument("--policy-tuning-horizon", type=int, default=60)
    ap.add_argument("--walk-forward-max-files", type=int, default=80)
    ap.add_argument("--offline-eval-history-dir", default="", help="显式隔离 replay 的 offline_eval_reports 目录")
    args = ap.parse_args()

    # 默认"最顺滑"路径：调用 preflight service 生成 weekly_governance_review SSOT，
    # 并在 stdout 打印精简摘要（避免刷屏）。
    #
    # 若用户显式要求 skip*，则进入 legacy 模式（只生成所选分片，不写 weekly_governance_review_last.json）。
    legacy = bool(args.skip_market_env or args.skip_walk_forward or args.skip_policy_tuning)

    out: dict[str, Any] = {"status": "ok", "results": {}, "facts_only": True, "mode": ("legacy" if legacy else "ssot")}

    if not legacy:
        from zservices.preflight.weekly_governance_review_service import generate_weekly_governance_review_report

        rep = generate_weekly_governance_review_report(
            policy_tuning_horizon_trading_days=int(args.policy_tuning_horizon),
            walk_forward_max_files=int(args.walk_forward_max_files),
            walk_forward_offline_eval_history_dir=str(args.offline_eval_history_dir or "") or None,
            write=True,
        )
        # Keep stdout concise.
        out["status"] = str(rep.get("status") or "ok")
        res = _as_dict(rep.get("results"))
        arts = _as_dict(rep.get("artifacts"))
        out["results"] = {
            "market_env_trader_weight_policy": _short(res.get("market_env_trader_weight_policy")),
            "market_env_validation": _short(res.get("market_env_validation")),
            "walk_forward_governance_report": _short(res.get("walk_forward_governance_report")),
            "trading_policy_tuning_report": _short(res.get("trading_policy_tuning_report")),
            "market_breadth_crosscheck": _short(res.get("market_breadth_crosscheck")),
            "stable_env_shadow_summary": _short(res.get("stable_env_shadow_summary")),
            "team_arbitration_weight_policy_compare": _short(res.get("team_arbitration_weight_policy_compare")),
            "position_sizing_mode_offline_compare_batch": _short(res.get("position_sizing_mode_offline_compare_batch")),
            "position_sizing_mode_policy": _short(res.get("position_sizing_mode_policy")),
            "exit_policy_offline_compare_batch": _short(res.get("exit_policy_offline_compare_batch")),
            "trader_style_snapshot": _short(res.get("trader_style_snapshot")),
        }
        out["artifacts"] = {
            "weekly_governance_review_last": arts.get("weekly_governance_review_last"),
            "weekly_governance_review_history": arts.get("weekly_governance_review_history"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if not args.skip_market_env:
        out["results"]["market_env_trader_weight_policy"] = {
            "status": "skipped",
            "reason": "market_env_trader_policy_default_refresh_retired",
            "facts_only": True,
        }

    if not args.skip_walk_forward:
        from tools.diagnostics.walk_forward_governance_report import (
            generate_walk_forward_governance_report,
        )

        if not str(args.offline_eval_history_dir or "").strip():
            raise ValueError("--offline-eval-history-dir is required when walk-forward is enabled")
        wf = generate_walk_forward_governance_report(
            offline_eval_history_dir=Path(str(args.offline_eval_history_dir)),
            max_files=int(args.walk_forward_max_files),
            write=True,
        )
        out["results"]["walk_forward_governance_report"] = _short(wf)

    if not args.skip_policy_tuning:
        from zservices.trading.trading_plan_offline_evaluation_service import (
            generate_trading_policy_tuning_report,
        )

        tp = generate_trading_policy_tuning_report(horizon_trading_days=int(args.policy_tuning_horizon), write=True)
        out["results"]["trading_policy_tuning_report"] = _short(tp)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

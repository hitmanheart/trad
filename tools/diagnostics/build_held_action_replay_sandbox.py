#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/build_held_action_replay_sandbox.py
文件名：build_held_action_replay_sandbox.py
文件职责：运行隔离 held_action replay sandbox，补 held 历史样本与 formal_candidate 研究证据。
"""

from __future__ import annotations

import argparse
from typing import Any

from zservices.trading.replay.index_service import (
    DEFAULT_RUNTIME_INPUT_ROOT,
    DEFAULT_SANDBOX_ROOT,
    DEFAULT_TRADER_TYPES,
    run_held_action_replay_sandbox,
)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _bootstrap_cli_services() -> None:
    """Initialize the standard DI composition root for standalone sandbox runs."""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="运行隔离 held_action replay sandbox")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--round1-replay-mode", default="rebuild_all_with_current_incumbents")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument("--runtime-input-root", default=str(DEFAULT_RUNTIME_INPUT_ROOT))
    parser.add_argument("--sandbox-root-base", default=str(DEFAULT_SANDBOX_ROOT))
    parser.add_argument("--trader-types", default=",".join(DEFAULT_TRADER_TYPES))
    parser.add_argument("--max-dates-per-root", type=int, default=120)
    parser.add_argument("--paper-horizon", type=int, default=120)
    parser.add_argument("--example-limit", type=int, default=20)
    parser.add_argument("--paper-trader-type", required=True)
    parser.add_argument(
        "--enable-opportunistic-research-candidate-a",
        action="store_true",
        help="为 round2 opportunistic held 样本启用 candidate A research-only override",
    )
    parser.add_argument("--trace-id", default="")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    _bootstrap_cli_services()
    trader_types = [item.strip() for item in str(args.trader_types or "").split(",") if item.strip()]
    payload = run_held_action_replay_sandbox(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        plan_root=str(args.plan_root),
        round1_replay_mode=str(args.round1_replay_mode),
        snapshot_root=str(args.snapshot_root),
        runtime_input_root=str(args.runtime_input_root),
        sandbox_root_base=str(args.sandbox_root_base),
        trader_types=trader_types,
        max_dates_per_root=int(args.max_dates_per_root),
        paper_horizon=int(args.paper_horizon),
        example_limit=int(args.example_limit),
        paper_trader_type=str(args.paper_trader_type or ""),
        enable_opportunistic_research_candidate_a=bool(
            args.enable_opportunistic_research_candidate_a
        ),
        trace_id=str(args.trace_id or ""),
    )
    artifacts = _as_dict(payload.get("artifacts"))
    evidence = _as_dict(payload.get("evidence"))
    summary = _as_dict(evidence.get("summary"))
    print("build_held_action_replay_sandbox ok")
    print(f"trace_id {str(payload.get('trace_id') or '')}")
    print(f"sandbox_root {str(artifacts.get('sandbox_root') or '')}")
    print(f"round2_plan_root {str(artifacts.get('round2_plan_root') or '')}")
    print(f"evidence_headline {str(summary.get('headline') or '')}")
    print(f"evidence_last {str(artifacts.get('evidence_last_path') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

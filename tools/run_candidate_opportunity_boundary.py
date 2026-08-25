#!/usr/bin/env python3
"""
文件路径：tools/run_candidate_opportunity_boundary.py
文件名：run_candidate_opportunity_boundary.py
文件职责：在显式 research 输出根内运行候选机会边界只读诊断，并在 CLI 边界装配既有 DI 组合根。
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

from zservices.preflight.candidate_opportunity_boundary_service import (
    generate_candidate_opportunity_boundary_report,
)


class _RunSummary(TypedDict):
    trader_type: str
    status: str
    projection_capture_status: str
    rl_selection_capture_status: str
    projection_capture_rate: object
    rl_selection_capture_rate: object
    total_capture_rate: object
    output_path: str


def _parse_trader_types(value: str) -> list[str]:
    traders = [item.strip().lower() for item in str(value).split(",") if item.strip()]
    allowed = {"stable", "trend", "opportunistic", "explorer"}
    if not traders or any(item not in allowed for item in traders):
        raise ValueError("trader_types_must_be_subset_of_stable_trend_opportunistic_explorer")
    return list(dict.fromkeys(traders))


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Research-only candidate opportunity boundary. It never writes formal plans or evaluation SSOTs."
    )
    parser.add_argument("--plan-root", required=True, help="Frozen per-day formal trader plan root")
    parser.add_argument("--runtime-root", default="runtime_data", help="Runtime root containing candidate history")
    parser.add_argument("--unified-root", default="trad_data/unified", help="Unified data root")
    parser.add_argument("--output-root", required=True, help="New or isolated research output root")
    parser.add_argument("--trader-types", default="stable,trend,opportunistic,explorer")
    parser.add_argument("--signal-window-start", required=True, help="Inclusive signal day, YYYY-MM-DD")
    parser.add_argument("--signal-window-end", required=True, help="Inclusive signal day, YYYY-MM-DD")
    parser.add_argument(
        "--data-cutoff-date",
        required=True,
        help="Inclusive market-data cutoff, YYYY-MM-DD; later local files are ignored",
    )
    parser.add_argument("--holding-days", type=int, required=True)
    parser.add_argument(
        "--initial-capital",
        type=float,
        default=50000.0,
        help="Independent standard seat capital; current fair25d convention is 50000",
    )
    parser.add_argument("--min-signal-days", type=int, default=20)
    parser.add_argument(
        "--candidate-snapshot-root",
        required=True,
        help="Frozen selector snapshot root from the same research/fair25d plan input.",
    )
    return parser.parse_args(argv)


def _bootstrap_research_runtime_dependencies() -> None:
    """Keep DI setup at the standalone CLI boundary, not in the domain service."""
    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.bootstrap import get_container

    register_di_lifecycle_services(get_container())


def run(args: argparse.Namespace) -> list[_RunSummary]:
    traders = _parse_trader_types(str(args.trader_types))
    output_root = Path(str(args.output_root))
    snapshot_value = str(args.candidate_snapshot_root).strip()
    if not snapshot_value:
        raise ValueError("candidate_snapshot_root_required")
    snapshot_root = Path(snapshot_value)
    _bootstrap_research_runtime_dependencies()

    summaries: list[_RunSummary] = []
    for trader in traders:
        report = generate_candidate_opportunity_boundary_report(
            plan_root=Path(str(args.plan_root)),
            runtime_root=Path(str(args.runtime_root)),
            unified_root=Path(str(args.unified_root)),
            output_root=output_root,
            trader_type=trader,
            signal_window_start=str(args.signal_window_start),
            signal_window_end=str(args.signal_window_end),
            data_cutoff_date=str(args.data_cutoff_date),
            holding_days=int(args.holding_days),
            initial_capital=float(args.initial_capital),
            min_signal_days=int(args.min_signal_days),
            candidate_snapshot_root=snapshot_root,
        )
        result = report.get("result")
        result_dict = result if isinstance(result, dict) else {}
        status = str(report.get("status") or "")
        run_key = (
            f"{trader}_{str(args.signal_window_start).replace('-', '')}_"
            f"{str(args.signal_window_end).replace('-', '')}_h{int(args.holding_days)}"
        )
        summaries.append(
            {
                "trader_type": trader,
                "status": status,
                "projection_capture_status": str(
                    result_dict.get("projection_capture_status") or ""
                ),
                "rl_selection_capture_status": str(
                    result_dict.get("rl_selection_capture_status") or ""
                ),
                "projection_capture_rate": result_dict.get("projection_capture_rate"),
                "rl_selection_capture_rate": result_dict.get(
                    "rl_selection_capture_rate"
                ),
                "total_capture_rate": result_dict.get("total_capture_rate"),
                "output_path": (
                    (output_root / run_key / "summary.json").as_posix() if status == "ready" else ""
                ),
            }
        )
    return summaries


def main(argv: Sequence[str] | None = None) -> int:
    summaries = run(_parse_args(argv))
    print(json.dumps({"research_only": True, "results": summaries}, ensure_ascii=False, indent=2))
    return 0 if all(item["status"] == "ready" for item in summaries) else 2


if __name__ == "__main__":
    raise SystemExit(main())

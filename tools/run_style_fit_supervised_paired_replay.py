#!/usr/bin/env python3
"""
文件路径：tools/run_style_fit_supervised_paired_replay.py
文件名：run_style_fit_supervised_paired_replay.py
文件职责：
- 提供监督式 style_fit 最小配对回放 CLI；
- 只生成隔离研究证据，不修改正式 selector registry、不改正式 stock_selection history。
"""

from __future__ import annotations

import argparse
import json

from zservices.trading.style_fit_supervised_paired_replay_service import (
    generate_style_fit_supervised_paired_replay_report,
)


def _split_csv(raw: str) -> list[str]:
    return [str(item).strip() for item in str(raw or "").split(",") if str(item).strip()]


def _split_int_csv(raw: str) -> list[int]:
    out: list[int] = []
    for item in _split_csv(raw):
        try:
            out.append(int(item))
        except Exception:
            continue
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Run minimal supervised style_fit paired replay.")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--trader-types", default="default,stable,trend,opportunistic,explorer")
    parser.add_argument("--horizons", default="5,20,60")
    parser.add_argument("--source-snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument("--shadow-manifest-path", default="")
    parser.add_argument("--shadow-summary-path", default="")
    parser.add_argument("--blend-alpha", type=float, default=0.05)
    parser.add_argument(
        "--replay-mode",
        default="rebuild_all_with_current_incumbents",
        choices=["historical_artifacts_only", "rebuild_missing_artifacts", "rebuild_all_with_current_incumbents"],
    )
    parser.add_argument("--window-sampling", default="latest_only", choices=["latest_only", "weekly"])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-run-replay", action="store_true")
    parser.add_argument("--precheck-only", action="store_true")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args()

    report = generate_style_fit_supervised_paired_replay_report(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        trader_types=_split_csv(args.trader_types),
        horizons=_split_int_csv(args.horizons),
        source_snapshot_root=str(args.source_snapshot_root),
        shadow_manifest_path=str(args.shadow_manifest_path or ""),
        shadow_summary_path=str(args.shadow_summary_path or ""),
        blend_alpha=float(args.blend_alpha),
        replay_mode=str(args.replay_mode),
        window_sampling=str(args.window_sampling),
        dry_run=bool(args.dry_run),
        run_replay=not bool(args.no_run_replay),
        precheck_only=bool(args.precheck_only),
        write=not bool(args.no_write),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if str(report.get("status") or "").lower() not in {"error"} else 2


if __name__ == "__main__":
    raise SystemExit(main())

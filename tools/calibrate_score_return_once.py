"""
文件路径：tools/calibrate_score_return_once.py
文件名：calibrate_score_return_once.py
文件职责：生成 score→return 校准报告（facts-only，一次性运行）。

用途（人话）：
- 把默认/team 计划里的 policy_entry_score（0~1）映射到“未来 N 交易日的扣费后期望收益”，
  为后续自动切换/止盈止损策略提供数字化证据；
- 读取本地证据并打印报告。全局 calibration latest/history 的写入已退役。
- 默认窗口跟随当前公平对比口径：25 个交易日。
"""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import redirect_stdout


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline-eval-history-dir", required=True, help="显式隔离 replay 的 offline_eval_reports 目录")
    ap.add_argument("--plan-root", default="reports/trader_plans")
    ap.add_argument("--trader-types", default="default", help="comma-separated (default only is recommended)")
    ap.add_argument("--horizons", default="25", help="comma-separated trading days")
    ap.add_argument("--max-windows", type=int, default=16)
    ap.add_argument("--retention-days", type=int, default=180)
    ap.add_argument("--min-total-samples", type=int, default=200)
    ap.add_argument(
        "--paper-min-total-samples",
        type=int,
        default=0,
        help="paper/dev readiness threshold; <=0 means reuse --min-total-samples",
    )
    ap.add_argument("--min-samples-per-bucket", type=int, default=20)
    ap.add_argument("--max-age-days", type=int, default=21)
    ap.add_argument("--as-of-date", default="", help="YYYY-MM-DD；用于离线回放避免偷看未来（仅使用 window_end<=as_of 的证据）")
    ap.add_argument(
        "--no-write",
        action="store_true",
        help="兼容参数。校准报告始终只打印。",
    )
    ap.add_argument(
        "--write-legacy-global",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    args = ap.parse_args()
    if args.write_legacy_global:
        ap.error("--write-legacy-global 已退役。请移除此参数，读取校准报告输出。")
    return args


def _split_csv(s: str) -> list[str]:
    return [x.strip() for x in str(s or "").split(",") if x.strip()]


def main() -> int:
    args = _parse_args()
    # Imports and DI may emit diagnostics. Keep stdout available for the JSON report.
    with redirect_stdout(sys.stderr):
        from bootstrap_app_services import register_di_lifecycle_services
        from zinfra.di.bootstrap import get_container
        from zservices.trading.score_return_calibration_service import (
            ScoreReturnCalibrationInputs,
            generate_score_return_calibration_report,
        )

        register_di_lifecycle_services(get_container())

    inp = ScoreReturnCalibrationInputs(
        offline_eval_history_dir=str(args.offline_eval_history_dir),
        plan_root=str(args.plan_root),
        trader_types=_split_csv(args.trader_types) or ["default"],
        horizons_days=[int(x) for x in _split_csv(args.horizons) if str(x).isdigit()] or [25],
        as_of_date=str(args.as_of_date).strip() or None,
        retention_days=int(args.retention_days),
        max_windows=int(args.max_windows),
        min_total_samples=int(args.min_total_samples),
        paper_min_total_samples=(
            int(args.paper_min_total_samples) if int(args.paper_min_total_samples) > 0 else None
        ),
        min_samples_per_bucket=int(args.min_samples_per_bucket),
        max_age_days=int(args.max_age_days),
    )

    with redirect_stdout(sys.stderr):
        rep = generate_score_return_calibration_report(inputs=inp, write=False)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

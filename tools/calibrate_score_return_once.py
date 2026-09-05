"""
文件路径：tools/calibrate_score_return_once.py
文件名：calibrate_score_return_once.py
文件职责：生成 score→return 校准报告（facts-only，一次性运行）。

用途（人话）：
- 把默认/team 计划里的 policy_entry_score（0~1）映射到“未来 N 交易日的扣费后期望收益”，
  为后续自动切换/止盈止损策略提供数字化证据；
- 只读本地 SSOT，不触网取数；兼容写入路径仍可落盘
  `runtime_data/score_return_calibration_last.json`（+history），但该全局产物已退役，不得当作当前正式 SSOT。
  显式隔离输入不等于隔离输出；在 writer 完成单独迁移前，优先使用 `--no-write`，不要把本脚本当作当前正式链。
- 默认窗口跟随当前公平对比口径：25 个交易日。
"""

from __future__ import annotations

import argparse
import json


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
        help="兼容参数：只打印，不写入任何产物（默认已是只读）。",
    )
    ap.add_argument(
        "--write-legacy-global",
        action="store_true",
        help="显式写入已退役全局 calibration latest/history；仅兼容迁移使用，默认关闭。",
    )
    return ap.parse_args()


def _split_csv(s: str) -> list[str]:
    return [x.strip() for x in str(s or "").split(",") if x.strip()]


def main() -> int:
    args = _parse_args()
    from zservices.trading.score_return_calibration_service import (
        ScoreReturnCalibrationInputs,
        generate_score_return_calibration_report,
    )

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

    rep = generate_score_return_calibration_report(
        inputs=inp,
        write=bool(args.write_legacy_global) and not bool(args.no_write),
    )
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
文件路径：tools/run_stock_selection_weekly_compare_p0.py
文件名：run_stock_selection_weekly_compare_p0.py
文件职责：
- 用“容器/离线”方式生成阶段一周度对比报告（SL vs LGBM；MoE shadow 仅留证据但不参与 recommendation）。
- 便于复现实验：固定输出到 runtime_data/stock_selection_moe_weekly_compare_last.json（以及 history 目录）。

用法（容器内）：
  python tools/run_stock_selection_weekly_compare_p0.py --months 6 --end-date 2026-02-11 --recompute
  # 证据对照：两批随机基线（避免单次随机偏差），并跑组合层 deep backtest（输出 10 万资金盈亏）
  python tools/run_stock_selection_weekly_compare_p0.py --months 6 --end-date 2026-02-11 --baseline-random --baseline-random-runs 2 --baseline-deep
"""

from __future__ import annotations

import argparse
import json

from zservices.trading.stock_selection_moe_weekly_compare_service import (
    ComparePolicy,
    generate_stock_selection_moe_weekly_compare_report,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=6)
    ap.add_argument("--end-date", type=str, default="")
    ap.add_argument(
        "--lgbm-manifest-path",
        type=str,
        default="",
        help="显式绑定 compare 使用的 LGBM manifest；正式证据推荐传入，避免混到不同批次模型。",
    )
    ap.add_argument("--recompute", action="store_true")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument(
        "--week-stride",
        type=int,
        default=1,
        help="周采样步进：1=逐周；4=每4周取1周（用于24/30个月长窗口快速对比）",
    )
    ap.add_argument(
        "--trader-types",
        type=str,
        default="",
        help="逗号分隔；为空则使用默认 4 类 trader（stable,trend,opportunistic,explorer）",
    )
    ap.add_argument(
        "--deep-backtest-trader-types",
        type=str,
        default="stable,trend,opportunistic,explorer",
        help="逗号分隔；哪些 trader 要跑组合层深度回测（默认 4 类 trader 全部参与）",
    )
    ap.add_argument(
        "--lgbm-sticky-keep-ratio",
        type=float,
        default=0.0,
        help="LGBM 降换手实验：sticky TopK 的保留比例（0=关闭；建议 0.3~0.7）。仅用于对比实验，不进 recommendation。",
    )
    ap.add_argument(
        "--lgbm-sticky-deep",
        action="store_true",
        help="为 sticky 实验额外跑 deep backtest（会明显增加耗时；长窗口不建议打开）。",
    )
    ap.add_argument(
        "--baseline-random",
        action="store_true",
        help="加入 baseline：从候选池随机选 TopK（仅作为对照证据，不进 recommendation）。",
    )
    ap.add_argument(
        "--baseline-random-runs",
        type=int,
        default=1,
        help="baseline_random 批次数（用于避免单次随机抽样偶然性；默认 1，建议 2）。",
    )
    ap.add_argument(
        "--baseline-amount",
        action="store_true",
        help="加入 baseline：按当日成交额 amount 排序选 TopK（仅作为对照证据，不进 recommendation）。",
    )
    ap.add_argument(
        "--baseline-deep",
        action="store_true",
        help="为 baseline 额外跑 deep backtest（会明显增加耗时；长窗口不建议打开）。",
    )
    args = ap.parse_args()

    def _split_csv(s: str) -> list[str]:
        return [x.strip() for x in str(s or "").split(",") if x.strip()]

    trader_types = _split_csv(args.trader_types) or ["stable", "trend", "opportunistic", "explorer"]
    deep_bt = tuple(_split_csv(args.deep_backtest_trader_types) or [])

    pol = ComparePolicy(
        months=int(args.months),
        deep_backtest_trader_types=deep_bt,
        week_stride=int(args.week_stride),
        lgbm_sticky_keep_ratio=float(args.lgbm_sticky_keep_ratio or 0.0),
        lgbm_sticky_enable_deep_backtest=bool(args.lgbm_sticky_deep),
        baseline_random_enabled=bool(args.baseline_random),
        baseline_amount_enabled=bool(args.baseline_amount),
        baseline_random_runs=int(args.baseline_random_runs),
        baseline_enable_deep_backtest=bool(args.baseline_deep),
    )
    res = generate_stock_selection_moe_weekly_compare_report(
        policy=pol,
        trader_types=trader_types,
        end_date=(str(args.end_date).strip() or None),
        lgbm_manifest_path=(str(args.lgbm_manifest_path).strip() or None),
        recompute=bool(args.recompute),
        write=(not bool(args.no_write)),
        trace_id=f"p0_compare_{int(args.months)}m",
    )
    print(
        json.dumps(
            {
                "success": res.get("success"),
                "error": res.get("error"),
                "window": res.get("window"),
                "recommendation": res.get("recommendation"),
                "data_preflight": res.get("data_preflight"),
                "out_last": "runtime_data/stock_selection_moe_weekly_compare_last.json",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if bool(res.get("success")) else 1


if __name__ == "__main__":
    raise SystemExit(main())

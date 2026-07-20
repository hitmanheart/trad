"""
文件路径：tools/submit_phase0_offline_compare_request.py
文件名：submit_phase0_offline_compare_request.py
文件职责：提交 Phase0 离线对照任务请求到 canonical inbox，供 scheduler 容器消费。

我们想做什么（目标）：
- 给运维/新人一个稳定、易用的统一提交入口，避免继续直接运行旧诊断脚本。

为什么要做（贴近炒股赚钱）：
- Phase0 决定“仓位 cap + 分批执行”是否值得启用，是整个真实交易主链的地基；入口越统一，越不容易把成本/换手/回撤证据看乱。

做完如何判断有没有用（验收）：
- 执行脚本后，`runtime_data/task_requests/inbox/` 下会出现一份 `phase0_offline_compare` 请求 JSON。
- 注意：这只是研究/治理对照任务入口，不是正式交易计划生成入口，也不会直接改生产配置。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from tools.submit_offline_compare_request_common import submit_offline_compare_request


def submit_phase0_offline_compare_request(
    *,
    window_end: str,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = 'runtime_data/stock_selection_history',
    account_snapshot_root: str | None = None,
    plan_root_off: str = 'reports/phase0_compare/plans_off',
    plan_root_on: str = 'reports/phase0_compare/plans_on',
    overwrite_plans: bool = False,
    skip_plan_generation: bool = False,
    max_plan_build_count: int = 40,
    allow_long_plan_rebuild: bool = False,
    max_trade_fraction_per_day: float = 0.5,
    target_gross_exposure_off: float | None = None,
    target_gross_exposure_on: float | None = None,
    position_sizing_mode_off: str | None = None,
    position_sizing_mode_on: str | None = None,
    position_sizing_apply_mode_off: str | None = None,
    position_sizing_apply_mode_on: str | None = None,
    rebalance_scheduler_mode_off: str | None = None,
    rebalance_scheduler_mode_on: str | None = None,
    rebalance_scheduler_apply_mode_off: str | None = None,
    rebalance_scheduler_apply_mode_on: str | None = None,
    source: str = 'cli:phase0_offline_compare',
    base_dir: str = 'runtime_data/task_requests',
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        'window_end': str(window_end).strip(),
        'eval_horizon_trading_days': int(eval_horizon_trading_days),
        'snapshot_root': str(snapshot_root),
        'plan_root_off': str(plan_root_off),
        'plan_root_on': str(plan_root_on),
        'overwrite_plans': bool(overwrite_plans),
        'skip_plan_generation': bool(skip_plan_generation),
        'max_plan_build_count': int(max_plan_build_count),
        'allow_long_plan_rebuild': bool(allow_long_plan_rebuild),
        'max_trade_fraction_per_day': float(max_trade_fraction_per_day),
    }
    if target_gross_exposure_off is not None:
        payload['target_gross_exposure_off'] = float(target_gross_exposure_off)
    if target_gross_exposure_on is not None:
        payload['target_gross_exposure_on'] = float(target_gross_exposure_on)
    if account_snapshot_root is not None and str(account_snapshot_root).strip():
        payload['account_snapshot_root'] = str(account_snapshot_root).strip()
    optional = {
        'position_sizing_mode_off': position_sizing_mode_off,
        'position_sizing_mode_on': position_sizing_mode_on,
        'position_sizing_apply_mode_off': position_sizing_apply_mode_off,
        'position_sizing_apply_mode_on': position_sizing_apply_mode_on,
        'rebalance_scheduler_mode_off': rebalance_scheduler_mode_off,
        'rebalance_scheduler_mode_on': rebalance_scheduler_mode_on,
        'rebalance_scheduler_apply_mode_off': rebalance_scheduler_apply_mode_off,
        'rebalance_scheduler_apply_mode_on': rebalance_scheduler_apply_mode_on,
    }
    for key, value in optional.items():
        if value is not None and str(value).strip():
            payload[key] = str(value).strip()
    if not payload['window_end']:
        raise ValueError('window_end_required')
    return submit_offline_compare_request(
        request_type='phase0_offline_compare',
        payload=payload,
        source=str(source),
        base_dir=str(base_dir),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--window-end', required=True, help='YYYY-MM-DD')
    parser.add_argument('--eval-horizon-trading-days', type=int, default=60)
    parser.add_argument('--snapshot-root', default='runtime_data/stock_selection_history')
    parser.add_argument('--account-snapshot-root', default=None)
    parser.add_argument('--plan-root-off', default='reports/phase0_compare/plans_off')
    parser.add_argument('--plan-root-on', default='reports/phase0_compare/plans_on')
    parser.add_argument('--overwrite-plans', action='store_true')
    parser.add_argument('--skip-plan-generation', action='store_true')
    parser.add_argument('--max-plan-build-count', type=int, default=40)
    parser.add_argument('--allow-long-plan-rebuild', action='store_true')
    parser.add_argument('--max-trade-fraction-per-day', type=float, default=0.5)
    parser.add_argument('--target-gross-exposure-off', type=float, default=None)
    parser.add_argument('--target-gross-exposure-on', type=float, default=None)
    parser.add_argument('--position-sizing-mode-off', default=None)
    parser.add_argument('--position-sizing-mode-on', default=None)
    parser.add_argument('--position-sizing-apply-mode-off', default=None)
    parser.add_argument('--position-sizing-apply-mode-on', default=None)
    parser.add_argument('--rebalance-scheduler-mode-off', default=None)
    parser.add_argument('--rebalance-scheduler-mode-on', default=None)
    parser.add_argument('--rebalance-scheduler-apply-mode-off', default=None)
    parser.add_argument('--rebalance-scheduler-apply-mode-on', default=None)
    parser.add_argument('--source', default='cli:phase0_offline_compare')
    parser.add_argument('--task-request-base-dir', default='runtime_data/task_requests')
    args = parser.parse_args()

    req = submit_phase0_offline_compare_request(
        window_end=str(args.window_end),
        eval_horizon_trading_days=int(args.eval_horizon_trading_days),
        snapshot_root=str(args.snapshot_root),
        account_snapshot_root=args.account_snapshot_root,
        plan_root_off=str(args.plan_root_off),
        plan_root_on=str(args.plan_root_on),
        overwrite_plans=bool(args.overwrite_plans),
        skip_plan_generation=bool(args.skip_plan_generation),
        max_plan_build_count=int(args.max_plan_build_count),
        allow_long_plan_rebuild=bool(args.allow_long_plan_rebuild),
        max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
        target_gross_exposure_off=args.target_gross_exposure_off,
        target_gross_exposure_on=args.target_gross_exposure_on,
        position_sizing_mode_off=args.position_sizing_mode_off,
        position_sizing_mode_on=args.position_sizing_mode_on,
        position_sizing_apply_mode_off=args.position_sizing_apply_mode_off,
        position_sizing_apply_mode_on=args.position_sizing_apply_mode_on,
        rebalance_scheduler_mode_off=args.rebalance_scheduler_mode_off,
        rebalance_scheduler_mode_on=args.rebalance_scheduler_mode_on,
        rebalance_scheduler_apply_mode_off=args.rebalance_scheduler_apply_mode_off,
        rebalance_scheduler_apply_mode_on=args.rebalance_scheduler_apply_mode_on,
        source=str(args.source),
        base_dir=str(args.task_request_base_dir),
    )
    print(json.dumps(req, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

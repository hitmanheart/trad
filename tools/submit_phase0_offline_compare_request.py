"""
文件路径：tools/submit_phase0_offline_compare_request.py
文件名：submit_phase0_offline_compare_request.py
文件职责：提交 Phase0 离线对照任务请求到 canonical inbox，供 scheduler 容器消费。

我们想做什么（目标）：
- 给运维/新人一个稳定、易用的正式入口，避免继续直接运行旧诊断脚本。

为什么要做（贴近炒股赚钱）：
- Phase0 决定“仓位 cap + 分批执行”是否值得启用，是整个真实交易主链的地基；入口越统一，越不容易把成本/换手/回撤证据看乱。

做完如何判断有没有用（验收）：
- 执行脚本后，`runtime_data/task_requests/inbox/` 下会出现一份 `phase0_offline_compare` 请求 JSON。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths, submit_task_request


def submit_phase0_offline_compare_request(
    *,
    window_end: str,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = 'runtime_data/stock_selection_history',
    plan_root_off: str = 'reports/phase0_compare/plans_off',
    plan_root_on: str = 'reports/phase0_compare/plans_on',
    overwrite_plans: bool = False,
    max_trade_fraction_per_day: float = 0.5,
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
        'max_trade_fraction_per_day': float(max_trade_fraction_per_day),
    }
    if not payload['window_end']:
        raise ValueError('window_end_required')
    return submit_task_request(
        request_type='phase0_offline_compare',
        payload=payload,
        source=str(source),
        paths=TaskRequestPaths(base_dir=Path(str(base_dir))),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--window-end', required=True, help='YYYY-MM-DD')
    parser.add_argument('--eval-horizon-trading-days', type=int, default=60)
    parser.add_argument('--snapshot-root', default='runtime_data/stock_selection_history')
    parser.add_argument('--plan-root-off', default='reports/phase0_compare/plans_off')
    parser.add_argument('--plan-root-on', default='reports/phase0_compare/plans_on')
    parser.add_argument('--overwrite-plans', action='store_true')
    parser.add_argument('--max-trade-fraction-per-day', type=float, default=0.5)
    parser.add_argument('--source', default='cli:phase0_offline_compare')
    parser.add_argument('--task-request-base-dir', default='runtime_data/task_requests')
    args = parser.parse_args()

    req = submit_phase0_offline_compare_request(
        window_end=str(args.window_end),
        eval_horizon_trading_days=int(args.eval_horizon_trading_days),
        snapshot_root=str(args.snapshot_root),
        plan_root_off=str(args.plan_root_off),
        plan_root_on=str(args.plan_root_on),
        overwrite_plans=bool(args.overwrite_plans),
        max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
        source=str(args.source),
        base_dir=str(args.task_request_base_dir),
    )
    print(json.dumps(req, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

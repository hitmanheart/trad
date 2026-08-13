"""
文件路径：tools/submit_exit_policy_offline_compare_request.py
文件名：submit_exit_policy_offline_compare_request.py
文件职责：提交 ExitPolicy 离线对照任务请求到 canonical inbox，供 scheduler 容器消费。

我们想做什么（目标）：
- 给运维/新人一个稳定、易用的统一提交入口，避免继续直接运行旧诊断脚本。

为什么要做（贴近炒股赚钱）：
- 卖出逻辑一旦做错，常见后果就是收益被手续费吃掉、回撤更大、盈利单卖飞；所以它的离线证据入口必须统一，避免口径分叉。

做完如何判断有没有用（验收）：
- 执行脚本后，`runtime_data/task_requests/inbox/` 下会出现一份 `exit_policy_offline_compare` 请求 JSON。
- 注意：这只是研究/治理对照任务入口，不是正式交易计划生成入口，也不会直接改生产配置。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from tools.submit_offline_compare_request_common import submit_offline_compare_request


def submit_exit_policy_offline_compare_request(
    *,
    window_end: str | None = None,
    window_ends: str | None = None,
    window_ends_file: str | None = None,
    eval_horizon_trading_days: int = 60,
    exit_policy_horizon_days: int = 5,
    calib_min_samples_per_bucket: int = 20,
    offline_eval_history_dir: str,
    snapshot_root: str = 'runtime_data/stock_selection_history',
    account_snapshot_root: str | None = None,
    position_sizing_mode_requested: str = 'kelly_cap_only',
    plan_root_off: str = 'reports/exit_policy_compare/plans_off',
    plan_root_on: str = 'reports/exit_policy_compare/plans_on',
    overwrite_plans: bool = False,
    resume: bool = False,
    continue_on_error: bool = False,
    source: str = 'cli:exit_policy_offline_compare',
    base_dir: str = 'runtime_data/task_requests',
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        'eval_horizon_trading_days': int(eval_horizon_trading_days),
        'exit_policy_horizon_days': int(exit_policy_horizon_days),
        'calib_min_samples_per_bucket': int(calib_min_samples_per_bucket),
        'offline_eval_history_dir': str(offline_eval_history_dir).strip(),
        'snapshot_root': str(snapshot_root),
        'position_sizing_mode_requested': str(position_sizing_mode_requested),
        'plan_root_off': str(plan_root_off),
        'plan_root_on': str(plan_root_on),
        'overwrite_plans': bool(overwrite_plans),
        'resume': bool(resume),
        'continue_on_error': bool(continue_on_error),
    }
    if not payload['offline_eval_history_dir']:
        raise ValueError('isolated_offline_eval_history_dir_required')
    if account_snapshot_root is not None and str(account_snapshot_root).strip():
        payload['account_snapshot_root'] = str(account_snapshot_root).strip()
    if window_end is not None and str(window_end).strip():
        payload['window_end'] = str(window_end).strip()
    if window_ends is not None and str(window_ends).strip():
        payload['window_ends'] = str(window_ends).strip()
    if window_ends_file is not None and str(window_ends_file).strip():
        payload['window_ends_file'] = str(window_ends_file).strip()
    if not any(payload.get(k) for k in ('window_end', 'window_ends', 'window_ends_file')):
        raise ValueError('one_of_window_end_window_ends_window_ends_file_required')

    return submit_offline_compare_request(
        request_type='exit_policy_offline_compare',
        payload=payload,
        source=str(source),
        base_dir=str(base_dir),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--window-end', default=None, help='YYYY-MM-DD')
    group.add_argument('--window-ends', default=None, help='逗号或空格分隔多个 YYYY-MM-DD')
    group.add_argument('--window-ends-file', default=None, help='每行一个 YYYY-MM-DD（支持 # 注释）')
    parser.add_argument('--eval-horizon-trading-days', type=int, default=60)
    parser.add_argument('--exit-policy-horizon-days', type=int, default=5)
    parser.add_argument('--calib-min-samples-per-bucket', type=int, default=20)
    parser.add_argument(
        '--offline-eval-history-dir',
        required=True,
        help='显式隔离 replay 的 offline_eval_reports/history 根',
    )
    parser.add_argument('--snapshot-root', default='runtime_data/stock_selection_history')
    parser.add_argument('--account-snapshot-root', default=None)
    parser.add_argument('--position-sizing-mode-requested', default='kelly_cap_only')
    parser.add_argument('--plan-root-off', default='reports/exit_policy_compare/plans_off')
    parser.add_argument('--plan-root-on', default='reports/exit_policy_compare/plans_on')
    parser.add_argument('--overwrite-plans', action='store_true')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--continue-on-error', action='store_true')
    parser.add_argument('--source', default='cli:exit_policy_offline_compare')
    parser.add_argument('--task-request-base-dir', default='runtime_data/task_requests')
    args = parser.parse_args()

    req = submit_exit_policy_offline_compare_request(
        window_end=str(args.window_end) if args.window_end else None,
        window_ends=str(args.window_ends) if args.window_ends else None,
        window_ends_file=str(args.window_ends_file) if args.window_ends_file else None,
        eval_horizon_trading_days=int(args.eval_horizon_trading_days),
        exit_policy_horizon_days=int(args.exit_policy_horizon_days),
        calib_min_samples_per_bucket=int(args.calib_min_samples_per_bucket),
        offline_eval_history_dir=str(args.offline_eval_history_dir),
        snapshot_root=str(args.snapshot_root),
        account_snapshot_root=args.account_snapshot_root,
        position_sizing_mode_requested=str(args.position_sizing_mode_requested),
        plan_root_off=str(args.plan_root_off),
        plan_root_on=str(args.plan_root_on),
        overwrite_plans=bool(args.overwrite_plans),
        resume=bool(args.resume),
        continue_on_error=bool(args.continue_on_error),
        source=str(args.source),
        base_dir=str(args.task_request_base_dir),
    )
    print(json.dumps(req, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

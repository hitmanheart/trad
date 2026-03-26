"""
文件路径：tools/submit_trading_policy_tuning_batch_request.py
文件名：submit_trading_policy_tuning_batch_request.py
文件职责：提交 TradingPolicy tuning batch 任务请求到 canonical inbox，供 scheduler 容器消费。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from zservices.jobs.data_update_scheduler.task_request_inbox import TaskRequestPaths, submit_task_request


def submit_trading_policy_tuning_batch_request(
    *,
    plan_root: str = 'reports/position_sizing_mode_compare/plans_b',
    window_ends_file: str,
    horizon_trading_days: int = 60,
    cash_shift_options: str = '-0.05,0.0,0.05',
    turnover_scale_options: str = '0.8,1.0,1.2',
    entry_delta_shift_options: str = '-0.03,0.0,0.03',
    max_candidates: int = 27,
    out_last: str = 'runtime_data/trading_policy_tuning_batch_last.json',
    out_hist_dir: str = 'runtime_data/trading_policy_tuning_batch_history',
    out_one_dir: str = 'runtime_data/trading_policy_tuning_one_history',
    resume: bool = False,
    continue_on_error: bool = False,
    source: str = 'cli:trading_policy_tuning_batch',
    base_dir: str = 'runtime_data/task_requests',
) -> dict[str, Any]:
    payload = {
        'plan_root': str(plan_root),
        'window_ends_file': str(window_ends_file).strip(),
        'horizon_trading_days': int(horizon_trading_days),
        'cash_shift_options': str(cash_shift_options),
        'turnover_scale_options': str(turnover_scale_options),
        'entry_delta_shift_options': str(entry_delta_shift_options),
        'max_candidates': int(max_candidates),
        'out_last': str(out_last),
        'out_hist_dir': str(out_hist_dir),
        'out_one_dir': str(out_one_dir),
        'resume': bool(resume),
        'continue_on_error': bool(continue_on_error),
    }
    if not payload['window_ends_file']:
        raise ValueError('window_ends_file_required')
    return submit_task_request(
        request_type='trading_policy_tuning_batch',
        payload=payload,
        source=str(source),
        paths=TaskRequestPaths(base_dir=Path(str(base_dir))),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan-root', default='reports/position_sizing_mode_compare/plans_b')
    parser.add_argument('--window-ends-file', required=True)
    parser.add_argument('--horizon-trading-days', type=int, default=60)
    parser.add_argument('--cash-shift-options', default='-0.05,0.0,0.05')
    parser.add_argument('--turnover-scale-options', default='0.8,1.0,1.2')
    parser.add_argument('--entry-delta-shift-options', default='-0.03,0.0,0.03')
    parser.add_argument('--max-candidates', type=int, default=27)
    parser.add_argument('--out-last', default='runtime_data/trading_policy_tuning_batch_last.json')
    parser.add_argument('--out-hist-dir', default='runtime_data/trading_policy_tuning_batch_history')
    parser.add_argument('--out-one-dir', default='runtime_data/trading_policy_tuning_one_history')
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--continue-on-error', action='store_true')
    parser.add_argument('--source', default='cli:trading_policy_tuning_batch')
    parser.add_argument('--task-request-base-dir', default='runtime_data/task_requests')
    args = parser.parse_args()

    req = submit_trading_policy_tuning_batch_request(
        plan_root=str(args.plan_root),
        window_ends_file=str(args.window_ends_file),
        horizon_trading_days=int(args.horizon_trading_days),
        cash_shift_options=str(args.cash_shift_options),
        turnover_scale_options=str(args.turnover_scale_options),
        entry_delta_shift_options=str(args.entry_delta_shift_options),
        max_candidates=int(args.max_candidates),
        out_last=str(args.out_last),
        out_hist_dir=str(args.out_hist_dir),
        out_one_dir=str(args.out_one_dir),
        resume=bool(args.resume),
        continue_on_error=bool(args.continue_on_error),
        source=str(args.source),
        base_dir=str(args.task_request_base_dir),
    )
    print(json.dumps(req, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

"""
文件路径：tools/submit_position_sizing_mode_offline_compare_request.py
文件名：submit_position_sizing_mode_offline_compare_request.py
文件职责：提交 PositionSizing 模式离线对照任务请求到 canonical inbox，供 scheduler 容器消费。

我们想做什么（目标）：
- 给运维/新人一个稳定、易用的统一提交入口，避免继续直接运行旧诊断脚本。

为什么要做（贴近炒股赚钱）：
- 仓位模式对照是决定 bayes_kelly 是否值得启用的重要研究证据入口；入口越统一，结论越不容易被临时脚本分叉误导。

做完如何判断有没有用（验收）：
- 执行脚本后，`runtime_data/task_requests/inbox/` 下会出现一份 `position_sizing_mode_offline_compare` 请求 JSON。
- 注意：这只是研究/治理对照任务入口，不是正式交易计划生成入口，也不会改正式生产配置。
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from tools.submit_offline_compare_request_common import submit_offline_compare_request


def submit_position_sizing_mode_offline_compare_request(
    *,
    window_end: str | None = None,
    window_ends: str | None = None,
    window_ends_file: str | None = None,
    eval_horizon_trading_days: int = 60,
    snapshot_root: str = 'runtime_data/stock_selection_history',
    calibration_path: str | None = None,
    posterior_path: str | None = None,
    account_snapshot_root: str | None = None,
    plan_root_a: str = 'reports/position_sizing_mode_compare/plans_a',
    plan_root_b: str = 'reports/position_sizing_mode_compare/plans_b',
    mode_a: str = 'kelly_cap_only',
    mode_b: str = 'bayes_kelly',
    apply_mode: str = 'enforce',
    overwrite_plans: bool = False,
    skip_plan_generation: bool = False,
    allow_long_plan_rebuild: bool = False,
    max_plan_build_count: int = 40,
    resume: bool = False,
    continue_on_error: bool = False,
    max_trade_fraction_per_day: float = 0.5,
    require_evidence: bool = False,
    source: str = 'cli:position_sizing_mode_offline_compare',
    base_dir: str = 'runtime_data/task_requests',
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        'eval_horizon_trading_days': int(eval_horizon_trading_days),
        'snapshot_root': str(snapshot_root),
        'plan_root_a': str(plan_root_a),
        'plan_root_b': str(plan_root_b),
        'mode_a': str(mode_a),
        'mode_b': str(mode_b),
        'apply_mode': str(apply_mode),
        'overwrite_plans': bool(overwrite_plans),
        'skip_plan_generation': bool(skip_plan_generation),
        'allow_long_plan_rebuild': bool(allow_long_plan_rebuild),
        'max_plan_build_count': int(max_plan_build_count),
        'resume': bool(resume),
        'continue_on_error': bool(continue_on_error),
        'max_trade_fraction_per_day': float(max_trade_fraction_per_day),
        'require_evidence': bool(require_evidence),
    }
    if account_snapshot_root is not None and str(account_snapshot_root).strip():
        payload['account_snapshot_root'] = str(account_snapshot_root).strip()
    if calibration_path is not None and str(calibration_path).strip():
        payload['calibration_path'] = str(calibration_path).strip()
    if posterior_path is not None and str(posterior_path).strip():
        payload['posterior_path'] = str(posterior_path).strip()
    if window_end is not None and str(window_end).strip():
        payload['window_end'] = str(window_end).strip()
    if window_ends is not None and str(window_ends).strip():
        payload['window_ends'] = str(window_ends).strip()
    if window_ends_file is not None and str(window_ends_file).strip():
        payload['window_ends_file'] = str(window_ends_file).strip()
    if not any(payload.get(k) for k in ('window_end', 'window_ends', 'window_ends_file')):
        raise ValueError('one_of_window_end_window_ends_window_ends_file_required')

    return submit_offline_compare_request(
        request_type='position_sizing_mode_offline_compare',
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
    parser.add_argument('--snapshot-root', default='runtime_data/stock_selection_history')
    parser.add_argument('--calibration-path', default=None)
    parser.add_argument('--posterior-path', default=None)
    parser.add_argument('--account-snapshot-root', default=None)
    parser.add_argument('--plan-root-a', default='reports/position_sizing_mode_compare/plans_a')
    parser.add_argument('--plan-root-b', default='reports/position_sizing_mode_compare/plans_b')
    parser.add_argument('--mode-a', default='kelly_cap_only', help='off|kelly_cap_only|bayes_kelly|bayes_kelly_sizing_overlay_v0')
    parser.add_argument('--mode-b', default='bayes_kelly', help='off|kelly_cap_only|bayes_kelly|bayes_kelly_sizing_overlay_v0')
    parser.add_argument('--apply-mode', default='enforce')
    parser.add_argument('--overwrite-plans', action='store_true')
    parser.add_argument('--skip-plan-generation', action='store_true')
    parser.add_argument('--allow-long-plan-rebuild', action='store_true')
    parser.add_argument('--max-plan-build-count', type=int, default=40)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--continue-on-error', action='store_true')
    parser.add_argument('--max-trade-fraction-per-day', type=float, default=0.5)
    parser.add_argument('--require-evidence', action='store_true')
    parser.add_argument('--source', default='cli:position_sizing_mode_offline_compare')
    parser.add_argument('--task-request-base-dir', default='runtime_data/task_requests')
    args = parser.parse_args()

    req = submit_position_sizing_mode_offline_compare_request(
        window_end=str(args.window_end) if args.window_end else None,
        window_ends=str(args.window_ends) if args.window_ends else None,
        window_ends_file=str(args.window_ends_file) if args.window_ends_file else None,
        eval_horizon_trading_days=int(args.eval_horizon_trading_days),
        snapshot_root=str(args.snapshot_root),
        calibration_path=args.calibration_path,
        posterior_path=args.posterior_path,
        account_snapshot_root=args.account_snapshot_root,
        plan_root_a=str(args.plan_root_a),
        plan_root_b=str(args.plan_root_b),
        mode_a=str(args.mode_a),
        mode_b=str(args.mode_b),
        apply_mode=str(args.apply_mode),
        overwrite_plans=bool(args.overwrite_plans),
        skip_plan_generation=bool(args.skip_plan_generation),
        allow_long_plan_rebuild=bool(args.allow_long_plan_rebuild),
        max_plan_build_count=int(args.max_plan_build_count),
        resume=bool(args.resume),
        continue_on_error=bool(args.continue_on_error),
        max_trade_fraction_per_day=float(args.max_trade_fraction_per_day),
        require_evidence=bool(args.require_evidence),
        source=str(args.source),
        base_dir=str(args.task_request_base_dir),
    )
    print(json.dumps(req, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

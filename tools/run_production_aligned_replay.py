#!/usr/bin/env python3
"""
文件路径：tools/run_production_aligned_replay.py
文件名：run_production_aligned_replay.py
文件职责：
- 提供“生产对齐回放外壳”的 CLI 入口；
- 让运维 / 新人 / AI 能用统一命令，对指定历史区间做生产对齐回放或周度重放；
- 所有offline-eval证据只写本次显式runtime channel的隔离根；旧全局last/history已退役。
"""

from __future__ import annotations

import argparse
import json

from zservices.trading.replay.index_service import (
    generate_production_aligned_replay_report,
)


def _bootstrap_cli_services() -> None:
    """Initialize the standard DI composition root for standalone replay runs."""
    from zinfra.di.bootstrap import get_container
    from zinfra.di.service_bootstrap import bootstrap_services

    bootstrap_services(get_container())


def _split_csv(raw: str) -> list[str]:
    return [str(item).strip() for item in str(raw or "").split(",") if str(item).strip()]


def _split_int_csv(raw: str) -> list[int]:
    out: list[int] = []
    for item in _split_csv(raw):
        try:
            out.append(int(item))
        except ValueError:
            continue
    return out


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", required=True, help="回放开始日（YYYY-MM-DD）")
    parser.add_argument("--end-date", required=True, help="回放结束日（YYYY-MM-DD）")
    parser.add_argument(
        "--trader-types",
        default="default,stable,trend,opportunistic,explorer",
        help="逗号分隔的 trader 列表",
    )
    parser.add_argument(
        "--horizons",
        default="25",
        help="逗号分隔的离线评估窗口（交易日）",
    )
    parser.add_argument(
        "--replay-mode",
        default="historical_artifacts_only",
        choices=[
            "historical_artifacts_only",
            "rebuild_missing_artifacts",
            "rebuild_all_with_current_incumbents",
        ],
        help="只用历史工件、只补缺口，或用当前正式主链整段重建后回放",
    )
    parser.add_argument(
        "--window-sampling",
        default="latest_only",
        choices=["latest_only", "weekly"],
        help="只回放窗口末日，或按周做严格重放",
    )
    parser.add_argument("--plan-root", default="reports/trader_plans")
    parser.add_argument("--snapshot-root", default="runtime_data/stock_selection_history")
    parser.add_argument(
        "--account-snapshot-root",
        default="",
        help="可选：显式指定账户快照根；当 alignment-mode=formal-current 且 replay-mode=rebuild_all_with_current_incumbents 时必须显式传入",
    )
    parser.add_argument(
        "--generated-plan-root-base",
        default="runtime_data/production_aligned_replay_generated_plans",
        help="仅 rebuild_all_with_current_incumbents 使用。计划生成逻辑变更后的新对照使用新的独立输出根",
    )
    parser.add_argument("--retention-days", type=int, default=365)
    parser.add_argument("--refresh-derived", action="store_true", help="回放完成后刷新 promotion/weekly review 等派生产物")
    parser.add_argument("--dry-run", action="store_true", help="只看计划与覆盖率，不执行回放")
    parser.add_argument("--prepare-only", action="store_true", help="只生成/检查计划，不进入 offline_eval 成绩单")
    parser.add_argument("--no-resume", action="store_true", help="禁用续跑复用。首次验证新的计划生成逻辑时配合新输出根")
    parser.add_argument("--request-source", default="cli", help="请求来源标签（如 cli/ui）")
    parser.add_argument("--runtime-channel", default="official", help="运行通道；研究任务应使用独立通道")
    parser.add_argument(
        "--trading-policy-override-path",
        default="",
        help="研究态 TradingPolicy override JSON；仅允许配合非 official runtime_channel 使用",
    )
    parser.add_argument(
        "--current-incumbents-snapshot-override-path",
        default="",
        help="研究态 current incumbents snapshot override JSON；仅允许配合非 official runtime_channel 使用",
    )
    parser.add_argument(
        "--trader-rl-serving-registry-override-path",
        default="",
        help="研究态 RL serving registry override JSON；仅允许配合非 official runtime_channel 使用",
    )
    parser.add_argument(
        "--alignment-mode",
        default="formal-current",
        choices=["formal-current", "historical-baseline", "research-compare"],
        help="结果对齐语义：默认评估当前正式系统；历史归因时才允许 historical-baseline",
    )
    parser.add_argument(
        "--evaluation-seat-allocation-mode",
        default="production",
        choices=["production", "equal_seat"],
        help="研究 fair25d 的四席资金条件；equal_seat 仅允许 research + formal-current",
    )
    parser.add_argument(
        "--evaluation-target-source",
        default="formal_current",
        choices=[
            "formal_current",
            "policy_raw_seat_local",
            "policy_raw_seat_local_after_budget",
        ],
        help="评估目标：正式下游计划、RL RAW 目标，或 research-only 预算后目标",
    )
    parser.add_argument(
        "--preserve-selector-candidate-order",
        action="store_true",
        help="仅 research + policy RAW：保留 selector snapshot 顺序进入 RL active slots",
    )
    parser.add_argument(
        "--research-candidate-budget-prelimit",
        action="store_true",
        help="仅 research + policy RAW：按席位一手预算过滤候选并保持 selector 顺序补位",
    )
    parser.add_argument(
        "--trajectory-output-dir",
        default="",
        help="可选：仅研究通道写入逐日账户轨迹；official 通道会拒绝该请求",
    )
    parser.add_argument("--trace-id", default="", help="本次回放追踪编号")
    parser.add_argument("--parent-trace-id", default="", help="外层任务追踪编号")
    return parser


def main() -> int:
    parser = _build_arg_parser()
    args = parser.parse_args()

    _bootstrap_cli_services()
    research_experiment_flags: dict[str, object] = {}
    if bool(args.preserve_selector_candidate_order):
        research_experiment_flags["preserve_selector_candidate_order_v1"] = True
    if bool(args.research_candidate_budget_prelimit):
        research_experiment_flags["research_candidate_budget_prelimit_v1"] = True
    report = generate_production_aligned_replay_report(
        start_date=str(args.start_date),
        end_date=str(args.end_date),
        trader_types=_split_csv(str(args.trader_types)),
        horizons=_split_int_csv(str(args.horizons)),
        replay_mode=str(args.replay_mode),
        window_sampling=str(args.window_sampling),
        plan_root=str(args.plan_root),
        snapshot_root=str(args.snapshot_root),
        account_snapshot_root=str(args.account_snapshot_root or ""),
        generated_plan_root_base=str(args.generated_plan_root_base),
        write_reports=not bool(args.dry_run),
        retention_days=int(args.retention_days),
        refresh_derived=bool(args.refresh_derived),
        dry_run=bool(args.dry_run),
        prepare_only=bool(args.prepare_only),
        use_resume=not bool(args.no_resume),
        request_source=str(args.request_source),
        runtime_channel=str(args.runtime_channel),
        trading_policy_override_path=str(args.trading_policy_override_path or ""),
        current_incumbents_snapshot_override_path=str(
            args.current_incumbents_snapshot_override_path or ""
        ),
        trader_rl_serving_registry_override_path=str(
            args.trader_rl_serving_registry_override_path or ""
        ),
        alignment_mode=str(args.alignment_mode),
        evaluation_seat_allocation_mode=str(args.evaluation_seat_allocation_mode),
        evaluation_target_source=str(args.evaluation_target_source),
        research_experiment_flags=(research_experiment_flags or None),
        trajectory_output_dir=str(args.trajectory_output_dir or ""),
        trace_id=str(args.trace_id),
        parent_trace_id=str(args.parent_trace_id),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if str(report.get("status") or "").lower() not in {"error"} else 2


if __name__ == "__main__":
    raise SystemExit(main())

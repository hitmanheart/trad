# 文件路径：scripts/ai/replay_stock_selection_history.py
# 文件名：replay_stock_selection_history.py
# 主要功能/职责：
# - 离线回放补齐 runtime_data/stock_selection_history（可选补齐 moe_shadow_history），用于尽快产出监督学习 baseline / MoE 周对照所需的历史事实。
# - 约束：强制离线（禁止隐式下载）；只读本地 unified 数据；不触碰生产开关/配置。

from __future__ import annotations

import argparse
import math
from datetime import datetime


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description='离线回放补齐 stock_selection_history（本地数据）')
    p.add_argument('--window-calendar-days', type=int, default=90, help='回放窗口：按日历天数（默认90）')
    p.add_argument('--trader-types', type=str, default='stable,trend,opportunistic,explorer', help='交易员类型，逗号分隔（默认四类）')
    p.add_argument('--overwrite', action='store_true', help='允许覆盖同日期同名快照文件（默认不覆盖）')
    p.add_argument('--include-moe-shadow', action='store_true', help='可选：同时写入 runtime_data/stock_selection_moe_shadow_history（更慢）')
    p.add_argument('--run-moe-training', action='store_true', help='回放后触发一次 MoE/监督学习训练（默认关；推荐开启）')
    p.add_argument('--run-weekly-compare', action='store_true', help='回放后生成一次 MoE shadow 周对照报告（默认关；推荐开启）')
    p.add_argument('--compare-months', type=int, default=0, help='周对照窗口（月）。0 表示按 window-calendar-days 推导（约=days/30.5）。')
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    trader_types = [x.strip().lower() for x in str(args.trader_types).split(',') if x.strip()]
    if not trader_types:
        trader_types = ['stable']

    trace_id = f'replay_cli:{datetime.now().strftime("%Y%m%d_%H%M%S")}'
    print(f'[replay] trace_id={trace_id}')
    print(f'[replay] window_calendar_days={int(args.window_calendar_days)} overwrite={bool(args.overwrite)}')
    print(f'[replay] trader_types={trader_types}')

    from zservices.trading.stock_selection_moe_weekly_compare_service import replay_stock_selection_history

    stats = replay_stock_selection_history(
        window_calendar_days=int(args.window_calendar_days),
        trader_types=list(trader_types),
        overwrite=bool(args.overwrite),
        include_moe_shadow=bool(args.include_moe_shadow),
        trace_id=trace_id,
    )

    if not bool(stats.get("success", False)):
        print(f"[replay] failed: error={stats.get('error')} calendar_error={stats.get('calendar_error')}")
        print(f"[replay] calendar_window={stats.get('calendar_window')}")
        return 1

    ok = bool(stats.get('success', False))
    print(f"[replay] success={ok} written_sl={stats.get('written', {}).get('sl')} failed_days={stats.get('failed_days')}")
    if stats.get('errors'):
        print(f"[replay] errors_kept(last)={len(stats.get('errors') or [])} (详见 runtime_data/stock_selection_history_replay_last.json)")

    if args.run_moe_training:
        print('[train] running scheduled moe training job (supervised baseline)...')
        from zservices.training.moe_training_runtime import run_scheduled_moe_training_job

        res = run_scheduled_moe_training_job(
            window_days=90,
            trigger_source='replay_cli',
            extra_metadata={'trace_id': trace_id},
        )
        print(f"[train] success={bool(res.get('success'))} samples={res.get('sample_count')} error={res.get('error')}")

    if args.run_weekly_compare:
        months = int(args.compare_months)
        if months <= 0:
            months = max(1, int(math.ceil(float(args.window_calendar_days) / 30.5)))
        print(f'[compare] generating weekly compare report (months={months}, recompute=True)...')
        from zservices.trading.stock_selection_moe_weekly_compare_service import (
            ComparePolicy,
            generate_stock_selection_moe_weekly_compare_report,
        )

        pol = ComparePolicy(months=int(months))
        report = generate_stock_selection_moe_weekly_compare_report(
            policy=pol,
            trader_types=list(trader_types),
            write=True,
            recompute=True,
            trace_id=trace_id,
        )
        print(f"[compare] success={bool(report.get('success'))} error={report.get('error')}")

    return 0


if __name__ == '__main__':
    raise SystemExit(main())

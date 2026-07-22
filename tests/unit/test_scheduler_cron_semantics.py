'''
File: tests/unit/test_scheduler_cron_semantics.py
Purpose: Regression test for APScheduler CronTrigger day_of_week semantics.

Background:
- APScheduler's CronTrigger interprets numeric day_of_week differently from classic crontab.
- Using numeric ranges like 1-5 can cause Monday/weekend misfires and real missing trading-day data.
- To avoid ambiguity, the project standard is to use named days (mon-fri/sat/sun).
'''

from __future__ import annotations

from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger


def _next_fire_time(expr: str, base: datetime) -> datetime:
    tz = ZoneInfo('Asia/Shanghai')
    trigger = CronTrigger.from_crontab(expr, timezone=tz)
    nxt = trigger.get_next_fire_time(None, base)
    assert nxt is not None
    return cast(datetime, nxt)


def test_default_schedule_config_day_of_week_semantics() -> None:
    from zservices.jobs.data_update_scheduler.defaults import DEFAULT_SCHEDULE_CONFIG

    tz = ZoneInfo('Asia/Shanghai')

    # Monday: daily_workflow should run on the same day.
    base_mon = datetime(2026, 1, 19, 16, 0, 0, tzinfo=tz)
    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['daily_workflow'], base_mon) == datetime(
        2026, 1, 19, 17, 30, 0, tzinfo=tz
    )

    # Saturday: daily_workflow should NOT run on weekend; next is Monday.
    base_sat = datetime(2026, 1, 17, 16, 0, 0, tzinfo=tz)
    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['daily_workflow'], base_sat) == datetime(
        2026, 1, 19, 17, 30, 0, tzinfo=tz
    )

    base_fri = datetime(2026, 1, 16, 16, 0, 0, tzinfo=tz)

    # Weekly jobs should be pinned to sat/sun explicitly, except the lifecycle
    # snapshot which must be captured after each trading day for point-in-time replay.
    # NOTE(业务语义):
    # weekly_redownload 语义仍然存在，但默认不启用 cron（避免"定时大范围重拉"带来的外部依赖/数据污染风险）。
    # 该任务应由"数据完整性异常"触发（例如连续 2 个交易日不完整时），或通过 UI/跨进程请求手工触发。
    assert 'weekly_redownload' not in DEFAULT_SCHEDULE_CONFIG
    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['stock_basic_refresh'], base_fri) == datetime(
        2026, 1, 16, 18, 10, 0, tzinfo=tz
    )

    assert _next_fire_time(
        DEFAULT_SCHEDULE_CONFIG['weekly_trading_calendar_update'], base_fri
    ) == datetime(2026, 1, 18, 3, 50, 0, tzinfo=tz)

    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['market_env_training'], base_fri) == datetime(
        2026, 1, 18, 3, 40, 0, tzinfo=tz
    )

    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['trading_plan_offline_eval'], base_fri) == datetime(
        2026, 1, 18, 4, 10, 0, tzinfo=tz
    )

    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['trade_gate_offline_compare'], base_fri) == datetime(
        2026, 2, 1, 4, 30, 0, tzinfo=tz
    )

    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['distribution_t_track_pre_open_adjustment'], base_fri) == datetime(
        2026, 1, 19, 9, 0, 0, tzinfo=tz
    )

    # RL 自动周训与周期性 scratch challenger 已停止默认 cron；
    # 手工/Optuna 显式 challenger 能力另由工具链测试覆盖。
    assert 'training_schedule_runner' not in DEFAULT_SCHEDULE_CONFIG
    assert 'periodic_scratch_challenger' not in DEFAULT_SCHEDULE_CONFIG
    assert 'weekly_governance_review' not in DEFAULT_SCHEDULE_CONFIG

    base_jan_7 = datetime(2026, 1, 7, 16, 0, 0, tzinfo=tz)
    assert _next_fire_time(DEFAULT_SCHEDULE_CONFIG['monthly_macro_snapshot_update'], base_jan_7) == datetime(
        2026, 1, 8, 3, 10, 0, tzinfo=tz
    )

"""
文件路径：tests/unit/test_scheduler_sector_env_cron_semantics.py
文件名：test_scheduler_sector_env_cron_semantics.py
文件职责：验证 scheduler 默认配置里 sector_env_training 的 cron 语义稳定，避免周末错跑。
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger


def test_default_schedule_config_sector_env_training_runs_on_sunday() -> None:
    from zservices.jobs.data_update_scheduler.defaults import DEFAULT_SCHEDULE_CONFIG

    tz = ZoneInfo("Asia/Shanghai")
    trigger = CronTrigger.from_crontab(DEFAULT_SCHEDULE_CONFIG["sector_env_training"], timezone=tz)
    base_fri = datetime(2026, 1, 16, 16, 0, 0, tzinfo=tz)
    nxt = trigger.get_next_fire_time(None, base_fri)

    assert nxt == datetime(2026, 1, 18, 3, 55, 0, tzinfo=tz)

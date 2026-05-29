"""
文件路径：tests/unit/test_data_update_scheduler_registry.py
文件名：test_data_update_scheduler_registry.py
主要职责：防回归测试：DataUpdateScheduler 进程内注册/获取接口可用。
"""

from __future__ import annotations


def test_data_update_scheduler_registry_set_get_reset() -> None:
    from zservices.jobs.data_update_scheduler import (
        DataUpdateScheduler,
        DataUpdateSchedulerConfig,
        get_data_update_scheduler,
        reset_data_update_scheduler,
        set_data_update_scheduler,
    )

    reset_data_update_scheduler()
    assert get_data_update_scheduler(required=False) is None

    scheduler = DataUpdateScheduler(config=DataUpdateSchedulerConfig())
    set_data_update_scheduler(scheduler)
    assert get_data_update_scheduler(required=True) is scheduler

    reset_data_update_scheduler()
    assert get_data_update_scheduler(required=False) is None

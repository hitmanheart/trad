"""
文件路径：tests/unit/zservices/jobs/test_scheduler_stock_pool_update_factory_injection.py
文件名：test_scheduler_stock_pool_update_factory_injection.py
文件职责：验证 scheduler 股票池更新任务可通过注入 factory 避免直接依赖全局 StockPoolManagerFactory。
"""

from __future__ import annotations

from unittest.mock import Mock, patch

import pandas as pd

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


class _SchedulerWithStockPoolFactory(DataUpdateSchedulerTrainingMixin):
    stock_pool_factory: object


def test_stock_pool_update_uses_injected_factory_without_global_lookup() -> None:
    stock_pool_manager = Mock()
    stock_pool_manager.is_initialized = False
    stock_pool_manager.get_stock_pool.return_value = pd.DataFrame(
        {"symbol": ["000001.SZ", "600000.SH"]}
    )
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager
    scheduler = _SchedulerWithStockPoolFactory()
    scheduler.stock_pool_factory = stock_pool_factory
    task = DataUpdateTask(
        task_id="stock-pool-update-unit",
        task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
        metadata={"min_stock_count": 1},
    )

    with patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter:
        ok = scheduler._execute_stock_pool_update(task, "unit-trace")

    assert ok is True
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with(config_manager=None)
    stock_pool_manager.initialize.assert_called_once_with()
    global_getter.assert_not_called()

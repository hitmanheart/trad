"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_stock_pool_update.py
文件名：scheduler_training_mixin_stock_pool_update.py
文件职责：从 scheduler_training_mixin.py 拆分：股票池更新相关训练/治理任务（thin wrapper 由主文件提供）。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ..state_store import DataUpdateTask

logger = logging.getLogger(__name__)

STOCK_POOL_UPDATE_TASK_EXCEPTIONS = (
    ImportError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)

if TYPE_CHECKING:
    pass

def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool:
    """执行股票池更新任务。

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        logger.info(f"[{trace_id}] 开始股票池更新...")

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)

        # 确保初始化
        if not spm.is_initialized:
            spm.initialize()

        # 获取核心股票池（Universe）：单一口径，缺字段则跳过并可观测。
        stock_pool = spm.get_stock_pool()

        if stock_pool is None or stock_pool.empty:
            task.error_message = "股票池为空"
            logger.error(f"[{trace_id}] 股票池更新失败: 股票池为空")
            return False

        # 检查最小股票数
        min_count = task.metadata.get("min_stock_count", 2000)
        if len(stock_pool) < min_count:
            logger.warning(f"[{trace_id}] 股票池数量({len(stock_pool)})低于预期({min_count})")

        logger.info(f"[{trace_id}] 股票池更新成功: {len(stock_pool)}只股票")
        return True

    except STOCK_POOL_UPDATE_TASK_EXCEPTIONS as e:  # pragma: no cover - 原始实现保持
        logger.error(f"[{trace_id}] 股票池更新失败: {e}", exc_info=True)
        task.error_message = str(e)
        return False

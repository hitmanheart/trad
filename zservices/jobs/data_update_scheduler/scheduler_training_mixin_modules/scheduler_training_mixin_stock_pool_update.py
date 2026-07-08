"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_stock_pool_update.py
文件名：scheduler_training_mixin_stock_pool_update.py
文件职责：从 scheduler_training_mixin.py 拆分：股票池更新相关训练/治理任务（thin wrapper 由主文件提供）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from zinfra.logging import get_logger

from ..state_store import DataUpdateTask

logger = get_logger(__name__)

STOCK_POOL_UPDATE_TASK_EXCEPTIONS = (
    ImportError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)

if TYPE_CHECKING:
    pass


class _StockPoolManagerFactoryLike(Protocol):
    def get_stock_pool_manager(self, config_manager: object | None = None) -> object: ...


def _get_stock_pool_factory(scheduler: object) -> _StockPoolManagerFactoryLike:
    injected = getattr(scheduler, "stock_pool_factory", None)
    if injected is not None:
        return injected

    injected_private = getattr(scheduler, "_stock_pool_factory", None)
    if injected_private is not None:
        return injected_private

    from trad_data.stock_pool_factory import get_stock_pool_manager_factory

    return get_stock_pool_manager_factory()


def _execute_stock_pool_update(self: object, task: DataUpdateTask, trace_id: str) -> bool:
    """执行股票池更新任务。

    Args:
        task: 任务对象
        trace_id: 追踪ID

    Returns:
        bool: 是否成功
    """
    try:
        logger.info("[%s] 开始股票池更新...", trace_id)

        factory = _get_stock_pool_factory(self)
        spm = factory.get_stock_pool_manager(config_manager=None)

        # 确保初始化
        if not spm.is_initialized:
            spm.initialize()

        # 获取核心股票池（Universe）：单一口径，缺字段则跳过并可观测。
        stock_pool = spm.get_stock_pool()

        if stock_pool is None or stock_pool.empty:
            task.error_message = "股票池为空"
            logger.error("[%s] 股票池更新失败: 股票池为空", trace_id)
            return False

        # 检查最小股票数
        min_count = task.metadata.get("min_stock_count", 2000)
        if len(stock_pool) < min_count:
            logger.warning("[%s] 股票池数量(%s)低于预期(%s)", trace_id, len(stock_pool), min_count)

        logger.info("[%s] 股票池更新成功: %s只股票", trace_id, len(stock_pool))
        return True

    except STOCK_POOL_UPDATE_TASK_EXCEPTIONS as e:  # pragma: no cover - 原始实现保持
        logger.error("[%s] 股票池更新失败: %s", trace_id, e, exc_info=True)
        task.error_message = str(e)
        return False

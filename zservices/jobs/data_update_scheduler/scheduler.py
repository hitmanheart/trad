"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""

from __future__ import annotations

from share.tasks.task_scheduler import BaseTaskScheduler
from zinfra.logging import get_logger
from zservices.jobs.data_update_scheduler.scheduler_task_state_service import (
    TaskMap,
    TaskQueueMap,
)

logger = get_logger(__name__)



from .scheduler_core_mixin import DataUpdateSchedulerCoreMixin
from .scheduler_handlers_mixin import DataUpdateSchedulerHandlersMixin
from .scheduler_io_mixin import DataUpdateSchedulerIOMixin
from .scheduler_selection_mixin import DataUpdateSchedulerSelectionMixin
from .scheduler_training_mixin import DataUpdateSchedulerTrainingMixin


class DataUpdateScheduler(
    DataUpdateSchedulerCoreMixin,
    DataUpdateSchedulerHandlersMixin,
    DataUpdateSchedulerTrainingMixin,
    DataUpdateSchedulerSelectionMixin,
    DataUpdateSchedulerIOMixin,
    BaseTaskScheduler,
):
    """数据更新调度器（组合类）

    说明：
    - 具体实现拆分在同目录的 *mixin.py 中；此类仅负责组合与对外稳定入口。
    - BaseTaskScheduler 位于 MRO 末尾，供 mixin super() 链调用。
    """

    task_queues: TaskQueueMap
    running_tasks: TaskMap
    completed_tasks: TaskMap
    pending_workflow_tasks: TaskMap

    pass

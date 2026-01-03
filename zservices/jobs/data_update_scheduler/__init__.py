"""数据更新调度器包级门面，保持原导出路径，具体实现位于子模块。

补充：
- Web/UI 需要在“页面切换不影响后台任务”的前提下触发调度器任务。
- Streamlit 会在交互/页面切换时 rerun 脚本，因此不能用局部变量持有调度器实例。
- 这里提供进程内的调度器实例注册/获取接口（singleton registry），用于同一进程内
  的 UI/服务共享。
"""

from __future__ import annotations

import threading

from .scheduler import DataUpdateScheduler
from .scheduler_config import DataUpdateSchedulerConfig
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, TaskPriority

_scheduler_instance: DataUpdateScheduler | None = None
_scheduler_lock = threading.Lock()


def set_data_update_scheduler(scheduler: DataUpdateScheduler) -> None:
    """注册当前进程内的 DataUpdateScheduler 实例。"""
    global _scheduler_instance
    with _scheduler_lock:
        _scheduler_instance = scheduler


def get_data_update_scheduler(*, required: bool = True) -> DataUpdateScheduler | None:
    """获取当前进程内的 DataUpdateScheduler 实例。

    Args:
        required: 若为 True 且实例未注册，则抛出 RuntimeError。
    """
    with _scheduler_lock:
        scheduler = _scheduler_instance
    if scheduler is None and required:
        raise RuntimeError(
            "DataUpdateScheduler 尚未在当前进程注册（请确认 web_ui 已启动并完成后台服务初始化）"
        )
    return scheduler


def reset_data_update_scheduler() -> None:
    """重置调度器实例（仅供测试）。"""
    global _scheduler_instance
    with _scheduler_lock:
        _scheduler_instance = None


__all__ = [
    "DataUpdateScheduler",
    "DataUpdateSchedulerConfig",
    "DataUpdateTask",
    "TaskPriority",
    "_DEFAULT_TASK_PARAMS",
    "_TASK_TYPE_PARAMS",
    "get_data_update_scheduler",
    "set_data_update_scheduler",
    "reset_data_update_scheduler",
]

"""数据更新调度器包级门面，保持原导出路径，具体实现位于子模块。

补充：
- 该模块提供"进程内"的调度器实例注册/获取接口（singleton registry），主要用于：
  - 测试注入（tests patch/fixture）；
  - 少量需要同进程共享 scheduler 的场景。

重要约束（生产默认）：
- Web/UI 不内嵌启动 DataUpdateScheduler；
- 生产链路的调度器应由独立容器常驻运行：`docker compose up -d scheduler`；
- 这样可避免 UI rerun/多进程导致的重复任务与 SSOT 污染。
"""

from __future__ import annotations

import threading
import time

from .scheduler import DataUpdateScheduler
from .scheduler_config import DataUpdateSchedulerConfig
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, TaskPriority


class _SchedulerInstanceHolder:
    scheduler: DataUpdateScheduler | None = None


_SCHEDULER_INSTANCE_HOLDER = _SchedulerInstanceHolder()
_scheduler_lock = threading.Lock()


def set_data_update_scheduler(scheduler: DataUpdateScheduler) -> None:
    """注册当前进程内的 DataUpdateScheduler 实例。"""
    with _scheduler_lock:
        _SCHEDULER_INSTANCE_HOLDER.scheduler = scheduler


def get_data_update_scheduler(*, required: bool = True) -> DataUpdateScheduler | None:
    """获取当前进程内的 DataUpdateScheduler 实例。

    Args:
        required: 若为 True 且实例未注册，则抛出 RuntimeError。
    """
    with _scheduler_lock:
        scheduler = _SCHEDULER_INSTANCE_HOLDER.scheduler
    if scheduler is None and required:
        raise RuntimeError(
            "DataUpdateScheduler 尚未在当前进程注册。"
            "生产默认不在 Web/UI 进程内启动调度器；请启动独立调度器容器："
            "`docker compose up -d scheduler`。"
        )
    return scheduler


def ensure_data_update_scheduler_started(
    *,
    wait_seconds: float = 2.0,
    config: DataUpdateSchedulerConfig | None = None,
) -> DataUpdateScheduler:
    """确保 DataUpdateScheduler 在当前进程内已注册。

    注意：该函数不再进行"兜底自启动"。
    - 生产默认：调度器由独立容器运行（避免 Web/UI 内嵌造成双调度器）。
    - 需要在同进程内使用时（例如测试），请显式调用 `set_data_update_scheduler(...)`。
    """
    deadline = time.time() + max(float(wait_seconds), 0.0)
    while time.time() < deadline:
        scheduler = get_data_update_scheduler(required=False)
        if scheduler is not None:
            return scheduler
        time.sleep(0.05)

    scheduler = get_data_update_scheduler(required=False)
    if scheduler is not None:
        return scheduler

    raise RuntimeError(
        "DataUpdateScheduler 未就绪：当前进程未注册 scheduler 实例。"
        "生产默认不在 Web/UI 进程内启动调度器；请启动独立调度器容器："
        "`docker compose up -d scheduler`。"
    )


def reset_data_update_scheduler() -> None:
    """重置调度器实例（仅供测试）。"""
    with _scheduler_lock:
        _SCHEDULER_INSTANCE_HOLDER.scheduler = None


__all__ = [
    "DataUpdateScheduler",
    "DataUpdateSchedulerConfig",
    "DataUpdateTask",
    "TaskPriority",
    "_DEFAULT_TASK_PARAMS",
    "_TASK_TYPE_PARAMS",
    "get_data_update_scheduler",
    "ensure_data_update_scheduler_started",
    "set_data_update_scheduler",
    "reset_data_update_scheduler",
]

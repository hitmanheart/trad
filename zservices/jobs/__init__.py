#!/usr/bin/env python3
"""任务调度模块 - 后台任务与调度。

说明：
- 避免在包导入阶段就触发重量级/可选依赖的导入失败；
- 对外入口以 `DataUpdateScheduler` 为准；已清理未实现的占位服务，避免“假能力”。
"""

from importlib import import_module
from typing import Any

__all__ = [
    "DataUpdateScheduler",
]


def _load_data_update_scheduler_class() -> Any:
    module_name = f"{__name__}.data_update_scheduler"
    try:
        module = import_module(".data_update_scheduler", __name__)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            raise ImportError(f"Scheduler module is unavailable: {module_name}") from exc
        raise

    try:
        return module.DataUpdateScheduler
    except AttributeError as exc:
        raise ImportError(f"Scheduler class is unavailable: {module_name}.DataUpdateScheduler") from exc


def __getattr__(name: str):
    if name == "DataUpdateScheduler":
        return _load_data_update_scheduler_class()
    raise AttributeError(name)

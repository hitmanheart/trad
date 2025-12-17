#!/usr/bin/env python3
"""任务调度模块 - 后台任务与调度。

说明：
- 避免在包导入阶段就触发重量级/可选依赖的导入失败；
- 保持对外 API（`DataUpdateScheduler`/`DataUpdateService`）不变。
"""

from importlib import import_module

__all__ = [
    "DataUpdateScheduler",
    "DataUpdateService",
]


def __getattr__(name: str):
    if name == "DataUpdateScheduler":
        return import_module(".data_update_scheduler", __name__).DataUpdateScheduler
    if name == "DataUpdateService":
        return import_module(".data_update_service", __name__).DataUpdateService
    raise AttributeError(name)

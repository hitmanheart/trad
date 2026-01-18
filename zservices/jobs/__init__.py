#!/usr/bin/env python3
"""任务调度模块 - 后台任务与调度。

说明：
- 避免在包导入阶段就触发重量级/可选依赖的导入失败；
- 对外入口以 `DataUpdateScheduler` 为准；已清理未实现的占位服务，避免“假能力”。
"""

from importlib import import_module

__all__ = [
    "DataUpdateScheduler",
]


def __getattr__(name: str):
    if name == "DataUpdateScheduler":
        return import_module(".data_update_scheduler", __name__).DataUpdateScheduler
    raise AttributeError(name)

"""Task scheduler base (Share layer).

该文件提供一个极简的调度器抽象，供上层调度器（如 DataUpdateScheduler）继承使用。

约束：
- Share 层不依赖具体实现层；这里只提供“接口/基类/通用上下文”。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TaskContext:
    task_id: str
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseTaskScheduler:
    def __init__(self, *, max_workers: int, logger: Any, executor: Any) -> None:
        self.max_workers = int(max_workers)
        self.logger = logger
        self.executor = executor

    def register_callback(self, event: str, callback: Callable[..., Any]) -> None:
        """可选扩展：由具体调度器决定是否使用。"""
        _ = event
        _ = callback


__all__ = ["BaseTaskScheduler", "TaskContext"]

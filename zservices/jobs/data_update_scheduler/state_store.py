"""任务状态/存储相关导出子模块（保持兼容路径）。"""

from __future__ import annotations

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Any

from share.types import TaskStatus
from .task_defs import DataUpdateTaskType, TaskPriority


@dataclass
class DataUpdateTask:
    """数据更新任务"""

    task_id: str
    task_type: DataUpdateTaskType
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    created_at: datetime.datetime = field(default_factory=datetime.datetime.now)
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None
    scheduled_at: datetime.datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    retry_count: int = 0
    max_retries: int = 5  # ✅ 修改：最多重试5次

    # ✅ DAG任务流支持（2025-10-20新增）
    depends_on: list[str] = field(default_factory=list)  # 依赖的任务ID列表
    dependent_tasks: list[str] = field(default_factory=list)  # 依赖于此任务的下游任务ID列表


__all__ = ["DataUpdateTask"]

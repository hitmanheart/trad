"""任务状态/存储相关导出子模块（保持兼容路径）。"""

from __future__ import annotations

import datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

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
    metadata: dict[str, object] = field(default_factory=dict)
    error_message: str | None = None
    retry_count: int = 0
    max_retries: int = 5  # ✅ 修改：最多重试5次

    # ✅ DAG任务流支持（2025-10-20新增）
    depends_on: list[str] = field(default_factory=list)  # 依赖的任务ID列表
    dependent_tasks: list[str] = field(default_factory=list)  # 依赖于此任务的下游任务ID列表

    # Process-local hook used by leased research jobs to persist a metadata
    # patch before long work starts. It is omitted from serialized payloads.
    metadata_persistor: Callable[[Mapping[str, object]], Mapping[str, object] | None] | None = field(
        default=None,
        repr=False,
        compare=False,
    )

    def persist_metadata(self, updates: Mapping[str, object]) -> bool:
        """Merge metadata locally and persist the same patch when leased."""

        patch = dict(updates)
        self.metadata.update(patch)
        if self.metadata_persistor is None:
            return True
        result = self.metadata_persistor(patch)
        return not (
            isinstance(result, Mapping)
            and str(result.get("status") or "") == "stale_claim"
        )

    @property
    def timed_out(self) -> bool:
        record = self.metadata.get("scheduler_timeout")
        return isinstance(record, Mapping) and bool(record.get("timed_out"))

    def check_timeout(self) -> None:
        if self.timed_out:
            raise TimeoutError(self.error_message or f"scheduler_task_timeout:{self.task_id}")


__all__ = ["DataUpdateTask"]

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class TrainingTaskType(str, Enum):
    STAGE_ONE = "stage_one"
    STAGE_TWO = "stage_two"
    MODEL_TRAINING = "model_training"


class TrainingTaskPriority(int, Enum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class TrainingTaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class TrainingTaskConfig:
    task_id: str
    task_type: TrainingTaskType | Any
    priority: TrainingTaskPriority = TrainingTaskPriority.MEDIUM
    parameters: dict[str, Any] = field(default_factory=dict)
    dependencies: list[str] = field(default_factory=list)
    timeout_seconds: int | None = None
    retry_count: int = 0


@dataclass
class TrainingTaskResult:
    task_id: str
    task_type: TrainingTaskType
    status: TrainingTaskStatus
    priority: TrainingTaskPriority
    parameters: dict[str, Any]
    dependencies: list[str]
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    progress: int = 0
    progress_message: str = ""
    error_message: str | None = None
    retry_count: int = 0
    timeout_seconds: int | None = None


class TrainingManagerOrchestrator:
    def __init__(self):
        self.active_tasks: dict[str, TrainingTaskResult] = {}
        self.task_queue: list[str] = []
        self.orchestrator_config: dict[str, Any] = {
            "max_concurrent_tasks": 3,
            "task_timeout_seconds": 3600,
            "enable_legacy_mode": True,
        }
        self._shutdown = False

    def submit_task(self, task_config: TrainingTaskConfig) -> TrainingTaskResult:
        if self._shutdown:
            raise RuntimeError("Orchestrator is shut down")

        task_id = task_config.task_id
        if task_id in self.active_tasks:
            raise ValueError("Task ID already exists")

        if not isinstance(task_config.task_type, TrainingTaskType):
            raise ValueError("Invalid task type")

        result = TrainingTaskResult(
            task_id=task_id,
            task_type=task_config.task_type,
            status=TrainingTaskStatus.PENDING,
            priority=task_config.priority,
            parameters=dict(task_config.parameters),
            dependencies=list(task_config.dependencies),
            created_at=datetime.now(),
            retry_count=task_config.retry_count,
            timeout_seconds=task_config.timeout_seconds,
        )
        self.active_tasks[task_id] = result
        self.task_queue.append(task_id)
        return result

    def get_task_status(self, task_id: str) -> TrainingTaskResult:
        if task_id not in self.active_tasks:
            raise ValueError("Task not found")
        return self.active_tasks[task_id]

    def cancel_task(self, task_id: str) -> bool:
        task = self.get_task_status(task_id)
        task.status = TrainingTaskStatus.CANCELLED
        task.completed_at = datetime.now()
        return True

    def list_tasks(self, status: TrainingTaskStatus | None = None) -> list[TrainingTaskResult]:
        tasks = list(self.active_tasks.values())
        if status is not None:
            tasks = [t for t in tasks if t.status == status]
        # Stable ordering: higher priority first, then creation time.
        return sorted(tasks, key=lambda t: (-int(t.priority), t.created_at))

    def get_orchestrator_status(self) -> dict[str, Any]:
        counts = {
            TrainingTaskStatus.PENDING: 0,
            TrainingTaskStatus.RUNNING: 0,
            TrainingTaskStatus.COMPLETED: 0,
            TrainingTaskStatus.FAILED: 0,
        }
        for task in self.active_tasks.values():
            if task.status in counts:
                counts[task.status] += 1

        return {
            "active_tasks_count": len(self.active_tasks),
            "pending_tasks": counts[TrainingTaskStatus.PENDING],
            "running_tasks": counts[TrainingTaskStatus.RUNNING],
            "completed_tasks": counts[TrainingTaskStatus.COMPLETED],
            "failed_tasks": counts[TrainingTaskStatus.FAILED],
            "max_concurrent_tasks": self.orchestrator_config.get("max_concurrent_tasks", 3),
            "legacy_mode_enabled": bool(self.orchestrator_config.get("enable_legacy_mode", True)),
        }

    def update_task_progress(self, task_id: str, progress: int, message: str = "") -> None:
        task = self.get_task_status(task_id)
        task.progress = int(progress)
        task.progress_message = str(message)

    def cleanup_completed_tasks(self) -> int:
        completed_ids = [
            task_id
            for task_id, task in self.active_tasks.items()
            if task.status == TrainingTaskStatus.COMPLETED
        ]
        for task_id in completed_ids:
            self.active_tasks.pop(task_id, None)
        return len(completed_ids)

    def shutdown(self) -> bool:
        self._shutdown = True
        return True

    # Backward-compatibility helpers (legacy interface used by tests)
    def stage_one_training(self, start_date: str, end_date: str) -> dict[str, Any]:
        if not self.orchestrator_config.get("enable_legacy_mode", True):
            raise RuntimeError("Legacy mode disabled")
        return self._legacy_stage_one_training(start_date, end_date)

    def stage_two_training(self, recent_days: int = 10, training_rounds: int = 5) -> dict[str, Any]:
        if not self.orchestrator_config.get("enable_legacy_mode", True):
            raise RuntimeError("Legacy mode disabled")
        return self._legacy_stage_two_training(recent_days, training_rounds)

    def _legacy_stage_one_training(self, start_date: str, end_date: str) -> dict[str, Any]:
        raise NotImplementedError

    def _legacy_stage_two_training(self, recent_days: int, training_rounds: int) -> dict[str, Any]:
        raise NotImplementedError


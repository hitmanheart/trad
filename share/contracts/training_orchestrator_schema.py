"""TrainingManager 编排器模式契约定义
重构目标：从训练实现者转为作业编排器
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict

# Migrated to share.types.training_types - 2024-12-19
from share.types.training_types import (
    TrainingTaskPriority,
    TrainingTaskStatus,
    TrainingTaskType,
)

# Backward compatibility imports


@dataclass
class TrainingTaskConfig:
    """训练任务配置"""

    task_id: str
    task_type: TrainingTaskType
    priority: TrainingTaskPriority
    parameters: dict[str, Any]
    dependencies: list[str]  # 依赖的任务ID列表
    timeout_seconds: int = 3600
    retry_count: int = 3
    created_at: datetime | None = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()


@dataclass
class TrainingTaskResult:
    """训练任务结果"""

    task_id: str
    status: TrainingTaskStatus
    config: TrainingTaskConfig | None = None
    result_data: dict[str, Any] | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    execution_time_seconds: float | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TrainingOrchestratorConfig(TypedDict):
    """编排器配置"""

    max_concurrent_tasks: int
    task_timeout_seconds: int
    retry_failed_tasks: bool
    task_queue_size: int


class LegacyTrainingParams(TypedDict):
    """向后兼容的训练参数"""

    start_date: str
    end_date: str
    recent_days: int
    training_rounds: int


class LegacyTrainingSubmissionResult(TypedDict):
    """向后兼容：stage_one/stage_two 提交结果"""

    status: str
    task_id: str
    task_type: str
    parameters: dict[str, Any]


class TrainingOrchestratorInterface:
    """训练编排器接口定义"""

    def submit_task(self, task_config: TrainingTaskConfig) -> str:
        """提交训练任务"""
        raise NotImplementedError

    def get_task_status(self, task_id: str) -> TrainingTaskResult:
        """获取任务状态"""
        raise NotImplementedError

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        raise NotImplementedError

    def list_tasks(
        self,
        status_filter: TrainingTaskStatus | None = None,
    ) -> list[TrainingTaskResult]:
        """列出任务"""
        raise NotImplementedError

    def get_orchestrator_status(self) -> dict[str, Any]:
        """获取编排器状态"""
        raise NotImplementedError

    # 向后兼容接口
    def stage_one_training(self, start_date: str, end_date: str) -> LegacyTrainingSubmissionResult:
        """向后兼容的第一阶段训练接口"""
        raise NotImplementedError

    def stage_two_training(self, recent_days: int = 5, training_rounds: int = 3) -> LegacyTrainingSubmissionResult:
        """向后兼容的第二阶段训练接口"""
        raise NotImplementedError


# I/O 对齐矩阵
class IOAlignment:
    """输入输出对齐矩阵"""

    # 输入参数对齐
    LEGACY_TO_NEW_PARAMS = {
        "start_date": "parameters.start_date",
        "end_date": "parameters.end_date",
        "recent_days": "parameters.recent_days",
        "training_rounds": "parameters.training_rounds",
    }

    # 输出结果对齐
    NEW_TO_LEGACY_RESULT = {
        "TrainingTaskResult.status": "TrainingResult.status",
        "TrainingTaskResult.error_message": "TrainingResult.message",
    }

    # 状态映射
    STATUS_MAPPING = {
        TrainingTaskStatus.COMPLETED: "success",
        TrainingTaskStatus.FAILED: "error",
        TrainingTaskStatus.RUNNING: "running",
        TrainingTaskStatus.PENDING: "pending",
    }

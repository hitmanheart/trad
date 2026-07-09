"""训练协调器 - 统一训练流程管理

负责协调和管理整个训练过程，包括：
- 训练任务调度和执行
- 训练资源分配和管理
- 训练进度监控和控制
- 训练结果收集和汇总
"""

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Protocol, SupportsInt, TypedDict, cast
from uuid import uuid4

# Migrated to share.types.training_types - 2024-12-19
from share.types.training_types import TrainingStatus
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

TRAINING_COORDINATOR_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

JsonDict = dict[str, object]


class TaskMetadataRecord(TypedDict):
    priority: int
    submitted_at: str
    metadata: JsonDict
    trace_id: str


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _int_config(config: Mapping[str, object], key: str, default: int) -> int:
    value = config.get(key, default)
    return int(cast(str | bytes | bytearray | SupportsInt, value))


def _bool_config(config: Mapping[str, object], key: str, default: bool) -> bool:
    value = config.get(key, default)
    return bool(value)


def _generate_trace_id() -> str:
    # Local trace id generator to avoid hard dependency on share.di (being retired).
    return uuid4().hex


class TrainingTask(Protocol):
    """训练任务协议"""

    def execute(self) -> JsonDict:
        """执行训练任务"""
        ...

    def get_progress(self) -> float:
        """获取训练进度 (0.0-1.0)"""
        ...

    def pause(self) -> None:
        """暂停训练"""
        ...

    def resume(self) -> None:
        """恢复训练"""
        ...

    def cancel(self) -> None:
        """取消训练"""
        ...


class TrainingCoordinator(UnifiedBaseManager):
    """训练协调器

    统一管理和协调训练流程，提供：
    - 训练任务调度
    - 资源管理
    - 进度监控
    - 结果汇总
    """

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: object | None = None,
        logger: logging.Logger | None = None,
        logger_name: str | None = None,
        auto_initialize: bool = True,
        **kwargs: object,
    ) -> None:
        """初始化训练协调器

        Args:
            config: 配置字典
            config_manager: 配置管理器
            logger: 日志记录器
            **kwargs: 其他初始化参数

        """
        super().__init__(
            manager_name="training_coordinator",
            config=config,
            config_manager=config_manager,
            logger=logger,
            logger_name=logger_name,
            auto_initialize=False,
        )

        # 训练任务管理
        self._active_tasks: dict[str, TrainingTask] = {}
        self._task_status: dict[str, TrainingStatus] = {}
        self._task_results: dict[str, JsonDict] = {}
        self._task_metadata: dict[str, TaskMetadataRecord] = {}

        # 资源管理
        self._max_concurrent_tasks: int = _int_config(self._config, "max_concurrent_tasks", 3)
        self._resource_pool: JsonDict = _json_dict(self._config.get("resource_pool", {}))

        # 监控配置
        self._progress_update_interval: int = _int_config(
            self._config,
            "progress_update_interval",
            30,
        )
        self._enable_auto_checkpoint: bool = _bool_config(
            self._config,
            "enable_auto_checkpoint",
            True,
        )
        self._checkpoint_interval: int = _int_config(
            self._config,
            "checkpoint_interval",
            300,
        )

        if auto_initialize:
            self.initialize(**kwargs)

    def _initialize(self, **kwargs) -> None:
        """初始化训练协调器"""
        self._logger.info("训练协调器初始化完成")

    def submit_training_task(
        self,
        task: TrainingTask,
        task_id: str | None = None,
        priority: int = 0,
        metadata: Mapping[str, object] | None = None,
    ) -> str:
        """提交训练任务

        Args:
            task: 训练任务实例
            task_id: 任务ID，如果不提供则自动生成
            priority: 任务优先级
            metadata: 任务元数据

        Returns:
            任务ID

        """
        if task_id is None:
            task_id = f"task_{_generate_trace_id()}"

        # 检查并发限制
        active_count = len([s for s in self._task_status.values() if s == TrainingStatus.RUNNING])
        if active_count >= self._max_concurrent_tasks:
            self._logger.warning("达到最大并发任务数限制: %s", self._max_concurrent_tasks)
            self._task_status[task_id] = TrainingStatus.PENDING
        else:
            self._task_status[task_id] = TrainingStatus.RUNNING

        self._active_tasks[task_id] = task
        self._task_metadata[task_id] = {
            "priority": priority,
            "submitted_at": datetime.now().isoformat(),
            "metadata": dict(metadata or {}),
            "trace_id": _generate_trace_id(),
        }

        self._logger.info("训练任务已提交: %s, 状态: %s", task_id, self._task_status[task_id])
        return task_id

    def get_task_status(self, task_id: str) -> TrainingStatus | None:
        """获取任务状态

        Args:
            task_id: 任务ID

        Returns:
            任务状态，如果任务不存在则返回None

        """
        return self._task_status.get(task_id)

    def get_task_progress(self, task_id: str) -> float | None:
        """获取任务进度

        Args:
            task_id: 任务ID

        Returns:
            任务进度 (0.0-1.0)，如果任务不存在则返回None

        """
        task = self._active_tasks.get(task_id)
        if task is None:
            return None

        try:
            return task.get_progress()
        except TRAINING_COORDINATOR_RECOVERABLE_EXCEPTIONS as e:
            self._logger.error("获取任务进度失败 %s: %s", task_id, e)
            return None

    def pause_task(self, task_id: str) -> bool:
        """暂停训练任务

        Args:
            task_id: 任务ID

        Returns:
            是否成功暂停

        """
        task = self._active_tasks.get(task_id)
        if task is None:
            self._logger.warning("任务不存在: %s", task_id)
            return False

        try:
            task.pause()
            self._task_status[task_id] = TrainingStatus.PAUSED
            self._logger.info("任务已暂停: %s", task_id)
            return True
        except TRAINING_COORDINATOR_RECOVERABLE_EXCEPTIONS as e:
            self._logger.error("暂停任务失败 %s: %s", task_id, e)
            return False

    def resume_task(self, task_id: str) -> bool:
        """恢复训练任务

        Args:
            task_id: 任务ID

        Returns:
            是否成功恢复

        """
        task = self._active_tasks.get(task_id)
        if task is None:
            self._logger.warning("任务不存在: %s", task_id)
            return False

        try:
            task.resume()
            self._task_status[task_id] = TrainingStatus.RUNNING
            self._logger.info("任务已恢复: %s", task_id)
            return True
        except TRAINING_COORDINATOR_RECOVERABLE_EXCEPTIONS as e:
            self._logger.error("恢复任务失败 %s: %s", task_id, e)
            return False

    def cancel_task(self, task_id: str) -> bool:
        """取消训练任务

        Args:
            task_id: 任务ID

        Returns:
            是否成功取消

        """
        task = self._active_tasks.get(task_id)
        if task is None:
            self._logger.warning("任务不存在: %s", task_id)
            return False

        try:
            task.cancel()
            self._task_status[task_id] = TrainingStatus.CANCELLED
            self._logger.info("任务已取消: %s", task_id)
            return True
        except TRAINING_COORDINATOR_RECOVERABLE_EXCEPTIONS as e:
            self._logger.error("取消任务失败 %s: %s", task_id, e)
            return False

    def get_task_result(self, task_id: str) -> JsonDict | None:
        """获取任务结果

        Args:
            task_id: 任务ID

        Returns:
            任务结果，如果任务未完成或不存在则返回None

        """
        if self._task_status.get(task_id) != TrainingStatus.COMPLETED:
            return None

        return self._task_results.get(task_id)

    def get_all_tasks_status(self) -> dict[str, JsonDict]:
        """获取所有任务状态概览

        Returns:
            任务状态字典

        """
        result: dict[str, JsonDict] = {}
        for task_id in self._active_tasks.keys():
            result[task_id] = {
                "status": self._task_status.get(task_id),
                "progress": self.get_task_progress(task_id),
                "metadata": self._task_metadata.get(task_id, {}),
                "has_result": task_id in self._task_results,
            }
        return result

    def cleanup_completed_tasks(self, keep_results: bool = True) -> int:
        """清理已完成的任务

        Args:
            keep_results: 是否保留任务结果

        Returns:
            清理的任务数量

        """
        completed_tasks = [
            task_id
            for task_id, status in self._task_status.items()
            if status in [TrainingStatus.COMPLETED, TrainingStatus.FAILED, TrainingStatus.CANCELLED]
        ]

        cleaned_count = 0
        for task_id in completed_tasks:
            # 移除任务实例和状态
            self._active_tasks.pop(task_id, None)
            self._task_status.pop(task_id, None)
            self._task_metadata.pop(task_id, None)

            # 根据配置决定是否保留结果
            if not keep_results:
                self._task_results.pop(task_id, None)

            cleaned_count += 1

        self._logger.info("清理了 %s 个已完成任务", cleaned_count)
        return cleaned_count

    def get_resource_usage(self) -> JsonDict:
        """获取资源使用情况

        Returns:
            资源使用统计

        """
        active_count = len([s for s in self._task_status.values() if s == TrainingStatus.RUNNING])
        pending_count = len([s for s in self._task_status.values() if s == TrainingStatus.PENDING])

        return {
            "active_tasks": active_count,
            "pending_tasks": pending_count,
            "max_concurrent": self._max_concurrent_tasks,
            "resource_utilization": (
                active_count / self._max_concurrent_tasks if self._max_concurrent_tasks > 0 else 0
            ),
            "total_tasks": len(self._active_tasks),
        }

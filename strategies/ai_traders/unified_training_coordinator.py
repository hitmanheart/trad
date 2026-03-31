#!/usr/bin/env python3
"""统一训练协调器

负责训练任务的调度、队列管理和执行协调。
支持优先级队列、并发控制和任务状态跟踪。

边界说明：
- 这是历史统一训练引擎协调器，不是当前 `RL schedule + observation_schema_version` 正式夜跑主链。
"""

import datetime
import logging
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from share.types.training_types import TrainingTaskPriority

from .role_training_engines import RoleType, create_role_training_engine
from .unified_training_engine import ModelType, TrainingConfig, TrainingMode, UnifiedTrainingEngine

# 配置日志
logger = logging.getLogger(__name__)


@dataclass
class TrainingTask:
    """训练任务数据类"""

    task_id: str
    model_name: str
    task_type: str  # "supervised", "reinforcement", "hybrid"
    priority: TrainingTaskPriority
    training_data_path: str
    config_params: dict[str, Any] = field(default_factory=dict)
    created_at: datetime.datetime = field(default_factory=datetime.datetime.now)
    status: str = "pending"  # pending, running, completed, failed
    error_message: str | None = None
    result: dict[str, Any] | None = None
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None


class TrainingEngineFactory:
    """训练引擎工厂类"""

    @staticmethod
    def create_engine(task: TrainingTask) -> UnifiedTrainingEngine:
        """根据任务配置创建训练引擎

        Args:
            task: 训练任务

        Returns:
            UnifiedTrainingEngine: 训练引擎实例

        """
        # 从任务配置中提取训练参数
        config_params = task.config_params or {}

        # 创建训练配置
        training_config = TrainingConfig(
            model_type=ModelType.from_string(config_params.get("model_type", "rl")),
            mode=TrainingMode.from_string(task.task_type),
            max_epochs=config_params.get("max_epochs", 100),
            learning_rate=config_params.get("learning_rate", 0.001),
            batch_size=config_params.get("batch_size", 32),
            random_seed=config_params.get("random_seed", 42),
        )

        # 根据模型名称推断角色类型
        role_type = TrainingEngineFactory._infer_role_type(task.model_name)

        if role_type:
            # 创建角色特定引擎
            return create_role_training_engine(role_type, training_config)
        # 使用默认的趋势引擎
        return create_role_training_engine(RoleType.TREND, training_config)

    @staticmethod
    def _infer_role_type(model_name: str) -> RoleType | None:
        """从模型名称推断角色类型"""
        model_name_lower = model_name.lower()

        if "trend" in model_name_lower:
            return RoleType.TREND
        if "opportunistic" in model_name_lower or "opportunity" in model_name_lower:
            return RoleType.OPPORTUNISTIC
        if "stable" in model_name_lower or "conservative" in model_name_lower:
            return RoleType.STABLE

        return None


class UnifiedTrainingCoordinator:
    """统一训练协调器

    管理训练任务的调度和执行，支持：
    - 优先级队列管理
    - 并发任务控制
    - 任务状态跟踪
    - 历史记录持久化
    """

    def __init__(
        self,
        max_concurrent_tasks: int = 2,
        history_dir: str = "data_cache/training_history",
        enable_persistence: bool = True,
        executor_type: str = "thread",
    ):
        """初始化协调器

        Args:
            max_concurrent_tasks: 最大并发任务数
            history_dir: 训练历史存储目录
            enable_persistence: 是否启用持久化
            executor_type: 执行器类型，"thread"（默认）或"process"
                - "thread": 使用ThreadPoolExecutor（适合I/O密集型，受GIL限制）
                - "process": 使用ProcessPoolExecutor（适合CPU密集型，绕过GIL，训练速度提升1.8-2.5x）

        """
        self.max_concurrent_tasks = max_concurrent_tasks
        self.history_dir = history_dir
        self.enable_persistence = enable_persistence
        self.executor_type = executor_type

        # 任务队列 - 按优先级分组
        self.task_queues = {
            TrainingTaskPriority.CRITICAL: deque(),
            TrainingTaskPriority.HIGH: deque(),
            TrainingTaskPriority.MEDIUM: deque(),
            TrainingTaskPriority.LOW: deque(),
        }

        # 运行状态
        self.running_tasks: dict[str, TrainingTask] = {}
        self.completed_tasks: dict[str, TrainingTask] = {}
        self.failed_tasks: dict[str, TrainingTask] = {}

        # 创建执行器（支持thread和process两种模式）
        self.executor = self._create_executor()
        self.lock = threading.RLock()

        logger.info(
            f"统一训练协调器初始化完成，执行器类型: {self.executor_type}，"
            f"最大并发任务数: {max_concurrent_tasks}"
        )

    def _create_executor(self):
        """创建执行器（支持自动降级）

        Returns:
            ThreadPoolExecutor or ProcessPoolExecutor: 执行器实例

        """
        from concurrent.futures import ThreadPoolExecutor

        if self.executor_type == "process":
            try:
                from concurrent.futures import ProcessPoolExecutor

                executor = ProcessPoolExecutor(max_workers=self.max_concurrent_tasks)
                logger.info(f"成功创建ProcessPoolExecutor，进程数: {self.max_concurrent_tasks}")
                return executor
            except Exception as e:
                logger.warning(f"ProcessPoolExecutor创建失败: {e}，降级为ThreadPoolExecutor")
                self.executor_type = "thread"  # 更新类型标记
                return ThreadPoolExecutor(max_workers=self.max_concurrent_tasks)
        else:
            # 默认使用ThreadPoolExecutor
            logger.info(f"使用ThreadPoolExecutor，线程数: {self.max_concurrent_tasks}")
            return ThreadPoolExecutor(max_workers=self.max_concurrent_tasks)

    def add_task(self, task: TrainingTask) -> str:
        """添加训练任务到队列

        Args:
            task: 训练任务对象

        Returns:
            str: 任务ID

        """
        if not task.task_id:
            task.task_id = f"{task.model_name}_{uuid.uuid4().hex[:8]}"

        with self.lock:
            self.task_queues[task.priority].append(task)

        logger.info(
            f"添加训练任务: {task.task_id}, 优先级: {task.priority.name}, 类型: {task.task_type}",
        )
        return task.task_id

    def coordinate_training(self) -> None:
        """协调训练过程 - 主调度循环"""
        logger.info("开始训练协调调度")

        while self._has_pending_tasks() or self.running_tasks:
            # 启动新任务（如果有空闲槽位）
            self._start_available_tasks()

            # 检查完成的任务
            self._check_completed_tasks()

            # 短暂休眠避免CPU占用过高
            threading.Event().wait(0.1)

        logger.info("训练协调调度完成")

    def _has_pending_tasks(self) -> bool:
        """检查是否有待处理任务"""
        with self.lock:
            return any(queue for queue in self.task_queues.values())

    def _start_available_tasks(self) -> None:
        """启动可用的任务"""
        with self.lock:
            available_slots = self.max_concurrent_tasks - len(self.running_tasks)

            if available_slots <= 0:
                return

            # 按优先级顺序获取任务
            for priority in [
                TrainingTaskPriority.CRITICAL,
                TrainingTaskPriority.HIGH,
                TrainingTaskPriority.MEDIUM,
                TrainingTaskPriority.LOW,
            ]:
                queue = self.task_queues[priority]

                while queue and available_slots > 0:
                    task = queue.popleft()
                    self._execute_task(task)
                    available_slots -= 1

    def _execute_task(self, task: TrainingTask) -> None:
        """执行训练任务

        Args:
            task: 要执行的训练任务

        """
        task.status = "running"
        task.started_at = datetime.datetime.now()
        self.running_tasks[task.task_id] = task

        # 提交到线程池执行
        future = self.executor.submit(self._run_training_task, task)
        task.future = future  # 保存future引用用于状态检查

        logger.info(f"开始执行训练任务: {task.task_id}")

    def _run_training_task(self, task: TrainingTask) -> TrainingTask:
        """运行具体的训练任务

        Args:
            task: 训练任务

        Returns:
            TrainingTask: 更新后的任务对象

        """
        try:
            logger.info(f"执行训练任务 {task.task_id}: {task.task_type}")

            # 创建训练引擎
            training_engine = TrainingEngineFactory.create_engine(task)

            # 准备训练数据（严禁模拟/占位数据；必须从 task.training_data_path 加载可回放数据集）
            training_data = self._prepare_training_data(task)

            # 执行训练
            training_result = training_engine.train(data=training_data)

            if training_result.success:
                # 设置成功结果
                task.status = "completed"
                task.completed_at = datetime.datetime.now()
                task.result = {
                    "success": True,
                    "model_path": training_result.model_path
                    or f"models/trained/{task.model_name}_{task.task_id}.pkl",
                    "metrics": training_result.metrics,
                    "metadata": training_result.metadata,
                }
                logger.info(f"训练任务 {task.task_id} 执行成功")
            else:
                # 设置失败结果
                task.status = "failed"
                task.error_message = training_result.error_message or "训练失败，原因未知"
                task.completed_at = datetime.datetime.now()
                logger.error(f"训练任务 {task.task_id} 执行失败: {task.error_message}")

        except Exception as e:
            logger.error(f"训练任务 {task.task_id} 执行异常: {e!s}", exc_info=True)
            task.status = "failed"
            task.error_message = str(e)
            task.completed_at = datetime.datetime.now()

        return task

    def _prepare_training_data(self, task: TrainingTask) -> Any:
        """准备训练数据

        Args:
            task: 训练任务

        Returns:
            Any: 训练数据

        """
        # NOTE: Synthetic/mock data is forbidden for training evidence.
        # training_data_path must point to a local dataset file.
        import pandas as pd
        from pathlib import Path

        raw_path = str(getattr(task, "training_data_path", "") or "").strip()
        if not raw_path:
            raise ValueError(
                "training_data_path is required (synthetic training data removed)."
            )

        p = Path(raw_path)
        if not p.exists() or not p.is_file():
            raise FileNotFoundError(str(p))

        suf = p.suffix.lower()
        if suf == ".csv":
            return pd.read_csv(p)
        if suf in {".parquet", ".pq"}:
            return pd.read_parquet(p)
        if suf in {".pkl", ".pickle"}:
            return pd.read_pickle(p)

        raise ValueError(f"Unsupported training data format: {p}")

    def _check_completed_tasks(self) -> None:
        """检查已完成的任务"""
        completed_task_ids = []

        with self.lock:
            for task_id, task in self.running_tasks.items():
                if hasattr(task, "future") and task.future.done():
                    completed_task_ids.append(task_id)

        # 处理完成的任务
        for task_id in completed_task_ids:
            self._handle_completed_task(task_id)

    def _handle_completed_task(self, task_id: str) -> None:
        """处理已完成的任务

        Args:
            task_id: 任务ID

        """
        with self.lock:
            task = self.running_tasks.pop(task_id)

            if task.status == "completed":
                self.completed_tasks[task_id] = task
                logger.info(f"训练任务完成: {task_id}")
            else:
                self.failed_tasks[task_id] = task
                logger.error(f"训练任务失败: {task_id}, 错误: {task.error_message}")

    def get_status(self) -> dict[str, Any]:
        """获取协调器状态

        Returns:
            Dict[str, Any]: 状态信息

        """
        with self.lock:
            return {
                "running_tasks": len(self.running_tasks),
                "completed_tasks": len(self.completed_tasks),
                "failed_tasks": len(self.failed_tasks),
                "queued_tasks": {
                    priority.value: len(queue) for priority, queue in self.task_queues.items()
                },
                "max_concurrent_tasks": self.max_concurrent_tasks,
            }

    def get_task_info(self, task_id: str) -> TrainingTask | None:
        """获取任务信息

        Args:
            task_id: 任务ID

        Returns:
            Optional[TrainingTask]: 任务信息，如果不存在返回None

        """
        with self.lock:
            # 检查各个状态的任务
            for task_dict in [self.running_tasks, self.completed_tasks, self.failed_tasks]:
                if task_id in task_dict:
                    return task_dict[task_id]

            # 检查队列中的任务
            for queue in self.task_queues.values():
                for task in queue:
                    if task.task_id == task_id:
                        return task

        return None

    def cancel_task(self, task_id: str) -> bool:
        """取消训练任务

        Args:
            task_id: 任务ID

        Returns:
            bool: 取消是否成功

        """
        with self.lock:
            # 检查运行中的任务
            if task_id in self.running_tasks:
                task = self.running_tasks[task_id]
                # 尝试取消future
                if hasattr(task, "future") and not task.future.done():
                    task.future.cancel()

                # 更新任务状态
                task.status = "cancelled"
                task.completed_at = datetime.datetime.now()

                # 移动到失败任务列表（取消视为失败）
                self.failed_tasks[task_id] = self.running_tasks.pop(task_id)

                logger.info(f"已取消运行中的任务: {task_id}")
                return True

            # 检查队列中的任务
            for queue in self.task_queues.values():
                for i, task in enumerate(queue):
                    if task.task_id == task_id:
                        # 从队列中移除
                        del queue[i]

                        # 更新任务状态并添加到失败任务列表
                        task.status = "cancelled"
                        task.completed_at = datetime.datetime.now()
                        self.failed_tasks[task_id] = task

                        logger.info(f"已取消队列中的任务: {task_id}")
                        return True

            # 检查已完成或已失败的任务
            if task_id in self.completed_tasks or task_id in self.failed_tasks:
                logger.warning(f"任务 {task_id} 已完成或已失败，无法取消")
                return False

            logger.warning(f"任务 {task_id} 不存在")
            return False

    def shutdown(self) -> None:
        """关闭协调器"""
        logger.info("关闭训练协调器")
        self.executor.shutdown(wait=True)

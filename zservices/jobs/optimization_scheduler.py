"""
优化任务调度器集成现有任务调度体系，提供参数优化任务的调度和管理功能"""

import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from share.types.business_types import TraderType
from zinfra.base.audit import generate_trace_id
from zinfra.config.config_manager import ConfigManager
from zinfra.di.service_locator import get_service_locator
from zinfra.logging import get_logger
from zservices.autogen.parameter_optimizer import OptimizationConfig


class OptimizationTaskType(Enum):
    """优化任务类型"""

    PARAMETER_OPTIMIZATION = "parameter_optimization"
    HYPERPARAMETER_TUNING = "hyperparameter_tuning"
    STRATEGY_OPTIMIZATION = "strategy_optimization"
    MODEL_OPTIMIZATION = "model_optimization"


class OptimizationTaskStatus(Enum):
    """优化任务状态"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class OptimizationTaskPriority(Enum):
    """优化任务优先级"""

    EMERGENCY = "emergency"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


@dataclass
class OptimizationTask:
    """优化任务数据结构"""

    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    task_type: OptimizationTaskType = OptimizationTaskType.PARAMETER_OPTIMIZATION
    trader_type: TraderType = TraderType.STABLE
    param_space: dict[str, Any] = field(default_factory=dict)
    optimization_config: dict[str, Any] | None = None
    priority: OptimizationTaskPriority = OptimizationTaskPriority.NORMAL
    status: OptimizationTaskStatus = OptimizationTaskStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    schedule_time: datetime | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None
    trace_id: str = field(default_factory=generate_trace_id)
    metadata: dict[str, Any] = field(default_factory=dict)


class OptimizationScheduler:
    """优化任务调度器
    集成现有任务调度体系，提供参数优化任务的调度、执行和管理功能
    """

    def __init__(self, config_manager: ConfigManager | None = None):
        """
        初始化优化任务调度器

        Args:
            config_manager: 配置管理器，如果为None则从ServiceLocator获取
        """
        self.logger = get_logger(__name__)

        # 获取服务依赖
        service_locator = get_service_locator()
        # 尝试获取AI框架服务，如果不存在则创建模拟实例
        try:
            self.ai_framework = service_locator.try_get("ai_evolutionary_framework")
            if self.ai_framework is None:
                # 创建模拟的AI框架实例用于测试
                from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework

                self.ai_framework = AIEvolutionaryFramework()
        except Exception:
            # 如果服务获取失败，创建模拟实例
            from zservices.ai.ai_evolutionary_framework import AIEvolutionaryFramework

            self.ai_framework = AIEvolutionaryFramework()

        # 配置管理
        self.config_manager = config_manager or service_locator.try_get("config_manager")
        # 如果无法获取配置管理器，创建默认实例
        if self.config_manager is None:
            from zinfra.config.config_manager import ConfigManager

            self.config_manager = ConfigManager()
        self.scheduler_config = self._load_scheduler_config()

        # 任务管理
        self.tasks: dict[str, OptimizationTask] = {}
        self.task_queue = deque()
        self.running_tasks: dict[str, OptimizationTask] = {}
        self.completed_tasks: dict[str, OptimizationTask] = {}

        # 调度器和线程池
        self.scheduler = BackgroundScheduler()
        self.executor = ThreadPoolExecutor(
            max_workers=self.scheduler_config.get("max_workers", 4),
            thread_name_prefix="optimization_worker",
        )

        # 启动调度器
        self._initialize_scheduler()

        self.logger.info(f"优化任务调度器初始化完成，最大工作线程数: {self.executor._max_workers}")

    def _load_scheduler_config(self) -> dict[str, Any]:
        """加载调度器配置"""
        try:
            config = self.config_manager.get_config("optimization_scheduler", {})

            # 默认配置
            default_config = {
                "max_workers": 4,
                "task_timeout": 3600,  # 1小时
                "cleanup_interval": 86400,  # 24小时
                "max_history_size": 1000,
                "retry_attempts": 3,
                "retry_delay": 300,  # 5分钟
            }

            # 合并配置
            return {**default_config, **config}

        except Exception as e:
            self.logger.error(f"加载调度器配置失败: {e}")
            return {
                "max_workers": 4,
                "task_timeout": 3600,
                "cleanup_interval": 86400,
                "max_history_size": 1000,
                "retry_attempts": 3,
                "retry_delay": 300,
            }

    def _initialize_scheduler(self) -> None:
        """初始化调度器"""
        try:
            # 添加定期清理任务
            self.scheduler.add_job(
                func=self._cleanup_completed_tasks,
                trigger=CronTrigger(hour=2, minute=0),  # 每天凌晨2点清理
                id="cleanup_completed_tasks",
                name="清理已完成的优化任务",
                replace_existing=True,
            )

            # 添加任务队列处理
            self.scheduler.add_job(
                func=self._process_task_queue,
                trigger="interval",
                seconds=30,  # 30秒检查一次队列
                id="process_task_queue",
                name="处理优化任务队列",
                replace_existing=True,
            )

            self.scheduler.start()
            self.logger.info("优化任务调度器启动成功")

        except Exception as e:
            self.logger.error(f"初始化调度器失败: {e}")
            raise

    def schedule_optimization_task(
        self,
        trader_type: TraderType,
        param_space: dict[str, Any],
        schedule_time: datetime | None = None,
        optimization_config: dict[str, Any] | None = None,
        priority: OptimizationTaskPriority = OptimizationTaskPriority.NORMAL,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """
        调度优化任务

        Args:
            trader_type: 交易员类型
            param_space: 参数空间定义
            schedule_time: 调度时间，如果为None则立即执行
            optimization_config: 优化配置
            priority: 任务优先级
            metadata: 任务元数据
        Returns:
            str: 任务ID

        Raises:
            ValueError: 当参数无效时
        """
        try:
            # 参数验证
            if not isinstance(param_space, dict) or not param_space:
                raise ValueError("参数空间必须为非空字典")

            if not isinstance(trader_type, TraderType):
                raise ValueError(f"交易员类型必须为TraderType枚举，当前类型: {type(trader_type)}")

            # 创建任务
            task = OptimizationTask(
                task_type=OptimizationTaskType.PARAMETER_OPTIMIZATION,
                trader_type=trader_type,
                param_space=param_space,
                optimization_config=optimization_config,
                priority=priority,
                schedule_time=schedule_time,
                metadata=metadata or {},
            )

            # 存储任务
            self.tasks[task.task_id] = task

            # 根据调度时间处理
            if schedule_time is None or schedule_time <= datetime.now():
                # 立即加入队列
                self.task_queue.append(task)
                self.logger.info(
                    f"优化任务已加入队列 {task.task_id}, 交易员类型: {trader_type.value}"
                )
            else:
                # 定时调度
                self.scheduler.add_job(
                    func=self._add_task_to_queue,
                    trigger="date",
                    run_date=schedule_time,
                    args=[task.task_id],
                    id=f"schedule_task_{task.task_id}",
                    name=f"调度优化任务 {task.task_id}",
                    replace_existing=True,
                )
                self.logger.info(f"优化任务已调度 {task.task_id}, 执行时间: {schedule_time}")

            return task.task_id

        except Exception as e:
            self.logger.error(f"调度优化任务失败: {e}")
            raise

    def run_batch_optimization(
        self, optimization_configs: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """
        批量运行优化

        Args:
            optimization_configs: 优化配置列表，每个配置包含trader_type、param_space等
        Returns:
            list: 优化结果列表

        Raises:
            ValueError: 当配置无效时
        """
        try:
            if not isinstance(optimization_configs, list) or not optimization_configs:
                raise ValueError("优化配置必须为非空列表")

            task_ids = []
            results = []

            # 创建批量任务
            for i, config in enumerate(optimization_configs):
                try:
                    trader_type = TraderType(config.get("trader_type", "stable"))
                    param_space = config.get("param_space", {})
                    opt_config = config.get("optimization_config")
                    priority = OptimizationTaskPriority(config.get("priority", "normal"))

                    task_id = self.schedule_optimization_task(
                        trader_type=trader_type,
                        param_space=param_space,
                        optimization_config=opt_config,
                        priority=priority,
                        metadata={"batch_index": i, "batch_size": len(optimization_configs)},
                    )

                    task_ids.append(task_id)

                except Exception as e:
                    self.logger.error(f"创建批量任务 {i} 失败: {e}")
                    results.append({"error": str(e), "config_index": i})

            # 等待所有任务完成
            self.logger.info(f"批量优化任务创建完成，共 {len(task_ids)} 个任务")

            # 收集结果
            for task_id in task_ids:
                try:
                    result = self.get_task_result(task_id, wait_for_completion=True)
                    results.append(result)
                except Exception as e:
                    self.logger.error(f"获取任务 {task_id} 结果失败: {e}")
                    results.append({"error": str(e), "task_id": task_id})

            return results

        except Exception as e:
            self.logger.error(f"批量优化失败: {e}")
            raise

    def get_optimization_history(
        self, trader_type: TraderType, limit: int = 100
    ) -> list[dict[str, Any]]:
        """
        获取优化历史

        Args:
            trader_type: 交易员类型
            limit: 返回记录数限制
        Returns:
            list: 优化历史记录列表
        """
        try:
            # 筛选指定交易员类型的任务
            filtered_tasks = [
                task for task in self.completed_tasks.values() if task.trader_type == trader_type
            ]

            # 按完成时间排序（最新的在前）
            filtered_tasks.sort(key=lambda x: x.completed_at or datetime.min, reverse=True)

            # 限制返回数量
            limited_tasks = filtered_tasks[:limit]

            # 转换为字典格式
            history = []
            for task in limited_tasks:
                task_dict = asdict(task)
                # 转换datetime为字符串
                for key, value in task_dict.items():
                    if isinstance(value, datetime):
                        task_dict[key] = value.isoformat() if value else None
                    elif isinstance(
                        value,
                        (
                            TraderType,
                            OptimizationTaskType,
                            OptimizationTaskStatus,
                            OptimizationTaskPriority,
                        ),
                    ):
                        task_dict[key] = value.value

                history.append(task_dict)

            self.logger.info(
                f"获取优化历史完成，交易员类型: {trader_type.value}, 记录数: {len(history)}"
            )

            return history

        except Exception as e:
            self.logger.error(f"获取优化历史失败: {e}")
            return []

    def get_task_status(self, task_id: str) -> dict[str, Any] | None:
        """
        获取任务状态
        Args:
            task_id: 任务ID

        Returns:
            dict: 任务状态信息，如果任务不存在则返回None
        """
        try:
            task = self.tasks.get(task_id)
            if task is None:
                return None

            task_dict = asdict(task)

            # 转换特殊类型
            for key, value in task_dict.items():
                if isinstance(value, datetime):
                    task_dict[key] = value.isoformat() if value else None
                elif isinstance(
                    value,
                    (
                        TraderType,
                        OptimizationTaskType,
                        OptimizationTaskStatus,
                        OptimizationTaskPriority,
                    ),
                ):
                    task_dict[key] = value.value

            return task_dict

        except Exception as e:
            self.logger.error(f"获取任务状态失败: {e}")
            return None

    def get_task_result(
        self, task_id: str, wait_for_completion: bool = False, timeout: int = 3600
    ) -> dict[str, Any] | None:
        """
        获取任务结果

        Args:
            task_id: 任务ID
            wait_for_completion: 是否等待任务完成
            timeout: 等待超时时间（秒）
        Returns:
            dict: 任务结果，如果任务不存在或未完成则返回None
        """
        try:
            task = self.tasks.get(task_id)
            if task is None:
                return None

            if wait_for_completion and task.status not in [
                OptimizationTaskStatus.COMPLETED,
                OptimizationTaskStatus.FAILED,
                OptimizationTaskStatus.CANCELLED,
            ]:
                # 等待任务完成
                import time

                start_time = time.time()

                while (time.time() - start_time) < timeout:
                    task = self.tasks.get(task_id)
                    if task and task.status in [
                        OptimizationTaskStatus.COMPLETED,
                        OptimizationTaskStatus.FAILED,
                        OptimizationTaskStatus.CANCELLED,
                    ]:
                        break
                    time.sleep(1)
                else:
                    self.logger.warning(f"等待任务 {task_id} 完成超时")

            return task.result if task else None

        except Exception as e:
            self.logger.error(f"获取任务结果失败: {e}")
            return None

    def cancel_task(self, task_id: str) -> bool:
        """
        取消任务

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否成功取消
        """
        try:
            task = self.tasks.get(task_id)
            if task is None:
                return False

            if task.status == OptimizationTaskStatus.PENDING:
                # 从队列中移除
                try:
                    self.task_queue.remove(task)
                except ValueError:
                    pass  # 任务可能已经被处理
                task.status = OptimizationTaskStatus.CANCELLED
                task.completed_at = datetime.now()

                self.logger.info(f"任务 {task_id} 已取消")
                return True

            elif task.status == OptimizationTaskStatus.RUNNING:
                # 标记为取消，由执行线程检查
                task.status = OptimizationTaskStatus.CANCELLED
                self.logger.info(f"运行中的任务 {task_id} 已标记为取消")
                return True

            else:
                self.logger.warning(f"任务 {task_id} 状态为 {task.status.value}，无法取消")
                return False

        except Exception as e:
            self.logger.error(f"取消任务失败: {e}")
            return False

    def _add_task_to_queue(self, task_id: str) -> None:
        """将任务添加到队列"""
        try:
            task = self.tasks.get(task_id)
            if task and task.status == OptimizationTaskStatus.PENDING:
                self.task_queue.append(task)
                self.logger.info(f"定时任务 {task_id} 已加入队列")
        except Exception as e:
            self.logger.error(f"添加任务到队列失败: {e}")

    def _process_task_queue(self) -> None:
        """处理任务队列"""
        try:
            # 检查是否有可用的工作线程
            if len(self.running_tasks) >= self.executor._max_workers:
                return

            # 按优先级排序队列
            sorted_queue = sorted(self.task_queue, key=lambda x: (x.priority.value, x.created_at))

            # 处理队列中的任务
            while sorted_queue and len(self.running_tasks) < self.executor._max_workers:
                task = sorted_queue.pop(0)
                self.task_queue.remove(task)

                if task.status == OptimizationTaskStatus.PENDING:
                    # 提交任务到线程池
                    # 修复：移除未使用的future变量
                    # future = self.executor.submit(self._execute_optimization_task, task)
                    self.executor.submit(self._execute_optimization_task, task)
                    # 记录任务提交状态
                    self.logger.debug(f"任务 {task.task_id} 已提交到线程池")
                    task.status = OptimizationTaskStatus.RUNNING
                    task.started_at = datetime.now()
                    self.running_tasks[task.task_id] = task

                    self.logger.info(f"任务 {task.task_id} 开始执行")

        except Exception as e:
            self.logger.error(f"处理任务队列失败: {e}")

    def _execute_optimization_task(self, task: OptimizationTask) -> None:
        """执行优化任务"""
        try:
            self.logger.info(f"开始执行优化任务 {task.task_id}")

            # 检查任务是否被取消
            if task.status == OptimizationTaskStatus.CANCELLED:
                self.logger.info(f"任务 {task.task_id} 已被取消")
                return

            # 创建优化配置
            if task.optimization_config:
                opt_config = OptimizationConfig(**task.optimization_config)
            else:
                opt_config = OptimizationConfig()

            # 执行参数优化
            context = {
                "ai_framework": self.ai_framework,
                "trace_id": task.trace_id,
                "optimization_type": "parameter_optimization",
                "task_id": task.task_id,
            }

            result = self.ai_framework.run_parameter_optimization(
                param_space=task.param_space, optimization_config=opt_config, context=context
            )

            # 更新任务状态
            task.result = result
            task.status = OptimizationTaskStatus.COMPLETED
            task.completed_at = datetime.now()

            # 移动到已完成任务
            self.completed_tasks[task.task_id] = task

            self.logger.info(f"优化任务 {task.task_id} 执行完成")

        except Exception as e:
            # 任务执行失败
            task.status = OptimizationTaskStatus.FAILED
            task.error_message = str(e)
            task.completed_at = datetime.now()

            self.logger.error(f"优化任务 {task.task_id} 执行失败: {e}")

        finally:
            # 从运行任务中移除
            self.running_tasks.pop(task.task_id, None)

    def _cleanup_completed_tasks(self) -> None:
        """清理已完成的任务"""
        try:
            max_history = self.scheduler_config.get("max_history_size", 1000)

            if len(self.completed_tasks) > max_history:
                # 按完成时间排序，保留最新的任务
                sorted_tasks = sorted(
                    self.completed_tasks.values(),
                    key=lambda x: x.completed_at or datetime.min,
                    reverse=True,
                )

                # 保留最新的任务
                tasks_to_keep = sorted_tasks[:max_history]
                tasks_to_remove = sorted_tasks[max_history:]
                # 记录保留的任务数
                self.logger.debug(f"将保留 {len(tasks_to_keep)} 个历史任务")

                # 清理旧任务
                for task in tasks_to_remove:
                    self.completed_tasks.pop(task.task_id, None)
                    self.tasks.pop(task.task_id, None)

                self.logger.info(f"清理了 {len(tasks_to_remove)} 个历史任务")

        except Exception as e:
            self.logger.error(f"清理已完成任务失败: {e}")

    def shutdown(self) -> None:
        """关闭调度器"""
        try:
            self.logger.info("正在关闭优化任务调度器..")

            # 关闭调度器
            if self.scheduler.running:
                self.scheduler.shutdown(wait=True)

            # 关闭线程池
            self.executor.shutdown(wait=True)

            self.logger.info("优化任务调度器已关闭")

        except Exception as e:
            self.logger.error(f"关闭调度器失败: {e}")

    def __del__(self):
        """析构函数"""
        try:
            self.shutdown()
        except Exception:
            pass  # 忽略析构时的异常

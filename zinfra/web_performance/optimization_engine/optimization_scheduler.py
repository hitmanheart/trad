"""优化调度器
管理优化任务的执行和调度
"""

import threading
import time
import weakref
from collections import defaultdict, deque
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum

from share.types import TaskStatus
from zinfra.logging import get_logger
from zinfra.web_performance.contracts.optimization_types import JsonDict

from .optimization_strategy_manager import OptimizationLevel, OptimizationResult, OptimizationType
from .performance_analyzer import AnalysisResult, IssueSeverity, PerformanceAnalyzer, PerformanceIssue

_OPTIMIZATION_SCHEDULER_INSTANCES: weakref.WeakSet["OptimizationScheduler"] = weakref.WeakSet()


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _analysis_result_or_none(value: object) -> AnalysisResult | None:
    return value if isinstance(value, AnalysisResult) else None


class TaskPriority(Enum):
    """任务优先级"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4
    URGENT = 5


class ScheduleMode(Enum):
    """调度模式"""

    IMMEDIATE = "immediate"  # 立即执行
    SCHEDULED = "scheduled"  # 定时执行
    TRIGGERED = "triggered"  # 触发执行
    ADAPTIVE = "adaptive"  # 自适应执行


@dataclass
class OptimizationTask:
    """优化任务"""

    task_id: str
    optimization_type: OptimizationType
    optimization_level: OptimizationLevel
    priority: TaskPriority
    schedule_mode: ScheduleMode
    target_config: JsonDict

    # 调度相关
    scheduled_time: float | None = None
    interval: float | None = None  # 重复执行间隔（秒）
    max_retries: int = 3
    timeout: float = 300.0  # 5分钟超时

    # 依赖关系
    dependencies: list[str] = field(default_factory=list)
    dependents: list[str] = field(default_factory=list)

    # 执行状态
    status: TaskStatus = TaskStatus.PENDING
    created_time: float = field(default_factory=time.time)
    start_time: float | None = None
    end_time: float | None = None
    retry_count: int = 0

    # 结果
    result: OptimizationResult | None = None
    error: str | None = None

    # 元数据
    metadata: JsonDict = field(default_factory=dict)


@dataclass
class SchedulerStats:
    """调度器统计信息"""

    total_tasks: int = 0
    pending_tasks: int = 0
    running_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    cancelled_tasks: int = 0

    total_execution_time: float = 0.0
    average_execution_time: float = 0.0
    success_rate: float = 0.0

    tasks_by_type: dict[str, int] = field(default_factory=dict)
    tasks_by_priority: dict[int, int] = field(default_factory=dict)


class OptimizationScheduler:
    """优化调度器"""

    def __init__(self, max_workers: int = 4, max_queue_size: int = 100) -> None:
        self.logger = get_logger(self.__class__.__name__)
        self._lock = threading.RLock()

        # 线程池
        self.max_workers = max_workers
        self._executor = ThreadPoolExecutor(max_workers=max_workers)

        # 任务队列
        self.max_queue_size = max_queue_size
        self._task_queue: deque = deque(maxlen=max_queue_size)
        self._running_tasks: dict[str, OptimizationTask] = {}
        self._completed_tasks: deque = deque(maxlen=1000)  # 保留最近1000个完成的任务

        # 任务索引
        self._tasks_by_id: dict[str, OptimizationTask] = {}
        self._tasks_by_type: dict[OptimizationType, list[str]] = defaultdict(list)
        self._tasks_by_priority: dict[TaskPriority, list[str]] = defaultdict(list)

        # 调度器状态
        self._is_running = False
        self._scheduler_thread: threading.Thread | None = None

        # 性能分析器
        self._performance_analyzer: PerformanceAnalyzer | None = None

        # 配置
        self._config = {
            "adaptive_scheduling": True,
            "auto_retry": True,
            "priority_boost": True,
            "load_balancing": True,
            "performance_monitoring": True,
        }

        # 统计信息
        self._stats = SchedulerStats()
        self._execution_history: deque = deque(maxlen=1000)

        # 回调函数
        self._task_callbacks: dict[str, list[Callable]] = defaultdict(list)

        self.logger.info("优化调度器初始化完成，最大工作线程数: %s", max_workers)
        _OPTIMIZATION_SCHEDULER_INSTANCES.add(self)

    def start(self) -> None:
        """启动调度器"""
        with self._lock:
            if self._is_running:
                self.logger.warning("调度器已在运行")
                return

            self._is_running = True
            self._scheduler_thread = threading.Thread(
                target=self._scheduler_loop,
                name="OptimizationScheduler",
                daemon=True,
            )
            self._scheduler_thread.start()

            self.logger.info("优化调度器已启动")

    def stop(self, wait_for_completion: bool = True) -> None:
        """停止调度器"""
        with self._lock:
            if not self._is_running:
                self.logger.warning("调度器未在运行")
                return

            self._is_running = False

            if wait_for_completion:
                # 等待正在运行的任务完成
                self._wait_for_running_tasks()
            else:
                # 取消所有任务
                self._cancel_all_tasks()

            # 关闭线程池
            self._executor.shutdown(wait=wait_for_completion)

            if self._scheduler_thread and self._scheduler_thread.is_alive():
                self._scheduler_thread.join(timeout=5.0)

            self.logger.info("优化调度器已停止")

    def submit_task(self, task: OptimizationTask) -> str:
        """提交优化任务"""
        with self._lock:
            if len(self._task_queue) >= self.max_queue_size:
                raise RuntimeError(f"任务队列已满 (最大容量: {self.max_queue_size})")

            # 生成任务ID
            if not task.task_id:
                task.task_id = f"opt_{int(time.time() * 1000)}_{len(self._tasks_by_id)}"

            # 检查任务ID是否重复
            if task.task_id in self._tasks_by_id:
                raise ValueError(f"任务ID重复: {task.task_id}")

            # 验证依赖关系
            self._validate_dependencies(task)

            # 添加到队列和索引
            self._task_queue.append(task)
            self._tasks_by_id[task.task_id] = task
            self._tasks_by_type[task.optimization_type].append(task.task_id)
            self._tasks_by_priority[task.priority].append(task.task_id)

            # 更新统计
            self._stats.total_tasks += 1
            self._stats.pending_tasks += 1
            self._stats.tasks_by_type[task.optimization_type.value] = (
                self._stats.tasks_by_type.get(task.optimization_type.value, 0) + 1
            )
            self._stats.tasks_by_priority[task.priority.value] = (
                self._stats.tasks_by_priority.get(task.priority.value, 0) + 1
            )

            self.logger.info("任务已提交: %s (%s)", task.task_id, task.optimization_type.value)
            return task.task_id

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        with self._lock:
            task = self._tasks_by_id.get(task_id)
            if not task:
                return False

            if task.status == TaskStatus.RUNNING:
                # 尝试取消正在运行的任务
                if task_id in self._running_tasks:
                    task.status = TaskStatus.CANCELLED
                    # 注意：实际的线程可能仍在运行，需要在执行函数中检查状态
                    self.logger.info("任务已标记为取消: %s", task_id)
                    return True
            elif task.status == TaskStatus.PENDING:
                # 从队列中移除
                try:
                    self._task_queue.remove(task)
                    task.status = TaskStatus.CANCELLED
                    task.end_time = time.time()

                    # 更新统计
                    self._stats.pending_tasks -= 1
                    self._stats.cancelled_tasks += 1

                    self.logger.info("任务已取消: %s", task_id)
                    return True
                except ValueError:
                    pass

            return False

    def get_task_status(self, task_id: str) -> TaskStatus | None:
        """获取任务状态"""
        task = self._tasks_by_id.get(task_id)
        return task.status if task else None

    def get_task_result(self, task_id: str) -> OptimizationResult | None:
        """获取任务结果"""
        task = self._tasks_by_id.get(task_id)
        return task.result if task else None

    def get_pending_tasks(self) -> list[OptimizationTask]:
        """获取待执行任务"""
        with self._lock:
            return [task for task in self._task_queue if task.status == TaskStatus.PENDING]

    def get_running_tasks(self) -> list[OptimizationTask]:
        """获取正在运行的任务"""
        with self._lock:
            return list(self._running_tasks.values())

    def get_scheduler_stats(self) -> SchedulerStats:
        """获取调度器统计信息"""
        with self._lock:
            # 更新实时统计
            self._update_stats()
            return self._stats

    def set_performance_analyzer(self, analyzer: PerformanceAnalyzer) -> None:
        """设置性能分析器"""
        self._performance_analyzer = analyzer
        self.logger.info("性能分析器已设置")

    def add_task_callback(self, task_id: str, callback: Callable[[OptimizationTask], None]) -> None:
        """添加任务回调"""
        self._task_callbacks[task_id].append(callback)

    def schedule_adaptive_optimization(self) -> list[str]:
        """调度自适应优化"""
        if not self._performance_analyzer:
            self.logger.warning("未设置性能分析器，无法进行自适应优化")
            return []

        # 获取性能分析结果
        analysis_summary = self._performance_analyzer.get_analysis_summary()

        if analysis_summary.get("status") != "analyzed":
            return []

        task_ids = []

        # 根据分析结果创建优化任务
        analyses = _mapping_or_empty(analysis_summary.get("analyses"))

        # 处理当前性能问题
        current_analysis = _analysis_result_or_none(analyses.get("current"))
        if current_analysis and current_analysis.issues:
            for issue in current_analysis.issues:
                if issue.severity in [IssueSeverity.CRITICAL, IssueSeverity.HIGH]:
                    task_id = self._create_issue_optimization_task(issue)
                    if task_id:
                        task_ids.append(task_id)

        # 处理瓶颈问题
        bottleneck_analysis = _analysis_result_or_none(analyses.get("bottlenecks"))
        if bottleneck_analysis and bottleneck_analysis.issues:
            for issue in bottleneck_analysis.issues:
                task_id = self._create_bottleneck_optimization_task(issue)
                if task_id:
                    task_ids.append(task_id)

        self.logger.info("自适应优化调度完成，创建了 %s 个任务", len(task_ids))
        return task_ids

    def _scheduler_loop(self) -> None:
        """调度器主循环"""
        self.logger.info("调度器主循环已启动")

        while self._is_running:
            try:
                # 处理待执行任务
                self._process_pending_tasks()

                # 检查超时任务
                self._check_timeout_tasks()

                # 自适应调度
                if self._config["adaptive_scheduling"]:
                    self._adaptive_scheduling()

                # 清理完成的任务
                self._cleanup_completed_tasks()

                # 短暂休眠
                time.sleep(1.0)

            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                self.logger.error("调度器循环出错: %s", e, exc_info=True)
                time.sleep(5.0)  # 出错时休眠更长时间
        self.logger.info("调度器主循环已退出")

    def _process_pending_tasks(self) -> None:
        """处理待执行任务"""
        with self._lock:
            if not self._task_queue:
                return

            # 获取可执行的任务
            executable_tasks = self._get_executable_tasks()

            # 按优先级排序
            executable_tasks.sort(key=lambda t: (t.priority.value, t.created_time), reverse=True)

            # 提交执行
            for task in executable_tasks:
                if len(self._running_tasks) >= self.max_workers:
                    break

                if self._can_execute_task(task):
                    self._execute_task(task)

    def _get_executable_tasks(self) -> list[OptimizationTask]:
        """获取可执行的任务"""
        executable_tasks = []

        for task in list(self._task_queue):
            if task.status != TaskStatus.PENDING:
                continue

            # 检查调度时间
            if task.scheduled_time and time.time() < task.scheduled_time:
                continue

            # 检查依赖关系
            if not self._are_dependencies_satisfied(task):
                continue

            executable_tasks.append(task)

        return executable_tasks

    def _can_execute_task(self, task: OptimizationTask) -> bool:
        """检查是否可以执行任务"""
        # 检查同类型任务限制
        same_type_running = sum(
            1 for t in self._running_tasks.values() if t.optimization_type == task.optimization_type
        )

        # 限制同类型任务的并发数
        max_same_type = {
            OptimizationType.CONTAINER: 1,  # 容器优化只能串行
            OptimizationType.DATABASE_IO: 2,  # 数据库优化限制并发
        }.get(task.optimization_type, self.max_workers)

        return same_type_running < max_same_type

    def _execute_task(self, task: OptimizationTask) -> None:
        """执行任务"""
        try:
            # 从队列中移除
            self._task_queue.remove(task)

            # 更新状态
            task.status = TaskStatus.RUNNING
            task.start_time = time.time()
            self._running_tasks[task.task_id] = task

            # 更新统计
            self._stats.pending_tasks -= 1
            self._stats.running_tasks += 1

            # 提交到线程池
            future = self._executor.submit(self._run_optimization_task, task)

            # 添加完成回调
            future.add_done_callback(lambda f: self._on_task_completed(task, f))

            self.logger.info("任务开始执行: %s", task.task_id)

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("执行任务失败: %s, 错误: %s", task.task_id, e)
            self._on_task_failed(task, str(e))

    def _run_optimization_task(self, task: OptimizationTask) -> OptimizationResult:
        """运行优化任务"""
        try:
            # 检查任务是否被取消
            if task.status == TaskStatus.CANCELLED:
                raise RuntimeError("任务已被取消")

            # Hard constraint: do not fabricate "success" or "performance improvement" signals.
            # Until a real optimizer is wired in, return an explicit failure result.
            start_time = task.start_time if task.start_time is not None else time.time()
            execution_time = time.time() - start_time
            return OptimizationResult(
                optimization_name=task.task_id,
                optimization_type=task.optimization_type,
                success=False,
                old_config={},
                new_config=task.target_config,
                performance_improvement=0.0,
                execution_time=execution_time,
                timestamp=time.time(),
                error_message="not_implemented: optimization task execution is not wired to a real optimizer",
                metrics={"task_id": task.task_id, "config": task.target_config},
            )

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("优化任务执行出错: %s, 错误: %s", task.task_id, e)
            raise

    def _on_task_completed(self, task: OptimizationTask, future: Future) -> None:
        """任务完成回调"""
        with self._lock:
            try:
                # 获取结果
                result = future.result()
                task.result = result
                task.status = TaskStatus.COMPLETED
                task.end_time = time.time()

                # 更新统计
                self._stats.running_tasks -= 1
                self._stats.completed_tasks += 1

                if task.end_time is None or task.start_time is None:
                    execution_time = 0.0
                else:
                    execution_time = task.end_time - task.start_time
                self._stats.total_execution_time += execution_time
                self._execution_history.append(execution_time)

                self.logger.info("任务执行成功: %s, 耗时: %.2fs", task.task_id, execution_time)

            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self._on_task_failed(task, str(e))

            finally:
                # 从运行任务中移除
                self._running_tasks.pop(task.task_id, None)

                # 添加到完成任务
                self._completed_tasks.append(task)

                # 执行回调
                self._execute_task_callbacks(task)

                # 触发依赖任务
                self._trigger_dependent_tasks(task)

    def _on_task_failed(self, task: OptimizationTask, error: str) -> None:
        """任务失败处理"""
        task.error = error
        task.status = TaskStatus.FAILED
        task.end_time = time.time()

        # 更新统计
        self._stats.running_tasks -= 1
        self._stats.failed_tasks += 1

        # 检查是否需要重试
        if (
            self._config["auto_retry"]
            and task.retry_count < task.max_retries
            and "取消" not in error
        ):
            task.retry_count += 1
            task.status = TaskStatus.PENDING
            task.start_time = None
            task.end_time = None

            # 重新加入队列
            self._task_queue.append(task)
            self._stats.pending_tasks += 1
            self._stats.failed_tasks -= 1

            self.logger.info("任务将重试: %s (第%s次)", task.task_id, task.retry_count)
        else:
            self.logger.error("任务执行失败: %s, 错误: %s", task.task_id, error)

    def _check_timeout_tasks(self) -> None:
        """检查超时任务"""
        current_time = time.time()
        timeout_tasks = []

        with self._lock:
            for task in self._running_tasks.values():
                if task.start_time and current_time - task.start_time > task.timeout:
                    timeout_tasks.append(task)

        for task in timeout_tasks:
            self.logger.warning("任务超时: %s", task.task_id)
            self._on_task_failed(task, f"任务超时 ({task.timeout}s)")

    def _adaptive_scheduling(self) -> None:
        """自适应调度"""
        if not self._performance_analyzer:
            return

        # 定期触发自适应优化
        current_time = time.time()
        last_adaptive = getattr(self, "_last_adaptive_time", 0)

        if current_time - last_adaptive > 300:  # 5分钟间隔
            self.schedule_adaptive_optimization()
            self._last_adaptive_time = current_time

    def _cleanup_completed_tasks(self) -> None:
        """清理完成的任务"""
        # 清理旧的任务索引
        current_time = time.time()
        cleanup_threshold = 3600  # 1小时

        with self._lock:
            expired_task_ids = []

            for task_id, task in self._tasks_by_id.items():
                if (
                    task.status in [TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED]
                    and task.end_time
                    and current_time - task.end_time > cleanup_threshold
                ):
                    expired_task_ids.append(task_id)

            for task_id in expired_task_ids:
                try:
                    task = self._tasks_by_id.pop(task_id)
                except KeyError:
                    continue

                # 从类型和优先级索引中移除
                self._tasks_by_type[task.optimization_type].remove(task_id)
                self._tasks_by_priority[task.priority].remove(task_id)

            if expired_task_ids:
                self.logger.info("清理了 %s 个过期任务", len(expired_task_ids))

    def _validate_dependencies(self, task: OptimizationTask) -> None:
        """验证任务依赖关系"""
        for dep_id in task.dependencies:
            if dep_id not in self._tasks_by_id:
                raise ValueError(f"依赖任务不存在: {dep_id}")

            # 检查循环依赖
            if self._has_circular_dependency(task.task_id, dep_id):
                raise ValueError(f"检测到循环依赖: {task.task_id} -> {dep_id}")

    def _has_circular_dependency(self, task_id: str, dep_id: str) -> bool:
        """检查循环依赖"""
        visited = set()

        def dfs(current_id: str) -> bool:
            if current_id == task_id:
                return True
            if current_id in visited:
                return False

            visited.add(current_id)
            current_task = self._tasks_by_id.get(current_id)
            if current_task:
                for dep in current_task.dependencies:
                    if dfs(dep):
                        return True
            return False

        return dfs(dep_id)

    def _are_dependencies_satisfied(self, task: OptimizationTask) -> bool:
        """检查依赖是否满足"""
        for dep_id in task.dependencies:
            dep_task = self._tasks_by_id.get(dep_id)
            if not dep_task or dep_task.status != TaskStatus.COMPLETED:
                return False
        return True

    def _trigger_dependent_tasks(self, completed_task: OptimizationTask) -> None:
        """触发依赖任务"""
        for dep_id in completed_task.dependents:
            dep_task = self._tasks_by_id.get(dep_id)
            if (
                dep_task
                and dep_task.status == TaskStatus.PENDING
                and self._are_dependencies_satisfied(dep_task)
            ):
                self.logger.info("依赖任务可执行: %s", dep_id)

    def _execute_task_callbacks(self, task: OptimizationTask) -> None:
        """执行任务回调"""
        callbacks = self._task_callbacks.get(task.task_id, [])
        for callback in callbacks:
            try:
                callback(task)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error("任务回调执行失败: %s", e)

    def _create_issue_optimization_task(self, issue: PerformanceIssue) -> str | None:
        """根据性能问题创建优化任务"""
        if not issue.optimization_types:
            return None

        # 选择主要优化类型
        optimization_type = issue.optimization_types[0]

        # 确定优化级别
        optimization_level = {
            IssueSeverity.CRITICAL: OptimizationLevel.AGGRESSIVE,
            IssueSeverity.HIGH: OptimizationLevel.BALANCED,
            IssueSeverity.MEDIUM: OptimizationLevel.MINIMAL,
            IssueSeverity.LOW: OptimizationLevel.MINIMAL,
        }.get(issue.severity, OptimizationLevel.MINIMAL)

        # 确定任务优先级
        task_priority = {
            IssueSeverity.CRITICAL: TaskPriority.CRITICAL,
            IssueSeverity.HIGH: TaskPriority.HIGH,
            IssueSeverity.MEDIUM: TaskPriority.MEDIUM,
            IssueSeverity.LOW: TaskPriority.LOW,
        }.get(issue.severity, TaskPriority.LOW)

        task = OptimizationTask(
            task_id=f"issue_{issue.issue_type.value}_{int(time.time() * 1000)}",
            optimization_type=optimization_type,
            optimization_level=optimization_level,
            priority=task_priority,
            schedule_mode=ScheduleMode.IMMEDIATE,
            target_config={
                "issue_type": issue.issue_type.value,
                "current_value": issue.current_value,
                "threshold_value": issue.threshold_value,
            },
            metadata={"source": "performance_issue", "issue": issue},
        )

        return self.submit_task(task)

    def _create_bottleneck_optimization_task(self, issue: PerformanceIssue) -> str | None:
        """根据瓶颈问题创建优化任务"""
        return self._create_issue_optimization_task(issue)  # 暂时使用相同逻辑

    def _update_stats(self) -> None:
        """更新统计信息"""
        # 计算平均执行时间
        if self._execution_history:
            self._stats.average_execution_time = sum(self._execution_history) / len(
                self._execution_history
            )

        # 计算成功率
        total_finished = self._stats.completed_tasks + self._stats.failed_tasks
        if total_finished > 0:
            self._stats.success_rate = self._stats.completed_tasks / total_finished

    def _wait_for_running_tasks(self, timeout: float = 30.0) -> None:
        """等待正在运行的任务完成"""
        start_time = time.time()

        while self._running_tasks and time.time() - start_time < timeout:
            time.sleep(0.5)

        if self._running_tasks:
            self.logger.warning("仍有 %s 个任务在运行", len(self._running_tasks))

    def _cancel_all_tasks(self) -> None:
        """取消所有任务"""
        with self._lock:
            # 取消待执行任务
            for task in list(self._task_queue):
                task.status = TaskStatus.CANCELLED
                task.end_time = time.time()

            # 标记正在运行的任务为取消
            for task in self._running_tasks.values():
                task.status = TaskStatus.CANCELLED

            self._task_queue.clear()


_OPTIMIZATION_SCHEDULER_KEY = "zinfra.web_performance.OptimizationScheduler"


def get_optimization_scheduler() -> OptimizationScheduler:
    """获取优化调度器的单例实例"""
    from zinfra.web_performance.di_lifecycle import get_or_register_container_singleton

    return get_or_register_container_singleton(
        _OPTIMIZATION_SCHEDULER_KEY,
        OptimizationScheduler,
    )


def shutdown_all_optimization_schedulers_for_tests() -> None:
    """Stop OptimizationScheduler instances left behind by tests."""
    for scheduler in list(_OPTIMIZATION_SCHEDULER_INSTANCES):
        try:
            if scheduler._is_running:
                scheduler.stop(wait_for_completion=False)
            else:
                scheduler._executor.shutdown(wait=False, cancel_futures=True)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError):
            continue

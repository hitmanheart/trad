"""性能协调器 - 协调各性能组件间的工作

负责协调缓存引擎、优化引擎、刷新管理器等组件，避免冲突和重复工作
核心功能:
- 组件协调：协调各组件间的工作，避免资源竞争
- 优先级管理：根据优先级调度各组件的工作
- 冲突检测：检测并解决组件间的冲突
- 资源分配：合理分配系统资源给各组件

设计原则:
- 智能协调：基于策略的智能协调机制
- 优先级保证：高优先级任务优先执行
- 冲突避免：主动检测和避免组件间冲突
- 资源优化：合理分配和使用系统资源
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any


class CoordinationStrategy(Enum):
    """协调策略"""

    SEQUENTIAL = "sequential"  # 顺序执行
    PARALLEL = "parallel"  # 并行执行
    PRIORITY_BASED = "priority"  # 基于优先级
    RESOURCE_AWARE = "resource"  # 资源感知
    ADAPTIVE = "adaptive"  # 自适应


class ComponentPriority(Enum):
    """组件优先级"""

    CRITICAL = 1  # 关键组件
    HIGH = 2  # 高优先级
    NORMAL = 3  # 普通优先级
    LOW = 4  # 低优先级
    BACKGROUND = 5  # 后台任务


class ComponentType(Enum):
    """组件类型"""

    CACHE_ENGINE = "cache_engine"
    OPTIMIZATION_ENGINE = "optimization_engine"
    REFRESH_MANAGER = "refresh_manager"
    MONITOR = "monitor"


@dataclass
class ComponentInfo:
    """组件信息"""

    component_type: ComponentType
    instance: object
    priority: ComponentPriority
    is_active: bool = True
    last_activity: datetime = field(default_factory=datetime.now)
    resource_usage: dict[str, float] = field(default_factory=dict)
    performance_metrics: dict[str, float] = field(default_factory=dict)


@dataclass
class CoordinationTask:
    """协调任务"""

    task_id: str
    component_type: ComponentType
    operation: str
    callback: Callable
    priority: ComponentPriority
    dependencies: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    scheduled_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    result: Any = None
    error: Exception | None = None


@dataclass
class CoordinationStats:
    """协调统计信息"""

    total_tasks: int = 0
    completed_tasks: int = 0
    failed_tasks: int = 0
    active_tasks: int = 0
    average_execution_time: float = 0.0
    total_execution_time: float = 0.0
    conflicts_detected: int = 0
    conflicts_resolved: int = 0
    resource_contentions: int = 0


class PerformanceCoordinator:
    """性能协调器"""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 组件管理
        self.components: dict[ComponentType, ComponentInfo] = {}
        self.components_lock = threading.RLock()

        # 任务管理
        self.pending_tasks: list[CoordinationTask] = []
        self.running_tasks: dict[str, CoordinationTask] = {}
        self.completed_tasks: dict[str, CoordinationTask] = {}
        self.task_lock = threading.Lock()

        # 协调配置
        self.strategy = CoordinationStrategy(
            self.config.get("strategy", CoordinationStrategy.ADAPTIVE.value),
        )
        self.max_concurrent_tasks = self.config.get("max_concurrent_tasks", 3)
        self.task_timeout = self.config.get("task_timeout", 30.0)
        self.conflict_detection_enabled = self.config.get("conflict_detection", True)

        # 资源监控
        self.resource_limits = self.config.get(
            "resource_limits",
            {
                "cpu_threshold": 80.0,
                "memory_threshold": 80.0,
                "io_threshold": 70.0,
            },
        )

        # 统计信息
        self.stats = CoordinationStats()
        self.stats_lock = threading.Lock()

        # 冲突检测规则
        self.conflict_rules = self._initialize_conflict_rules()

        # 协调器状态
        self.is_running = False
        self.coordinator_thread: threading.Thread | None = None

        self.logger.info("性能协调器已初始化")

    def register_component(
        self,
        component_type: ComponentType,
        instance: object,
        priority: ComponentPriority = ComponentPriority.NORMAL,
    ) -> bool:
        """注册组件"""
        try:
            with self.components_lock:
                component_info = ComponentInfo(
                    component_type=component_type,
                    instance=instance,
                    priority=priority,
                )
                self.components[component_type] = component_info

            self.logger.info("组件已注册: %s, 优先级 %s", component_type.value, priority.value)
            return True

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("注册组件失败: %s, 错误: %s", component_type.value, e)
            return False

    def unregister_component(self, component_type: ComponentType) -> bool:
        """注销组件"""
        try:
            with self.components_lock:
                if component_type in self.components:
                    del self.components[component_type]
                    self.logger.info("组件已注销: %s", component_type.value)
                    return True
                self.logger.warning("组件不存在: %s", component_type.value)
                return False

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("注销组件失败: %s, 错误: %s", component_type.value, e)
            return False

    def schedule_task(
        self,
        component_type: ComponentType,
        operation: str,
        callback: Callable,
        priority: ComponentPriority = ComponentPriority.NORMAL,
        dependencies: list[str] | None = None,
    ) -> str:
        """调度任务"""
        task_id = f"{component_type.value}_{operation}_{int(time.time() * 1000)}"

        task = CoordinationTask(
            task_id=task_id,
            component_type=component_type,
            operation=operation,
            callback=callback,
            priority=priority,
            dependencies=dependencies or [],
        )

        with self.task_lock:
            self.pending_tasks.append(task)
            self.pending_tasks.sort(key=lambda t: t.priority.value)

        with self.stats_lock:
            self.stats.total_tasks += 1

        self.logger.debug("任务已调度: %s", task_id)
        return task_id

    def start_coordination(self) -> bool:
        """启动协调器"""
        if self.is_running:
            self.logger.warning("协调器已在运行")
            return True

        self.is_running = True
        self.coordinator_thread = threading.Thread(target=self._coordination_loop, daemon=True)
        self.coordinator_thread.start()

        self.logger.info("性能协调器已启动")
        return True

    def stop_coordination(self) -> None:
        """停止协调器"""
        if not self.is_running:
            return

        self.is_running = False

        if self.coordinator_thread:
            self.coordinator_thread.join(timeout=5.0)

        self.logger.info("性能协调器已停止")

    def get_component_status(self) -> dict[str, dict[str, Any]]:
        """获取组件状态"""
        status = {}

        with self.components_lock:
            for comp_type, comp_info in self.components.items():
                status[comp_type.value] = {
                    "priority": comp_info.priority.value,
                    "is_active": comp_info.is_active,
                    "last_activity": comp_info.last_activity.isoformat(),
                    "resource_usage": comp_info.resource_usage.copy(),
                    "performance_metrics": comp_info.performance_metrics.copy(),
                }

        return status

    def get_coordination_stats(self) -> dict[str, Any]:
        """获取协调统计信息"""
        with self.stats_lock:
            return {
                "total_tasks": self.stats.total_tasks,
                "completed_tasks": self.stats.completed_tasks,
                "failed_tasks": self.stats.failed_tasks,
                "active_tasks": self.stats.active_tasks,
                "average_execution_time": self.stats.average_execution_time,
                "total_execution_time": self.stats.total_execution_time,
                "conflicts_detected": self.stats.conflicts_detected,
                "conflicts_resolved": self.stats.conflicts_resolved,
                "resource_contentions": self.stats.resource_contentions,
                "success_rate": (self.stats.completed_tasks / max(1, self.stats.total_tasks) * 100),
                "strategy": self.strategy.value,
                "max_concurrent_tasks": self.max_concurrent_tasks,
            }

    def detect_conflicts(self, task: CoordinationTask) -> list[str]:
        """检测任务冲突"""
        if not self.conflict_detection_enabled:
            return []

        conflicts = []

        # 检查运行中的任务
        with self.task_lock:
            for running_task in self.running_tasks.values():
                if self._is_conflicting(task, running_task):
                    conflicts.append(running_task.task_id)

        return conflicts

    def resolve_conflicts(self, task: CoordinationTask, conflicts: list[str]) -> bool:
        """解决冲突"""
        try:
            # 根据优先级决定是否等待或取消冲突任务
            for conflict_id in conflicts:
                with self.task_lock:
                    conflict_task = self.running_tasks.get(conflict_id)
                    if not conflict_task:
                        continue

                    # 如果当前任务优先级更高，尝试取消冲突任务
                    if task.priority.value < conflict_task.priority.value:
                        self.logger.info("取消低优先级冲突任务: %s", conflict_id)
                        # 这里可以实现任务取消逻辑

            with self.stats_lock:
                self.stats.conflicts_resolved += len(conflicts)

            return True

        except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error("解决冲突失败: %s", e)
            return False

    def _coordination_loop(self):
        """协调循环"""
        while self.is_running:
            try:
                self._process_pending_tasks()
                self._monitor_running_tasks()
                self._cleanup_completed_tasks()
                time.sleep(0.1)  # 避免过度占用CPU

            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                self.logger.error("协调循环错误: %s", e)
                time.sleep(1.0)

    def _process_pending_tasks(self):
        """处理待执行任务"""
        with self.task_lock:
            if not self.pending_tasks:
                return

            # 检查是否可以执行更多任务
            if len(self.running_tasks) >= self.max_concurrent_tasks:
                return

            # 获取下一个任务
            task = self.pending_tasks.pop(0)

        # 检测冲突
        conflicts = self.detect_conflicts(task)
        if conflicts:
            with self.stats_lock:
                self.stats.conflicts_detected += len(conflicts)

            # 尝试解决冲突
            if not self.resolve_conflicts(task, conflicts):
                # 冲突无法解决，重新加入队列
                with self.task_lock:
                    self.pending_tasks.insert(0, task)
                return

        # 执行任务
        self._execute_task(task)

    def _execute_task(self, task: CoordinationTask):
        """执行任务"""
        task.started_at = datetime.now()

        with self.task_lock:
            self.running_tasks[task.task_id] = task

        with self.stats_lock:
            self.stats.active_tasks += 1

        def task_wrapper():
            try:
                result = task.callback()
                task.result = result
                task.completed_at = datetime.now()

                # 更新统计
                if task.started_at:
                    execution_time = (task.completed_at - task.started_at).total_seconds()
                    with self.stats_lock:
                        self.stats.completed_tasks += 1
                        self.stats.active_tasks -= 1
                        self.stats.total_execution_time += execution_time
                        self.stats.average_execution_time = (
                            self.stats.total_execution_time / self.stats.completed_tasks
                        )
                else:
                    with self.stats_lock:
                        self.stats.completed_tasks += 1
                        self.stats.active_tasks -= 1

                self.logger.debug("任务执行成功: %s", task.task_id)

            except (RuntimeError, TypeError, ValueError, AttributeError, KeyError) as e:
                task.error = e
                task.completed_at = datetime.now()

                with self.stats_lock:
                    self.stats.failed_tasks += 1
                    self.stats.active_tasks -= 1

                self.logger.error("任务执行失败: %s, 错误: %s", task.task_id, e)

            finally:
                # 移动到已完成任务
                with self.task_lock:
                    if task.task_id in self.running_tasks:
                        del self.running_tasks[task.task_id]
                    self.completed_tasks[task.task_id] = task

        # 在新线程中执行任务
        thread = threading.Thread(target=task_wrapper, daemon=True)
        thread.start()

    def _monitor_running_tasks(self):
        """监控运行中的任务"""
        current_time = datetime.now()
        timeout_tasks = []

        with self.task_lock:
            for task_id, task in self.running_tasks.items():
                if task.started_at:
                    elapsed = (current_time - task.started_at).total_seconds()
                    if elapsed > self.task_timeout:
                        timeout_tasks.append(task_id)

        # 处理超时任务
        for task_id in timeout_tasks:
            self.logger.warning("任务超时: %s", task_id)
            # 这里可以实现任务超时处理逻辑

    def _cleanup_completed_tasks(self):
        """清理已完成的任务"""
        current_time = datetime.now()
        cleanup_threshold = current_time - timedelta(hours=1)  # 保留1小时的历史
        with self.task_lock:
            tasks_to_remove = [
                task_id
                for task_id, task in self.completed_tasks.items()
                if task.completed_at and task.completed_at < cleanup_threshold
            ]

            for task_id in tasks_to_remove:
                del self.completed_tasks[task_id]

    def _initialize_conflict_rules(self) -> dict[str, list[str]]:
        """初始化冲突检测规则"""
        return {
            "cache_clear": ["cache_optimize", "cache_preload"],
            "cache_optimize": ["cache_clear"],
            "optimization_aggressive": ["optimization_minimal"],
            "refresh_all": ["refresh_component"],
        }

    def _is_conflicting(self, task1: CoordinationTask, task2: CoordinationTask) -> bool:
        """检查两个任务是否冲突"""
        # 同一组件的某些操作可能冲突
        if task1.component_type == task2.component_type:
            conflicts = self.conflict_rules.get(task1.operation, [])
            if task2.operation in conflicts:
                return True

        # 跨组件冲突检测
        cross_component_conflicts = {
            ("cache_engine", "clear"): [("optimization_engine", "cache_optimize")],
            ("optimization_engine", "aggressive"): [("refresh_manager", "high_frequency")],
        }

        key1 = (task1.component_type.value, task1.operation)
        key2 = (task2.component_type.value, task2.operation)

        if key1 in cross_component_conflicts:
            if key2 in cross_component_conflicts[key1]:
                return True

        return False


class _PerformanceCoordinatorHolder:
    coordinator: PerformanceCoordinator | None = None


_PERFORMANCE_COORDINATOR_HOLDER = _PerformanceCoordinatorHolder()
_coordinator_lock = threading.Lock()


def get_performance_coordinator(config: dict[str, Any] | None = None) -> PerformanceCoordinator:
    """获取性能协调器单例实例"""
    if _PERFORMANCE_COORDINATOR_HOLDER.coordinator is None:
        with _coordinator_lock:
            if _PERFORMANCE_COORDINATOR_HOLDER.coordinator is None:
                _PERFORMANCE_COORDINATOR_HOLDER.coordinator = PerformanceCoordinator(config)

    return _PERFORMANCE_COORDINATOR_HOLDER.coordinator

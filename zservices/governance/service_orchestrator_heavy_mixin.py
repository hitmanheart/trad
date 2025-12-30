"""
文件路径：zservices/governance/service_orchestrator_heavy_mixin.py
文件名：service_orchestrator_heavy_mixin.py
主要职责：ServiceOrchestrator 的任务队列/调度相关重方法同层拆分（超大文件治理，>800）。

说明：
- 仅做同层拆分与职责聚合，不改业务语义；
- 对外 import surface 保持由 service_orchestrator.py 统一提供。
"""

from __future__ import annotations

import logging
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from threading import Event, Lock, Thread
from typing import TYPE_CHECKING, Any, TypeAlias, TypedDict

from config.unified_config import UnifiedConfigManager
from zinfra.base.audit import audit_logger, generate_trace_id
from zservices.governance.health_monitor import HealthMonitorConfig, ServiceHealthMonitor
from zservices.governance.interfaces import IServiceOrchestrator, ServiceState as IServiceState
from zservices.governance.service_base import ServiceHealthStatus
from zservices.governance.service_factory import ServiceGovernanceFactory

# 使用接口中定义的 ServiceState
ServiceState: TypeAlias = IServiceState


class OrchestrationMetrics(TypedDict):
    total_tasks: int
    completed_tasks: int
    failed_tasks: int
    services_managed: int
    last_orchestration_time: datetime | None
    average_task_duration: float


class OrchestrationAction(Enum):
    """编排动作"""

    START = "start"  # 启动
    STOP = "stop"  # 停止
    RESTART = "restart"  # 重启
    HEALTH_CHECK = "health_check"  # 健康检查
    DEPENDENCY_CHECK = "dependency_check"  # 依赖检查


@dataclass
class ServiceDependency:
    """服务依赖关系"""

    service_name: str
    depends_on: list[str] = field(default_factory=list)  # 依赖的服务
    required: bool = True  # 是否为必需依赖
    timeout: int = 300  # 依赖等待超时（秒）
    retry_count: int = 3  # 重试次数


@dataclass
class OrchestrationTask:
    """编排任务"""

    task_id: str
    action: OrchestrationAction
    service_name: str
    created_time: datetime
    timeout: int = 300
    retry_count: int = 3
    dependencies: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    # 执行状态
    status: str = "pending"  # pending, running, completed, failed
    start_time: datetime | None = None
    end_time: datetime | None = None
    error_message: str | None = None
    attempts: int = 0


@dataclass
class OrchestrationConfig:
    """编排配置"""

    max_concurrent_tasks: int = 10  # 最大并发任务数
    default_timeout: int = 300  # 默认超时时间（秒）
    default_retry_count: int = 3  # 默认重试次数
    health_check_interval: int = 60  # 健康检查间隔（秒）
    enable_auto_recovery: bool = True  # 启用自动恢复
    dependency_wait_timeout: int = 600  # 依赖等待超时（秒）
    batch_operation_delay: float = 1.0  # 批量操作间隔（秒）


class ServiceOrchestratorHeavyMixin:
    # Type-only contract for composed class (implemented by ServiceOrchestrator).
    config: OrchestrationConfig
    logger: logging.Logger
    _lock: Lock
    _task_queue: deque[OrchestrationTask]
    _running_tasks: dict[str, OrchestrationTask]
    _completed_tasks: list[OrchestrationTask]
    _orchestration_metrics: OrchestrationMetrics
    _dependency_graph: dict[str, set[str]]
    _reverse_dependency_graph: dict[str, set[str]]
    _service_start_order: list[str]

    if TYPE_CHECKING:
        def _generate_task_id(self) -> str: ...
        def _are_dependencies_satisfied(self, task: OrchestrationTask) -> bool: ...
        def _execute_task(self, task: OrchestrationTask) -> None: ...
        def _get_service_dependencies(self, service_name: str) -> list[str]: ...
        def _start_service_impl(self, service_name: str) -> bool: ...
        def _stop_service_impl(self, service_name: str, force: bool = False) -> bool: ...
        def _restart_service_impl(self, service_name: str) -> bool: ...

    def _calculate_start_order(self):
        """计算服务启动顺序（拓扑排序）"""
        # 使用Kahn算法进行拓扑排序
        in_degree = defaultdict(int)
        all_services = set(self._dependency_graph.keys())

        # 添加所有被依赖的服务
        for deps in self._dependency_graph.values():
            all_services.update(deps)

        # 计算入度
        for service in all_services:
            in_degree[service] = 0

        for service, deps in self._dependency_graph.items():
            for dep in deps:
                in_degree[service] += 1
                self.logger.debug(f"Service {service} depends on {dep}")

        # 拓扑排序
        queue = deque([service for service in all_services if in_degree[service] == 0])
        start_order = []

        while queue:
            service = queue.popleft()
            start_order.append(service)

            # 更新依赖该服务的其他服务的入度
            for dependent in self._reverse_dependency_graph[service]:
                in_degree[dependent] -= 1
                if in_degree[dependent] == 0:
                    queue.append(dependent)

        # 检查是否存在循环依赖
        if len(start_order) != len(all_services):
            remaining_services = all_services - set(start_order)
            self.logger.error(f"检测到循环依赖: {remaining_services}")

            # 审计循环依赖
            audit_logger.info(
                stage="service_orchestrator",
                event="circular_dependency_detected",
                data={
                    "remaining_services": list(remaining_services),
                    "dependency_graph": {k: list(v) for k, v in self._dependency_graph.items()},
                },
            )

            # 将剩余服务添加到启动顺序末尾
            start_order.extend(remaining_services)

        self._service_start_order = start_order
        self.logger.info(f"服务启动顺序: {start_order}")

    def _process_task_queue(self):
        """处理任务队列"""
        with self._lock:
            # 检查是否有可执行的任务
            if len(self._running_tasks) >= self.config.max_concurrent_tasks or not self._task_queue:
                return

            # 查找可执行的任务
            executable_tasks = []
            remaining_tasks = deque()

            while self._task_queue:
                task = self._task_queue.popleft()

                # 检查依赖是否满足
                if self._are_dependencies_satisfied(task):
                    executable_tasks.append(task)
                    if (
                        len(executable_tasks) + len(self._running_tasks)
                        >= self.config.max_concurrent_tasks
                    ):
                        break
                # 检查任务是否超时
                elif datetime.now() - task.created_time > timedelta(seconds=task.timeout):
                    task.status = "failed"
                    task.error_message = "任务等待依赖超时"
                    task.end_time = datetime.now()
                    self._completed_tasks.append(task)

                    # 审计任务超时
                    audit_logger.info(
                        stage="service_orchestrator",
                        event="task_timeout",
                        data={
                            "task_id": task.task_id,
                            "service_name": task.service_name,
                            "action": task.action.value,
                            "timeout_seconds": task.timeout,
                        },
                    )
                else:
                    remaining_tasks.append(task)

            # 将未执行的任务放回队列
            self._task_queue = remaining_tasks

            # 执行可执行的任务
            for task in executable_tasks:
                self._execute_task(task)

    def _run_task(self, task: OrchestrationTask):
        """运行编排任务

        Args:
            task: 编排任务

        """
        try:
            success = False

            if task.action == OrchestrationAction.START:
                success = self._start_service_impl(task.service_name)
            elif task.action == OrchestrationAction.STOP:
                success = self._stop_service_impl(
                    task.service_name,
                    task.metadata.get("force", False),
                )
            elif task.action == OrchestrationAction.RESTART:
                success = self._restart_service_impl(task.service_name)

            # 更新任务状态
            with self._lock:
                task.status = "completed" if success else "failed"
                task.end_time = datetime.now()

                if not success:
                    task.error_message = f"执行 {task.action.value} 操作失败"

                # 从运行任务中移除
                if task.task_id in self._running_tasks:
                    del self._running_tasks[task.task_id]

                # 添加到完成任务列表
                self._completed_tasks.append(task)

                # 更新指标
                self._orchestration_metrics["total_tasks"] += 1
                if success:
                    self._orchestration_metrics["completed_tasks"] += 1
                else:
                    self._orchestration_metrics["failed_tasks"] += 1

                # 计算平均任务持续时间
                if task.start_time and task.end_time:
                    duration = (task.end_time - task.start_time).total_seconds()
                    total_completed = self._orchestration_metrics["completed_tasks"]
                    current_avg = self._orchestration_metrics["average_task_duration"]
                    self._orchestration_metrics["average_task_duration"] = (
                        current_avg * (total_completed - 1) + duration
                    ) / total_completed

            # 审计任务完成
            audit_logger.info(
                stage="service_orchestrator",
                event="task_execution_complete",
                data={
                    "task_id": task.task_id,
                    "service_name": task.service_name,
                    "action": task.action.value,
                    "success": success,
                    "duration_seconds": (task.end_time - task.start_time).total_seconds()
                    if task.start_time and task.end_time
                    else 0,
                    "error_message": task.error_message,
                },
            )

        except Exception as e:
            # 处理任务执行异常
            with self._lock:
                task.status = "failed"
                task.error_message = str(e)
                task.end_time = datetime.now()

                if task.task_id in self._running_tasks:
                    del self._running_tasks[task.task_id]

                self._completed_tasks.append(task)
                self._orchestration_metrics["failed_tasks"] += 1

            # 审计任务异常
            audit_logger.audit_exception(
                stage="service_orchestrator",
                exception=e,
                context={
                    "operation": "run_task",
                    "module": "ServiceOrchestrator",
                },
            )

            self.logger.error(f"执行任务 {task.task_id} 时出错 {e}")

    def _check_running_tasks(self):
        """检查运行中的任务"""
        current_time = datetime.now()
        timeout_tasks = []

        with self._lock:
            for task_id, task in list(self._running_tasks.items()):
                # 检查任务是否超时
                if task.start_time and current_time - task.start_time > timedelta(
                    seconds=task.timeout,
                ):
                    timeout_tasks.append(task)
                    self.logger.debug(f"Task {task_id} has timed out")

        # 处理超时任务
        for task in timeout_tasks:
            with self._lock:
                task.status = "failed"
                task.error_message = "任务执行超时"
                task.end_time = current_time

                if task.task_id in self._running_tasks:
                    del self._running_tasks[task.task_id]

                self._completed_tasks.append(task)
                self._orchestration_metrics["failed_tasks"] += 1

            # 审计任务超时
            audit_logger.info(
                stage="service_orchestrator",
                event="task_execution_timeout",
                data={
                    "task_id": task.task_id,
                    "service_name": task.service_name,
                    "action": task.action.value,
                    "timeout_seconds": task.timeout,
                },
            )

            self.logger.warning(f"任务 {task.task_id} 执行超时")

    def _enqueue_task(
        self,
        action: OrchestrationAction,
        service_name: str,
        *,
        timeout: int | None = None,
        force: bool = False,
        wait_for_dependencies: bool = False,
        audit_event: str,
        extra_metadata: dict[str, Any] | None = None,
    ) -> OrchestrationTask:
        """创建任务并加入队列的辅助函数

        Args:
            action: 编排动作
            service_name: 服务名称
            timeout: 超时时间，默认使用配置的默认超时
            force: 是否强制执行（用于停止操作）
            wait_for_dependencies: 是否等待依赖服务（用于启动操作）
            audit_event: 审计事件名称
            extra_metadata: 额外的元数据

        Returns:
            创建的编排任务
        """
        task_id = self._generate_task_id()

        # 构建基础元数据
        metadata: dict[str, Any] = {}
        if force:
            metadata["force"] = force
        if wait_for_dependencies is not None:
            metadata["wait_for_dependencies"] = wait_for_dependencies
        if extra_metadata:
            metadata.update(extra_metadata)

        # 确定超时时间
        if timeout is None:
            if action == OrchestrationAction.RESTART:
                timeout = self.config.default_timeout * 2  # 重启需要更长时间
            else:
                timeout = self.config.default_timeout

        # 确定依赖关系
        dependencies = []
        if wait_for_dependencies or action == OrchestrationAction.RESTART:
            dependencies = self._get_service_dependencies(service_name)

        # 创建任务
        task = OrchestrationTask(
            task_id=task_id,
            action=action,
            service_name=service_name,
            created_time=datetime.now(),
            timeout=timeout,
            dependencies=dependencies,
            metadata=metadata,
        )

        # 加入队列
        with self._lock:
            self._task_queue.append(task)

        # 记录审计日志
        audit_data: dict[str, Any] = {
            "service_name": service_name,
            "task_id": task_id,
        }
        if force:
            audit_data["force"] = force
        if wait_for_dependencies:
            audit_data["wait_for_dependencies"] = wait_for_dependencies
            audit_data["dependencies"] = dependencies

        audit_logger.info(
            stage="service_orchestrator",
            event=audit_event,
            data=audit_data,
        )

        return task

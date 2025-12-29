#!/usr/bin/env python3
"""服务编排器
统一管理服务的生命周期、依赖关系和编排逻辑.
提供服务启动、停止、重启、依赖检查等核心编排功能.

核心功能:
1. 服务依赖关系管理
2. 服务生命周期编排
3. 批量服务操作
4. 服务启动顺序控制
5. 故障隔离和恢复
6. 服务状态同步
"""

import logging
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from threading import Event, Lock, Thread
from typing import Any, TypeAlias, TypedDict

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


class ServiceOrchestrator(IServiceOrchestrator):
    """服务编排器
    负责管理服务的生命周期、依赖关系和编排逻辑.
    提供统一的服务管理接口和自动化编排能力.
    """

    def __init__(
        self,
        service_factory: ServiceGovernanceFactory,
        config: OrchestrationConfig | None = None,
        config_manager: UnifiedConfigManager | None = None,
        enable_health_monitor: bool = True,
    ):
        """初始化服务编排器

        Args:
            service_factory: 服务工厂实例
            config: 编排配置
            config_manager: 配置管理器
            enable_health_monitor: 是否启用健康监控

        """
        self.service_factory = service_factory
        self.config = config or OrchestrationConfig()
        self.config_manager = config_manager or UnifiedConfigManager()
        self.logger = logging.getLogger("ServiceOrchestrator")

        # 编排状态
        self._running = False
        self._orchestrator_thread: Thread | None = None
        self._stop_event = Event()
        self._lock = Lock()

        # 服务依赖关系
        self._service_dependencies: dict[str, ServiceDependency] = {}
        self._dependency_graph: dict[str, set[str]] = defaultdict(set)  # 依赖图
        self._reverse_dependency_graph: dict[str, set[str]] = defaultdict(set)  # 反向依赖图
        # 服务状态管理
        self._service_states: dict[str, ServiceState] = {}
        self._service_start_order: list[str] = []  # 服务启动顺序

        # 任务队列和执行状态
        self._task_queue: deque = deque()
        self._running_tasks: dict[str, OrchestrationTask] = {}
        self._completed_tasks: list[OrchestrationTask] = []
        self._task_counter = 0

        # 健康监控器
        self._health_monitor: ServiceHealthMonitor | None = None
        if enable_health_monitor:
            health_config = HealthMonitorConfig(
                check_interval=self.config.health_check_interval,
                enable_auto_recovery=self.config.enable_auto_recovery,
            )
            self._health_monitor = ServiceHealthMonitor(
                service_factory=service_factory,
                config=health_config,
                config_manager=config_manager,
            )

        # 编排指标
        self._orchestration_metrics: OrchestrationMetrics = {
            "total_tasks": 0,
            "completed_tasks": 0,
            "failed_tasks": 0,
            "services_managed": 0,
            "last_orchestration_time": None,
            "average_task_duration": 0.0,
        }

        self._orchestrator_trace_id = generate_trace_id()

        # 审计编排器初始化
        audit_logger.info(
            stage="service_orchestrator",
            event="orchestrator_initialized",
            data={
                "initialization_time": datetime.now().isoformat(),
                "config": {
                    "max_concurrent_tasks": self.config.max_concurrent_tasks,
                    "enable_auto_recovery": self.config.enable_auto_recovery,
                    "health_monitor_enabled": enable_health_monitor,
                },
            },
        )

        self.logger.info("服务编排器初始化完成")

    def start(self):
        """启动服务编排器"""
        if self._running:
            self.logger.warning("服务编排器已在运行")
            return

        self._running = True
        self._stop_event.clear()

        # 启动编排线程
        self._orchestrator_thread = Thread(target=self._orchestration_loop, daemon=True)
        self._orchestrator_thread.start()

        # 启动健康监控器
        if self._health_monitor:
            self._health_monitor.start()

        # 审计编排器启动
        audit_logger.info(
            stage="service_orchestrator",
            event="orchestrator_started",
            data={
                "start_time": datetime.now().isoformat(),
                "health_monitor_enabled": self._health_monitor is not None,
            },
        )

        self.logger.info("服务编排器已启动")

    def stop(self):
        """停止服务编排器"""
        if not self._running:
            return

        self._running = False
        self._stop_event.set()

        # 停止健康监控器
        if self._health_monitor:
            self._health_monitor.stop()

        # 等待编排线程结束
        if self._orchestrator_thread and self._orchestrator_thread.is_alive():
            self._orchestrator_thread.join(timeout=10)

        # 审计编排器停止
        audit_logger.info(
            stage="service_orchestrator",
            event="orchestrator_stopped",
            data={
                "stop_time": datetime.now().isoformat(),
                "final_metrics": self._orchestration_metrics.copy(),
            },
        )

        self.logger.info("服务编排器已停止")

    def register_service_dependency(
        self,
        service_name: str,
        depends_on: list[str],
        required: bool = True,
        timeout: int = 300,
    ):
        """注册服务依赖关系

        Args:
            service_name: 服务名称
            depends_on: 依赖的服务列表
            required: 是否为必需依赖
            timeout: 依赖等待超时时间

        """
        dependency = ServiceDependency(
            service_name=service_name,
            depends_on=depends_on,
            required=required,
            timeout=timeout,
        )

        with self._lock:
            self._service_dependencies[service_name] = dependency

            # 更新依赖图
            self._dependency_graph[service_name] = set(depends_on)

            # 更新反向依赖图
            for dep_service in depends_on:
                self._reverse_dependency_graph[dep_service].add(service_name)

            # 重新计算启动顺序
            self._calculate_start_order()

        # 审计依赖注册
        audit_logger.info(
            stage="service_orchestrator",
            event="dependency_registered",
            data={
                "service_name": service_name,
                "depends_on": depends_on,
                "required": required,
                "timeout": timeout,
            },
        )

        self.logger.info(f"注册服务依赖: {service_name} -> {depends_on}")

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

    def start_service(
        self,
        service_name: str,
        wait_for_dependencies: bool = True,
        timeout: int | None = None,
    ) -> str:
        """启动服务

        Args:
            service_name: 服务名称
            wait_for_dependencies: 是否等待依赖服务
            timeout: 超时时间

        Returns:
            任务ID

        """
        task = self._enqueue_task(
            action=OrchestrationAction.START,
            service_name=service_name,
            timeout=timeout,
            wait_for_dependencies=wait_for_dependencies,
            audit_event="service_start_requested",
        )

        self.logger.info(f"请求启动服务: {service_name} (任务ID: {task.task_id})")
        return task.task_id

    def stop_service(
        self, service_name: str, force: bool = False, timeout: int | None = None
    ) -> str:
        """停止服务

        Args:
            service_name: 服务名称
            force: 是否强制停止
            timeout: 超时时间

        Returns:
            任务ID

        """
        task = self._enqueue_task(
            action=OrchestrationAction.STOP,
            service_name=service_name,
            timeout=timeout,
            force=force,
            audit_event="service_stop_requested",
        )

        self.logger.info(f"请求停止服务: {service_name} (任务ID: {task.task_id})")
        return task.task_id

    def restart_service(self, service_name: str, timeout: int | None = None) -> str:
        """重启服务

        Args:
            service_name: 服务名称
            timeout: 超时时间

        Returns:
            任务ID

        """
        task = self._enqueue_task(
            action=OrchestrationAction.RESTART,
            service_name=service_name,
            timeout=timeout,
            audit_event="service_restart_requested",
        )

        self.logger.info(f"请求重启服务: {service_name} (任务ID: {task.task_id})")
        return task.task_id

    def start_all_services(self, timeout: int | None = None) -> list[str]:
        """按依赖顺序启动所有服务
        Args:
            timeout: 超时时间

        Returns:
            任务ID列表

        """
        # 确保启动顺序已计算
        if not self._service_start_order:
            self._calculate_start_order()

        task_ids = []

        # 如果没有依赖关系, 直接启动所有已注册的服务
        services_to_start = (
            self._service_start_order
            if self._service_start_order
            else self.service_factory.list_services()
        )

        for service_name in services_to_start:
            if service_name in self.service_factory.list_services():
                task_id = self.start_service(
                    service_name=service_name,
                    wait_for_dependencies=True,
                    timeout=timeout,
                )
                task_ids.append(task_id)

        # 标准化审计日志记录
        audit_logger.info(
            stage="service_orchestrator",
            event="batch_start_requested",
            data={
                "services": services_to_start,
                "task_ids": task_ids,
                "service_count": len(task_ids),
            },
        )

        self.logger.info(f"请求启动所有服务 生成 {len(task_ids)} 个任务")
        return task_ids

    def stop_all_services(self, timeout: int | None = None) -> list[str]:
        """按反向依赖顺序停止所有服务
        Args:
            timeout: 超时时间

        Returns:
            任务ID列表

        """
        task_ids = []

        # 反向顺序停止服务
        for service_name in reversed(self._service_start_order):
            if service_name in self.service_factory.list_services():
                task_id = self.stop_service(service_name=service_name, timeout=timeout)
                task_ids.append(task_id)

        # 标准化审计日志记录
        audit_logger.info(
            stage="service_orchestrator",
            event="batch_stop_requested",
            data={
                "services": list(reversed(self._service_start_order)),
                "task_ids": task_ids,
                "service_count": len(task_ids),
            },
        )

        self.logger.info(f"请求停止所有服务 生成 {len(task_ids)} 个任务")
        return task_ids

    def _orchestration_loop(self):
        """编排主循环"""
        while self._running and not self._stop_event.is_set():
            try:
                # 处理任务队列
                self._process_task_queue()

                # 检查运行中的任务
                self._check_running_tasks()

                # 更新服务状态
                self._update_service_states()

                # 短暂等待
                if self._stop_event.wait(timeout=1.0):
                    break

            except Exception as e:
                self.logger.error(f"编排循环异常: {e}")

                # 审计编排异常
                audit_logger.audit_exception(
                    stage="service_orchestrator",
                    exception=e,
                    context={
                        "operation": "orchestration_loop",
                        "module": "ServiceOrchestrator",
                    },
                )

                # 短暂等待后继续
                if self._stop_event.wait(timeout=10):
                    break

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

    def _are_dependencies_satisfied(self, task: OrchestrationTask) -> bool:
        """检查任务依赖是否满足
        Args:
            task: 编排任务

        Returns:
            依赖是否满足

        """
        if not task.dependencies:
            return True

        for dep_service in task.dependencies:
            dep_state = self._service_states.get(dep_service, ServiceState.UNKNOWN)
            if dep_state != ServiceState.RUNNING:
                return False

        return True

    def _execute_task(self, task: OrchestrationTask):
        """执行编排任务

        Args:
            task: 编排任务

        """
        task.status = "running"
        task.start_time = datetime.now()
        task.attempts += 1

        self._running_tasks[task.task_id] = task

        # 在新线程中执行任务
        thread = Thread(target=self._run_task, args=(task,), daemon=True)
        thread.start()

        # 审计任务开始执行
        audit_logger.info(
            stage="service_orchestrator",
            event="task_execution_start",
            data={
                "task_id": task.task_id,
                "service_name": task.service_name,
                "action": task.action.value,
                "attempt": task.attempts,
            },
        )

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

    def _start_service_impl(self, service_name: str) -> bool:
        """启动服务实现

        Args:
            service_name: 服务名称

        Returns:
            是否成功

        """
        try:
            service = self.service_factory.get_service(service_name)
            if not service:
                self.logger.error(f"服务 {service_name} 不存在")
                return False

            # 检查服务是否已经运行
            if hasattr(service, "is_running") and service.is_running():
                self.logger.info(f"服务 {service_name} 已在运行")
                return True

            # 启动服务
            if hasattr(service, "start"):
                service.start()
            elif hasattr(service, "initialize"):
                service.initialize()

            # 更新服务状态
            self._service_states[service_name] = ServiceState.RUNNING

            self.logger.info(f"服务 {service_name} 启动成功")
            return True

        except Exception as e:
            self.logger.error(f"启动服务 {service_name} 失败: {e}")
            self._service_states[service_name] = ServiceState.FAILED
            return False

    def _stop_service_impl(self, service_name: str, force: bool = False) -> bool:
        """停止服务实现

        Args:
            service_name: 服务名称
            force: 是否强制停止

        Returns:
            是否成功

        """
        try:
            service = self.service_factory.get_service(service_name)
            if not service:
                self.logger.error(f"服务 {service_name} 不存在")
                return False

            # 停止服务
            if hasattr(service, "stop"):
                service.stop()
            elif hasattr(service, "shutdown"):
                service.shutdown()

            # 更新服务状态
            self._service_states[service_name] = ServiceState.STOPPED

            self.logger.info(f"服务 {service_name} 停止成功")
            return True

        except Exception as e:
            self.logger.error(f"停止服务 {service_name} 失败: {e}")
            return False

    def _restart_service_impl(self, service_name: str) -> bool:
        """重启服务实现

        Args:
            service_name: 服务名称

        Returns:
            是否成功

        """
        # 先停止服务
        if not self._stop_service_impl(service_name):
            return False

        # 短暂等待
        import time

        time.sleep(self.config.batch_operation_delay)

        # 再启动服务
        return self._start_service_impl(service_name)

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

    def _update_service_states(self):
        """更新服务状态"""
        services = self.service_factory.list_services()

        for service_name in services:
            try:
                # 如果服务已被明确停止, 不要覆盖其状态
                current_state = self._service_states.get(service_name)
                if current_state == ServiceState.STOPPED:
                    continue

                service = self.service_factory.get_service(service_name)
                if service:
                    # 检查服务健康状态
                    health_info = service.check_health()
                    health_status = health_info.get("status", ServiceHealthStatus.UNKNOWN)

                    # 映射健康状态到服务状态
                    if health_status == ServiceHealthStatus.HEALTHY:
                        self._service_states[service_name] = ServiceState.RUNNING
                    elif health_status == ServiceHealthStatus.DEGRADED:
                        self._service_states[service_name] = ServiceState.RUNNING  # 降级但仍在运行
                    elif health_status == ServiceHealthStatus.UNHEALTHY:
                        self._service_states[service_name] = ServiceState.FAILED
                    else:
                        self._service_states[service_name] = ServiceState.UNKNOWN

            except Exception as e:
                self.logger.warning(f"更新服务 {service_name} 状态失败 {e}")
                self._service_states[service_name] = ServiceState.UNKNOWN

    def _generate_task_id(self) -> str:
        """生成任务ID

        Returns:
            任务ID

        """
        with self._lock:
            self._task_counter += 1
            return f"task_{self._task_counter}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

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

    def _get_service_dependencies(self, service_name: str) -> list[str]:
        """获取服务依赖列表

        Args:
            service_name: 服务名称

        Returns:
            依赖服务列表

        """
        dependency = self._service_dependencies.get(service_name)
        return dependency.depends_on if dependency else []

    def get_task_status(self, task_id: str) -> dict[str, Any] | None:
        """获取任务状态
        Args:
            task_id: 任务ID

        Returns:
            任务状态信息

        """
        with self._lock:
            # 检查运行中的任务
            if task_id in self._running_tasks:
                task = self._running_tasks[task_id]
                return self._task_to_dict(task)

            # 检查已完成的任务
            for task in self._completed_tasks:
                if task.task_id == task_id:
                    return self._task_to_dict(task)

            # 检查队列中的任务
            for task in self._task_queue:
                if task.task_id == task_id:
                    return self._task_to_dict(task)

        return None

    def _task_to_dict(self, task: OrchestrationTask) -> dict[str, Any]:
        """将任务转换为字典

        Args:
            task: 编排任务

        Returns:
            任务字典

        """
        return {
            "task_id": task.task_id,
            "action": task.action.value,
            "service_name": task.service_name,
            "status": task.status,
            "created_time": task.created_time.isoformat(),
            "start_time": task.start_time.isoformat() if task.start_time else None,
            "end_time": task.end_time.isoformat() if task.end_time else None,
            "error_message": task.error_message,
            "attempts": task.attempts,
            "dependencies": task.dependencies,
            "metadata": task.metadata,
        }

    def get_orchestration_status(self) -> dict[str, Any]:
        """获取编排状态
        Returns:
            编排状态信息
        """
        with self._lock:
            return {
                "orchestrator_running": self._running,
                "health_monitor_enabled": self._health_monitor is not None,
                "service_states": {k: v.value for k, v in self._service_states.items()},
                "service_start_order": self._service_start_order.copy(),
                "pending_tasks": len(self._task_queue),
                "running_tasks": len(self._running_tasks),
                "completed_tasks": len(self._completed_tasks),
                "orchestration_metrics": self._orchestration_metrics.copy(),
                "dependency_graph": {k: list(v) for k, v in self._dependency_graph.items()},
            }

    def get_service_state(self, service_name: str) -> ServiceState:
        """获取服务状态
        Args:
            service_name: 服务名称

        Returns:
            服务状态

        """
        return self._service_states.get(service_name, ServiceState.UNKNOWN)

    def list_pending_tasks(self) -> list[dict[str, Any]]:
        """列出待处理任务
        Returns:
            待处理任务列表
        """
        with self._lock:
            return [self._task_to_dict(task) for task in self._task_queue]

    def list_running_tasks(self) -> list[dict[str, Any]]:
        """列出运行中任务
        Returns:
            运行中任务列表
        """
        with self._lock:
            return [self._task_to_dict(task) for task in self._running_tasks.values()]

    def get_health_monitor(self) -> ServiceHealthMonitor | None:
        """获取健康监控器
        Returns:
            健康监控器实例
        """
        return self._health_monitor

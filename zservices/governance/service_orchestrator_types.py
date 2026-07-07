# zservices/governance/service_orchestrator_types.py
# service_orchestrator_types.py
# 主要功能: ServiceOrchestrator 编排类型的单一事实源(SSOT), 用于避免跨文件重复定义导致的契约不一致.

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TypedDict

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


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
    timeout: int = 300  # 依赖等待超时(秒)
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
    metadata: JsonDict = field(default_factory=dict)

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
    default_timeout: int = 300  # 默认超时时间(秒)
    default_retry_count: int = 3  # 默认重试次数
    health_check_interval: int = 60  # 健康检查间隔(秒)
    enable_auto_recovery: bool = True  # 启用自动恢复
    dependency_wait_timeout: int = 600  # 依赖等待超时(秒)
    batch_operation_delay: float = 1.0  # 批量操作间隔(秒)

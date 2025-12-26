"""数据编排服务接口定义

定义统一的数据编排抽象接口，负责协调各种数据服务的执行流程。
通过接口抽象实现编排层的纯化，消除对具体实现的依赖。
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any


class OrchestrationMode(Enum):
    """编排模式枚举"""

    SEQUENTIAL = "sequential"  # 顺序执行
    PARALLEL = "parallel"  # 并行执行
    CONDITIONAL = "conditional"  # 条件执行
    PIPELINE = "pipeline"  # 流水线执行


class ExecutionStatus(Enum):
    """执行状态枚举"""

    PENDING = "pending"  # 待执行
    RUNNING = "running"  # 执行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取消
    SKIPPED = "skipped"  # 已跳过


@dataclass
class OrchestrationStep:
    """编排步骤定义"""

    step_id: str
    step_name: str
    service_name: str
    method_name: str
    parameters: dict[str, Any]
    dependencies: list[str] | None = None  # 依赖的步骤ID列表
    condition: Callable | None = None  # 执行条件函数
    retry_count: int = 0
    timeout_seconds: int = 300
    metadata: dict[str, Any] | None = None


@dataclass
class OrchestrationResult:
    """编排执行结果"""

    orchestration_id: str
    total_steps: int
    completed_steps: int
    failed_steps: int
    skipped_steps: int
    execution_time_seconds: float
    overall_status: ExecutionStatus
    step_results: dict[str, Any]  # 步骤ID -> 执行结果
    error_summary: list[str]
    trace_id: str
    start_time: str
    end_time: str


class IDataOrchestrationService(ABC):
    """数据编排服务接口
    定义数据编排服务的核心接口，负责数据的统一编排和调度。
    核心功能：1. 数据编排 - 协调不同数据服务的执行顺序 2. 数据调度 - 调度数据任务的执行
    3. 数据监控 - 监控数据任务的执行状态 4. 数据优化 - 优化数据编排的性能
    设计原则：- 支持多种编排策略 - 提供可配置的编排规则 - 集成到数据管理框架
    - 确保编排过程的可靠性和效率"""

    @abstractmethod
    def create_orchestration(
        self,
        orchestration_name: str,
        steps: list[OrchestrationStep],
        mode: OrchestrationMode = OrchestrationMode.SEQUENTIAL,
        trace_id: str | None = None,
    ) -> str:
        """创建编排任务

        Args:
            orchestration_name: 编排任务名称
            steps: 编排步骤列表
            mode: 编排模式
            trace_id: 追踪ID

        Returns:
            编排任务ID
        """
        raise NotImplementedError

    @abstractmethod
    def execute_orchestration(
        self, orchestration_id: str, dry_run: bool = False
    ) -> OrchestrationResult:
        """执行编排任务

        Args:
            orchestration_id: 编排任务ID
            dry_run: 是否为预演模式
        Returns:
            编排执行结果
        """
        raise NotImplementedError

    @abstractmethod
    def get_orchestration_status(self, orchestration_id: str) -> dict[str, Any]:
        """获取编排任务状态
        Args:
            orchestration_id: 编排任务ID

        Returns:
            编排任务状态信息
        """
        raise NotImplementedError

    @abstractmethod
    def cancel_orchestration(self, orchestration_id: str, force: bool = False) -> bool:
        """取消编排任务

        Args:
            orchestration_id: 编排任务ID
            force: 是否强制取消

        Returns:
            是否成功取消
        """
        raise NotImplementedError

    @abstractmethod
    def register_service(
        self, service_name: str, service_instance: Any, service_methods: list[str]
    ) -> bool:
        """注册服务实例

        Args:
            service_name: 服务名称
            service_instance: 服务实例
            service_methods: 可调用的方法列表

        Returns:
            是否成功注册
        """
        raise NotImplementedError

    @abstractmethod
    def unregister_service(self, service_name: str) -> bool:
        """注销服务实例

        Args:
            service_name: 服务名称

        Returns:
            是否成功注销
        """
        raise NotImplementedError

    @abstractmethod
    def validate_orchestration(self, steps: list[OrchestrationStep]) -> dict[str, Any]:
        """验证编排配置

        Args:
            steps: 编排步骤列表

        Returns:
            验证结果字典，包含is_valid和error_messages
        """
        raise NotImplementedError

    @abstractmethod
    def get_service_health(self) -> dict[str, Any]:
        """获取已注册服务的健康状态
        Returns:
            服务健康状态字典
        """
        raise NotImplementedError

    @abstractmethod
    def create_data_download_orchestration(
        self,
        stock_symbols: list[str],
        index_symbols: list[str],
        enable_integrity_check: bool = True,
        use_cache: bool = False,
        trace_id: str | None = None,
    ) -> str:
        """创建数据下载编排任务（预定义模板）
        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存
            trace_id: 追踪ID

        Returns:
            编排任务ID
        """
        raise NotImplementedError

    @abstractmethod
    def create_gap_analysis_orchestration(
        self, data_types: list[str], use_full_market: bool = True, trace_id: str | None = None
    ) -> str:
        """创建缺口分析编排任务（预定义模板）
        Args:
            data_types: 数据类型列表
            use_full_market: 是否使用全市场数据
            trace_id: 追踪ID

        Returns:
            编排任务ID
        """
        raise NotImplementedError

    @abstractmethod
    def create_data_validation_orchestration(
        self, data_types: list[str], validation_rules: dict[str, Any], trace_id: str | None = None
    ) -> str:
        """创建数据验证编排任务（预定义模板）
        Args:
            data_types: 数据类型列表
            validation_rules: 验证规则字典
            trace_id: 追踪ID

        Returns:
            编排任务ID
        """
        raise NotImplementedError

    @abstractmethod
    def get_orchestration_history(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        """获取编排任务历史
        Args:
            limit: 返回记录数限制
            offset: 偏移量

        Returns:
            编排任务历史列表
        """
        raise NotImplementedError

    @abstractmethod
    def cleanup_completed_orchestrations(self, days_old: int = 30) -> int:
        """清理已完成的编排任务
        Args:
            days_old: 保留天数

        Returns:
            清理的任务数量
        """
        raise NotImplementedError

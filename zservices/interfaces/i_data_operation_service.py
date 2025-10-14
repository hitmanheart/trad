"""数据操作服务接口定义

定义统一的数据操作抽象接口。支持数据获取、更新、状态检查等核心功能。
通过接口抽象实现操作层与业务层的解耦，解决循环依赖问题。
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class OperationType(Enum):
    """操作类型枚举"""

    FULL_LOAD = "full_load"  # 全量加载
    INCREMENTAL = "incremental"  # 增量更新
    UNIFIED_DOWNLOAD = "unified_download"  # 统一下载（基于缺口分析）
    STATUS_CHECK = "status_check"  # 状态检查


class TaskStatus(Enum):
    """任务状态枚举"""

    PENDING = "pending"  # 待执行
    RUNNING = "running"  # 执行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取消


class IDataOperationService(ABC):
    """数据操作服务接口

    定义数据操作服务的核心接口，负责数据的各种操作和管理。
    核心功能：1. 数据操作 - 提供数据的增删改查操作 2. 数据管理 - 管理数据的生命周期
    3. 数据验证 - 确保数据质量和一致性 4. 数据优化 - 优化数据存储和访问性能
    设计原则：- 支持多种数据操作类型 - 提供数据操作的可配置性 - 集成到数据管理框架
    - 确保数据操作的可靠性和效率"""

    @abstractmethod
    def check_data_status(self) -> dict[str, Any]:
        """检查数据状态
        Returns:
            数据状态信息字典。包含各类数据的完整性、最新日期等
        """
        pass

    @abstractmethod
    def get_stock_symbols(self, use_full_market: bool = True) -> list[str]:
        """获取股票代码列表

        Args:
            use_full_market: 是否使用全市场数据
        Returns:
            股票代码列表
        """
        pass

    @abstractmethod
    def trigger_full_load_async(self, years: int = 3, trace_id: str | None = None) -> bool:
        """异步触发全量数据加载

        Args:
            years: 回溯年数
            trace_id: 追踪ID

        Returns:
            是否成功启动任务
        """
        pass

    @abstractmethod
    def trigger_incremental_update_async(
        self, data_status: dict[str, Any] | None = None, trace_id: str | None = None
    ) -> bool:
        """异步触发增量数据更新

        Args:
            data_status: 数据状态信息。None时自动检查
            trace_id: 追踪ID

        Returns:
            是否成功启动任务
        """
        pass

    @abstractmethod
    def trigger_unified_download(
        self, dry_run: bool = False, trace_id: str | None = None
    ) -> dict[str, Any]:
        """触发统一数据下载（基于缺口分析）

        Args:
            dry_run: 是否为预演模式
            trace_id: 追踪ID

        Returns:
            执行结果信息字典
        """
        pass

    @abstractmethod
    def orchestrate_unified_data_analysis_and_download(
        self,
        stock_symbols: list[str],
        index_symbols: list[str],
        enable_integrity_check: bool = True,
        use_cache: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """编排统一数据分析和下载
        Args:
            stock_symbols: 股票代码列表
            index_symbols: 指数代码列表
            enable_integrity_check: 是否启用完整性检查
            use_cache: 是否使用缓存
            trace_id: 追踪ID

        Returns:
            编排执行结果字典
        """
        pass

    @abstractmethod
    def check_task_status(self, task_id: str | None = None) -> dict[str, Any]:
        """检查任务状态
        Args:
            task_id: 任务ID, None时返回当前活跃任务状态
        Returns:
            任务状态信息字典
        """
        pass

    @abstractmethod
    def stop_task(self, task_id: str | None = None) -> bool:
        """停止任务

        Args:
            task_id: 任务ID, None时停止当前活跃任务
        Returns:
            是否成功停止
        """
        pass

    @abstractmethod
    def get_operation_history(
        self, operation_type: OperationType | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """获取操作历史

        Args:
            operation_type: 操作类型过滤, None时返回所有类型
            limit: 返回记录数限制
        Returns:
            操作历史记录列表
        """
        pass

    @abstractmethod
    def validate_operation_parameters(
        self, operation_type: OperationType, parameters: dict[str, Any]
    ) -> dict[str, Any]:
        """验证数据操作参数

        Args:
            operation_type: 操作类型
            parameters: 参数字典

        Returns:
            验证结果字典，包含is_valid和error_messages
        """
        pass

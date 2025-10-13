"""数据操作服务接口

定义统一的数据操作抽象接口，支持数据获取、更新、状态检查等核心功能。通过接口抽象实现操作层与业务层的解耦，解决循环依赖。
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import Any


class OperationType(Enum):
    """操作类型枚举"""

    FULL_LOAD = "full_load"  # 全量加载
    INCREMENTAL = "incremental"  # 增量更新
    UNIFIED_DOWNLOAD = "unified_download"  # 统一下载(基于缺口分析)
    STATUS_CHECK = "status_check"  # 状态检查

class TaskStatus(Enum):
    """任务状态枚举"""

    IDLE = "idle"  # 空闲
    PENDING = "pending"  # 待执行
    RUNNING = "running"  # 执行中
    COMPLETED = "completed"  # 已完成
    FAILED = "failed"  # 失败
    CANCELLED = "cancelled"  # 已取消

class IDataOperationService(ABC):
    """数据操作服务接口

    定义统一的数据操作抽象，支持：
    - 数据状态检查
    - 批量数据获取和更新
    - 任务管理和进度跟踪
    - 智能决策(全量/增量)
    - 异步任务执行
    """

    @abstractmethod
    def check_data_status(self) -> dict[str, Any]:
        """检查数据状态

        Returns:
            数据状态信息字典，包含各类数据的完整性、最新日期等

        """

    @abstractmethod
    def get_stock_symbols(self, use_full_market: bool = True) -> list[str]:
        """获取股票代码列表

        Args:
            use_full_market: 是否使用全市场数据

        Returns:
            股票代码列表

        """

    @abstractmethod
    def trigger_unified_download(
        self,
        dry_run: bool = False,
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """触发统一下载

        Args:
            dry_run: 是否为演练模式
            trace_id: 追踪ID

        Returns:
            执行结果信息字典

        """

    @abstractmethod
    def check_task_status(self, task_id: str | None = None) -> dict[str, Any]:
        """检查任务状态

        Args:
            task_id: 任务ID，None时返回当前活跃任务状态

        Returns:
            任务状态信息字典

        """

    @abstractmethod
    def stop_task(self, task_id: str | None = None) -> bool:
        """停止任务

        Args:
            task_id: 任务ID，None时停止当前活跃任务

        Returns:
            是否成功停止

        """


__all__ = ["IDataOperationService", "OperationType", "TaskStatus"]

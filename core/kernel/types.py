"""共享内核 - 基础类型定义

定义系统中所有基础枚举类型和数据类型, 作为共享内核的核心组成部分.
所有业务模块都可以安全依赖这些类型定义.

设计原则:
1. 类型安全:使用枚举确保类型安全
2. 向后兼容:保持现有API兼容性
3. 统一标准:避免重复定义
4. 零依赖:不依赖任何业务模块
"""

from dataclasses import dataclass
from enum import Enum
from typing import Any, Literal


class DataType(Enum):
    """数据类型枚举 - 系统统一定义

    这是项目中DataType的唯一权威定义, 所有其他模块都应该从这里导入.
    枚举值与metadata_config.py中的DATA_TYPE_CONFIGS保持完全一致.
    """

    # 股票相关
    STOCK = "stock"
    STOCK_DAILY = "stock_daily"
    STOCK_BASIC = "stock_basic"
    STOCK_MINUTE = "stock_minute"
    STOCK_FUNDAMENTAL = "stock_fundamental"
    STOCK_TECHNICAL = "stock_technical"

    # 基金相关
    FUND_DATA = "fund_data"

    # 指数相关
    INDEX_DAILY = "index_daily"

    # 其他数据类型
    NEWS = "news"
    POLICY = "policy"
    SHARE_CAPITAL = "share_capital"

    def __str__(self) -> str:
        """返回枚举值的字符串表示"""
        return self.value

    @classmethod
    def get_all_types(cls) -> list[str]:
        """获取所有数据类型的字符串列表"""
        return [item.value for item in cls]


class DataStatus(Enum):
    """数据状态枚举

    定义数据的基本状态:
    - COMPLETE: 数据完整
    - PARTIAL: 数据部分缺失
    - MISSING: 数据大量缺失或完全缺失
    - ERROR: 数据存在错误或损坏
    - UNKNOWN: 状态未知
    """

    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"
    ERROR = "error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return self.value


class HealthStatus(Enum):
    """健康状态枚举"""

    HEALTHY = "healthy"
    WARNING = "warning"
    ERROR = "error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return self.value


class ServiceStatus(Enum):
    """服务状态枚举"""

    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:
        return self.value


class TaskStatus(Enum):
    """任务状态枚举"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    def __str__(self) -> str:
        return self.value


class OperationType(Enum):
    """操作类型枚举"""

    CREATE = "create"
    READ = "read"
    UPDATE = "update"
    DELETE = "delete"
    VALIDATE = "validate"
    SYNC = "sync"

    def __str__(self) -> str:
        return self.value


class CacheStrategy(Enum):
    """缓存策略枚举"""

    MEMORY_ONLY = "memory_only"
    FILE_ONLY = "file_only"
    MEMORY_AND_FILE = "memory_and_file"
    REDIS_ONLY = "redis_only"
    MULTI_LEVEL = "multi_level"

    def __str__(self) -> str:
        return self.value


class ValidationLevel(Enum):
    """验证级别

    定义数据验证的严格程度
    """

    BASIC = "basic"  # 基础验证:基本格式和结构检查
    COMPREHENSIVE = "comprehensive"  # 全面验证:包含数据质量和连续性检查
    STRICT = "strict"  # 严格模式:任何问题都报错
    NORMAL = "normal"  # 正常模式:重要问题报错, 轻微问题警告
    LOOSE = "loose"  # 宽松模式:只对严重问题报错


class ValidationResultEnum(Enum):
    """验证结果枚举

    注意:重命名为ValidationResultEnum以避免与contracts.py中的ValidationResult冲突
    """

    PASS = "pass"  # 通过
    WARNING = "warning"  # 警告
    ERROR = "error"  # 错误


@dataclass(frozen=True)
class ValidationIssue:
    """验证问题

    用于描述数据验证过程中发现的问题
    """

    level: str  # ValidationResultEnum的值
    category: str
    message: str
    file_path: str | None = None
    details: dict[str, Any] | None = None


@dataclass
class ValidationReport:
    """验证报告

    用于汇总数据验证的结果和统计信息
    """

    total_files: int
    passed_files: int
    warning_files: int
    error_files: int
    issues: list[ValidationIssue]
    summary: dict[str, Any]
    is_valid: bool | None = None
    quality_score: float | None = None

    def __post_init__(self):
        """初始化后处理"""
        if self.is_valid is None:
            self.is_valid = self.error_files == 0
        if self.quality_score is None:
            if self.total_files > 0:
                self.quality_score = (self.passed_files / self.total_files) * 100
            else:
                self.quality_score = 100.0

    @property
    def has_errors(self) -> bool:
        """是否有错误"""
        return self.error_files > 0

    @property
    def has_warnings(self) -> bool:
        """是否有警告"""
        return self.warning_files > 0


# 类型别名定义
StatusLevel = Literal["info", "warning", "error", "critical"]
Priority = Literal["low", "medium", "high", "critical"]
Environment = Literal["development", "testing", "staging", "production"]

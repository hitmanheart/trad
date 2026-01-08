"""业务类型模块

统一管理业务相关的字段和枚举定义。
"""

# 数据类型（已存在的枚举）
from .data_types import (
    CacheStrategy,
    # 新增字段
    DataEntityFields,
    DataFormat,
    DataProcessingFields,
    DataSource,
    DataStatus,
    DataStatusLevel,
    DataType,
    # 操作和格式类型
    OperationType,
    ValidationIssue,
    ValidationLevel as DataValidationLevel,
    ValidationReport,
    ValidationResultEnum,
    # 验证相关
    ValidationSeverity,
)

# 市场类型
from .market_types import (
    MarketEnvironmentFields,
    MarketStatus,
    MarketTrend,
)

# 策略类型
from .strategy_types import (
    StrategyFields,
    StrategyStatus,
    StrategyType,
    StrategyRiskProfile,
    TradingFields,
)

__all__ = [
    # 数据相关
    "DataStatus",
    "DataStatusLevel",
    "DataType",
    "DataValidationLevel",
    "DataEntityFields",
    "DataProcessingFields",
    # 操作和格式
    "OperationType",
    "DataFormat",
    "DataSource",
    "CacheStrategy",
    # 验证相关
    "ValidationSeverity",
    "ValidationIssue",
    "ValidationReport",
    "ValidationResultEnum",
    # 策略相关
    "StrategyStatus",
    "StrategyType",
    "StrategyRiskProfile",
    "StrategyFields",
    "TradingFields",
    # 市场相关
    "MarketStatus",
    "MarketTrend",
    "MarketEnvironmentFields",
]

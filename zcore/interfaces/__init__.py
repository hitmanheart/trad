"""核心接口模块

提供系统核心接口的统一导入入口。
"""

# 从 share.interfaces 导入统一接口
from share.interfaces import ICacheManager, IConfigManager, IDataManager

# 策略服务接口
from zcore.interfaces.i_strategy_service import IStrategyService, StrategyType

# 指标/技术指标接口（canonical = zcore.kernel.interfaces）
from zcore.kernel.interfaces import (
    IIndicatorCalculator,
    IIndicatorProvider,
    ITechnicalIndicators,
    ITechnicalIndicatorsFactory,
)
from zcore.strategy.models import TaskStatus

# 导入 IDataCatalogService 接口（以 zinfra.interfaces 为准，避免 NoneType 静默降级）
from zinfra.interfaces import IDataCatalogService

__all__ = [
    "IConfigManager",
    "IDataCatalogService",
    "IDataManager",
    "ICacheManager",
    "IIndicatorCalculator",
    "IIndicatorProvider",
    "IStrategyService",
    "ITechnicalIndicators",
    "ITechnicalIndicatorsFactory",
    "StrategyType",
    "TaskStatus",
]

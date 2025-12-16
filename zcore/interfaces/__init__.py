"""核心接口模块

提供系统核心接口的统一导入入口。
"""

# 从share.interfaces导入统一接口
from share.interfaces import ICacheManager, IConfigManager, IDataManager

# 导入IDataCatalogService接口
try:
    from share.interfaces import IDataCatalogService
except ImportError:
    IDataCatalogService = None

# 从其他模块导入接口 - 只捕获ImportError避免隐藏其他错误
try:
    from zcore.domain.kernel.interfaces import (
        IIndicatorCalculator,
        IIndicatorProvider,
        ITechnicalIndicators,
        ITechnicalIndicatorsFactory,
    )
except ImportError:
    # 如果kernel.interfaces不存在，定义接口占位符
    IIndicatorCalculator = None
    IIndicatorProvider = None
    ITechnicalIndicators = None
    ITechnicalIndicatorsFactory = None

# 导入策略服务接口
try:
    from zcore.interfaces.i_strategy_service import IStrategyService, StrategyType
    from zcore.strategy.models import TaskStatus
except ImportError:
    IStrategyService = None
    StrategyType = None
    TaskStatus = None

# 导出所有接口
__all__ = [
    "IConfigManager",
    "IDataCatalogService",
    "IDataManager",
    "IIndicatorCalculator",
    "IIndicatorProvider",
    "IStrategyService",
    "ITechnicalIndicators",
    "ITechnicalIndicatorsFactory",
    "StrategyType",
    "TaskStatus",
]

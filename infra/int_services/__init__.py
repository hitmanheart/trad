"""服务接口模块 (int_services)

定义业务服务的核心接口, 包括:
- 策略服务接口 (IStrategyService)
- 新闻数据服务接口 (INewsDataService)
- 统一服务注册表接口 (IUnifiedServiceRegistry)

提供统一的业务服务抽象.
"""

from .i_gap_analysis_service import IGapAnalysisService
from .i_news_data_service import INewsDataService
from .i_strategy_service import IStrategyService
from .i_unified_service_registry import IUnifiedServiceRegistry

__all__ = [
    "INewsDataService",
    "IStrategyService",
    "IUnifiedServiceRegistry",
    "IGapAnalysisService",
]

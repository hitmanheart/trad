"""市场状态标准化模块

提供市场状态与新闻模块之间状态映射统一对接功能
"""

from ..mapping.unified_mapper import UnifiedMapper, UnifiedMarketState
from .state_provider import MarketStateProvider
from .unified_interface import MarketStateConfig, UnifiedMarketStateInterface

__all__ = [
    "MarketStateConfig",
    "MarketStateProvider",
    "UnifiedMapper",
    "UnifiedMarketStateInterface",
    "UnifiedMarketState",
]

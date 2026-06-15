"""市场状态标准化模块

提供市场环境官与新闻模块之间的状态映射统一功能
"""

from .state_provider import MarketStateProvider

__all__ = [
    "MarketStateProvider",
]

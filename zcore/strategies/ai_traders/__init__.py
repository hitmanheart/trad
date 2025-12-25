# 文件路径: zcore/strategies/ai_traders/__init__.py
# 文件名: __init__.py
# 主要功能: 桥接顶层 strategies.ai_traders 下的交易员实现，兼容旧导入。

from .trader_opportunistic import OpportunisticTrader

__all__ = ['OpportunisticTrader']

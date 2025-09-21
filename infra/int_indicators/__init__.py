"""技术指标接口模块 (int_indicators)

定义技术指标计算的核心接口, 包括:
- 指标计算器接口 (IIndicatorCalculator)
- 技术指标接口 (ITechnicalIndicators)

提供统一的技术指标计算抽象.
"""

from .i_indicator_calculator import IIndicatorCalculator
from .i_technical_indicators import ITechnicalIndicators

__all__ = [
    "IIndicatorCalculator",
    "ITechnicalIndicators",
]

"""技术指标计算器实现包

提供统一的技术指标计算接口实现, 包括:
- TechnicalIndicatorCalculator: 基础技术指标计算器
- IndicatorProvider: 高级指标管理和配置
- CachedIndicatorCalculator: 带缓存的指标计算器

使用示例:
    # 基础使用
    calculator = TechnicalIndicatorCalculator()
    config = {"name": "sma", "parameters": {"period": 20}}
    result = calculator.calculate_single_indicator(data, config)

    # 使用指标提供器
    provider = IndicatorProvider(calculator)
    trend_results = provider.calculate_trend_indicators(data)

    # 使用缓存计算器
    cached_calculator = CachedIndicatorCalculator(calculator)
    result = cached_calculator.calculate_single_indicator(data, config)
"""

from .cached_indicator_calculator import CachedIndicatorCalculator
from .indicator_provider import IndicatorProvider
from .technical_indicator_calculator import TechnicalIndicatorCalculator

__all__ = ["CachedIndicatorCalculator", "IndicatorProvider", "TechnicalIndicatorCalculator"]

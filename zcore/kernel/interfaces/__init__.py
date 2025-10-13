"""核心接口层 - 接口定义
接口系统核心模块，为共享核心的各组件提供一致的接口契约。
设计原则：
1. 接口稳定，核心接口保持向后兼容
2. 低耦合，任何组件不依赖特定实现
3. 类型安全，使用抽象类确保契约一致性
4. 组合扩展，通过继承和组合扩展接口功能
"""

from .indicator_calculator import (
    IIndicatorCalculator,
    IIndicatorProvider,
)
from .technical_indicators import (
    ITechnicalIndicators,
    ITechnicalIndicatorsFactory,
)

__all__ = [
    # 指标计算接口
    "IIndicatorCalculator",
    "IIndicatorProvider",
    # 技术指标管理接口
    "ITechnicalIndicators",
    "ITechnicalIndicatorsFactory",
]

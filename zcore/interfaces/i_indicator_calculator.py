"""
文件路径：zcore/interfaces/i_indicator_calculator.py
文件名：i_indicator_calculator.py
文件职责：迁移 shim：保持历史 import surface（zcore.interfaces.i_indicator_calculator），转发到正式 SSOT：
  zcore.kernel.interfaces.indicator_calculator
"""

from zcore.kernel.interfaces.indicator_calculator import IIndicatorCalculator, IIndicatorProvider

__all__ = [
    "IIndicatorCalculator",
    "IIndicatorProvider",
]

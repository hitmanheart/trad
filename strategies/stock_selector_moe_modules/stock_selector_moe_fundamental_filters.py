"""
文件路径：strategies/stock_selector_moe_modules/stock_selector_moe_fundamental_filters.py
文件名：stock_selector_moe_fundamental_filters.py
文件职责：
- 历史命名兼容层：兼容旧 fundamental filter 导入路径；
- 当前 canonical 实现位于 `strategies/stock_selector_modules/stock_selector_fundamental_filters.py`。
"""

from ..stock_selector_modules.stock_selector_fundamental_filters import _fundamental_filter

__all__ = ["_fundamental_filter"]

"""
文件路径：strategies/stock_selector_moe.py
文件名：stock_selector_moe.py
文件职责：
- 历史命名兼容层：兼容旧导入路径；
- 当前正式 canonical 入口已迁至 `strategies/stock_selector.py`；
- 新代码不得继续把本文件当作正式入口。
"""

from .stock_selector import StockSelector, create_stock_selector, generate_trace_id

__all__ = ["StockSelector", "create_stock_selector", "generate_trace_id"]

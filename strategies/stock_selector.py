#!/usr/bin/env python3
"""向后兼容性模块 - 重定向到 stock_selector_moe.py

此文件仅用于向后兼容，所有新代码应直接使用 stock_selector_moe.py
"""

# 导入重命名后的模块中的所有内容
# 保持向后兼容的警告
import warnings

from .stock_selector_moe import StockSelector, create_stock_selector

warnings.warn(
    "stock_selector.py 已重命名为 stock_selector_moe.py，请更新导入语句",
    DeprecationWarning,
    stacklevel=2,
)

__all__ = ["StockSelector", "create_stock_selector"]

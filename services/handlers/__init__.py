#!/usr/bin/env python3
"""
数据处理器模块

提供不同数据类型的处理器实现, 支持下载、验证、缺口分析等功能.
"""

from .fund_data_handler import FundDataHandler
from .index_data_handler import IndexDataHandler
from .news_data_handler import NewsDataHandler
from .stock_data_handler import StockDataHandler

__all__ = ["StockDataHandler", "FundDataHandler", "NewsDataHandler", "IndexDataHandler"]

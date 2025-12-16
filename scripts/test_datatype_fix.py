#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

from share.types import DataType

print("测试 DataType 类型判断方法:")
print(f"  STOCK是股票相关? {DataType.is_stock_related(DataType.STOCK)}")
print(f"  INDEX_DAILY是指数相关? {DataType.is_index_related(DataType.INDEX_DAILY)}")
print(f"  FUND_DATA是资金相关? {DataType.is_fund_related(DataType.FUND_DATA)}")
print(f"  DRAGON_TIGER_LIST是资金相关? {DataType.is_fund_related(DataType.DRAGON_TIGER_LIST)}")
print(f"  SHARE_CAPITAL是股票相关? {DataType.is_stock_related(DataType.SHARE_CAPITAL)}")

#!/usr/bin/env python3
"""验证向后兼容类型删除"""

import sys
from pathlib import Path

from share.types import DataType

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

print("=" * 80)
print("向后兼容类型删除验证")
print("=" * 80)

# 检查已删除的类型
deleted_types = ["MARKET_DATA", "FINANCIAL_DATA"]
print("\n✅ 已删除的类型:")
for type_name in deleted_types:
    try:
        getattr(DataType, type_name)
        print(f"   ❌ {type_name} 仍存在")
        sys.exit(1)
    except AttributeError:
        print(f"   ✅ {type_name} 已删除")

# 检查保留的类型
print("\n📊 当前数据类型统计:")
all_types = DataType.get_all_types()
print(f"   总数: {len(all_types)} 种")

# 核心类型（排除 STOCK）
core_types = [t for t in all_types if t != "stock"]
print(f"   核心类型: {len(core_types)} 种")

# STOCK 类型检查
print("\n⚠️  保留的通用类型:")
try:
    stock_type = DataType.STOCK
    print(f"   - STOCK: '{stock_type.value}' (需要后续分析)")
except AttributeError:
    print("   ✅ STOCK 已删除")

print("\n📋 完整类型列表:")
for dtype in DataType:
    marker = "⚠️ " if dtype.value == "stock" else "   "
    print(f"{marker}- {dtype.name:25} = '{dtype.value}'")

print("\n" + "=" * 80)
print("✅ MARKET_DATA 和 FINANCIAL_DATA 删除完成！")
print("⚠️  STOCK 类型保留，待分析")
print("=" * 80)

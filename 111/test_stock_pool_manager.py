#!/usr/bin/env python3
"""
测试StockPoolManager使用本地数据源
"""

import sys

sys.path.append('/app')

from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager


def test_stock_pool_manager_with_local():
    """测试StockPoolManager使用本地数据源"""
    try:
        print("=== 测试StockPoolManager使用本地数据源 ===")
        
        # 创建DataLoader，使用local数据源
        data_loader = DataLoader(source='local')
        print("DataLoader创建成功，使用数据源: local")
        
        # 创建StockPoolManager
        stock_pool_manager = StockPoolManager()
        stock_pool_manager.set_data_loader(data_loader)
        print("StockPoolManager创建成功并注入DataLoader")
        
        # 测试get_all_stocks方法
        print("\n--- 测试get_all_stocks方法 ---")
        all_stocks = stock_pool_manager.get_all_stocks()
        print(f"get_all_stocks返回股票数量: {len(all_stocks)}")
        if not all_stocks.empty:
            print(f"列名: {list(all_stocks.columns)}")
            print("前5只股票:")
            print(all_stocks.head())
        
        # 测试get_all_stocks_full方法
        print("\n--- 测试get_all_stocks_full方法 ---")
        all_stocks_full = stock_pool_manager.get_all_stocks_full()
        print(f"get_all_stocks_full返回股票数量: {len(all_stocks_full)}")
        if not all_stocks_full.empty:
            print(f"列名: {list(all_stocks_full.columns)}")
            print("前5只股票:")
            print(all_stocks_full.head())
        
        # 验证两个方法返回的数据是否一致
        if len(all_stocks) == len(all_stocks_full):
            print("\n✅ get_all_stocks和get_all_stocks_full返回的股票数量一致")
        else:
            print(f"\n❌ 数量不一致: get_all_stocks={len(all_stocks)}, get_all_stocks_full={len(all_stocks_full)}")
        
        return True
        
    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = test_stock_pool_manager_with_local()
    if success:
        print("\n🎉 测试完成")
    else:
        print("\n💥 测试失败")
        sys.exit(1)

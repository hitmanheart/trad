#!/usr/bin/env python3
"""
测试UniverseResolver的实际执行结果
"""

import sys

sys.path.insert(0, "/app")

from core.logging.log_config import get_logger
from services.universe_resolver import UniverseResolver

logger = get_logger(__name__)


def test_universe_resolver():
    """测试UniverseResolver获取股票数据"""
    try:
        print("=== 测试UniverseResolver ===\n")

        # 创建UniverseResolver实例
        resolver = UniverseResolver()

        # 获取全部股票
        print("1. 获取全部股票数据...")
        stocks = resolver.get_all_stocks()
        print(f"   股票数量: {len(stocks)}")

        if stocks:
            print("   前5只股票:")
            for i, stock in enumerate(stocks[:5]):
                print(f"   {i + 1}. {stock.symbol} - {stock.name} ({stock.exchange})")

        # 获取资产数量汇总
        print("\n2. 获取资产数量汇总...")
        summary = resolver.get_asset_count_summary()
        for key, value in summary.items():
            print(f"   {key}: {value}")

        # 检查StockPoolManager状态
        print("\n3. 检查StockPoolManager状态...")
        if resolver.stock_pool_manager:
            print("   StockPoolManager已初始化")

            # 直接调用get_all_stocks_full
            all_stocks_df = resolver.stock_pool_manager.get_all_stocks_full()
            print(f"   get_all_stocks_full返回数据行数: {len(all_stocks_df)}")

            if not all_stocks_df.empty:
                print(f"   数据列: {list(all_stocks_df.columns)}")
                print("   前3行数据:")
                for i, (_, row) in enumerate(all_stocks_df.head(3).iterrows()):
                    symbol = row.get("code", row.get("symbol", "N/A"))
                    name = row.get("name", "N/A")
                    print(f"     {i + 1}. {symbol} - {name}")

            # 检查DataLoader状态
            if resolver.stock_pool_manager.data_loader:
                print("   DataLoader已初始化")
                try:
                    basic_data = resolver.stock_pool_manager.data_loader.get_stock_basic()
                    print(
                        f"   DataLoader.get_stock_basic()返回数据行数: "
                        f"{len(basic_data) if basic_data is not None else 0}"
                    )
                except Exception as e:
                    print(f"   DataLoader.get_stock_basic()执行失败: {e}")
            else:
                print("   DataLoader未初始化")
        else:
            print("   StockPoolManager未初始化")

    except Exception as e:
        print(f"测试失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    test_universe_resolver()

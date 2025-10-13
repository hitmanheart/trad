#!/usr/bin/env python3
"""
测试UniverseResolver模块
验证股票数据获取和资产统计功�?"""

import sys
import traceback
from pathlib import Path

from zservices.services.asset_universe_service import UniverseResolver

from zinfra.logging.log_config import get_logger

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

logger = get_logger(__name__)


def test_universe_resolver():
    """测试UniverseResolver获取股票数据"""

    try:
        print("=== 测试UniverseResolver ===\n")

        # 创建UniverseResolver实例

        resolver = UniverseResolver()

        # 获取所有股票数�?
        print("1. 获取所有股票数�?..")

        stocks = resolver.get_all_stocks()

        print(f"   股票数量: {len(stocks)}")

        if stocks:
            print("   前几只股�?")

            for i, stock in enumerate(stocks[:5]):
                print(f"   {i + 1}. {stock.symbol} - {stock.name} ({stock.exchange})")

        # 获取资产统计摘要

        print("\n2. 获取资产统计摘要...")

        summary = resolver.get_asset_count_summary()

        for key, value in summary.items():
            print(f"   {key}: {value}")

        # 检查StockPoolManager状�?
        print("\n3. 检查StockPoolManager状�?..")

        if resolver.stock_pool_manager:
            print("   StockPoolManager已初始化")

            # 获取所有股票完整数�?
            all_stocks_df = resolver.stock_pool_manager.get_all_stocks_full()

            print(f"   get_all_stocks_full获取数据条数: {len(all_stocks_df)}")

            if not all_stocks_df.empty:
                print(f"   数据包含�? {list(all_stocks_df.columns)}")

                print("   前几条数�?")

                for i, (_, row) in enumerate(all_stocks_df.head(3).iterrows()):
                    symbol = row.get("code", row.get("symbol", "N/A"))

                    name = row.get("name", "N/A")

                    print(f"     {i + 1}. {symbol} - {name}")

            # 检查DataLoader状�?
            if resolver.stock_pool_manager.data_loader:
                print("   DataLoader已初始化")

                try:
                    basic_data = resolver.stock_pool_manager.data_loader.get_stock_basic()

                    print(
                        f"   DataLoader.get_stock_basic()获取数据条数: "
                        f"{len(basic_data) if basic_data is not None else 0}"
                    )

                except Exception as e:
                    print(f"   DataLoader.get_stock_basic()获取失败: {e}")

            else:
                print("   DataLoader未初始化")

        else:
            print("   StockPoolManager未初始化")

    except Exception as e:
        print(f"测试失败: {e}")

        traceback.print_exc()


if __name__ == "__main__":
    test_universe_resolver()

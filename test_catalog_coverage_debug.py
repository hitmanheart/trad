#!/usr/bin/env python3
"""
调试CatalogService数据覆盖检查的详细脚本
专门测试get_symbol_coverage方法的实际返回结果
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))


def test_catalog_coverage():
    """测试CatalogService的数据覆盖检查功能"""
    print("=== CatalogService数据覆盖调试测试 ===")

    try:
        # 初始化CatalogService
        from core.di.bootstrap import get_initialized_container
        from core.interfaces.data_catalog_service import IDataCatalogService

        container = get_initialized_container()
        catalog_service = container.get(IDataCatalogService)
        print("CatalogService初始化成功")

        # 测试1: 检查catalog中有多少条目
        print("\n1. 检查catalog总体状态:")
        snapshot = catalog_service.get_current_snapshot()
        if not snapshot:
            print("   未找到快照，尝试构建新快照...")
            snapshot = catalog_service.build_snapshot()

        all_entries = snapshot.entries if snapshot else []
        print(f"   总条目数: {len(all_entries)}")

        # 按数据类型分组统计
        type_counts = {}
        for entry in all_entries:
            data_type = entry.data_type
            type_counts[data_type] = type_counts.get(data_type, 0) + 1

        print("   按数据类型统计:")
        for data_type, count in type_counts.items():
            print(f"     {data_type}: {count} 条目")

        # 测试2: 检查股票数据覆盖
        print("\n2. 检查股票数据类型覆盖:")
        stock_entries = catalog_service.get_entries_by_data_type("stock_daily")
        print(f"   stock_daily条目数: {len(stock_entries)}")

        if stock_entries:
            # 获取前5个股票的详细覆盖信息
            unique_symbols = list(set(entry.symbol for entry in stock_entries[:20]))
            print(f"   前20个条目涉及的唯一股票数: {len(unique_symbols)}")

            for _i, symbol in enumerate(unique_symbols[:5]):
                print(f"\n   股票 {symbol} 的覆盖信息:")
                coverage = catalog_service.get_symbol_coverage(
                    symbol=symbol,
                    data_type="stock_daily",
                    start_date="2024-01-01",
                    end_date="2024-12-31",
                )
                print(f"     总文件数: {coverage['total_files']}")
                print(f"     总记录数: {coverage['total_records']}")
                print(f"     文件大小: {coverage['file_size_mb']} MB")
                print(f"     覆盖范围数: {len(coverage['covered_ranges'])}")

                if coverage["covered_ranges"]:
                    print(f"     覆盖范围示例: {coverage['covered_ranges'][:3]}")

        # 测试3: 检查资金数据覆盖
        print("\n3. 检查资金数据类型覆盖:")
        fund_entries = catalog_service.get_entries_by_data_type("fund_flow")
        print(f"   fund_flow条目数: {len(fund_entries)}")

        if fund_entries:
            unique_symbols = list(set(entry.symbol for entry in fund_entries[:10]))
            print(f"   前10个条目涉及的唯一股票数: {len(unique_symbols)}")

            if unique_symbols:
                symbol = unique_symbols[0]
                print(f"\n   资金数据示例 {symbol}:")
                coverage = catalog_service.get_symbol_coverage(
                    symbol=symbol,
                    data_type="fund_flow",
                    start_date="2024-01-01",
                    end_date="2024-12-31",
                )
                print(f"     总文件数: {coverage['total_files']}")
                print(f"     总记录数: {coverage['total_records']}")

        # 测试4: 检查数据类型整体覆盖
        print("\n4. 检查数据类型整体覆盖:")
        stock_coverage = catalog_service.get_data_type_coverage(
            data_type="stock_daily", start_date="2024-01-01", end_date="2024-12-31"
        )
        print("   股票数据整体覆盖:")
        print(f"     涉及股票数: {stock_coverage['symbols_count']}")
        print(f"     总文件数: {stock_coverage['total_files']}")
        print(f"     总记录数: {stock_coverage['total_records']}")

        # 测试5: 检查具体几只知名股票的覆盖情况
        print("\n5. 检查知名股票覆盖情况:")
        test_symbols = ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH", "000858.SZ"]

        for symbol in test_symbols:
            coverage = catalog_service.get_symbol_coverage(
                symbol=symbol,
                data_type="stock_daily",
                start_date="2024-01-01",
                end_date="2024-12-31",
            )
            print(
                f"   {symbol}: 文件数={coverage['total_files']}, 记录数={coverage['total_records']}"
            )

        # 测试6: 检查catalog文件路径和加载状态
        print("\n6. 检查catalog加载状态:")
        print(f"   catalog文件路径: {getattr(catalog_service, 'catalog_file_path', 'N/A')}")
        print(f"   最后更新时间: {getattr(catalog_service, 'last_updated', 'N/A')}")

        # 测试7: 检查是否有空的覆盖结果
        print("\n7. 检查空覆盖结果:")
        empty_coverage = catalog_service.get_symbol_coverage(
            symbol="NONEXISTENT.SZ", data_type="stock_daily"
        )
        print(f"   不存在股票的覆盖结果: {empty_coverage}")

    except Exception as e:
        print(f"测试过程中发生错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    test_catalog_coverage()

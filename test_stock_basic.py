#!/usr/bin/env python3
"""
测试股票基本信息获取
"""

import sys

sys.path.insert(0, "/app")

from pathlib import Path

from trad_data.sources.local.local_loader import LocalLoader


def test_data_paths():
    """测试数据路径"""
    print("=== 测试数据路径 ===")

    # 测试不同的数据路径
    paths_to_test = [
        "/app/trad_data/unified/raw",
        "/app/data/trad_data/unified/raw",
        "./trad_data/unified/raw",
        "./data/trad_data/unified/raw",
    ]

    for path_str in paths_to_test:
        path = Path(path_str)
        stock_daily_dir = path / "stock" / "daily"
        print(f"路径: {path}")
        print(f"  存在: {path.exists()}")
        print(f"  股票日线目录: {stock_daily_dir}")
        print(f"  股票日线目录存在: {stock_daily_dir.exists()}")
        if stock_daily_dir.exists():
            csv_files = list(stock_daily_dir.glob("*.csv"))
            print(f"  CSV文件数量: {len(csv_files)}")
            if csv_files:
                print(f"  示例文件: {csv_files[0].name}")
        print()


def test_local_loader_with_different_paths():
    """测试不同路径下的LocalLoader"""
    print("=== 测试LocalLoader ===")

    # 测试不同的数据根路径
    data_roots = ["/app/data/trad_data/unified/raw", "/app/trad_data/unified/raw"]

    for data_root in data_roots:
        print(f"\n测试数据根路径: {data_root}")
        try:
            loader = LocalLoader(data_root=data_root)
            stock_basic = loader.get_stock_basic()

            if stock_basic is not None and not stock_basic.empty:
                print(f"✅ 成功获取{len(stock_basic)}只股票信息")
                print("前5只股票:")
                for i, (_, row) in enumerate(stock_basic.head().iterrows()):
                    print(f"  {i + 1}. {row['symbol']} - {row['name']}")
                return stock_basic
            else:
                print("❌ 获取股票信息为空")

        except Exception as e:
            print(f"❌ LocalLoader失败: {e}")

    return None


def test_stock_pool_manager():
    """测试StockPoolManager"""
    print("\n=== 测试StockPoolManager ===")

    try:
        from config.unified_config import UnifiedConfigManager
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        # 使用工厂类创建正确配置的StockPoolManager
        config_manager = UnifiedConfigManager()
        factory = StockPoolManagerFactory.get_instance()
        stock_pool_manager = factory.get_stock_pool_manager(config_manager)

        print("测试get_all_stocks方法...")
        all_stocks = stock_pool_manager.get_all_stocks()

        if all_stocks is not None and not all_stocks.empty:
            print(f"✅ StockPoolManager成功获取{len(all_stocks)}只股票")
            return all_stocks
        else:
            print("❌ StockPoolManager获取股票信息为空")

    except Exception as e:
        print(f"❌ StockPoolManager失败: {e}")
        import traceback

        traceback.print_exc()

    return None


def main():
    """主函数"""
    print("开始测试股票基本信息获取...\n")

    # 1. 测试数据路径
    test_data_paths()

    # 2. 测试LocalLoader
    stock_basic = test_local_loader_with_different_paths()

    # 3. 测试StockPoolManager
    if stock_basic is None:
        print("LocalLoader失败，测试StockPoolManager...")
        stock_basic = test_stock_pool_manager()

    # 4. 总结
    print("\n=== 测试总结 ===")
    if stock_basic is not None and not stock_basic.empty:
        print(f"✅ 成功获取股票基本信息，共{len(stock_basic)}只股票")
        print("现在可以进行缺口分析了")
    else:
        print("❌ 无法获取股票基本信息，需要检查数据路径或数据源配置")


if __name__ == "__main__":
    main()

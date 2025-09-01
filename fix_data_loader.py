#!/usr/bin/env python3
"""修复DataUpdateService中的data_loader引用问题"""

import sys

sys.path.insert(0, "/app")


def fix_data_loader_issue():
    """修复DataSourceManager缺少data_loader属性的问题"""
    try:
        from config.config_manager import ConfigManager
        from trad_data.loader.data_source_manager import DataSourceManager

        print("=== 修复DataUpdateService问题 ===")

        # 检查DataSourceManager是否有data_loader属性
        cm = ConfigManager()
        dsm = DataSourceManager(cm)

        print(f"DataSourceManager属性: {[attr for attr in dir(dsm) if not attr.startswith('_')]}")

        # 检查是否有get_loader方法
        has_get_loader = hasattr(dsm, "get_loader")
        print(f"DataSourceManager有get_loader方法: {has_get_loader}")

        if has_get_loader:
            loader = dsm.get_loader("tushare")
            print(f"获取到的加载器: {type(loader)}")

            # 检查加载器是否有load_data_with_fallback方法
            if loader and hasattr(loader, "load_data_with_fallback"):
                print("✓ 加载器有load_data_with_fallback方法")
            else:
                print("✗ 加载器缺少load_data_with_fallback方法")

        return True

    except Exception as e:
        print(f"修复失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_data_download():
    """测试数据下载"""
    try:
        from config.config_manager import ConfigManager
        from trad_data.loader.data_source_manager import DataSourceManager

        cm = ConfigManager()
        dsm = DataSourceManager(cm)

        # 获取股票池
        stocks = dsm.get_stock_pool()
        print(f"股票池数量: {len(stocks)}")

        # 测试单个股票下载
        if len(stocks) > 0:
            test_stock = stocks[0]
            print(f"测试股票: {test_stock}")

            loader = dsm.get_loader("tushare")
            if loader:
                df = loader.load_stock_daily(test_stock, "2024-01-01", "2024-01-03")
                print(f"下载数据行数: {len(df) if df is not None else 0}")
                return True

    except Exception as e:
        print(f"测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("=== 数据加载器问题诊断 ===")
    fix_data_loader_issue()
    test_data_download()

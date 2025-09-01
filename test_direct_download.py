#!/usr/bin/env python3
"""
直接测试数据源功能
"""

import sys

# 添加项目根目录到Python路径
sys.path.insert(0, "/app")

from trad_data.sources.akshare.akshare_loader import AkshareLoader
from trad_data.sources.baostock.baostock_loader import BaostockLoader
from trad_data.sources.tushare.tushare_loader import TushareLoader


def test_tushare_direct():
    """直接测试tushare"""
    print("=== 测试 Tushare 数据源 ===")
    try:
        loader = TushareLoader()
        df = loader.load_stock_daily("000001.SZ", "20241201", "20241231")
        if df is not None and not df.empty:
            print(f"✅ Tushare 成功: {len(df)} 条数据")
            print(f"  数据范围: {df['trade_date'].min()} - {df['trade_date'].max()}")
            print("  前3行:")
            print(df[["trade_date", "open", "high", "low", "close", "volume"]].head(3))
            return True
        else:
            print("❌ Tushare 返回空数据")
            return False
    except Exception as e:
        print(f"❌ Tushare 失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_baostock_direct():
    """直接测试baostock"""
    print("\n=== 测试 Baostock 数据源 ===")
    try:
        loader = BaostockLoader()
        df = loader.load_stock_daily("000001.SZ", "2024-12-01", "2024-12-31", adjust="3")
        if df is not None and not df.empty:
            print(f"✅ Baostock 成功: {len(df)} 条数据")
            print(f"  数据范围: {df['trade_date'].min()} - {df['trade_date'].max()}")
            print("  前3行:")
            print(df[["trade_date", "open", "high", "low", "close", "volume"]].head(3))
            return True
        else:
            print("❌ Baostock 返回空数据")
            return False
    except Exception as e:
        print(f"❌ Baostock 失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_akshare_direct():
    """直接测试akshare"""
    print("\n=== 测试 Akshare 数据源 ===")
    try:
        loader = AkshareLoader()
        df = loader.load_stock_daily("000001", "2024-12-01", "2024-12-31")
        if df is not None and not df.empty:
            print(f"✅ Akshare 成功: {len(df)} 条数据")
            print(f"  数据范围: {df['trade_date'].min()} - {df['trade_date'].max()}")
            print("  前3行:")
            print(df[["trade_date", "open", "high", "low", "close", "volume"]].head(3))
            return True
        else:
            print("❌ Akshare 返回空数据")
            return False
    except Exception as e:
        print(f"❌ Akshare 失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    print("开始直接数据源测试...")

    results = []
    results.append(("Tushare", test_tushare_direct()))
    results.append(("Baostock", test_baostock_direct()))
    results.append(("Akshare", test_akshare_direct()))

    print("\n=== 测试结果汇总 ===")
    for name, success in results:
        status = "✅ 成功" if success else "❌ 失败"
        print(f"{name}: {status}")

    successful = [name for name, success in results if success]
    if successful:
        print(f"\n🎉 可用数据源: {', '.join(successful)}")
    else:
        print("\n⚠️  所有数据源都不可用")


if __name__ == "__main__":
    main()

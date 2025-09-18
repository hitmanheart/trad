#!/usr/bin/env python3
"""
测试股票基础信息重复获取问题
"""

import logging
import time

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)


def test_stock_basic_repeat():
    """测试股票基础信息是否重复获取"""
    print("=== 测试股票基础信息重复获取问题 ===\n")

    try:
        from trad_data.loader.data_loader import DataLoader
        from trad_data.stock_pool_manager import StockPoolManager

        # 创建实例
        data_loader = DataLoader()
        stock_pool_manager = StockPoolManager()
        stock_pool_manager.set_data_loader(data_loader)

        print("=== 第一次调用 get_all_stocks ===")
        start_time = time.time()
        stocks1 = stock_pool_manager.get_all_stocks()
        first_call_time = time.time() - start_time
        print(f"第一次获取到 {len(stocks1) if stocks1 is not None else 0} 只股票")
        print(f"第一次调用耗时: {first_call_time:.2f} 秒\n")

        print("=== 第二次调用 get_all_stocks ===")
        start_time = time.time()
        stocks2 = stock_pool_manager.get_all_stocks()
        second_call_time = time.time() - start_time
        print(f"第二次获取到 {len(stocks2) if stocks2 is not None else 0} 只股票")
        print(f"第二次调用耗时: {second_call_time:.2f} 秒\n")

        # 分析结果
        if first_call_time > 0 and second_call_time > 0:
            if second_call_time < first_call_time * 0.1:  # 如果第二次调用时间明显更短
                print("✅ 可能存在缓存机制，第二次调用明显更快")
            else:
                print("⚠️  第二次调用时间与第一次相近，可能存在重复获取")

        return True

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_data_baseline_service():
    """测试数据基准服务的股票信息获取"""
    print("\n=== 测试数据基准服务股票信息获取 ===\n")

    try:
        from services.data_baseline_service import DataBaselineService

        # 创建服务实例
        baseline_service = DataBaselineService()

        print("=== 第一次调用 _get_all_stocks_with_lifecycle ===")
        start_time = time.time()
        stocks1 = baseline_service._get_all_stocks_with_lifecycle()
        first_call_time = time.time() - start_time
        print(f"第一次获取到 {len(stocks1)} 只股票生命周期信息")
        print(f"第一次调用耗时: {first_call_time:.2f} 秒\n")

        print("=== 第二次调用 _get_all_stocks_with_lifecycle ===")
        start_time = time.time()
        stocks2 = baseline_service._get_all_stocks_with_lifecycle()
        second_call_time = time.time() - start_time
        print(f"第二次获取到 {len(stocks2)} 只股票生命周期信息")
        print(f"第二次调用耗时: {second_call_time:.2f} 秒\n")

        # 分析结果
        if first_call_time > 0 and second_call_time > 0:
            speedup = first_call_time / second_call_time if second_call_time > 0 else float("inf")
            print(f"性能提升: {speedup:.1f}x 倍")
            if speedup > 5:
                print("✅ 存在有效的缓存机制")
            else:
                print("⚠️  缓存效果不明显，可能存在重复获取")

        return True

    except Exception as e:
        print(f"❌ 数据基准服务测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("开始测试股票基础信息重复获取问题...\n")

    # 测试股票池管理器
    success1 = test_stock_basic_repeat()

    # 测试数据基准服务
    success2 = test_data_baseline_service()

    print("\n=== 测试总结 ===")
    if success1 and success2:
        print("✅ 所有测试完成")
    else:
        print("❌ 部分测试失败")

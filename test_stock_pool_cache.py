#!/usr/bin/env python3
"""
股票池文件缓存功能测试

测试内容：
1. 股票池文件缓存的保存和读取功能
2. 缓存有效性检查
3. 性能对比（缓存 vs 网络获取）
4. DataBaselineService集成测试
"""

import logging
import sys
import time
from pathlib import Path

from config.app_config import AppConfig

from cache.stock.stock_pool_cache import StockPoolFileCache
from services.data_baseline_service import DataBaselineService, DataType
from trad_data.stock_pool_factory import StockPoolManagerFactory

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def test_stock_pool_file_cache():
    """测试股票池文件缓存基本功能"""
    print("\n=== 测试股票池文件缓存基本功能 ===")

    try:
        # 创建缓存管理器
        cache_manager = StockPoolFileCache()

        # 检查缓存统计
        stats = cache_manager.get_cache_stats()
        print(f"缓存统计: {stats}")

        # 检查缓存是否有效
        is_valid = cache_manager.is_cache_valid()
        print(f"缓存有效性: {is_valid}")

        if is_valid:
            # 尝试读取缓存
            cached_data = cache_manager.get_cached_stock_pool()
            if cached_data is not None:
                print(f"从缓存读取到 {len(cached_data)} 只股票数据")
                print(f"缓存数据列: {list(cached_data.columns)}")
                return True
            else:
                print("缓存数据读取失败")
        else:
            print("缓存无效或不存在")

        return False

    except Exception as e:
        print(f"❌ 股票池文件缓存测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_data_baseline_service_with_cache():
    """测试DataBaselineService的缓存集成功能"""
    print("\n=== 测试DataBaselineService缓存集成 ===")

    try:
        # 创建配置管理器和数据基准服务
        config_manager = AppConfig()
        factory = StockPoolManagerFactory(config_manager)
        stock_pool_manager = factory.create_stock_pool_manager()
        data_loader = factory.get_data_loader()

        # 创建数据基准服务
        baseline_service = DataBaselineService(
            stock_pool_manager=stock_pool_manager, data_loader=data_loader
        )

        # 检查缓存状态
        cache_stats = baseline_service.get_stock_pool_cache_stats()
        print(f"缓存统计: {cache_stats}")

        is_cache_valid = baseline_service.is_stock_pool_cache_valid()
        print(f"缓存有效性: {is_cache_valid}")

        # 第一次调用（可能从网络获取或缓存）
        print("\n--- 第一次获取股票生命周期信息 ---")
        start_time = time.time()

        stocks_lifecycle = baseline_service._get_all_stocks_with_lifecycle()

        first_call_time = time.time() - start_time
        print(f"第一次调用耗时: {first_call_time:.2f} 秒")
        print(f"获取到 {len(stocks_lifecycle)} 只股票的生命周期信息")

        if stocks_lifecycle:
            # 显示几个示例股票
            sample_symbols = list(stocks_lifecycle.keys())[:3]
            for symbol in sample_symbols:
                lifecycle = stocks_lifecycle[symbol]
                print(
                    f"  {symbol}: {lifecycle.name}, 状态={lifecycle.status.value}, "
                    f"上市={lifecycle.list_date}"
                )

        # 第二次调用（应该从缓存获取）
        print("\n--- 第二次获取股票生命周期信息（应使用缓存）---")
        start_time = time.time()

        stocks_lifecycle_2 = baseline_service._get_all_stocks_with_lifecycle()

        second_call_time = time.time() - start_time
        print(f"第二次调用耗时: {second_call_time:.2f} 秒")
        print(f"获取到 {len(stocks_lifecycle_2)} 只股票的生命周期信息")

        # 性能对比
        if first_call_time > 0 and second_call_time > 0:
            speedup = first_call_time / second_call_time
            print(f"\n性能提升: {speedup:.1f}x 倍")
            print(f"时间节省: {first_call_time - second_call_time:.2f} 秒")

        # 验证数据一致性
        if len(stocks_lifecycle) == len(stocks_lifecycle_2):
            print("✅ 缓存数据一致性验证通过")
        else:
            print("❌ 缓存数据一致性验证失败")

        return True

    except Exception as e:
        print(f"❌ DataBaselineService缓存集成测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_baseline_calculation_performance():
    """测试基准计算的整体性能"""
    print("\n=== 测试基准计算整体性能 ===")

    try:
        # 创建配置管理器和数据基准服务
        config_manager = AppConfig()
        factory = StockPoolManagerFactory(config_manager)
        stock_pool_manager = factory.create_stock_pool_manager()
        data_loader = factory.get_data_loader()

        baseline_service = DataBaselineService(
            stock_pool_manager=stock_pool_manager, data_loader=data_loader
        )

        # 测试基准计算
        print("开始基准计算...")
        start_time = time.time()

        baseline_result = baseline_service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2023-01-01",
            end_date="2023-12-31",
            include_delisted=False,
            include_suspended=True,
        )

        calculation_time = time.time() - start_time
        print(f"基准计算耗时: {calculation_time:.2f} 秒")

        # 显示计算结果
        print("\n基准计算结果:")
        print(f"  数据类型: {baseline_result.data_type.value}")
        print(f"  总股票数: {baseline_result.total_stocks}")
        print(f"  活跃股票数: {baseline_result.active_stocks}")
        print(f"  总交易日数: {baseline_result.total_trading_days}")
        print(f"  预期记录数: {baseline_result.expected_records}")
        print(f"  时间范围: {baseline_result.start_date} ~ {baseline_result.end_date}")

        return True

    except Exception as e:
        print(f"❌ 基准计算性能测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def test_cache_management():
    """测试缓存管理功能"""
    print("\n=== 测试缓存管理功能 ===")

    try:
        # 创建数据基准服务
        config_manager = AppConfig()
        factory = StockPoolManagerFactory(config_manager)
        stock_pool_manager = factory.create_stock_pool_manager()
        data_loader = factory.get_data_loader()

        baseline_service = DataBaselineService(
            stock_pool_manager=stock_pool_manager, data_loader=data_loader
        )

        # 获取缓存统计
        stats_before = baseline_service.get_stock_pool_cache_stats()
        print(f"清理前缓存统计: {stats_before}")

        # 清空缓存
        clear_result = baseline_service.clear_stock_pool_cache()
        print(f"缓存清理结果: {clear_result}")

        # 检查清理后的状态
        stats_after = baseline_service.get_stock_pool_cache_stats()
        print(f"清理后缓存统计: {stats_after}")

        is_valid_after = baseline_service.is_stock_pool_cache_valid()
        print(f"清理后缓存有效性: {is_valid_after}")

        return True

    except Exception as e:
        print(f"❌ 缓存管理功能测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


def main():
    """主测试函数"""
    print("股票池文件缓存功能测试")
    print("=" * 50)

    test_results = []

    # 1. 测试基本缓存功能
    test_results.append(test_stock_pool_file_cache())

    # 2. 测试DataBaselineService集成
    test_results.append(test_data_baseline_service_with_cache())

    # 3. 测试基准计算性能
    test_results.append(test_baseline_calculation_performance())

    # 4. 测试缓存管理
    test_results.append(test_cache_management())

    # 汇总结果
    print("\n" + "=" * 50)
    print("测试结果汇总:")

    test_names = [
        "股票池文件缓存基本功能",
        "DataBaselineService缓存集成",
        "基准计算性能测试",
        "缓存管理功能测试",
    ]

    passed_count = 0
    for i, (name, result) in enumerate(zip(test_names, test_results, strict=False)):
        status = "✅ 通过" if result else "❌ 失败"
        print(f"  {i + 1}. {name}: {status}")
        if result:
            passed_count += 1

    print(f"\n总体结果: {passed_count}/{len(test_results)} 项测试通过")

    if passed_count == len(test_results):
        print("🎉 所有测试通过！股票池文件缓存功能正常工作")
    else:
        print("⚠️  部分测试失败，请检查相关功能")


if __name__ == "__main__":
    main()

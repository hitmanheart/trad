#!/usr/bin/env python3
"""
测试基准数据类型转换问题
"""

import sys

sys.path.append("/app")

from datetime import datetime, timedelta

from services.gap_analysis_service import GapAnalysisService
from trad_data.data_type_definitions import DataType


def test_data_type_conversion():
    """测试数据类型转换"""
    print("=== 数据类型转换测试 ===")

    # 测试DataType枚举
    print(f"DataType.STOCK: {DataType.STOCK}")
    print(f"DataType.STOCK.value: {DataType.STOCK.value}")
    print(f"DataType.FUND_DATA: {DataType.FUND_DATA}")
    print(f"DataType.FUND_DATA.value: {DataType.FUND_DATA.value}")
    print(f"DataType.INDEX_DAILY: {DataType.INDEX_DAILY}")
    print(f"DataType.INDEX_DAILY.value: {DataType.INDEX_DAILY.value}")

    # 测试字符串到枚举的转换
    print("\n--- 字符串到枚举转换测试 ---")
    test_values = ["stock", "fund_data", "index_daily"]

    for value in test_values:
        try:
            data_type = DataType(value)
            print(f"✓ '{value}' -> {data_type} (成功)")
        except ValueError as e:
            print(f"✗ '{value}' -> 转换失败: {e}")

    # 测试GapAnalysisService的转换方法
    print("\n--- GapAnalysisService转换方法测试 ---")
    try:
        gap_service = GapAnalysisService()

        test_types = [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]

        for data_type in test_types:
            try:
                # 转换到基准数据类型
                baseline_type_str = gap_service._convert_to_baseline_data_type(data_type)
                print(f"步骤1: {data_type} -> '{baseline_type_str}'")

                # 转换回DataType枚举
                baseline_data_type = DataType(baseline_type_str)
                print(f"步骤2: '{baseline_type_str}' -> {baseline_data_type}")

                # 验证是否一致
                if baseline_data_type == data_type:
                    print(f"✓ 转换一致: {data_type}")
                else:
                    print(f"✗ 转换不一致: {data_type} != {baseline_data_type}")

            except Exception as e:
                print(f"✗ 转换失败 {data_type}: {e}")
                import traceback

                traceback.print_exc()

    except Exception as e:
        print(f"✗ GapAnalysisService初始化失败: {e}")
        import traceback

        traceback.print_exc()


def test_baseline_service_call():
    """测试基准服务调用"""
    print("\n=== 基准服务调用测试 ===")

    try:
        from services.data_baseline_service import get_data_baseline_service

        baseline_service = get_data_baseline_service()
        print("✓ 基准服务初始化成功")

        # 测试不同的数据类型
        test_types = [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]

        for data_type in test_types:
            print(f"\n--- 测试数据类型: {data_type} ---")

            try:
                end_date = datetime.now().date()
                start_date = end_date - timedelta(days=3)

                print("调用参数:")
                print(f"  data_type: {data_type} (类型: {type(data_type)})")
                print(f"  start_date: {start_date.strftime('%Y-%m-%d')}")
                print(f"  end_date: {end_date.strftime('%Y-%m-%d')}")

                result = baseline_service.calculate_baseline(
                    data_type=data_type,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=end_date.strftime("%Y-%m-%d"),
                    include_delisted=True,
                    include_suspended=True,
                )

                print("✓ 基准计算成功")
                print(f"  结果类型: {type(result)}")
                print(f"  总股票数: {result.total_stocks}")
                print(f"  活跃股票数: {result.active_stocks}")
                print(f"  预期记录数: {result.expected_records}")

            except Exception as e:
                print(f"✗ 基准计算失败: {e}")
                print(f"错误类型: {type(e).__name__}")
                import traceback

                traceback.print_exc()

    except Exception as e:
        print(f"✗ 基准服务初始化失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    test_data_type_conversion()
    test_baseline_service_call()
    print("\n=== 测试完成 ===")

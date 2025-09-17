#!/usr/bin/env python3
"""
简化的基准数据计算测试
"""

import sys

sys.path.append("/app")

from datetime import datetime, timedelta

from trad_data.data_type_definitions import DataType


def test_baseline_calculation_simple():
    """简化的基准数据计算测试"""
    print("=== 简化基准数据计算测试 ===")

    try:
        from services.data_baseline_service import get_data_baseline_service

        # 获取基准服务
        baseline_service = get_data_baseline_service()
        print("✓ 基准服务初始化成功")

        # 测试DataType.STOCK
        print("\n--- 测试DataType.STOCK ---")
        print(f"DataType.STOCK: {DataType.STOCK}")
        print(f"DataType.STOCK.value: {DataType.STOCK.value}")
        print(f"type(DataType.STOCK): {type(DataType.STOCK)}")

        # 准备参数
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=3)

        print("\n调用参数:")
        print(f"  data_type: {DataType.STOCK}")
        print(f"  start_date: {start_date.strftime('%Y-%m-%d')}")
        print(f"  end_date: {end_date.strftime('%Y-%m-%d')}")

        # 调用基准计算
        result = baseline_service.calculate_baseline(
            data_type=DataType.STOCK,
            start_date=start_date.strftime("%Y-%m-%d"),
            end_date=end_date.strftime("%Y-%m-%d"),
            include_delisted=True,
            include_suspended=True,
        )

        print("\n✓ 基准计算成功!")
        print(f"  结果类型: {type(result)}")
        print(f"  数据类型: {result.data_type}")
        print(f"  总股票数: {result.total_stocks}")
        print(f"  活跃股票数: {result.active_stocks}")
        print(f"  预期记录数: {result.expected_records}")
        print(f"  交易日数: {result.total_trading_days}")

        # 测试结果访问方式
        print("\n--- 测试结果访问方式 ---")

        # 属性访问
        print(f"属性访问 - stock_details: {len(result.stock_details)}个股票")

        # get方法访问
        symbols_via_get = result.get("symbols", [])
        print(f"get方法访问 - symbols: {len(symbols_via_get)}个股票")

        # to_dict方法
        result_dict = result.to_dict()
        print(f"to_dict方法 - symbols: {len(result_dict.get('symbols', []))}个股票")

        return True

    except Exception as e:
        print(f"✗ 测试失败: {e}")
        print(f"错误类型: {type(e).__name__}")
        import traceback

        traceback.print_exc()
        return False


def test_gap_service_conversion():
    """测试缺口分析服务的数据类型转换"""
    print("\n=== 缺口分析服务转换测试 ===")

    try:
        from services.gap_analysis_service import GapAnalysisService

        gap_service = GapAnalysisService()
        print("✓ 缺口分析服务初始化成功")

        # 测试转换方法
        test_type = DataType.STOCK
        print(f"\n原始类型: {test_type} (值: {test_type.value})")

        # 步骤1: 转换到基准数据类型字符串
        baseline_type_str = gap_service._convert_to_baseline_data_type(test_type)
        print(f"转换后字符串: '{baseline_type_str}'")

        # 步骤2: 字符串转换回DataType枚举
        baseline_data_type = DataType(baseline_type_str)
        print(f"转换回枚举: {baseline_data_type}")

        # 验证一致性
        if baseline_data_type == test_type:
            print("✓ 转换一致")
            return True
        else:
            print(f"✗ 转换不一致: {test_type} != {baseline_data_type}")
            return False

    except Exception as e:
        print(f"✗ 转换测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    success1 = test_baseline_calculation_simple()
    success2 = test_gap_service_conversion()

    print("\n=== 测试总结 ===")
    print(f"基准计算测试: {'✓ 成功' if success1 else '✗ 失败'}")
    print(f"类型转换测试: {'✓ 成功' if success2 else '✗ 失败'}")

    if success1 and success2:
        print("\n🎉 所有测试通过！基准数据计算功能正常。")
    else:
        print("\n❌ 存在问题，需要进一步调查。")

#!/usr/bin/env python3
"""
临时脚本：检查系统口径统计
"""

import sys

sys.path.insert(0, "/app")


from datetime import datetime, timedelta

from services.gap_analysis_service import get_gap_analysis_service
from services.unified_data_status_service import unified_data_status_service


def main():
    print("=== 系统口径统计检查 ===")

    try:
        # 获取统一数据状态服务
        status_service = unified_data_status_service
        print("✅ UnifiedDataStatusService初始化成功")

        # 获取缺口分析服务
        gap_service = get_gap_analysis_service()
        print("✅ GapAnalysisService初始化成功")

        # 设置3年时间窗口
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=3 * 365)

        print("\n=== 时间窗口 ===")
        print(f"开始日期: {start_date}")
        print(f"结束日期: {end_date}")

        # 获取快速状态 - 需要提供股票代码列表
        print("\n=== 快速状态检查 ===")
        test_symbols = ["000001", "000002", "000004"]  # 使用实际存在的股票代码
        quick_status = status_service.get_quick_status(
            symbols=test_symbols, data_type="stock_daily"
        )
        print(f"快速状态结果类型: {type(quick_status)}")
        print(f"状态级别: {quick_status.status_level}")
        print(f"状态消息: {quick_status.message}")
        print(f"总股票数: {quick_status.total_symbols}")
        print(f"有缺口股票数: {quick_status.symbols_with_gaps}")
        print(f"总缺失天数: {quick_status.total_missing_days}")

        # 检查缺口信息
        if hasattr(quick_status, "gaps") and quick_status.gaps:
            print("\n=== 缺口详情（前3个）===")
            for i, gap in enumerate(quick_status.gaps[:3]):
                print(f"缺口{i + 1}类型: {type(gap)}")
                if hasattr(gap, "get"):
                    print("  - 这是字典类型，有get方法")
                    print(f"  - 股票代码: {gap.get('symbol', 'N/A')}")
                    print(f"  - 开始日期: {gap.get('start_date', 'N/A')}")
                    print(f"  - 结束日期: {gap.get('end_date', 'N/A')}")
                else:
                    print("  - 这是对象类型，无get方法")
                    if hasattr(gap, "symbol"):
                        print(f"  - 股票代码: {gap.symbol}")
                    if hasattr(gap, "start_date"):
                        print(f"  - 开始日期: {gap.start_date}")
                    if hasattr(gap, "end_date"):
                        print(f"  - 结束日期: {gap.end_date}")

        # 直接调用缺口分析服务
        print("\n=== 直接缺口分析 ===")
        from trad_data.data_type_definitions import DataType

        gap_result = gap_service.analyze_gaps(
            symbols=test_symbols, data_type=DataType.STOCK, use_full_market=False
        )

        print(f"缺口分析结果类型: {type(gap_result)}")
        if hasattr(gap_result, "gaps"):
            print(f"直接分析缺口数量: {len(gap_result.gaps)}")

            # 按数据类型分组统计
            gap_by_type = {}
            for gap in gap_result.gaps:
                data_type = getattr(gap, "data_type", "unknown")
                if data_type not in gap_by_type:
                    gap_by_type[data_type] = 0
                gap_by_type[data_type] += 1

            print("按数据类型分组:")
            for data_type, count in gap_by_type.items():
                print(f"  - {data_type}: {count}个缺口")

    except Exception as e:
        print(f"❌ 检查失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()

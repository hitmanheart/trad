#!/usr/bin/env python3
"""
修复脚本：统一GapInfo对象到字典的转换
解决UI层'GapInfo object has no attribute get'错误
"""

import sys

sys.path.insert(0, "/app")


from services.gap_analysis_service import get_gap_analysis_service
from services.unified_data_status_service import unified_data_status_service
from trad_data.data_type_definitions import DataType


def convert_gap_to_dict(gap):
    """
    统一将GapInfo对象或DataGapInfo对象转换为字典格式
    """
    if isinstance(gap, dict):
        # 已经是字典，直接返回
        return gap

    # 处理GapInfo对象（来自GapAnalysisService）
    if hasattr(gap, "symbol") and hasattr(gap, "start_date"):
        return {
            "symbol": getattr(gap, "symbol", "N/A"),
            "start_date": str(getattr(gap, "start_date", "N/A")),
            "end_date": str(getattr(gap, "end_date", "N/A")),
            "missing_days": getattr(gap, "gap_days", getattr(gap, "missing_days", 0)),
            "priority": getattr(gap, "priority", "medium"),
            "data_type": getattr(gap, "data_type", "unknown"),
        }

    # 处理DataGapInfo对象（来自UnifiedDataStatusService）
    if hasattr(gap, "to_dict"):
        return gap.to_dict()

    # 未知类型，尝试提取基本属性
    result = {}
    for attr in ["symbol", "start_date", "end_date", "missing_days", "priority", "data_type"]:
        if hasattr(gap, attr):
            value = getattr(gap, attr)
            if attr in ["start_date", "end_date"]:
                result[attr] = str(value)
            else:
                result[attr] = value
        else:
            result[attr] = (
                "N/A"
                if attr in ["symbol", "start_date", "end_date", "priority", "data_type"]
                else 0
            )

    return result


def test_conversion():
    """
    测试转换功能
    """
    print("=== 测试GapInfo对象到字典的转换 ===")

    try:
        # 获取服务实例
        status_service = unified_data_status_service
        gap_service = get_gap_analysis_service()

        # 测试股票代码
        test_symbols = ["000001", "000002", "000004"]

        print("\n1. 测试UnifiedDataStatusService的转换:")

        # 获取状态信息
        status_info = status_service.get_quick_status(
            symbols=test_symbols, data_type="stock_daily", use_cache=False
        )

        if hasattr(status_info, "gaps") and status_info.gaps:
            print(f"原始缺口数量: {len(status_info.gaps)}")
            print(f"第一个缺口类型: {type(status_info.gaps[0])}")

            # 转换为字典
            converted_gaps = [convert_gap_to_dict(gap) for gap in status_info.gaps]
            print(f"转换后缺口数量: {len(converted_gaps)}")
            print(f"第一个转换后缺口类型: {type(converted_gaps[0])}")

            # 测试UI层调用
            first_converted = converted_gaps[0]
            print(f"✅ 转换后可以使用.get(): symbol = {first_converted.get('symbol', 'N/A')}")
            print(
                f"✅ 转换后可以使用.get(): start_date = {first_converted.get('start_date', 'N/A')}"
            )
            print(
                f"✅ 转换后可以使用.get(): missing_days = {first_converted.get('missing_days', 0)}"
            )

            # 显示完整的转换结果
            print(f"\n完整转换结果示例: {first_converted}")

        print("\n2. 测试GapAnalysisService的转换:")

        # 直接获取缺口分析结果
        gap_result = gap_service.analyze_gaps(
            symbols=test_symbols, data_type=DataType.STOCK, use_full_market=False
        )

        if hasattr(gap_result, "gaps") and gap_result.gaps:
            print(f"原始缺口数量: {len(gap_result.gaps)}")
            print(f"第一个缺口类型: {type(gap_result.gaps[0])}")

            # 转换为字典
            converted_gaps = [convert_gap_to_dict(gap) for gap in gap_result.gaps]
            print(f"转换后缺口数量: {len(converted_gaps)}")
            print(f"第一个转换后缺口类型: {type(converted_gaps[0])}")

            # 测试UI层调用
            first_converted = converted_gaps[0]
            print(f"✅ 转换后可以使用.get(): symbol = {first_converted.get('symbol', 'N/A')}")
            print(
                f"✅ 转换后可以使用.get(): start_date = {first_converted.get('start_date', 'N/A')}"
            )
            print(
                f"✅ 转换后可以使用.get(): missing_days = {first_converted.get('missing_days', 0)}"
            )

            # 显示完整的转换结果
            print(f"\n完整转换结果示例: {first_converted}")

        print("\n=== 转换测试成功 ===")
        print("转换函数可以统一处理GapInfo和DataGapInfo对象，输出UI层兼容的字典格式")

    except Exception as e:
        print(f"❌ 转换测试失败: {e}")
        import traceback

        traceback.print_exc()


def create_ui_compatible_gaps_converter():
    """
    创建UI兼容的缺口转换器代码
    """
    converter_code = '''
def convert_gaps_to_ui_format(gaps):
    """
    将GapInfo对象列表转换为UI层兼容的字典列表

    Args:
        gaps: GapInfo对象列表或DataGapInfo对象列表

    Returns:
        List[Dict]: UI层兼容的字典列表
    """
    if not gaps:
        return []

    converted_gaps = []
    for gap in gaps:
        if isinstance(gap, dict):
            # 已经是字典，直接添加
            converted_gaps.append(gap)
        elif hasattr(gap, 'to_dict'):
            # DataGapInfo对象，使用to_dict方法
            converted_gaps.append(gap.to_dict())
        elif hasattr(gap, 'symbol') and hasattr(gap, 'start_date'):
            # GapInfo对象，手动转换
            converted_gaps.append({
                'symbol': getattr(gap, 'symbol', 'N/A'),
                'start_date': str(getattr(gap, 'start_date', 'N/A')),
                'end_date': str(getattr(gap, 'end_date', 'N/A')),
                'missing_days': getattr(gap, 'gap_days', getattr(gap, 'missing_days', 0)),
                'priority': getattr(gap, 'priority', 'medium'),
                'data_type': getattr(gap, 'data_type', 'unknown')
            })
        else:
            # 未知类型，尝试提取基本属性
            gap_dict = {}
            for attr in ['symbol', 'start_date', 'end_date', 'missing_days',
                         'priority', 'data_type']:
                if hasattr(gap, attr):
                    value = getattr(gap, attr)
                    if attr in ['start_date', 'end_date']:
                        gap_dict[attr] = str(value)
                    else:
                        gap_dict[attr] = value
                else:
                    gap_dict[attr] = 'N/A' if attr in ['symbol', 'start_date',
                                                         'end_date', 'priority', 'data_type'] else 0
            converted_gaps.append(gap_dict)

    return converted_gaps
'''

    print("=== UI兼容的缺口转换器代码 ===")
    print(converter_code)
    print("\n这个函数可以添加到unified_data_status_service.py中，")
    print("然后在所有返回gaps的方法中使用，确保UI层始终获得字典格式的数据。")


if __name__ == "__main__":
    test_conversion()
    print("\n" + "=" * 60)
    create_ui_compatible_gaps_converter()

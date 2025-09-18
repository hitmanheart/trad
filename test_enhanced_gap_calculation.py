#!/usr/bin/env python3
"""
测试增强的缺口计算逻辑
"""

import sys

sys.path.append("/app")

from services.gap_analysis_service import GapAnalysisService
from trad_data.data_type_definitions import DataType


def test_enhanced_gap_calculation():
    """测试增强的缺口计算逻辑"""
    print("=== 测试增强的缺口计算逻辑 ===")

    try:
        # 初始化服务
        service = GapAnalysisService()
        print("✓ GapAnalysisService 初始化成功")

        # 测试单个股票的缺口分析
        print("\n--- 测试单个股票缺口分析 ---")
        try:
            print("开始调用analyze_gaps...")

            # 直接测试缺口分析，看看是否会降级到原有逻辑
            print("测试缺口分析服务（可能会降级到原有逻辑）...")

            # 添加更多调试信息
            print("调用analyze_gaps方法...")
            try:
                result = service.analyze_gaps(["000001"], DataType.FUND_DATA, use_full_market=False)
                print(f"analyze_gaps返回结果类型: {type(result)}")
                print(f"analyze_gaps返回结果值: {result}")
            except Exception as e:
                print(f"analyze_gaps抛出异常: {type(e).__name__}: {e}")
                import traceback

                traceback.print_exc()
                result = None

            if result is None:
                print("✗ 分析结果为None")
                return False

            print(f"✓ 分析完成，共分析 {result.total_symbols} 个标的")
            print(f"诊断信息: {result.diagnosis}")

            if result.gaps:
                print(f"发现 {len(result.gaps)} 个缺口:")
                for gap in result.gaps[:3]:  # 只显示前3个
                    print(f"  - {gap.symbol}: {gap.data_type}, 缺失 {gap.gap_days} 天数据")
            else:
                print("未发现数据缺口")
        except Exception as gap_error:
            print(f"✗ 缺口分析失败: {gap_error}")
            import traceback

            traceback.print_exc()
            return False

        # 显示详细的缺口信息
        if result.gaps:
            print("\n详细缺口信息:")
            for i, gap in enumerate(result.gaps[:5]):  # 只显示前5个缺口
                print(
                    f"  缺口{i + 1}: {gap.symbol} - {gap.start_date} ~ "
                    f"{gap.end_date} ({gap.gap_days}天)"
                )
                if gap.metadata:
                    print(f"    元数据: {gap.metadata}")

        print("\n✓ 增强缺口计算测试完成")

    except Exception as e:
        print(f"✗ 测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False

    return True


if __name__ == "__main__":
    success = test_enhanced_gap_calculation()
    sys.exit(0 if success else 1)

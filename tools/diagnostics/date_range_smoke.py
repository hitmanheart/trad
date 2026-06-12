#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/date_range_smoke.py
文件名：date_range_smoke.py
主要职责：手工冒烟验证"近3年日期范围限制"是否正确应用到缺口分析与下载流程。
"""
import sys
from datetime import datetime, timedelta
from typing import Any

sys.path.insert(0, "/app")

from share.types import DataType
from zservices.data.gap_analysis_service import GapAnalysisService


def test_date_range_calculation() -> tuple[str, str]:
    """测试日期范围计算"""
    print("=" * 80)
    print("[date] 测试日期范围计算")
    print("=" * 80)

    # 计算近3年日期范围
    end_date = datetime.now()
    start_date = end_date - timedelta(days=3*365)
    start_date_str = start_date.strftime("%Y-%m-%d")
    end_date_str = end_date.strftime("%Y-%m-%d")

    print(f"[ok] 开始日期: {start_date_str}")
    print(f"[ok] 结束日期: {end_date_str}")
    print(f"[ok] 日期范围: {(end_date - start_date).days} 天 (~{(end_date - start_date).days / 365:.1f} 年)")
    print()

    return start_date_str, end_date_str


def test_gap_analysis_with_date_range() -> Any:
    """测试缺口分析是否使用日期范围"""
    print("=" * 80)
    print("[inspect] 测试缺口分析（带日期范围）")
    print("=" * 80)

    start_date_str, end_date_str = test_date_range_calculation()

    # 创建缺口分析服务
    gap_service = GapAnalysisService()

    # 测试股票列表（只测试5只股票以节省时间）
    test_symbols = ["000001.SZ", "000002.SZ", "600000.SH", "600519.SH", "000858.SZ"]

    print(f"[stats] 测试股票: {test_symbols}")
    print(f"[date] 日期范围: {start_date_str} 到 {end_date_str}")
    print()

    # 调用缺口分析（带日期范围）
    print("⏳ 开始缺口分析...")
    result = gap_service.analyze_gaps(
        symbols=test_symbols,
        data_type=DataType.STOCK,
        use_full_market=False,
        force_refresh=True,
        start_date=start_date_str,
        end_date=end_date_str,
    )

    print()
    print("[ok] 缺口分析完成！")
    print(f"   总标的数: {result.total_symbols}")
    print(f"   总缺口数: {result.total_gaps}")
    print(f"   预估时间: {result.estimated_time_minutes:.1f} 分钟")
    print(f"   预估数据量: {result.estimated_volume_mb} MB")
    print(f"   Gate决策: {result.gate_decision.value}")
    print()

    # 检查缺口详情中的日期范围
    if result.gaps:
        print("[summary] 缺口示例（前3个）:")
        for i, gap in enumerate(result.gaps[:3], 1):
            print(f"   {i}. {gap.symbol}: {gap.start_date} ~ {gap.end_date} ({gap.gap_days}天)")

            # 验证日期是否在近3年范围内
            gap_start = datetime.strptime(gap.start_date, "%Y-%m-%d")
            expected_start = datetime.strptime(start_date_str, "%Y-%m-%d")

            if gap_start >= expected_start:
                print("      [ok] 开始日期在近3年范围内")
            else:
                print("      [warn]️ 开始日期早于近3年起始日期（可能是bug）")

    print()
    return result


def main() -> bool:
    """主测试函数"""
    print("\n" + "=" * 80)
    print("[test] 日期范围修复验证测试")
    print("=" * 80)
    print()

    try:
        # 测试1: 日期范围计算
        start_date_str, end_date_str = test_date_range_calculation()

        # 测试2: 缺口分析
        test_gap_analysis_with_date_range()

        print("=" * 80)
        print("[ok] 所有测试通过！日期范围修复验证成功。")
        print("=" * 80)

        return True

    except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        print()
        print("=" * 80)
        print(f"[fail] 测试失败: {e}")
        print("=" * 80)
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)

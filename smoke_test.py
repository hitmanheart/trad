#!/usr/bin/env python3
"""手工冒烟测试脚本

测试 estimated_time/estimated_volume 估算逻辑的一致性
通过模拟缺口数据验证两个估算函数的结果是否一致
"""

import json
from datetime import datetime


def simulate_gap_info(symbol, start_date, end_date, gap_days):
    """模拟 GapInfo 对象"""

    class MockGapInfo:
        def __init__(self, symbol, start_date, end_date, gap_days):
            self.symbol = symbol
            self.start_date = start_date
            self.end_date = end_date
            self.gap_days = gap_days
            self.data_type = "stock"
            self.priority = "medium"

    return MockGapInfo(symbol, start_date, end_date, gap_days)


def estimate_download_time_from_gaps_v1(gaps):
    """模拟 UnifiedDataDownloader._estimate_download_time_from_gaps 逻辑"""
    total_seconds = 0
    for gap in gaps:
        if hasattr(gap, "start_date") and hasattr(gap, "end_date"):
            start_date = gap.start_date
            end_date = gap.end_date
            if isinstance(start_date, str):
                start = datetime.strptime(start_date, "%Y-%m-%d")
            else:
                start = start_date
            if isinstance(end_date, str):
                end = datetime.strptime(end_date, "%Y-%m-%d")
            else:
                end = end_date
            days = (end - start).days + 1
        else:
            continue

        # 假设交易日约为总天数的70%
        trading_days = int(days * 0.7)
        total_seconds += trading_days * 2

    return total_seconds / 60  # 转换为分钟


def estimate_data_volume_from_gaps_v1(gaps, data_type="stock"):
    """模拟 UnifiedDataDownloader._estimate_data_volume_from_gaps 逻辑"""
    total_mb = 0
    kb_per_day = 200 if data_type == "fund" else 50  # 股票数据：50KB/天

    for gap in gaps:
        if hasattr(gap, "start_date") and hasattr(gap, "end_date"):
            start_date = gap.start_date
            end_date = gap.end_date
            if isinstance(start_date, str):
                start = datetime.strptime(start_date, "%Y-%m-%d")
            else:
                start = start_date
            if isinstance(end_date, str):
                end = datetime.strptime(end_date, "%Y-%m-%d")
            else:
                end = end_date
            days = (end - start).days + 1
        else:
            continue

        # 假设交易日约为总天数的70%
        trading_days = int(days * 0.7)
        total_mb += (trading_days * kb_per_day) / 1024  # 转换为MB

    return int(total_mb)


def estimate_download_resources_v2(gaps, data_type="stock"):
    """模拟 GapAnalysisService 中的估算逻辑"""
    if not gaps:
        return {"estimated_time_minutes": 0.0, "estimated_volume_mb": 0}

    total_days = sum(gap.gap_days for gap in gaps)

    # 基于数据类型的估算参数
    if data_type == "fund":
        minutes_per_day = 0.05
        mb_per_day = 0.2
    elif data_type == "index":
        minutes_per_day = 0.03
        mb_per_day = 0.1
    else:  # stock
        minutes_per_day = 0.1
        mb_per_day = 0.05

    estimated_time = total_days * minutes_per_day
    estimated_volume = int(total_days * mb_per_day)

    return {"estimated_time_minutes": estimated_time, "estimated_volume_mb": estimated_volume}


def main():
    print("=== 手工冒烟测试：estimated_time/estimated_volume 估算逻辑一致性 ===")

    # 创建模拟缺口数据
    test_gaps = [
        simulate_gap_info(
            "000001.SZ", datetime(2024, 1, 1), datetime(2024, 1, 31), 22
        ),  # 22个交易日
        simulate_gap_info(
            "000002.SZ", datetime(2024, 2, 1), datetime(2024, 2, 29), 20
        ),  # 20个交易日
    ]

    try:
        print(
            f"\n测试数据：{len(test_gaps)} 个缺口，"
            f"总计 {sum(gap.gap_days for gap in test_gaps)} 个交易日"
        )

        # 1. 测试 UnifiedDataDownloader 估算逻辑 (v1)
        print("\n1. 测试 UnifiedDataDownloader 估算逻辑...")
        v1_time = estimate_download_time_from_gaps_v1(test_gaps)
        v1_volume = estimate_data_volume_from_gaps_v1(test_gaps, "stock")

        print("=== UnifiedDataDownloader 估算结果 ===")
        v1_metrics = {"estimated_time": round(v1_time, 2), "estimated_volume": v1_volume}
        print(json.dumps(v1_metrics, indent=2, ensure_ascii=False))

        # 2. 测试 GapAnalysisService 估算逻辑 (v2)
        print("\n2. 测试 GapAnalysisService 估算逻辑...")
        v2_result = estimate_download_resources_v2(test_gaps, "stock")

        print("=== GapAnalysisService 估算结果 ===")
        v2_metrics = {
            "estimated_time": v2_result["estimated_time_minutes"],
            "estimated_volume": v2_result["estimated_volume_mb"],
        }
        print(json.dumps(v2_metrics, indent=2, ensure_ascii=False))

        # 3. 一致性检查
        print("\n=== 一致性检查 ===")
        time_consistent = abs(v1_metrics["estimated_time"] - v2_metrics["estimated_time"]) < 0.1
        volume_consistent = v1_metrics["estimated_volume"] == v2_metrics["estimated_volume"]

        print(f"estimated_time 近似一致 (差异<0.1分钟): {time_consistent}")
        print(f"  - UnifiedDataDownloader: {v1_metrics['estimated_time']} 分钟")
        print(f"  - GapAnalysisService: {v2_metrics['estimated_time']} 分钟")
        print(
            f"  - 差异: {abs(v1_metrics['estimated_time'] - v2_metrics['estimated_time']):.3f} 分钟"
        )

        print(f"estimated_volume 一致: {volume_consistent}")
        print(f"  - UnifiedDataDownloader: {v1_metrics['estimated_volume']} MB")
        print(f"  - GapAnalysisService: {v2_metrics['estimated_volume']} MB")

        # 4. 总结
        print("\n=== 冒烟测试总结 ===")
        if time_consistent and volume_consistent:
            print("✅ 通过：estimated_time/estimated_volume 估算逻辑基本一致")
            print("   两种估算方法的结果在可接受范围内")
            return True
        else:
            print("❌ 失败：estimated_time/estimated_volume 估算逻辑存在差异")
            if not time_consistent:
                diff = abs(v1_metrics["estimated_time"] - v2_metrics["estimated_time"])
                print(f"  - 时间估算差异过大: {diff:.3f} 分钟 (阈值: 0.1分钟)")
            if not volume_consistent:
                print(
                    f"  - 数据量估算不一致: "
                    f"{v1_metrics['estimated_volume']} vs {v2_metrics['estimated_volume']} MB"
                )

            print("\n🔍 可能原因分析:")
            print("  - UnifiedDataDownloader 使用基于日期范围的计算 (考虑交易日70%比例)")
            print("  - GapAnalysisService 使用基于gap_days的直接计算")
            print("  - 两种方法的参数设置可能不同 (每日时间/数据量系数)")
            return False

    except Exception as e:
        print(f"❌ 冒烟测试执行失败: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)

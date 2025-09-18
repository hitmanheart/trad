#!/usr/bin/env python3
"""
元数据准确性验证脚本
验证元数据管理器计算的缺口数量是否与实际文件系统情况一致
"""

import os
import sys
from datetime import datetime

# 添加项目路径
sys.path.append("/app")

from core.data.data_gap_planner import DataGapPlanner
from trad_data.metadata.manager_factory import MetaManagerFactory


def count_actual_files(data_dir: str, pattern: str = "*.csv") -> dict:
    """统计实际文件系统中的文件数量"""
    result = {"total_files": 0, "by_symbol": {}, "date_range": {"start": None, "end": None}}

    if not os.path.exists(data_dir):
        print(f"数据目录不存在: {data_dir}")
        return result

    # 扫描所有CSV文件
    for _root, _dirs, files in os.walk(data_dir):
        for file in files:
            if file.endswith(".csv"):
                result["total_files"] += 1

                # 尝试从文件名提取股票代码
                symbol = None
                if "_" in file:
                    parts = file.split("_")
                    if len(parts) > 0:
                        symbol = parts[0]

                if symbol:
                    if symbol not in result["by_symbol"]:
                        result["by_symbol"][symbol] = 0
                    result["by_symbol"][symbol] += 1

    return result


def test_metadata_accuracy():
    """测试元数据准确性"""
    print("=== 元数据准确性验证 ===")
    print(f"测试时间: {datetime.now()}")
    print()

    # 测试数据类型
    test_types = [
        ("stock_daily", "/app/trad_data/unified/raw/stock/daily"),
        ("fund", "/app/trad_data/unified/raw/fund"),
        ("stock_fundamental", "/app/trad_data/unified/raw/stock/fundamental"),
    ]

    for data_type, data_dir in test_types:
        print(f"\n--- 测试 {data_type} ---")

        # 1. 获取元数据管理器的统计
        try:
            manager = MetaManagerFactory.get_manager(data_type)
            if manager:
                metadata = manager.get_metadata()
                meta_file_count = metadata.get("file_count", 0)
                meta_date_range = metadata.get("date_range", {})
                print(f"元数据统计 - 文件数: {meta_file_count}")
                print(f"元数据统计 - 日期范围: {meta_date_range}")
            else:
                print(f"无法获取 {data_type} 的元数据管理器")
                meta_file_count = 0
        except Exception as e:
            print(f"获取元数据失败: {e}")
            meta_file_count = 0

        # 2. 统计实际文件系统
        actual_stats = count_actual_files(data_dir)
        actual_file_count = actual_stats["total_files"]
        print(f"实际文件数: {actual_file_count}")
        print(f"按股票分组: {len(actual_stats['by_symbol'])} 个股票")

        # 3. 对比结果
        if meta_file_count == actual_file_count:
            print(f"✅ 文件数量一致: {meta_file_count}")
        else:
            print(f"❌ 文件数量不一致: 元数据={meta_file_count}, 实际={actual_file_count}")
            print(f"   差异: {abs(meta_file_count - actual_file_count)} 个文件")

        # 4. 显示部分股票统计
        if actual_stats["by_symbol"]:
            print("前5个股票的文件数:")
            for _i, (symbol, count) in enumerate(list(actual_stats["by_symbol"].items())[:5]):
                print(f"  {symbol}: {count} 个文件")

    print("\n=== 缺口分析测试 ===")

    # 测试缺口分析
    try:
        gap_planner = DataGapPlanner()

        # 使用少量股票进行测试
        test_symbols = ["000001", "000002", "000004"]  # 从实际文件中看到的股票

        print(f"测试股票: {test_symbols}")

        # 分析股票日线数据缺口
        window_start = "2024-01-01"
        window_end = "2025-01-15"

        gaps = gap_planner.analyze_gaps(
            symbols=test_symbols,
            window_start=window_start,
            window_end=window_end,
            enable_integrity_check=False,  # 暂时禁用完整性检查以避免复杂性
        )

        print(f"发现缺口数量: {len(gaps)}")
        if gaps:
            print("缺口详情:")
            for gap in gaps[:3]:  # 只显示前3个
                print(f"  股票: {gap.get('symbol', 'N/A')}")
                print(f"  缺口范围: {gap.get('start_date', 'N/A')} - {gap.get('end_date', 'N/A')}")
                print(f"  缺失天数: {gap.get('missing_days', 'N/A')}")

    except Exception as e:
        print(f"缺口分析失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    test_metadata_accuracy()

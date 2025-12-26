#!/usr/bin/env python3
"""数据一致性验证脚本
验证UI展示与增量下载使用相同的数据口径
对比已有-应有-差距三项数字的一致性
"""

import os
import sys
from datetime import datetime
from pathlib import Path

# 将项目路径添加到系统路径中
sys.path.insert(0, "/app")

from zservices.unified_data_status_service import unified_data_status_service

from config.path_manager import get_path_manager
from share.types import DataType
from zservices.services.gap_analysis_service import (  # type: ignore[attr-defined]
    get_gap_analysis_service,
)


def get_sample_symbols():
    """获取测试用的股票代码样本"""
    return ["000001", "000002", "000004", "600000", "600036"]


def count_actual_files(data_type="stock"):
    """统计实际存在的数据文件数量"""
    try:
        path_manager = get_path_manager()
        data_root = path_manager.get_data_dir("raw")
        if data_type == "stock":
            stock_dir = Path(data_root) / "stock" / "daily"
        elif data_type == "fund_data":
            stock_dir = Path(data_root) / "fund"
        else:
            return 0, []

        if not stock_dir.exists():
            return 0, []

        existing_symbols = []
        file_count = 0

        if data_type == "stock":
            # 股票数据：检查每个股票目录下的CSV文件
            for symbol_dir in stock_dir.iterdir():
                if symbol_dir.is_dir():
                    csv_files = list(symbol_dir.glob("*.csv"))
                    if csv_files:
                        existing_symbols.append(symbol_dir.name)
                        file_count += len(csv_files)
        elif data_type == "fund_data":
            # 资金数据：直接检查CSV文件
            csv_files = list(stock_dir.glob("*.csv"))
            file_count = len(csv_files)
            for csv_file in csv_files:
                # 从文件名提取基金代码
                symbol = csv_file.stem.split("_")[0]
                if symbol not in existing_symbols:
                    existing_symbols.append(symbol)

        return file_count, existing_symbols
    except Exception as e:
        print(f"统计实际文件失败: {e}")
        return 0, []


def validate_stock_data_consistency():
    """验证股票数据的一致性"""
    print("\n=== 股票数据一致性验证 ===")

    # 1. 获取样本股票代码
    sample_symbols = get_sample_symbols()
    print(f"测试样本: {sample_symbols}")

    # 2. 统计实际文件情况
    actual_files, existing_symbols = count_actual_files("stock")
    print("\n实际文件统计:")
    print(f"  - 文件总数: {actual_files}")
    print(f"  - 有数据的股票: {len(existing_symbols)} 个")
    print(f"  - 有数据的股票代码: {existing_symbols}")

    # 3. 获取系统口径的缺口分析
    try:
        status_service = unified_data_status_service
        gap_service = get_gap_analysis_service()

        # 使用UnifiedDataStatusService分析
        print("\n系统口径分析 (UnifiedDataStatusService):")
        analysis_result = status_service.analyze_data_status_and_gaps(
            symbols=sample_symbols,
            data_type="stock",
            use_cache=False,
        )

        print(f"  - 状态级别: {analysis_result.status_info.status_level.name}")
        print(f"  - 总股票数: {analysis_result.status_info.total_symbols}")
        print(f"  - 有缺口股票数: {analysis_result.status_info.symbols_with_gaps}")
        print(f"  - 总缺失天数: {analysis_result.status_info.total_missing_days}")
        print(f"  - 缺口总数: {len(analysis_result.gaps)}")

        # 显示缺口详情
        if analysis_result.gaps:
            print("  - 缺口详情:")
            for gap in analysis_result.gaps[:3]:  # 只显示前3个
                print(
                    f"    * {gap.get('symbol', 'N/A')}: {gap.get('start_date', 'N/A')}"
                    f"~ {gap.get('end_date', 'N/A')} ({gap.get('missing_days', 0)}天)",
                )
            if len(analysis_result.gaps) > 3:
                print(f"    * ... 还有 {len(analysis_result.gaps) - 3} 个缺口")

        # 使用GapAnalysisService分析
        print("\n缺口分析服务 (GapAnalysisService):")
        gap_result = gap_service.analyze_gaps(
            symbols=sample_symbols,
            data_type=DataType.STOCK,
            use_full_market=False,
        )

        print(f"  - 缺口总数: {len(gap_result.gaps)}")
        print(f"  - Gate决策: {gap_result.gate_decision.name}")

        # 对比分析
        print("\n一致性对比:")
        unified_gaps = len(analysis_result.gaps)
        gap_service_gaps = len(gap_result.gaps)
        print(f"  - UnifiedDataStatusService缺口数: {unified_gaps}")
        print(f"  - GapAnalysisService缺口数: {gap_service_gaps}")
        print(f"  - 缺口数一致性: {'✅ 一致' if unified_gaps == gap_service_gaps else '❌ 不一致'}")

        # 验证缺口股票与实际文件的一致性
        gap_symbols = set(gap.get("symbol", "") for gap in analysis_result.gaps)
        missing_symbols = set(sample_symbols) - set(existing_symbols)
        print(f"  - 系统检测缺口股票: {gap_symbols}")
        print(f"  - 实际缺失文件股票: {missing_symbols}")
        print(f"  - 缺口股票一致性: {'✅ 一致' if gap_symbols == missing_symbols else '❌ 不一致'}")

        return {
            "actual_files": actual_files,
            "existing_symbols": len(existing_symbols),
            "unified_gaps": unified_gaps,
            "gap_service_gaps": gap_service_gaps,
            "consistency": unified_gaps == gap_service_gaps and gap_symbols == missing_symbols,
        }

    except Exception as e:
        print(f"❌ 系统口径分析失败: {e}")
        import traceback

        traceback.print_exc()
        return None


def validate_fund_data_consistency():
    """验证资金数据的一致性"""
    print("\n=== 资金数据一致性验证 ===")

    # 1. 统计实际文件情况
    actual_files, existing_symbols = count_actual_files("fund_data")
    print("实际文件统计:")
    print(f"  - 文件总数: {actual_files}")
    print(f"  - 有数据的基金: {len(existing_symbols)} 个")

    # 2. 获取系统口径分析（如果有资金数据的话）
    try:
        status_service = unified_data_status_service

        # 使用部分基金代码进行测试
        test_symbols = existing_symbols[:5] if existing_symbols else ["000001"]
        print(f"测试样本: {test_symbols}")

        analysis_result = status_service.analyze_data_status_and_gaps(
            symbols=test_symbols,
            data_type="fund_daily",
            use_cache=False,
        )

        print("\n系统口径分析:")
        print(f"  - 状态级别: {analysis_result.status_info.status_level.name}")
        print(f"  - 缺口总数: {len(analysis_result.gaps)}")

        return {
            "actual_files": actual_files,
            "existing_symbols": len(existing_symbols),
            "system_gaps": len(analysis_result.gaps),
        }

    except Exception as e:
        print(f"❌ 资金数据分析失败: {e}")
        return {"actual_files": actual_files, "existing_symbols": len(existing_symbols)}


def validate_path_consistency():
    """验证路径配置的一致性"""
    print("\n=== 路径配置一致性验证 ===")

    try:
        # 获取PathManager的路径配置
        path_manager = get_path_manager()
        data_root = path_manager.get_data_dir()
        raw_root = path_manager.get_data_dir("raw")

        print("PathManager配置:")
        print(f"  - 数据根目录: {data_root}")
        print(f"  - Raw数据目录: {raw_root}")

        # 获取GapAnalysisService的路径配置
        gap_service = get_gap_analysis_service()
        gap_data_root = gap_service.data_root

        print("\nGapAnalysisService配置:")
        print(f"  - 数据根目录: {gap_data_root}")

        # 检查一致性
        paths_consistent = str(gap_data_root) == str(raw_root)
        print(f"\n路径一致性: {'✅ 一致' if paths_consistent else '❌ 不一致'}")

        # 检查目录是否存在
        print("\n目录存在性检查:")
        print(f"  - {raw_root} 存在: {os.path.exists(raw_root)}")
        print(f"  - {raw_root}/stock 存在: {os.path.exists(os.path.join(raw_root, 'stock'))}")
        print(f"  - {raw_root}/fund 存在: {os.path.exists(os.path.join(raw_root, 'fund'))}")

        return paths_consistent

    except Exception as e:
        print(f"❌ 路径一致性检查失败: {e}")
        return False


def generate_consistency_report(stock_result, fund_result, path_consistent):
    """生成一致性验证报告"""
    print("\n" + "=" * 60)
    print("数据一致性验证报告")
    print("=" * 60)

    print(f"\n📊 验证时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # 路径一致性
    print(f"\n🔧 路径配置一致性: {'✅ 通过' if path_consistent else '❌ 失败'}")

    # 股票数据一致性
    if stock_result:
        print("\n📈 股票数据一致性:")
        print(f"  - 实际文件数: {stock_result['actual_files']}")
        print(f"  - 有数据股票数: {stock_result['existing_symbols']}")
        print(f"  - 系统检测缺口数: {stock_result['unified_gaps']}")
        print(f"  - 缺口服务检测数: {stock_result['gap_service_gaps']}")
        print(f"  - 整体一致性: {'✅ 通过' if stock_result['consistency'] else '❌ 失败'}")
    else:
        print("\n📈 股票数据一致性: ❌ 验证失败")

    # 资金数据一致性
    if fund_result:
        print("\n💰 资金数据一致性:")
        print(f"  - 实际文件数: {fund_result['actual_files']}")
        print(f"  - 有数据基金数: {fund_result['existing_symbols']}")
        if "system_gaps" in fund_result:
            print(f"  - 系统检测缺口数: {fund_result['system_gaps']}")

    # 总体结论
    overall_success = (
        path_consistent
        and (stock_result and stock_result["consistency"])
        and fund_result is not None
    )

    print(f"\n🎯 总体结论: {'✅ 数据一致性验证通过' if overall_success else '❌ 存在一致性问题'}")

    if not overall_success:
        print("\n⚠️  建议修复措施:")
        if not path_consistent:
            print("  - 统一路径配置，确保所有服务使用相同的数据根目录")
        if stock_result and not stock_result["consistency"]:
            print("  - 检查股票数据缺口检测逻辑，确保与实际文件状态一致")
        if fund_result is None:
            print("  - 修复资金数据分析功能")

    return overall_success


def main():
    """主函数"""
    print("开始数据一致性验证...")

    # 1. 验证路径一致性
    path_consistent = validate_path_consistency()

    # 2. 验证股票数据一致性
    stock_result = validate_stock_data_consistency()

    # 3. 验证资金数据一致性
    fund_result = validate_fund_data_consistency()

    # 4. 生成报告
    overall_success = generate_consistency_report(stock_result, fund_result, path_consistent)

    return overall_success


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)

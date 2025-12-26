#!/usr/bin/env python3
"""数据一致性深度调研脚本
对比地面真值与系统口径，识别路径不一致和数据差异问题
"""

import sys

sys.path.insert(0, "/app")

import os

import pandas as pd
from zservices.services.unified_data_status_service import unified_data_status_service

from config.path_manager import get_path_manager
from trad_data.metadata.manager_factory import MetaManagerFactory
from zservices.services.gap_analysis_service import (  # type: ignore[attr-defined]
    get_gap_analysis_service,
)


def investigate_path_consistency():
    """调研路径一致性问题"""
    print("=== 路径一致性调研 ===")

    try:
        # 1. 获取各服务的路径配置
        path_manager = get_path_manager()
        gap_service = get_gap_analysis_service()

        print("\n1. 路径配置对比:")
        print(f"PathManager数据根路径: {path_manager.get_data_dir()}")
        print(f"GapAnalysisService数据根路径: {gap_service.data_root}")

        # 2. 检查实际文件系统路径
        data_root = path_manager.get_data_dir()
        print("\n2. 实际文件系统检查:")
        print(f"数据根目录存在: {os.path.exists(data_root)}")

        if os.path.exists(data_root):
            # 列出数据根目录下的子目录
            subdirs = [
                d for d in os.listdir(data_root) if os.path.isdir(os.path.join(data_root, d))
            ]
            print(f"数据根目录子目录: {subdirs}")

            # 检查股票数据目录
            stock_dir = os.path.join(data_root, "stock")
            if os.path.exists(stock_dir):
                stock_subdirs = [
                    d for d in os.listdir(stock_dir) if os.path.isdir(os.path.join(stock_dir, d))
                ]
                print(f"股票数据子目录: {stock_subdirs}")

                # 检查daily数据
                daily_dir = os.path.join(stock_dir, "daily")
                if os.path.exists(daily_dir):
                    daily_files = os.listdir(daily_dir)
                    print(f"日线数据目录文件数: {len(daily_files)}")
                    print(f"前五个文件/目录: {daily_files[:5]}")

        # 3. 检查MetaManager的路径配置
        print("\n3. MetaManager路径配置:")
        stock_manager = MetaManagerFactory.get_manager("stock")
        if stock_manager:
            print(f"StockDailyDataMetaManager数据根路径: {stock_manager.data_root}")
            print(f"StockDailyDataMetaManager文件数量: {stock_manager.get_file_count()}")

        fund_manager = MetaManagerFactory.get_manager("fund_daily")
        if fund_manager:
            print(f"FundDataMetaManager数据根路径: {fund_manager.data_root}")
            print(f"FundDataMetaManager文件数量: {fund_manager.get_file_count()}")

    except Exception as e:
        print(f"❌ 路径一致性调研失败: {e}")
        import traceback

        traceback.print_exc()


def investigate_data_ground_truth():
    """调研地面真值数据情况"""
    print("\n=== 地面真值数据调研 ===")

    try:
        path_manager = get_path_manager()
        data_root = path_manager.get_data_dir()

        # 1. 统计实际文件数量和大小
        print("\n1. 实际文件统计:")

        total_files = 0
        total_size = 0
        file_types = {}

        for root, _dirs, files in os.walk(data_root):
            for file in files:
                file_path = os.path.join(root, file)
                if os.path.exists(file_path):
                    file_size = os.path.getsize(file_path)
                    total_files += 1
                    total_size += file_size

                    # 统计文件类型
                    ext = os.path.splitext(file)[1].lower()
                    file_types[ext] = file_types.get(ext, 0) + 1

        print(f"总文件数: {total_files}")
        print(f"总大小: {total_size / (1024 * 1024):.2f} MB")
        print(f"文件类型分布: {file_types}")

        # 2. 按数据类型统计
        print("\n2. 按数据类型统计:")

        data_types = ["stock", "fund", "index"]
        for data_type in data_types:
            type_dir = os.path.join(data_root, data_type)
            if os.path.exists(type_dir):
                type_files = 0
                type_size = 0

                for root, _dirs, files in os.walk(type_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        if os.path.exists(file_path):
                            type_files += 1
                            type_size += os.path.getsize(file_path)

                print(f"{data_type}数据: {type_files}个文件, {type_size / (1024 * 1024):.2f} MB")
            else:
                print(f"{data_type}数据目录不存在")

        # 3. 检查具体股票数据
        print("\n3. 具体股票数据检查:")

        stock_daily_dir = os.path.join(data_root, "stock", "daily")
        if os.path.exists(stock_daily_dir):
            stock_symbols = []
            for item in os.listdir(stock_daily_dir):
                item_path = os.path.join(stock_daily_dir, item)
                if os.path.isdir(item_path):
                    stock_symbols.append(item)
                elif item.endswith(".csv"):
                    # 直接的CSV文件
                    symbol = os.path.splitext(item)[0].replace("_daily", "")
                    stock_symbols.append(symbol)

            print(f"发现股票代码数量: {len(stock_symbols)}")
            print(f"前10个股票代码: {stock_symbols[:10]}")

            # 检查具体股票的数据文件
            if stock_symbols:
                sample_symbol = stock_symbols[0]
                sample_dir = os.path.join(stock_daily_dir, sample_symbol)
                sample_file = os.path.join(stock_daily_dir, f"{sample_symbol}_daily.csv")

                if os.path.exists(sample_dir):
                    sample_files = os.listdir(sample_dir)
                    print(f"样本股票{sample_symbol}目录文件: {sample_files}")
                elif os.path.exists(sample_file):
                    file_size = os.path.getsize(sample_file)
                    print(f"样本股票{sample_symbol}文件大小: {file_size} bytes")

                    # 尝试读取文件内容
                    try:
                        df = pd.read_csv(sample_file)
                        print(f"样本股票{sample_symbol}数据行数: {len(df)}")
                        if len(df) > 0:
                            print(f"数据列: {list(df.columns)}")
                            if "date" in df.columns:
                                print(f"日期范围: {df['date'].min()} - {df['date'].max()}")
                    except Exception as e:
                        print(f"读取样本文件失败: {e}")

    except Exception as e:
        print(f"❌ 地面真值调研失败: {e}")
        import traceback

        traceback.print_exc()


def investigate_system_vs_ground_truth():
    """对比系统口径与地面真值"""
    print("\n=== 系统口径 vs 地面真值对比 ===")

    try:
        # 1. 系统口径统计
        print("\n1. 系统口径统计:")

        status_service = unified_data_status_service

        # 测试股票代码
        test_symbols = ["000001", "000002", "000004", "600000", "600036"]

        # 获取系统状态
        system_status = status_service.get_quick_status(
            symbols=test_symbols,
            data_type="stock",
            use_cache=False,
        )

        print(f"系统检测到的缺口数量: {len(system_status.gaps) if system_status.gaps else 0}")
        print(f"系统状态级别: {system_status.status_level}")
        print(f"系统状态消息: {system_status.message}")

        if system_status.gaps:
            print("\n系统检测的缺口详情:")
            for i, gap in enumerate(system_status.gaps[:3]):
                print(
                    f"  缺口{i + 1}: {gap.get('symbol')} ("
                    f"{gap.get('start_date')} - {gap.get('end_date')}, "
                    f"{gap.get('missing_days')}天",
                )

        # 2. 地面真值验证
        print("\n2. 地面真值验证:")

        path_manager = get_path_manager()
        data_root = path_manager.get_data_dir()
        stock_daily_dir = os.path.join(data_root, "stock", "daily")

        ground_truth_files = {}
        ground_truth_data = {}

        for symbol in test_symbols:
            # 检查文件是否存在
            symbol_file = os.path.join(stock_daily_dir, f"{symbol}_daily.csv")
            symbol_dir = os.path.join(stock_daily_dir, symbol)

            file_exists = False
            data_info = None

            if os.path.exists(symbol_file):
                file_exists = True
                try:
                    df = pd.read_csv(symbol_file)
                    data_info = {"rows": len(df), "columns": list(df.columns), "date_range": None}
                    if "date" in df.columns and len(df) > 0:
                        data_info["date_range"] = (df["date"].min(), df["date"].max())
                except Exception as e:
                    data_info = {"error": str(e)}
            elif os.path.exists(symbol_dir):
                dir_files = os.listdir(symbol_dir)
                if dir_files:
                    file_exists = True
                    data_info = {"dir_files": dir_files}

            ground_truth_files[symbol] = file_exists
            ground_truth_data[symbol] = data_info

            print(f"  {symbol}: 文件存在={file_exists}, 数据信息={data_info}")

        # 3. 一致性对比分析
        print("\n3. 一致性对比分析:")

        system_gaps_symbols = set()
        if system_status.gaps:
            system_gaps_symbols = {gap.get("symbol") for gap in system_status.gaps}

        ground_truth_missing = {
            symbol for symbol, exists in ground_truth_files.items() if not exists
        }

        print(f"系统检测有缺口的股票: {system_gaps_symbols}")
        print(f"地面真值缺失文件的股票: {ground_truth_missing}")

        # 检查一致性
        consistent = system_gaps_symbols == ground_truth_missing
        print(f"系统口径与地面真值一致性: {'✅ 一致' if consistent else '❌ 不一致'}")

        if not consistent:
            only_in_system = system_gaps_symbols - ground_truth_missing
            only_in_ground = ground_truth_missing - system_gaps_symbols

            if only_in_system:
                print(f"  仅系统检测到缺口: {only_in_system}")
            if only_in_ground:
                print(f"  仅地面真值缺失: {only_in_ground}")

    except Exception as e:
        print(f"❌ 系统对比调研失败: {e}")
        import traceback

        traceback.print_exc()


def main():
    """主函数：执行完整的数据一致性调研"""
    print("开始数据一致性深度调研...")
    print("=" * 60)

    # 1. 路径一致性调研
    investigate_path_consistency()

    # 2. 地面真值数据调研
    investigate_data_ground_truth()

    # 3. 系统口径与地面真值对比
    investigate_system_vs_ground_truth()

    print("\n" + "=" * 60)
    print("数据一致性调研完成")

    print("\n=== 调研结论 ===")
    print("1. 路径配置：需要确认各服务使用的数据根路径是否一致")
    print("2. 地面真值：需要验证实际文件系统中的数据完整性")
    print("3. 系统口径：需要确认缺口检测逻辑与实际文件状态的一致性")
    print("4. 数据格式：需要统一GapInfo对象与字典格式的使用")


if __name__ == "__main__":
    main()

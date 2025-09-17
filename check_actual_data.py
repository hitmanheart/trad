#!/usr/bin/env python3
"""
实际数据统计脚本
统计当前存储的股票和资金数据的真实情况
"""

import os
import sys
from datetime import datetime

sys.path.append("/app")

from trad_data.metadata.manager_factory import MetaManagerFactory


def check_actual_data():
    """检查实际数据情况"""
    print("=== 实际数据统计 ===")
    print(f"检查时间: {datetime.now()}")

    # 1. 通过元数据管理器统计
    print("\n--- 元数据管理器统计 ---")

    # 股票数据
    try:
        stock_manager = MetaManagerFactory.get_manager("stock_daily")
        if stock_manager:
            stock_meta = stock_manager.get_metadata()
            print(f"股票文件数量: {stock_meta.get('file_count', 0)}")
            print(f"股票数据大小: {stock_meta.get('total_size_mb', 0)} MB")
            date_range = stock_meta.get("date_range", {})
            if date_range:
                print(
                    f"股票日期范围: {date_range.get('start_date')} 到 {date_range.get('end_date')}"
                )
            else:
                print("股票无日期范围信息")
        else:
            print("无法获取股票数据管理器")
    except Exception as e:
        print(f"股票数据统计失败: {e}")

    # 资金数据
    try:
        fund_manager = MetaManagerFactory.get_manager("fund")
        if fund_manager:
            fund_meta = fund_manager.get_metadata()
            print(f"资金文件数量: {fund_meta.get('file_count', 0)}")
            print(f"资金数据大小: {fund_meta.get('total_size_mb', 0)} MB")
            fund_date_range = fund_meta.get("date_range", {})
            if fund_date_range:
                start_date = fund_date_range.get("start_date")
                end_date = fund_date_range.get("end_date")
                print(f"资金日期范围: {start_date} 到 {end_date}")
            else:
                print("资金无日期范围信息")
        else:
            print("无法获取资金数据管理器")
    except Exception as e:
        print(f"资金数据统计失败: {e}")

    # 2. 直接文件系统统计
    print("\n--- 文件系统直接统计 ---")

    # 股票目录
    stock_dir = "/app/trad_data/unified/raw/stock/daily"
    if os.path.exists(stock_dir):
        try:
            stock_files = [f for f in os.listdir(stock_dir) if f.endswith(".csv")]
            print(f"股票目录实际CSV文件数: {len(stock_files)}")
            if stock_files:
                print(f"股票文件示例: {stock_files[:3]}")
        except Exception as e:
            print(f"读取股票目录失败: {e}")
    else:
        print("股票目录不存在")

    # 资金目录
    fund_dir = "/app/trad_data/unified/raw/fund"
    if os.path.exists(fund_dir):
        try:
            fund_files = [f for f in os.listdir(fund_dir) if f.endswith(".csv")]
            print(f"资金目录实际CSV文件数: {len(fund_files)}")

            # 分析资金文件涉及的股票
            unique_symbols = set()
            file_types = set()
            for f in fund_files[:20]:  # 分析前20个文件
                parts = f.split("_")
                if len(parts) >= 2:
                    unique_symbols.add(parts[0])
                if len(parts) >= 3:
                    file_types.add(parts[1])

            print(f"资金数据涉及股票数(前20个文件): {len(unique_symbols)}个")
            print(f"涉及股票: {sorted(list(unique_symbols))}")
            print(f"资金数据类型: {sorted(list(file_types))}")

            if fund_files:
                print(f"资金文件示例: {fund_files[:3]}")

        except Exception as e:
            print(f"读取资金目录失败: {e}")
    else:
        print("资金目录不存在")

    # 3. 计算数据天数
    print("\n--- 数据天数分析 ---")

    # 分析资金数据的日期范围
    if os.path.exists(fund_dir):
        try:
            fund_files = [f for f in os.listdir(fund_dir) if f.endswith(".csv")]
            dates = set()
            for f in fund_files:
                # 提取文件名中的日期 (格式: symbol_type_YYYYMMDD.csv)
                parts = f.replace(".csv", "").split("_")
                if len(parts) >= 3:
                    date_part = parts[-1]
                    if len(date_part) == 8 and date_part.isdigit():
                        dates.add(date_part)

            if dates:
                sorted_dates = sorted(list(dates))
                print(f"资金数据日期数量: {len(sorted_dates)}天")
                print(f"资金数据日期范围: {sorted_dates[0]} 到 {sorted_dates[-1]}")
                print(f"最近5个日期: {sorted_dates[-5:]}")
            else:
                print("无法从文件名提取日期信息")

        except Exception as e:
            print(f"分析资金数据日期失败: {e}")


if __name__ == "__main__":
    check_actual_data()
